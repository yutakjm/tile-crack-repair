#!/usr/bin/env python3
"""
test_glue.py
------------
ทดสอบระบบ Hot Glue ทีละขั้นตอน
- ต่อ Marlin + Custom firmware ผ่าน DualControllerManager
- ส่งคำสั่งแต่ละตัวและรอ confirm ก่อนไปขั้นตอนถัดไป

Usage
-----
  python test_glue.py
"""

import sys
import threading
import time
from pathlib import Path

from dual_controller import DualControllerManager, Controller


def connect_machine() -> DualControllerManager:
    print("=" * 50)
    print("Connecting to machine ...")
    print("=" * 50)

    manager = DualControllerManager()
    try:
        manager.connect()
    except Exception as e:
        if manager.marlin_serial and manager.marlin_serial.is_open:
            print(f"  (Custom firmware not auto-detected: {e})")
            print(f"  Marlin connected. Custom assumed connected.")
        else:
            sys.exit(f"ERROR: {e}")

    # เริ่ม read threads
    for ctrl in [Controller.MARLIN, Controller.CUSTOM]:
        ser = manager.marlin_serial if ctrl == Controller.MARLIN else manager.custom_serial
        if ser and ser.is_open:
            t = threading.Thread(
                target=manager.read_from_controller,
                args=(ctrl,),
                daemon=True,
            )
            t.start()
            name = "Marlin" if ctrl == Controller.MARLIN else "Custom"
            print(f"  Read thread started: {name} ({ser.port})")

    print()
    return manager


def send_marlin(manager: DualControllerManager, cmd: str):
    """ส่งคำสั่งไป Marlin และรอ buffer ว่าง"""
    print(f"  [MARLIN] >> {cmd}")
    manager.force_send_command(Controller.MARLIN, cmd)


def send_custom(manager: DualControllerManager, cmd: str):
    """Sync Marlin ก่อน แล้วส่งคำสั่งไป Custom firmware"""
    # sync: รอ Marlin หยุดก่อน
    manager.force_send_command(Controller.MARLIN, "M114")
    deadline = time.time() + 15
    while manager.marlin_pending and time.time() < deadline:
        time.sleep(0.05)
    print(f"  [CUSTOM] >> {cmd}")
    manager.force_send_command(Controller.CUSTOM, cmd)


def wait_confirm(prompt: str) -> bool:
    """รอ user กด Enter เพื่อดำเนินต่อ หรือ 'q' เพื่อหยุด"""
    ans = input(f"\n{prompt} [Enter=continue | q=quit]: ").strip().lower()
    return ans != "q"


def main():
    manager = connect_machine()

    print("=" * 50)
    print("HOT GLUE SYSTEM TEST")
    print("=" * 50)
    print("แต่ละขั้นตอนกด Enter เพื่อดำเนินต่อ หรือ q เพื่อหยุด")
    print()

    # ── Step 1: G28 Home ─────────────────────────────────────────────────────
    print("[1/7] G28 — Home machine")
    if not wait_confirm("ส่ง G28?"):
        manager.disconnect(); sys.exit(0)
    send_marlin(manager, "G28")
    manager.flush_all()
    print("  Done.")

    # ── Step 2: Heater ON ────────────────────────────────────────────────────
    print("\n[2/7] M6001 P100 — Heater ON")
    if not wait_confirm("เปิด heater?"):
        manager.disconnect(); sys.exit(0)
    send_custom(manager, "M6001 P100")
    print("  Heater ON — รอ 10 วินาที ...")
    time.sleep(10)
    print("  Done.")

    # ── Step 3: Move to test position ────────────────────────────────────────
    print("\n[3/7] G0 X130 Y130 — Move to center")
    if not wait_confirm("เคลื่อนไป X130 Y130?"):
        send_custom(manager, "M6000"); manager.disconnect(); sys.exit(0)
    send_marlin(manager, "G0 X130 Y130 F3000")
    manager.flush_all()
    print("  Done.")

    # ── Step 4: Lower Z ──────────────────────────────────────────────────────
    print("\n[4/7] G0 Z10 — Lower nozzle to dispense height")
    if not wait_confirm("ลด Z ลง?"):
        send_custom(manager, "M6000"); manager.disconnect(); sys.exit(0)
    send_marlin(manager, "G0 Z10 F1000")
    manager.flush_all()
    print("  Done.")

    # ── Step 5: Open solenoid ────────────────────────────────────────────────
    print("\n[5/7] M6003 — Open solenoid (START dispensing)")
    if not wait_confirm("เปิด solenoid?"):
        send_custom(manager, "M6000"); manager.disconnect(); sys.exit(0)
    send_custom(manager, "M6003")
    print("  Solenoid OPEN — รอ 3 วินาที ...")
    time.sleep(3)

    # ── Step 6: Close solenoid ───────────────────────────────────────────────
    print("\n[6/7] M6002 — Close solenoid (STOP dispensing)")
    if not wait_confirm("ปิด solenoid?"):
        send_custom(manager, "M6002")
        send_custom(manager, "M6000")
        manager.disconnect(); sys.exit(0)
    send_custom(manager, "M6002")
    print("  Solenoid CLOSED.")

    # ── Step 7: Heater OFF + Home ────────────────────────────────────────────
    print("\n[7/7] M6000 + G28 — Heater OFF and return home")
    if not wait_confirm("ปิด heater และ home?"):
        send_custom(manager, "M6000"); manager.disconnect(); sys.exit(0)
    send_marlin(manager, "G0 Z20 F3000")
    send_custom(manager, "M6000")
    send_marlin(manager, "G28")
    manager.flush_all()
    print("  Done.")

    print("\n" + "=" * 50)
    print("TEST COMPLETE")
    print("=" * 50)
    manager.disconnect()


if __name__ == "__main__":
    main()
