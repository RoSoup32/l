#define NOMINMAX
#include <Windows.h>
#include <setupapi.h>
#include <devguid.h>
#pragma comment(lib, "setupapi.lib")
#pragma comment(lib, "ws2_32.lib")

#include <cstdio>
#include <cstdint>
#include <cstring>
#include <string>
#include <vector>
#include <algorithm>
#include <chrono>
#include <thread>

#include "vmmdll.h"

// ============================================================
//  GLOBALS
// ============================================================
static VMM_HANDLE g_vmm = nullptr;
static DWORD      g_gamePid = 0;
static uint64_t   g_gafAsyncKeyState = 0;
static int        g_winlogonPid = 0;
static uint8_t    g_keyState[64] = {};

static HANDLE     g_comHandle = INVALID_HANDLE_VALUE;
static bool       g_kmConnected = false;

static bool       g_active = true;
static float      g_sensitivity = 1.0f;
static int        g_pullPrimary = 3;
static int        g_pullSecondary = 2;
static int        g_delayPrimary = 10;
static int        g_delaySecondary = 12;
static bool       g_usePrimary = true;

// ============================================================
//  KMBOX B PRO (SERIAL)
// ============================================================
static std::string FindCOMPort()
{
    HDEVINFO hDevInfo = SetupDiGetClassDevsA(&GUID_DEVCLASS_PORTS, 0, 0, DIGCF_PRESENT);
    if (hDevInfo == INVALID_HANDLE_VALUE) return "";
    SP_DEVINFO_DATA d{}; d.cbSize = sizeof(d);
    std::string result;
    for (DWORD i = 0; SetupDiEnumDeviceInfo(hDevInfo, i, &d); ++i) {
        char buf[512]; DWORD n = 0;
        if (SetupDiGetDeviceRegistryPropertyA(hDevInfo, &d, SPDRP_FRIENDLYNAME,
                NULL, (PBYTE)buf, sizeof(buf), &n) && n > 0) {
            buf[(std::min)((DWORD)(sizeof(buf)-1), n)] = '\0';
            std::string desc = buf;
            printf("  [~] Found port: %s\n", buf);
            if (desc.find("CH340") != std::string::npos ||
                desc.find("USB-SERIAL") != std::string::npos ||
                desc.find("USB Serial") != std::string::npos) {
                size_t comPos = desc.find("COM");
                size_t endPos = desc.find(")", comPos);
                if (comPos != std::string::npos && endPos != std::string::npos) {
                    result = desc.substr(comPos, endPos - comPos);
                }
            }
        }
    }
    SetupDiDestroyDeviceInfoList(hDevInfo);
    return result;
}

static bool KmConnect(const std::string& port)
{
    std::string path = "\\\\.\\" + port;
    g_comHandle = CreateFileA(path.c_str(), GENERIC_READ | GENERIC_WRITE,
        0, NULL, OPEN_EXISTING, 0, NULL);
    if (g_comHandle == INVALID_HANDLE_VALUE) return false;

    DCB dcb{}; dcb.DCBlength = sizeof(dcb);
    GetCommState(g_comHandle, &dcb);
    dcb.BaudRate = 115200;
    dcb.ByteSize = 8;
    dcb.StopBits = ONESTOPBIT;
    dcb.Parity = NOPARITY;
    SetCommState(g_comHandle, &dcb);

    COMMTIMEOUTS t{};
    t.ReadTotalTimeoutConstant = 500;
    t.WriteTotalTimeoutConstant = 500;
    SetCommTimeouts(g_comHandle, &t);

    Sleep(200);
    PurgeComm(g_comHandle, PURGE_RXCLEAR | PURGE_TXCLEAR);

    // test with version command
    const char* cmd = "km.version()\r\n";
    DWORD written = 0;
    WriteFile(g_comHandle, cmd, (DWORD)strlen(cmd), &written, NULL);
    Sleep(100);

    char resp[256] = {};
    DWORD rd = 0;
    ReadFile(g_comHandle, resp, sizeof(resp) - 1, &rd, NULL);
    if (rd > 0) {
        resp[rd] = '\0';
        printf("  [+] KMBox response: %s\n", resp);
    }

    g_kmConnected = true;
    return true;
}

