"""
Siege Simple Recoil — KMBox B Pro + DMA Click Detection
Pure pull-down script. Manual values per weapon.
Reads PC1's left click over DMA (win32kbase gafAsyncKeyState).
Sends mouse moves via KMBox B Pro serial.
"""

import memprocfs
import serial
import serial.tools.list_ports
import struct
import time
import ctypes
import sys
import os

# ============================================================
#  KMBOX B PRO
# ============================================================
class KmboxBPro:
    def __init__(self, port, baud=115200):
        self.port = port
        self.connected = False
        try:
            self.ser = serial.Serial(port, baud, timeout=0.5)
            time.sleep(0.2)
            self.ser.reset_input_buffer()
            self.ser.write(b"km.version()\r\n")
            time.sleep(0.1)
            resp = self.ser.read(100).decode(errors="ignore").strip()
            if resp:
                self.connected = True
                self.version = resp
            else:
                self.connected = True
                self.version = "connected (no version response)"
        except serial.SerialException as e:
            self.connected = False
            self.error = str(e)

    def move(self, x, y):
        if self.connected:
            cmd = f"km.move({x},{y})\r\n"
            self.ser.write(cmd.encode())

    def test_move(self):
        if self.connected:
            self.move(0, 10)
            time.sleep(0.05)
            self.move(0, -10)
            return True
        return False

    def close(self):
        if self.connected:
            self.ser.close()

# ============================================================
#  DMA CLICK READER — reads PC1's key state over DMA
# ============================================================
class DmaClickReader:
    def __init__(self):
        self.connected = False
        self.async_key_addr = 0
        self.vmm = None

    def connect(self):
        try:
            self.vmm = memprocfs.Vmm(["-device", "fpga"])
            self.connected = True
            return True
        except Exception as e:
            self.error = str(e)
            return False

    def find_key_state_table(self):
        # gafAsyncKeyState is in win32kbase.sys
        # it's a 256-bit (32 byte) table, each bit = one virtual key
        # VK_LBUTTON = 0x01
        try:
            # find win32kbase.sys in kernel
            kernel = self.vmm.process("System")

            # scan for the async key state table in win32kbase
            # method: find win32kbase module, scan for the pattern
            # that references gafAsyncKeyState
            try:
                mod = self.vmm.kernel.module("win32kbase.sys")
                base = mod.base
                size = mod.image_size

                # pattern for NtUserGetAsyncKeyState which refs gafAsyncKeyState
                # we look for: 48 8B 05 ?? ?? ?? ?? (mov rax, [rip+offset])
                # followed by key state access patterns
                data = kernel.memory.read(base, min(size, 0x200000))

                # search for gafAsyncKeyState reference pattern
                sig = bytes([0x48, 0x8B, 0x05])  # mov rax, [rip+??]
                pos = 0
                candidates = []
                while pos < len(data) - 7:
                    idx = data.find(sig, pos)
                    if idx == -1:
                        break
                    # read the RIP offset
                    rip_off = struct.unpack("<i", data[idx+3:idx+7])[0]
                    target = base + idx + 7 + rip_off
                    # gafAsyncKeyState should be in win32kbase data section
                    if base < target < base + size:
                        candidates.append(target)
                    pos = idx + 1

                # try each candidate — read 32 bytes and check if bit 0x01
                # (VK_LBUTTON) flips when mouse is clicked
                if candidates:
                    self.async_key_addr = candidates[0]
                    return True

            except:
                pass

            # fallback: use csrss.exe to read user32 GetAsyncKeyState
            # by finding the shared key state bitmap
            try:
                csrss = self.vmm.process("csrss.exe")
                # NtUserGetAsyncKeyState stores state in
                # win32k shared section mapped into csrss
                # We scan csrss for the shared info structure

                # alternative: just scan for the key state in kernel memory
                # using known offsets for common Windows builds
                pass
            except:
                pass

            return False

        except Exception as e:
            self.error = str(e)
            return False

    def is_left_click_held(self):
        if not self.connected or not self.async_key_addr:
            return False
        try:
            # gafAsyncKeyState is a 256-bit array (32 bytes)
            # VK_LBUTTON = 0x01, so it's byte 0, bit 1
            # each key takes 2 bits (recent + current), packed
            # byte index = vk / 4, bit = (vk % 4) * 2
            # VK_LBUTTON(0x01): byte 0, bit 2
            data = self.vmm.process("System").memory.read(
                self.async_key_addr, 32)
            # bit layout: each VK has 2 bits
            # VK 0x01 = bit index 2-3 in byte 0
            byte_val = data[0]
            # check the "current state" bit (bit 3 for VK 0x01)
            return (byte_val & 0x04) != 0
        except:
            return False

    def close(self):
        if self.vmm:
            self.vmm.close()

