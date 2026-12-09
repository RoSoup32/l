"""
Siege Simple Recoil — KMBox B Pro Only (No DMA)
Pure pull-down script. Manual values per weapon.
Mouse click detected on PC2 (this PC) — works because
your mouse passes through KMBox to PC1.
"""

import serial
import serial.tools.list_ports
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

def draw_status(active, weapon, sens_mult, km_connected, km_port, firing):
    clear()
    print()
    print("  ╔══════════════════════════════════════════════╗")
    print("  ║        SIEGE SIMPLE RECOIL v2.1              ║")
    print("  ║              KMBox B Pro                     ║")
    print("  ╚══════════════════════════════════════════════╝")
    print()

    if km_connected:
        print(f"  [✓] KMBox B Pro ····· CONNECTED ({km_port})")
    else:
        print(f"  [✗] KMBox B Pro ····· NOT CONNECTED")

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

def left_click_held():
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

    # scan for COM ports
    print("  [~] Scanning COM ports...")
    ports = find_com_ports()
    if not ports:
        print("  [!] NO COM PORTS FOUND!")
        print("  [!] Is the KMBox plugged in?")
        print("  [!] Check Device Manager → Ports (COM & LPT)")
        input("\n  Press Enter to exit...")
        sys.exit(1)

    print(f"  [+] Found {len(ports)} port(s):")
    for p in ports:
        print(f"      {p['port']} — {p['desc']}")
    print()

    # auto-detect or let user pick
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
        print(f"  [✗] FAILED TO CONNECT!")
        print(f"  [!] Error: {km.error}")
        print(f"  [!] Check the port and make sure nothing else is using it")
        input("\n  Press Enter to exit...")
        sys.exit(1)

    print()
    print("  [~] Testing mouse move (small nudge up then down)...")
    km.test_move()
    print("  [✓] Test sent! Did your cursor twitch? If yes, we're good!")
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

        # hotkeys
        if ctypes.windll.user32.GetAsyncKeyState(0x70) & 1:  # F1
            current = "primary"
            redraw = True
        if ctypes.windll.user32.GetAsyncKeyState(0x71) & 1:  # F2
            current = "secondary"
            redraw = True
        if ctypes.windll.user32.GetAsyncKeyState(0x72) & 1:  # F3 pull up
            WEAPONS[current]["pull"] = min(20, WEAPONS[current]["pull"] + 1)
            redraw = True
        if ctypes.windll.user32.GetAsyncKeyState(0x73) & 1:  # F4 pull down
            WEAPONS[current]["pull"] = max(0, WEAPONS[current]["pull"] - 1)
            redraw = True
        if ctypes.windll.user32.GetAsyncKeyState(0x74) & 1:  # F5
            active = not active
            redraw = True
        if ctypes.windll.user32.GetAsyncKeyState(0x75) & 1:  # F6
            clear()
            print("\n  [x] Exiting...")
            km.close()
            sys.exit()
        if ctypes.windll.user32.GetAsyncKeyState(0x76) & 1:  # F7 sens up
            sens_mult = min(5.0, sens_mult + 0.1)
            redraw = True
        if ctypes.windll.user32.GetAsyncKeyState(0x77) & 1:  # F8 sens down
            sens_mult = max(0.1, sens_mult - 0.1)
            redraw = True
        if ctypes.windll.user32.GetAsyncKeyState(0x78) & 1:  # F9 test
            km.test_move()
            redraw = True

        # firing
        was_firing = firing
        firing = left_click_held() and active
        if firing != was_firing:
            redraw = True

        # redraw every 500ms or on change
        if redraw or (now - last_draw > 0.5):
            draw_status(active, current, sens_mult, km.connected, km_port, firing)
            last_draw = now
            redraw = False

        # recoil logic
        if active and left_click_held():
            w = WEAPONS[current]
            pull = int(w["pull"] * sens_mult)
            km.move(0, pull)
            time.sleep(w["delay"] / 1000.0)
        else:
            time.sleep(0.005)

if __name__ == "__main__":
    main()