static void KmMove(int x, int y)
{
    if (!g_kmConnected) return;
    char cmd[64];
    int n = snprintf(cmd, sizeof(cmd), "km.move(%d,%d)\r\n", x, y);
    DWORD written = 0;
    WriteFile(g_comHandle, cmd, n, &written, NULL);
}

static void KmTestMove()
{
    KmMove(0, 10);
    Sleep(50);
    KmMove(0, -10);
}

// ============================================================
//  DMA KEYBOARD — reads PC1's gafAsyncKeyState
//  (ported from LoL-Personal InputManager.cpp)
// ============================================================
static bool IsKernelVa(uint64_t va) { return va > 0x7FFFFFFFFFFF; }

template<typename T>
static bool ReadKernel(int pid, uint64_t va, T& value)
{
    DWORD cb = 0;
    return VMMDLL_MemReadEx(g_vmm, pid | VMMDLL_PID_PROCESS_WITH_KERNELMEMORY, va,
        (PBYTE)&value, sizeof(T), &cb, VMMDLL_FLAG_NOCACHE) && cb == sizeof(T);
}

static bool FindModule(int pid, const char* name, uint64_t& base, uint32_t& size)
{
    PVMMDLL_MAP_MODULEENTRY m = nullptr;
    if (!VMMDLL_Map_GetModuleFromNameU(g_vmm, pid, (LPSTR)name, &m, VMMDLL_MODULE_FLAG_NORMAL))
        return false;
    base = m->vaBase; size = m->cbImageSize;
    VMMDLL_MemFree(m);
    return true;
}

static uint64_t ScanKernel(const char* signature, uint64_t start, uint64_t end, int pid)
{
    std::vector<int> pattern;
    for (const char* p = signature; *p;) {
        while (*p == ' ') ++p;
        if (!*p) break;
        if (*p == '?') { pattern.push_back(-1); while (*p == '?') ++p; }
        else {
            char b[3] = { p[0], p[1], 0 };
            pattern.push_back((int)strtoul(b, nullptr, 16));
            p += 2;
        }
    }
    auto matches = [&](const uint8_t* bytes) {
        for (size_t i = 0; i < pattern.size(); ++i)
            if (pattern[i] >= 0 && bytes[i] != (uint8_t)pattern[i]) return false;
        return true;
    };

    constexpr uint64_t kChunk = 64 * 1024;
    const uint64_t overlap = pattern.size() - 1;
    std::vector<uint8_t> buffer((size_t)(kChunk + overlap));
    std::vector<uint8_t> verified(pattern.size());
    for (uint64_t chunk = start; chunk < end; chunk += kChunk) {
        const DWORD requested = (DWORD)(std::min)(end - chunk, kChunk + overlap);
        std::fill(buffer.begin(), buffer.end(), 0);
        DWORD cb = 0;
        if (VMMDLL_MemReadEx(g_vmm, pid, chunk, buffer.data(), requested, &cb,
            VMMDLL_FLAG_NOCACHE | VMMDLL_FLAG_ZEROPAD_ON_FAIL) && requested >= pattern.size()) {
            for (size_t off = 0; off + pattern.size() <= requested; ++off) {
                if (!matches(buffer.data() + off)) continue;
                DWORD vcb = 0;
                if (VMMDLL_MemReadEx(g_vmm, pid, chunk + off, verified.data(), (DWORD)verified.size(),
                    &vcb, VMMDLL_FLAG_NOCACHE) && vcb == verified.size() && matches(verified.data()))
                    return chunk + off;
            }
        }
    }
    return 0;
}

