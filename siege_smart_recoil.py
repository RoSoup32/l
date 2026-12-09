"""
Siege Smart Recoil — DMA + KMBox B Pro
Reads camera pitch over DMA (FPGA), compensates recoil via KMBox B Pro serial.
"""

import memprocfs
import serial
import struct
import time
import ctypes
import sys

# ============================================================
#  KMBOX B PRO
# ============================================================
class KmboxBPro:
    def __init__(self, port, baud=115200):
        self.ser = serial.Serial(port, baud, timeout=0.1)
        time.sleep(0.1)
        self.ser.reset_input_buffer()

    def move(self, x, y):
        cmd = f"km.move({x},{y})\r\n"
        self.ser.write(cmd.encode())

    def close(self):
        self.ser.close()

# ============================================================
#  PATTERN SCANNER
# ============================================================
def pattern_to_bytes(sig_str):
    tokens = sig_str.strip().split()
    pattern = []
    mask = []
    for t in tokens:
        if t == "??":
            pattern.append(0)
            mask.append(False)
        else:
            pattern.append(int(t, 16))
            mask.append(True)
    return pattern, mask

def scan_module(process, module_name, sig_str):
    pattern, mask = pattern_to_bytes(sig_str)
    try:
        module = process.module(module_name)
        base = module.base
        size = module.image_size
        data = process.memory.read(base, size)
    except:
        print(f"[!] Failed to read module {module_name}")
        return 0

    plen = len(pattern)
    for i in range(len(data) - plen):
        found = True
        for j in range(plen):
            if mask[j] and data[i + j] != pattern[j]:
                found = False
                break
        if found:
            return base + i
    return 0

def resolve_rip(process, addr, offset_pos, instr_len):
    raw = process.memory.read(addr + offset_pos, 4)
    rip_offset = struct.unpack("<i", raw)[0]
    return addr + instr_len + rip_offset

# ============================================================
#  SIEGE SIGS
# ============================================================
SIGS = {
    "PlayerCameraManager":
        "48 8B 0D ?? ?? ?? ?? E8 ?? ?? ?? ?? 48 85 C0 74 ?? 48 8B C8 E8",
    "CamMatrixLoad_0x260":
        "?? 0F 28 ?? 60 02 00 00",
    "CamMatrixStore_Pair":
        "?? 0F 29 ?? 60 02 00 00 ?? 0F 29 ?? 70 02 00 00",
    "CamNearClip":
        "F3 ?? 0F 10 ?? A0 02 00 00",
    "XformVtblFn0":
        "48 8D 41 08 C3",
    "XformVtblStub":
        "48 8D 41 38 C3 CC CC CC",
    "RecordingManager":
        "48 8B 05 ?? ?? ?? ?? 48 85 C0 75 ?? 48 8D 0D",
}

CAM_MATRIX_OFFSET = 0x260
CAM_PITCH_OFFSET  = 0x280   # tune if needed
CAM_YAW_OFFSET    = 0x284

# ============================================================
#  CONFIG
# ============================================================
KMBOX_PORT      = "COM3"
PROCESS_NAME    = "RainbowSix.exe"
MODULE_NAME     = "RainbowSix.exe"
LOOP_MS         = 2
SENSITIVITY     = 1.0
DEADZONE_DEG    = 0.05
MAX_CORRECTION  = 15

# ============================================================
#  MAIN
# ============================================================
def left_click_held():
    return ctypes.windll.user32.GetAsyncKeyState(0x01) & 0x8000 != 0

def main():
    print("=" * 50)
    print("  SIEGE SMART RECOIL — DMA + KMBOX B PRO")
    print("=" * 50)

    print(f"[+] Connecting KMBox on {KMBOX_PORT}...")
    km = KmboxBPro(KMBOX_PORT)
    print("[+] KMBox connected")

    print("[+] Connecting DMA (FPGA)...")
    vmm = memprocfs.Vmm(["-device", "fpga"])
    print("[+] DMA connected")

    print(f"[+] Finding {PROCESS_NAME}...")
    process = vmm.process(PROCESS_NAME)
    print(f"[+] Found PID: {process.pid}")

    print("[+] Scanning for PlayerCameraManager...")
    cam_sig_addr = scan_module(process, MODULE_NAME, SIGS["PlayerCameraManager"])
    if not cam_sig_addr:
        print("[!] FAILED — PlayerCameraManager sig not found!")
        print("[!] Game might have updated. Check sigs.")
        sys.exit(1)

    cam_manager_ptr = resolve_rip(process, cam_sig_addr, 3, 7)
    print(f"[+] CameraManager pointer at: {hex(cam_manager_ptr)}")

    print()
    print("[+] READY!")
    print("[+] F5 = Toggle ON/OFF")
    print("[+] F7 = Increase sensitivity")
    print("[+] F8 = Decrease sensitivity")
    print("[+] F6 = Exit")
    print(f"[+] Sensitivity: {SENSITIVITY}")
    print()

    active = True
    sens = SENSITIVITY
    prev_pitch = None
    firing = False

    while True:
        if ctypes.windll.user32.GetAsyncKeyState(0x74) & 1:  # F5
            active = not active
            print(f"[>] Active: {active}")
        if ctypes.windll.user32.GetAsyncKeyState(0x76) & 1:  # F7
            sens += 0.1
            print(f"[>] Sensitivity: {sens:.1f}")
        if ctypes.windll.user32.GetAsyncKeyState(0x77) & 1:  # F8
            sens = max(0.1, sens - 0.1)
            print(f"[>] Sensitivity: {sens:.1f}")
        if ctypes.windll.user32.GetAsyncKeyState(0x75) & 1:  # F6
            print("[x] Exit")
            km.close()
            vmm.close()
            sys.exit()

        if not active:
            time.sleep(0.01)
            prev_pitch = None
            continue

        try:
            cam_mgr = struct.unpack("<Q",
                process.memory.read(cam_manager_ptr, 8))[0]
            if not cam_mgr:
                prev_pitch = None
                time.sleep(0.05)
                continue

            pitch = struct.unpack("<f",
                process.memory.read(cam_mgr + CAM_PITCH_OFFSET, 4))[0]
        except:
            prev_pitch = None
            time.sleep(0.05)
            continue

        if left_click_held():
            if prev_pitch is not None:
                delta = pitch - prev_pitch

                if abs(delta) > DEADZONE_DEG and abs(delta) < 10.0:
                    correction_y = int(delta * sens)
                    correction_y = max(-MAX_CORRECTION,
                                   min(MAX_CORRECTION, correction_y))
                    if correction_y != 0:
                        km.move(0, -correction_y)

            prev_pitch = pitch
            firing = True
        else:
            if firing:
                prev_pitch = None
                firing = False

        time.sleep(LOOP_MS / 1000.0)

if __name__ == "__main__":
    main()
