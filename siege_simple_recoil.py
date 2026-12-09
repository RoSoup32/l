"""
Siege Simple Recoil — KMBox B Pro Only (No DMA)
Pure pull-down script. Manual values per weapon.
Reads MAIN PC's mouse click via KMBox B Pro monitor mode.
"""

import serial
import serial.tools.list_ports
import time
import ctypes
import sys
import os
import threading

# ============================================================
#  KMBOX B PRO
# ============================================================
class KmboxBPro:
    def __init__(self, port, baud=115200):
        self.port = port
        self.connected = False
        self.left_held = False
        self._lock = threading.Lock()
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
                self.version = "no response (may still work)"
        except serial.SerialException as e:
            self.connected = False
            self.error = str(e)

    def move(self, x, y):
        if self.connected:
            with self._lock:
                cmd = f"km.move({x},{y})\r\n"
                self.ser.write(cmd.encode())

    def start_monitor(self):
        if self.connected:
            with self._lock:
                self.ser.write(b"km.monitor(1)\r\n")
                self.ser.reset_input_buffer()
            t = threading.Thread(target=self._monitor_loop, daemon=True)
            t.start()

    def _monitor_loop(self):
        while self.connected:
            try:
                with self._lock:
                    if self.ser.in_waiting:
                        line = self.ser.readline().decode(errors="ignore").strip()
                    else:
                        line = None
                if line:
                    # KMBox B Pro monitor reports mouse buttons
                    # format varies — look for left button state
                    low = line.lower()
                    if "left" in low and "down" in low:
                        self.left_held = True
                    elif "left" in low and "up" in low:
                        self.left_held = False
                    elif "btn" in low or "button" in low:
                        # try to parse button bitmask
                        if "1" in line.split(",")[0] if "," in line else "":
                            self.left_held = True
                        elif "0" in line.split(",")[0] if "," in line else "":
                            self.left_held = False
                time.sleep(0.001)
            except:
                time.sleep(0.01)

    def test_move(self):
        if self.connected:
            self.move(0, 5)
            time.sleep(0.05)
            self.move(0, -5)
            return True
        return False

    def close(self):
        if self.connected:
            try:
                with self._lock:
                    self.ser.write(b"km.monitor(0)\r\n")
                time.sleep(0.05)
                self.ser.close()
            except:
                pass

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

# click source: "kmbox" reads from main PC via KMBox monitor
#                "local" reads from PC2 (this pc) via GetAsyncKeyState
CLICK_SOURCE = "kmbox"

# ============================================================
#  DISPLAY
# ============================================================
def clear():
    os.system("cls" if os.name == "nt" else "clear")

def draw_status(active, weapon, sens_mult, km_connected, km_port, firing, click_src):
    clear()
    print()
    print("  ╔══════════════════════════════════════════════╗")
    print("  ║        SIEGE SIMPLE RECOIL v2.0              ║")
    print("  ║              KMBox B Pro                     ║")
    print("  ╚══════════════════════════════════════════════╝")
    print()

    if km_connected:
        print(f"  [✓] KMBox B Pro ····· CONNECTED ({km_port})")
    else:
        print(f"  [✗] KMBox B Pro ····· NOT CONNECTED")

    print(f"  [~] Click Source ···· {click_src.upper()} PC")
    print()

    if active:
        print("  [STATUS] ············ ON")
    else:
        print("  [STATUS] ············ OFF")

    if firing:
        print("  [FIRING] ············ >> ACTIVE <<")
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
    print("  │  F9 = Test move  F10 = Swap click source     │")
    print("  └──────────────────────────────────────────────┘")
    print()

def local_left_click():
    return ctypes.windll.user32.GetAsyncKeyState(0x01) & 0x8000 != 0

# ============================================================
#  MAIN
# ============================================================
def main():
    global CLICK_SOURCE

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
    print("  [~] Testing mouse move (small nudge)...")
    km.test_move()
    print("  [✓] Test sent! Did your cursor twitch? If yes, we're good!")
    print()

    # start monitor for main PC click detection
    print("  [~] Starting KMBox monitor for main PC clicks...")
    km.start_monitor()
    print("  [✓] Monitor started — reading clicks from MAIN PC")
    print()
    print("  [!] If click detection doesn't work, press F10 to")
    print("  [!] swap to LOCAL (PC2) click detection instead.")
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

        # hotkeys (these always read from PC2 — that's where the script runs)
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
        if ctypes.windll.user32.GetAsyncKeyState(0x79) & 1:  # F10 swap click source
            if CLICK_SOURCE == "kmbox":
                CLICK_SOURCE = "local"
            else:
                CLICK_SOURCE = "kmbox"
            redraw = True

        # check if firing based on click source
        if CLICK_SOURCE == "kmbox":
            clicking = km.left_held
        else:
            clicking = local_left_click()

        # firing state change triggers redraw
        was_firing = firing
        firing = clicking and active
        if firing != was_firing:
            redraw = True

        # redraw every 500ms or on change
        if redraw or (now - last_draw > 0.5):
            draw_status(active, current, sens_mult, km.connected, km_port, firing, CLICK_SOURCE)
            last_draw = now
            redraw = False

        # recoil logic
        if active and clicking:
            w = WEAPONS[current]
            pull = int(w["pull"] * sens_mult)
            km.move(0, pull)
            time.sleep(w["delay"] / 1000.0)
        else:
            time.sleep(0.005)

if __name__ == "__main__":
    main()