static bool PrimeBitmap()
{
    for (int attempt = 0; attempt < 3; ++attempt) {
        DWORD cb = 0;
        if (VMMDLL_MemReadEx(g_vmm, g_winlogonPid | VMMDLL_PID_PROCESS_WITH_KERNELMEMORY,
            g_gafAsyncKeyState, g_keyState, 64, &cb, VMMDLL_FLAG_NOCACHE) && cb == 64)
            return true;
        Sleep(5);
    }
    return false;
}

static bool InitFromEat()
{
    PVMMDLL_MAP_EAT eat_map = NULL;
    if (VMMDLL_Map_GetEATU(g_vmm, g_winlogonPid | VMMDLL_PID_PROCESS_WITH_KERNELMEMORY,
        (LPSTR)"win32kbase.sys", &eat_map) && eat_map->dwVersion == VMMDLL_MAP_EAT_VERSION) {
        for (DWORD i = 0; i < eat_map->cMap; i++) {
            if (strcmp(eat_map->pMap[i].uszFunction, "gafAsyncKeyState") == 0) {
                g_gafAsyncKeyState = eat_map->pMap[i].vaFunction;
                break;
            }
        }
    }
    if (eat_map) VMMDLL_MemFree(eat_map);
    if (IsKernelVa(g_gafAsyncKeyState) && PrimeBitmap()) return true;
    printf("[Input] EAT lookup: %s\n", IsKernelVa(g_gafAsyncKeyState) ? "found but unreadable" : "not found");
    g_gafAsyncKeyState = 0;
    return false;
}

static std::vector<int> GetPidList(const char* name)
{
    std::vector<int> pids;
    SIZE_T count = 0;
    if (!VMMDLL_PidList(g_vmm, NULL, &count) || !count) return pids;
    std::vector<DWORD> all(count);
    if (!VMMDLL_PidList(g_vmm, all.data(), &count)) return pids;
    for (DWORD i = 0; i < count; ++i) {
        VMMDLL_PROCESS_INFORMATION info{};
        info.magic = VMMDLL_PROCESS_INFORMATION_MAGIC;
        info.wVersion = VMMDLL_PROCESS_INFORMATION_VERSION;
        SIZE_T cb = sizeof(info);
        if (VMMDLL_ProcessGetInformation(g_vmm, all[i], &info, &cb) && strstr(info.szNameLong, name))
            pids.push_back((int)all[i]);
    }
    return pids;
}

