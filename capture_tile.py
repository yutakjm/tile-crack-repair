#!/usr/bin/env python3
"""
capture_tile.py
---------------
สั่ง G1 Y200 ให้เครื่องวิ่งก่อน รอจน ok แล้วเปิดกล้อง preview
กด SPACE เพื่อถ่ายรูป (rotate 180°), กด ESC เพื่อออก
รูปบันทึกใน Data/Data_no_point/

Usage
-----
  python capture_tile.py              # ใช้กล้อง index 0, COM7 (default)
  python capture_tile.py --camera 1   # ใช้กล้อง index อื่น
  python capture_tile.py --port COM3  # เปลี่ยน COM port ของ Marlin
  python capture_tile.py --no-move    # ข้าม G1 Y200 (ไม่ต่อเครื่อง)
  python capture_tile.py --name crack_01  # กำหนดชื่อไฟล์เอง
"""

import argparse
import sys
import threading
import time
from pathlib import Path

import cv2

from dual_controller import DualControllerManager, Controller

OUTPUT_DIR    = Path("Data/Data_no_point")
MOVE_Y        = 200      # mm — Y position to move to before capturing
MOVE_FEED     = 3000     # mm/min — feed rate for the positioning move


def marlin_move_y(y_mm: float, feed: int) -> None:
    """
    ใช้ DualControllerManager แบบเดียวกับ dual_controller.py:
    - auto_detect หา port Marlin อัตโนมัติ
    - connect() เปิด serial
    - เริ่ม read thread รับ 'ok'
    - ส่ง G90 + G1 Y + M400
    - รอจน pending buffer ว่าง แล้ว disconnect
    """
    manager = DualControllerManager()   # auto_detect=True, baudrate=115200

    # connect() จะ auto_detect_ports() แล้วเปิด serial ทั้งสอง
    # ถ้า Custom firmware ไม่ได้ต่ออยู่ จะ raise — ให้ข้ามไปใช้ marlin_serial ตรงๆ
    try:
        manager.connect()
    except Exception as e:
        # Custom firmware ไม่เจอ แต่ Marlin อาจ connect แล้ว
        if manager.marlin_serial and manager.marlin_serial.is_open:
            print(f"  (Custom firmware not found: {e} — using Marlin only)")
        else:
            raise

    # เริ่ม read thread สำหรับ Marlin (อ่าน 'ok' แล้ว pop pending buffer)
    t = threading.Thread(
        target=manager.read_from_controller,
        args=(Controller.MARLIN,),
        daemon=True,
    )
    t.start()

    # G28 = home ก่อน, G90 = absolute mode, G1 Y = move, M400 = รอให้เครื่องหยุดนิ่ง
    for cmd in ["G28", "G90", f"G1 Y{y_mm:.1f} F{feed}", "M400"]:
        manager.force_send_command(Controller.MARLIN, cmd)

    # รอจน pending buffer ว่าง = M400 ได้ 'ok' = เครื่องถึงตำแหน่งแล้ว
    print("Waiting for machine to reach position ...")
    deadline = time.time() + 60
    while manager.marlin_pending and time.time() < deadline:
        time.sleep(0.1)

    if manager.marlin_pending:
        print("WARNING: timeout — machine may not have reached position.")

    manager.disconnect()
    print("Marlin disconnected.\n")


def main():
    parser = argparse.ArgumentParser(description="Move machine then capture tile image")
    parser.add_argument("--camera",  type=int, default=0,
                        help="Camera device index (default: 0)")
    parser.add_argument("--no-move", action="store_true",
                        help="Skip G1 Y move (useful if machine not connected)")
    parser.add_argument("--name",    type=str, default=None,
                        help="Output filename stem. Default: 'tile'.")
    args = parser.parse_args()

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    # ── ขั้นตอนที่ 1: สั่งให้เครื่องวิ่ง G1 Y200 ────────────────────────────
    if not args.no_move:
        try:
            marlin_move_y(MOVE_Y, MOVE_FEED)
        except Exception as e:
            sys.exit(f"ERROR: {e}\n  Use --no-move to skip the machine move.")
    else:
        print("--no-move: skipping G1 Y move.")

    # ── ขั้นตอนที่ 2: เปิดกล้อง ──────────────────────────────────────────────
    cap = cv2.VideoCapture(args.camera, cv2.CAP_DSHOW)
    if not cap.isOpened():
        sys.exit(f"ERROR: Cannot open camera index {args.camera}")

    cap.set(cv2.CAP_PROP_FRAME_WIDTH, 1280)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 720)

    w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    print(f"Camera {args.camera} opened: {w}x{h}")
    print("Controls: SPACE = capture | ESC = exit")
    print("-" * 40)

    count = 0
    while True:
        ret, frame = cap.read()
        if not ret:
            print("ERROR: Failed to read frame from camera.")
            break

        preview = frame.copy()
        cv2.putText(preview, "SPACE: capture  |  ESC: exit",
                    (10, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 255, 0), 2)
        cv2.imshow("Camera Preview", preview)

        key = cv2.waitKey(1) & 0xFF

        if key == 27:   # ESC
            print("Exit.")
            break

        elif key == 32:  # SPACE — rotate 180° and save (overwrite)
            rotated = cv2.rotate(frame, cv2.ROTATE_180)

            stem = args.name if args.name else "tile"
            out_path = OUTPUT_DIR / f"{stem}.jpg"
            cv2.imwrite(str(out_path), rotated)
            count += 1
            print(f"  Saved: {out_path}")

            flash = rotated.copy()
            cv2.putText(flash, f"SAVED: {out_path.name}",
                        (10, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 0, 255), 2)
            cv2.imshow("Camera Preview", flash)
            cv2.waitKey(400)

    cap.release()
    cv2.destroyAllWindows()
    print(f"\nDone. {count} image(s) saved to {OUTPUT_DIR}/" if count else
          "\nNo images captured.")


if __name__ == "__main__":
    main()