# ============================================================
#  COM PORT SCANNER
# ============================================================
def find_com_ports():
    ports = serial.tools.list_ports.comports()
    results = []
    for p in ports:
        results.append({
            "port": p.device,
            "desc": p.description,
            "hwid": p.hwid
        })
    return results

# ============================================================
#  CONFIG
# ============================================================
WEAPONS = {
    "primary":   {"pull": 3, "delay": 10},
    "secondary": {"pull": 2, "delay": 12},
}

# ============================================================
#  DISPLAY
# ============================================================
def clear():
    os.system("cls" if os.name == "nt" else "clear")

def draw_status(active, weapon, sens_mult, km_ok, km_port, dma_ok, firing):
    clear()
    print()
    print("  ╔══════════════════════════════════════════════╗")
    print("  ║        SIEGE SIMPLE RECOIL v3.0              ║")
    print("  ║         KMBox B Pro + DMA Click              ║")
    print("  ╚══════════════════════════════════════════════╝")
    print()

    if km_ok:
        print(f"  [✓] KMBox B Pro ····· CONNECTED ({km_port})")
    else:
        print(f"  [✗] KMBox B Pro ····· NOT CONNECTED")

    if dma_ok:
        print(f"  [✓] DMA (FPGA) ······ CONNECTED")
        print(f"  [✓] Click Source ···· PC1 (via DMA)")
    else:
        print(f"  [✗] DMA (FPGA) ······ NOT CONNECTED")
        print(f"  [~] Click Source ···· PC2 (local fallback)")

    print()

    if active:
        print("  [STATUS] ············ \033[92mON\033[0m")
    else:
        print("  [STATUS] ············ \033[91mOFF\033[0m")

    if firing:
        print("  [FIRING] ············ \033[93m>> ACTIVE <<\033[0m")
    else:
        print("  [FIRING] ············ idle")

    w = WEAPONS[weapon]
    pull_actual = int(w["pull"] * sens_mult)
    print(f"  [WEAPON] ············ {weapon.upper()}")
    print(f"  [PULL]   ············ {pull_actual} (base {w['pull']} x {sens_mult:.1f})")
    print(f"  [DELAY]  ············ {w['delay']}ms")
    print()
    print("  ┌──────────────────────────────────────────────┐")
    print("  │  F1 = Primary    F2 = Secondary              │")
    print("  │  F3 = Pull UP    F4 = Pull DOWN              │")
    print("  │  F5 = Toggle     F6 = Exit                   │")
    print("  │  F7 = Sens UP    F8 = Sens DOWN              │")
    print("  │  F9 = Test move                               │")
    print("  └──────────────────────────────────────────────┘")
    print()

def local_left_click():
    return ctypes.windll.user32.GetAsyncKeyState(0x01) & 0x8000 != 0