static bool InitFromSession(uint64_t build)
{
    const bool is24H2 = build >= 26100;
    const char* mods[2] = { is24H2 ? "win32k.sys" : "win32ksgd.sys", is24H2 ? "win32ksgd.sys" : "win32k.sys" };

    for (int pid : GetPidList("csrss.exe")) {
        for (const char* mod : mods) {
            uint64_t modBase = 0; uint32_t modSize = 0;
            if (!FindModule(pid, mod, modBase, modSize)) continue;

            struct SessionSig { const char* pat; };
            const SessionSig sigs[] = {
                { "48 8B 05 ? ? ? ? FF C9 48 8B 04 C8" },
                { "48 8B 05 ? ? ? ? 48 8B 04 C8" },
                { "48 8B 05 ? ? ? ? FF C9" },
            };
            std::vector<uint64_t> slotTables;
            for (int si = 0; si < 3; ++si) {
                const uint64_t insn = ScanKernel(sigs[si].pat, modBase, modBase + modSize, pid);
                int32_t rel = 0;
                if (insn && ReadKernel(pid, insn + 3, rel)) {
                    slotTables.push_back(insn + 7 + rel);
                    break;
                }
            }
            if (slotTables.empty()) continue;

            std::vector<uint64_t> states;
            for (uint64_t slots : slotTables) {
                uint64_t slotPtr = 0;
                if (!IsKernelVa(slots) || !ReadKernel(pid, slots, slotPtr) || !IsKernelVa(slotPtr)) continue;
                for (uint64_t i = 0; i < 8; ++i) {
                    uint64_t slotValue = 0, state = 0;
                    if (!ReadKernel(pid, slotPtr + 8 * i, slotValue) || !IsKernelVa(slotValue)) continue;
                    if (ReadKernel(pid, slotValue, state) && IsKernelVa(state))
                        states.push_back(state);
                    else
                        states.push_back(slotValue);
                }
                if (states.empty()) states.push_back(slotPtr);
            }
            if (states.empty()) continue;

            uint64_t kbBase = 0; uint32_t kbSize = 0;
            if (!FindModule(pid, "win32kbase.sys", kbBase, kbSize)) continue;

            struct OffSig { const char* pat; int dispAt; };
            const OffSig offSigs[] = {
                { "48 8D 90 ? ? ? ? E8 ? ? ? ? 0F 57 C0", 3 },
                { "B9 00 80 FF FF ? 22 B4 ? ? ? ? ? 41", 9 },
                { "40 0F B6 ? 48 C1 E9 02 8A 94 08 ? ? ? ?", 11 },
            };
            uint32_t gafOffset = 0;
            for (const auto& s : offSigs) {
                const uint64_t hit = ScanKernel(s.pat, kbBase, kbBase + kbSize, pid);
                uint32_t off = 0;
                if (hit && ReadKernel(pid, hit + s.dispAt, off) && off >= 0x2000 && off <= 0x8000) {
                    gafOffset = off; break;
                }
            }
            if (!gafOffset) continue;

            for (uint64_t state : states) {
                g_gafAsyncKeyState = state + gafOffset;
                if (PrimeBitmap()) {
                    printf("[Input] gafAsyncKeyState 0x%llX (session+0x%X, %s)\n",
                        g_gafAsyncKeyState, gafOffset, mod);
                    return true;
                }
            }
            g_gafAsyncKeyState = 0;
        }
    }
    return false;
}

static bool InitKeyboard()
{
    g_gafAsyncKeyState = 0;

    ULONG64 build = 0;
    if (!VMMDLL_ConfigGet(g_vmm, VMMDLL_OPT_WIN_VERSION_BUILD, &build)) {
        printf("[Input] could not read Windows build\n");
        return false;
    }

    // find winlogon
    g_winlogonPid = 0;
    for (int pid : GetPidList("winlogon.exe")) {
        VMMDLL_PROCESS_INFORMATION info{};
        info.magic = VMMDLL_PROCESS_INFORMATION_MAGIC;
        info.wVersion = VMMDLL_PROCESS_INFORMATION_VERSION;
        SIZE_T cb = sizeof(info);
        if (VMMDLL_ProcessGetInformation(g_vmm, pid, &info, &cb) && info.win.dwSessionId > 0) {
            g_winlogonPid = pid;
            break;
        }
    }
    if (!g_winlogonPid) {
        printf("[Input] no winlogon found, using game pid\n");
        g_winlogonPid = g_gamePid;
    }
    printf("[Input] Windows build %llu, winlogon pid %d\n", build, g_winlogonPid);

    if (build <= 22000 && InitFromEat()) return true;
    if (build < 22000) return false;
    if (InitFromSession(build)) return true;
    return InitFromEat();
}

static void UpdateKeys()
{
    VMMDLL_MemReadEx(g_vmm, g_winlogonPid | VMMDLL_PID_PROCESS_WITH_KERNELMEMORY,
        g_gafAsyncKeyState, g_keyState, 64, NULL, VMMDLL_FLAG_NOCACHE);
}

static bool IsKeyDown(uint32_t vk)
{
    if (g_gafAsyncKeyState < 0x7FFFFFFFFFFF) return false;
    uint32_t bitPos = vk * 2;
    uint32_t byteIdx = bitPos / 8;
    uint32_t bitIdx = bitPos % 8;
    if (byteIdx >= 64) return false;
    return (g_keyState[byteIdx] >> bitIdx) & 1;
}

