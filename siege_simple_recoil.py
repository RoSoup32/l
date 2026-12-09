"""
Siege Simple Recoil — KMBox B Pro Only (No DMA)
Pure pull-down script. Manual values per weapon. Ported from G Hub Lua.
"""

import serial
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
#  CONFIG
# ============================================================
KMBOX_PORT = "COM3"

# weapon profiles — (pull_down_per_tick, delay_ms)
WEAPONS = {
    "primary":   {"pull": 3, "delay": 10},
    "secondary": {"pull": 2, "delay": 12},
}

# ============================================================
#  MAIN
# ============================================================
def left_click_held():
    return ctypes.windll.user32.GetAsyncKeyState(0x01) & 0x8000 != 0

def main():
    print("=" * 50)
    print("  SIEGE SIMPLE RECOIL — KMBOX B PRO")
    print("=" * 50)

    print(f"[+] Connecting KMBox on {KMBOX_PORT}...")
    km = KmboxBPro(KMBOX_PORT)
    print("[+] KMBox connected")

    current = "primary"
    active = True

    print()
    print("[+] READY!")
    print("[+] F1 = Primary weapon")
    print("[+] F2 = Secondary weapon")
    print("[+] F5 = Toggle ON/OFF")
    print("[+] F6 = Exit")
    print(f"[+] Weapon: {current}")
    print()

    while True:
        if ctypes.windll.user32.GetAsyncKeyState(0x70) & 1:  # F1
            current = "primary"
            print(f"[>] Weapon: {current}")
        if ctypes.windll.user32.GetAsyncKeyState(0x71) & 1:  # F2
            current = "secondary"
            print(f"[>] Weapon: {current}")
        if ctypes.windll.user32.GetAsyncKeyState(0x74) & 1:  # F5
            active = not active
            print(f"[>] Active: {active}")
        if ctypes.windll.user32.GetAsyncKeyState(0x75) & 1:  # F6
            print("[x] Exit")
            km.close()
            sys.exit()

        if not active:
            time.sleep(0.01)
            continue

        if left_click_held():
            w = WEAPONS[current]
            km.move(0, w["pull"])
            time.sleep(w["delay"] / 1000.0)
        else:
            time.sleep(0.005)

if __name__ == "__main__":
    main()