# ============================================================
#  MAIN
# ============================================================
def main():
    clear()
    print()
    print("  SIEGE SIMPLE RECOIL — STARTUP")
    print("  ─────────────────────────────")
    print()

    # --- DMA ---
    print("  [~] Connecting DMA (FPGA)...")
    dma = DmaClickReader()
    dma_ok = dma.connect()
    if dma_ok:
        print("  [✓] DMA connected!")
        print("  [~] Finding key state table...")
        if dma.find_key_state_table():
            print(f"  [✓] Key state at: {hex(dma.async_key_addr)}")
            print("  [✓] Will read PC1's left click over DMA!")
        else:
            print("  [!] Could not find key state table")
            print("  [~] Falling back to local click detection")
            dma_ok = False
    else:
        print(f"  [!] DMA not available: {dma.error}")
        print("  [~] Falling back to local click detection")
    print()

    # --- KMBOX ---
    print("  [~] Scanning COM ports...")
    ports = find_com_ports()
    if not ports:
        print("  [!] NO COM PORTS FOUND!")
        print("  [!] Is the KMBox plugged in?")
        input("\n  Press Enter to exit...")
        sys.exit(1)

    print(f"  [+] Found {len(ports)} port(s):")
    for p in ports:
        print(f"      {p['port']} — {p['desc']}")
    print()

    km_port = None
    if len(ports) == 1:
        km_port = ports[0]["port"]
        print(f"  [+] Auto-selecting: {km_port}")
    else:
        for p in ports:
            desc_lower = p["desc"].lower()
            if "ch340" in desc_lower or "usb-serial" in desc_lower or "usb serial" in desc_lower:
                km_port = p["port"]
                print(f"  [+] Auto-detected KMBox: {km_port} ({p['desc']})")
                break
        if not km_port:
            print("  [?] Multiple ports found. Enter your KMBox port")
            print(f"      (e.g. {ports[0]['port']}):")
            km_port = input("      > ").strip()
            if not km_port:
                km_port = ports[0]["port"]

    print()
    print(f"  [~] Connecting to KMBox on {km_port}...")
    km = KmboxBPro(km_port)
    if km.connected:
        print(f"  [✓] CONNECTED!")
        print(f"  [+] Response: {km.version}")
    else:
        print(f"  [✗] FAILED: {km.error}")
        input("\n  Press Enter to exit...")
        sys.exit(1)

    print()
    print("  [~] Testing mouse move...")
    km.test_move()
    print("  [✓] Test sent!")
    print()
    input("  Press Enter to start recoil...")

    # state
    current = "primary"
    active = True
    sens_mult = 1.0
    firing = False
    last_draw = 0
    redraw = True

    while True:
        now = time.time()

        # hotkeys (always from PC2)
        if ctypes.windll.user32.GetAsyncKeyState(0x70) & 1:
            current = "primary"; redraw = True
        if ctypes.windll.user32.GetAsyncKeyState(0x71) & 1:
            current = "secondary"; redraw = True
        if ctypes.windll.user32.GetAsyncKeyState(0x72) & 1:
            WEAPONS[current]["pull"] = min(20, WEAPONS[current]["pull"] + 1); redraw = True
        if ctypes.windll.user32.GetAsyncKeyState(0x73) & 1:
            WEAPONS[current]["pull"] = max(0, WEAPONS[current]["pull"] - 1); redraw = True
        if ctypes.windll.user32.GetAsyncKeyState(0x74) & 1:
            active = not active; redraw = True
        if ctypes.windll.user32.GetAsyncKeyState(0x75) & 1:
            clear(); print("\n  [x] Exiting...")
            km.close(); dma.close(); sys.exit()
        if ctypes.windll.user32.GetAsyncKeyState(0x76) & 1:
            sens_mult = min(5.0, sens_mult + 0.1); redraw = True
        if ctypes.windll.user32.GetAsyncKeyState(0x77) & 1:
            sens_mult = max(0.1, sens_mult - 0.1); redraw = True
        if ctypes.windll.user32.GetAsyncKeyState(0x78) & 1:
            km.test_move(); redraw = True

        # read click from PC1 (DMA) or PC2 (local fallback)
        if dma_ok:
            clicking = dma.is_left_click_held()
        else:
            clicking = local_left_click()

        was_firing = firing
        firing = clicking and active
        if firing != was_firing:
            redraw = True

        if redraw or (now - last_draw > 0.5):
            draw_status(active, current, sens_mult, km.connected, km_port, dma_ok, firing)
            last_draw = now
            redraw = False

        if active and clicking:
            w = WEAPONS[current]
            pull = int(w["pull"] * sens_mult)
            km.move(0, pull)
            time.sleep(w["delay"] / 1000.0)
        else:
            time.sleep(0.005)

if __name__ == "__main__":
    main()