// ============================================================
//  DISPLAY
// ============================================================
static void ClearScreen()
{
    HANDLE h = GetStdHandle(STD_OUTPUT_HANDLE);
    COORD c = {0, 0};
    DWORD w;
    CONSOLE_SCREEN_BUFFER_INFO csbi;
    GetConsoleScreenBufferInfo(h, &csbi);
    FillConsoleOutputCharacterA(h, ' ', csbi.dwSize.X * csbi.dwSize.Y, c, &w);
    SetConsoleCursorPosition(h, c);
}

static void DrawStatus(bool firing)
{
    ClearScreen();
    printf("\n");
    printf("  +================================================+\n");
    printf("  |        SIEGE RECOIL v1.0 (C++ / DMA)           |\n");
    printf("  |              KMBox B Pro                        |\n");
    printf("  +================================================+\n\n");

    if (g_kmConnected)
        printf("  [OK] KMBox B Pro .... CONNECTED\n");
    else
        printf("  [!!] KMBox B Pro .... NOT CONNECTED\n");

    if (g_gafAsyncKeyState > 0x7FFFFFFFFFFF)
        printf("  [OK] DMA Click ...... READING PC1\n");
    else
        printf("  [!!] DMA Click ...... FAILED\n");

    printf("\n");
    printf("  [STATUS] ............ %s\n", g_active ? "ON" : "OFF");
    printf("  [FIRING] ............ %s\n", firing ? ">> ACTIVE <<" : "idle");
    printf("  [WEAPON] ............ %s\n", g_usePrimary ? "PRIMARY" : "SECONDARY");
    printf("  [LCLICK] ............ %s\n", IsKeyDown(VK_LBUTTON) ? "DOWN" : "up");
    printf("  [GAF]    ............ 0x%llX\n", (unsigned long long)g_gafAsyncKeyState);
    printf("  [BYTE0]  ............ 0x%02X\n", g_keyState[0]);

    int pull = g_usePrimary ? g_pullPrimary : g_pullSecondary;
    int delay = g_usePrimary ? g_delayPrimary : g_delaySecondary;
    int actual = (int)(pull * g_sensitivity);
    printf("  [PULL]   ............ %d (base %d x %.1f)\n", actual, pull, g_sensitivity);
    printf("  [DELAY]  ............ %dms\n", delay);
    printf("\n");
    printf("  +----------------------------------------------+\n");
    printf("  |  F1 = Primary    F2 = Secondary              |\n");
    printf("  |  F3 = Pull UP    F4 = Pull DOWN              |\n");
    printf("  |  CAPS(PC1)=Toggle  F6 = Exit                 |\n");
    printf("  |  F7 = Sens UP    F8 = Sens DOWN              |\n");
    printf("  |  F9 = Test move                              |\n");
    printf("  +----------------------------------------------+\n\n");
}

