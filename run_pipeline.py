#!/usr/bin/env python3
"""
run_pipeline.py
---------------
1. รัน crack_to_gcode_v2.py เพื่อสร้าง G-code จากรูปใน Data/Data_no_point/
2. แสดง G-code ที่สร้างได้
3. ถามว่าจะให้เครื่องวิ่งตาม G-code ตอนนี้เลยหรือไม่

Usage
-----
  python run_pipeline.py              # รัน pipeline แล้วถาม
  python run_pipeline.py --no-send    # รันแค่ pipeline ไม่ส่ง G-code
"""

import subprocess
import sys
import threading
from pathlib import Path

from dual_controller import DualControllerManager, Controller

OUTPUT_DIR = Path("Output")

def run_crack_detection() -> list[Path]:
    """รัน crack_to_gcode_v2.py แล้วคืน list ของ G-code ไฟล์ที่สร้างได้"""
    print("=" * 60)
    print("Running crack detection pipeline ...")
    print("=" * 60)

    result = subprocess.run(
        [sys.executable, "crack_to_gcode_v2.py"],
        cwd=Path(__file__).parent,
    )

    if result.returncode != 0:
        print(f"\nERROR: crack_to_gcode_v2.py exited with code {result.returncode}")
        sys.exit(result.returncode)

    # หา G-code ไฟล์ที่สร้างใหม่
    gcode_files = sorted(OUTPUT_DIR.glob("*.txt"))
    return gcode_files


def send_gcode(gcode_path: Path) -> None:
    """เชื่อมต่อเครื่องผ่าน DualControllerManager แล้วส่ง G-code"""
    print(f"\nConnecting to machine (auto-detect ports) ...")
    manager = DualControllerManager()

    try:
        manager.connect()
    except Exception as e:
        if manager.marlin_serial and manager.marlin_serial.is_open:
            print(f"  (Custom firmware not found: {e} — using Marlin only)")
        else:
            raise

    # เริ่ม read threads สำหรับทุก controller ที่เชื่อมต่อ
    for ctrl in [Controller.MARLIN, Controller.CUSTOM]:
        ser = manager.marlin_serial if ctrl == Controller.MARLIN else manager.custom_serial
        if ser and ser.is_open:
            t = threading.Thread(
                target=manager.read_from_controller,
                args=(ctrl,),
                daemon=True,
            )
            t.start()

    print(f"Sending: {gcode_path.name}\n")
    manager.run_file(str(gcode_path))

    # flush สุดท้าย — รอให้ทุก move เสร็จ
    print("\nFinal flush ...")
    manager.flush_all()

    manager.disconnect()
    print("Done. Machine finished.")


def main():
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--no-send", action="store_true",
                        help="Run pipeline only, do not send G-code to machine")
    args = parser.parse_args()

    # ── ขั้นตอนที่ 1: รัน crack detection ─────────────────────────────────────
    gcode_files = run_crack_detection()

    if not gcode_files:
        print("\nNo G-code files found in Output/. Nothing to send.")
        sys.exit(0)

    # ── แสดงรายการ G-code ที่สร้างได้ ─────────────────────────────────────────
    print(f"\nG-code files generated ({len(gcode_files)}):")
    for i, f in enumerate(gcode_files):
        print(f"  [{i}] {f.name}")

    if args.no_send:
        sys.exit(0)

    # ── ขั้นตอนที่ 2: ถามว่าจะส่งเลยหรือไม่ ────────────────────────────────────
    print()
    if len(gcode_files) == 1:
        target = gcode_files[0]
        ans = input(f"Run G-code '{target.name}' now? [y/n]: ").strip().lower()
        if ans != "y":
            print("Cancelled.")
            sys.exit(0)
    else:
        ans = input("Run G-code now? Enter file number or 'n' to cancel: ").strip().lower()
        if ans == "n" or ans == "":
            print("Cancelled.")
            sys.exit(0)
        try:
            target = gcode_files[int(ans)]
        except (ValueError, IndexError):
            print("Invalid selection. Cancelled.")
            sys.exit(1)

    # ── ขั้นตอนที่ 3: ส่ง G-code เข้าเครื่อง ────────────────────────────────────
    try:
        send_gcode(target)
    except Exception as e:
        sys.exit(f"ERROR sending G-code: {e}")


if __name__ == "__main__":
    main()