// ============================================================
//  MAIN
// ============================================================
int main()
{
    SetConsoleTitleA("Siege Recoil");
    printf("\n  SIEGE RECOIL C++ — STARTUP\n");
    printf("  --------------------------\n\n");

    // --- DMA ---
    printf("  [~] Connecting DMA (FPGA)...\n");
    LPCSTR args[] = { "", "-device", "fpga", "" };
    g_vmm = VMMDLL_Initialize(3, args);
    if (!g_vmm) {
        printf("  [!!] DMA connection FAILED!\n");
        printf("  [!!] Is the FPGA plugged in?\n");
        system("pause");
        return 1;
    }
    printf("  [OK] DMA connected!\n\n");

    // find game (not strictly needed for recoil but helps keyboard init)
    printf("  [~] Looking for RainbowSix.exe...\n");
    auto pids = GetPidList("RainbowSix.exe");
    if (!pids.empty()) {
        g_gamePid = pids[0];
        printf("  [OK] Found PID: %d\n", g_gamePid);
    } else {
        printf("  [~] Game not running — will still init keyboard\n");
    }

    // init keyboard (gafAsyncKeyState)
    printf("\n  [~] Initializing keyboard state reader...\n");
    if (InitKeyboard()) {
        printf("  [OK] Reading PC1 input over DMA!\n");
    } else {
        printf("  [!!] Could not find gafAsyncKeyState!\n");
        printf("  [!!] Left click detection will NOT work!\n");
    }

    // --- KMBOX ---
    printf("\n  [~] Scanning COM ports...\n");
    std::string port = FindCOMPort();
    if (port.empty()) {
        printf("  [!!] No KMBox port found!\n");
        system("pause");
        return 1;
    }

    printf("  [~] Connecting to %s...\n", port.c_str());
    if (!KmConnect(port)) {
        printf("  [!!] Failed to open %s!\n", port.c_str());
        system("pause");
        return 1;
    }
    printf("  [OK] KMBox connected!\n\n");

    printf("  [~] Testing mouse move...\n");
    KmTestMove();
    printf("  [OK] Test sent!\n\n");

    system("pause");

    // main loop
    bool firing = false;
    auto lastDraw = std::chrono::steady_clock::now();
    bool redraw = true;

    while (true) {
        auto now = std::chrono::steady_clock::now();

        // update key state from PC1
        UpdateKeys();

        // hotkeys (read from PC2 locally)
        if (GetAsyncKeyState(VK_F1) & 1) { g_usePrimary = true; redraw = true; }
        if (GetAsyncKeyState(VK_F2) & 1) { g_usePrimary = false; redraw = true; }
        if (GetAsyncKeyState(VK_F3) & 1) {
            if (g_usePrimary) g_pullPrimary = (std::min)(20, g_pullPrimary + 1);
            else g_pullSecondary = (std::min)(20, g_pullSecondary + 1);
            redraw = true;
        }
        if (GetAsyncKeyState(VK_F4) & 1) {
            if (g_usePrimary) g_pullPrimary = (std::max)(0, g_pullPrimary - 1);
            else g_pullSecondary = (std::max)(0, g_pullSecondary - 1);
            redraw = true;
        }
        // caps lock on PC1 toggles script (read over DMA)
        static bool capsWasDown = false;
        bool capsDown = IsKeyDown(VK_CAPITAL);
        if (capsDown && !capsWasDown) { g_active = !g_active; redraw = true; }
        capsWasDown = capsDown;
        if (GetAsyncKeyState(VK_F6) & 1) {
            ClearScreen();
            printf("\n  [x] Exiting...\n");
            if (g_comHandle != INVALID_HANDLE_VALUE) CloseHandle(g_comHandle);
            VMMDLL_Close(g_vmm);
            return 0;
        }
        if (GetAsyncKeyState(VK_F7) & 1) { g_sensitivity = (std::min)(5.0f, g_sensitivity + 0.1f); redraw = true; }
        if (GetAsyncKeyState(VK_F8) & 1) { g_sensitivity = (std::max)(0.1f, g_sensitivity - 0.1f); redraw = true; }
        if (GetAsyncKeyState(VK_F9) & 1) { KmTestMove(); redraw = true; }

        // check PC1 left click via DMA
        bool clicking = IsKeyDown(VK_LBUTTON);

        bool wasFiring = firing;
        firing = clicking && g_active;
        if (firing != wasFiring) redraw = true;

        // redraw
        auto elapsed = std::chrono::duration_cast<std::chrono::milliseconds>(now - lastDraw).count();
        if (redraw || elapsed > 500) {
            DrawStatus(firing);
            lastDraw = now;
            redraw = false;
        }

        // recoil — smooth micro-moves
        if (g_active && clicking) {
            int pull = g_usePrimary ? g_pullPrimary : g_pullSecondary;
            int actual = (int)(pull * g_sensitivity);
            // split into tiny 1px moves for smooth feel
            for (int i = 0; i < actual; ++i) {
                KmMove(0, 1);
                Sleep(1);
            }
            Sleep(1);
        } else {
            Sleep(2);
        }
    }
}
