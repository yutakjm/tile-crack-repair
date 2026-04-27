# PROGRESS — Tile Crack Detection & G-code Pipeline

_อัพเดทล่าสุด: 2026-04-16_

---

## ✅ สิ่งที่ทำเสร็จแล้ว

### ไฟล์ที่สร้าง

| ไฟล์                   | หน้าที่                                                                        |
|------------------------|--------------------------------------------------------------------------------|
| `crack_to_gcode_v2.py` | สคริปต์หลักทั้งหมด: Phase 1 calibration + Phase 2 per-tile pipeline         |
| `calibration.json`     | Homography matrix H ที่ได้จาก auto-detection บนรูป `WIN_20260409_15_58_34` |
| `MANUAL.md`            | คู่มือภาษาไทยครบทุก section สำหรับผู้ใช้งาน                                 |
| `PROGRESS.md`          | ไฟล์นี้ — บันทึก progress สำหรับ session ต่อไป                               |
| `Output/`              | G-code `.txt` + `_debug/` สำหรับทุก tile (สร้างอัตโนมัติโดย pipeline)       |

---

### Pipeline ที่ Implement แล้ว (`crack_to_gcode_v2.py`)

**Phase 1 — Calibration:**
- `detect_frame_corners(image)`: threshold > 200 → findContours → largest near-square → 4 corners
- `generate_calibration(cal_image_path)`: auto-detect corners → `cv2.findHomography` → บันทึก `calibration.json`
- Flag `--calibrate <image>` และ `--calibrate-manual` (ใช้ `PIXEL_PTS_MANUAL`)

**Phase 2 — Per-tile Pipeline:**
1. Load `calibration.json` → matrix H
2. `detect_tile_roi(image)`: threshold > 200 → largest near-square contour → (x,y,w,h)
3. Crop tile + margin = 8 px
4. `detect_crack(tile_img)`: grayscale → threshold < 80 → morph close 3×3 → remove blobs < 200 px
5. `skeletonize` (scikit-image)
6. `extract_ordered_path(skeleton)`: 8-connected adjacency graph → DFS จาก endpoint
7. `pixels_to_mm(path, tile_x, tile_y, H)`: perspectiveTransform → clamp 0–260 mm
8. `simplify_path(mm_path, min_dist=0.5)`: ลบจุดใกล้เกิน 0.5 mm
9. `write_gcode(mm_path, out_path)`: G28 + G0 travel + G1 dispense + G28
10. บันทึก debug: `_1_tile.png`, `_2_mask.png`, `_3_overlay.png`

---

### Parameters ที่ Confirmed แล้ว (ทดสอบกับรูปจริง)

| Parameter         | ค่า  | ผลที่ได้                              |
|-------------------|------|---------------------------------------|
| `CRACK_THRESHOLD` | 80   | จับ crack สีดำบนพื้นเทาได้ครบ        |
| `MORPH_CLOSE_K`   | 3    | ไม่มี gap ใน crack mask               |
| `MIN_AREA_PX`     | 200  | กรอง noise เล็กๆ ได้ดี               |
| `TILE_MARGIN_PX`  | 8    | ตัดขอบขาวออกได้พอดี                   |
| `MIN_TILE_AREA`   | 10000| ตรวจพบ tile ได้ทุกรูป                |
| `MIN_SQUARE_RATIO`| 0.7  | ตรวจพบ tile ได้ทุกรูป                |

---

### ผล Pipeline รัน (session นี้)

รูปทั้งหมด 16 ใบจาก `Data/Data_no_point/` — **16/16 ผ่านทุกขั้นตอน**

| filename                        | tile_found | crack_px | skel_px | gcode_pts | X_mm_range   | Y_mm_range   |
|----------------------------------|------------|----------|---------|-----------|--------------|--------------|
| WIN_20260409_15_46_33_Pro_0      | True       | 1059     | 220     | 201       | 0.0–153.5    | 109.4–123.6  |
| WIN_20260409_15_46_35_Pro_0      | True       | 1047     | 222     | 202       | 0.0–153.5    | 109.4–123.6  |
| WIN_20260409_15_46_39_Pro_0      | True       | 1030     | 220     | 201       | 0.0–153.5    | 109.4–123.6  |
| WIN_20260409_15_57_29_Pro_0      | True       | 951      | 223     | 140       | 96.5–121.5   | 86.9–183.3   |
| WIN_20260409_15_57_41_Pro_0      | True       | 955      | 218     | 215       | 23.0–190.2   | 129.8–144.4  |
| WIN_20260409_15_57_42_Pro_0      | True       | 959      | 217     | 215       | 23.0–190.2   | 129.8–144.4  |
| WIN_20260409_15_57_52_Pro_0      | True       | 954      | 224     | 140       | 89.4–116.8   | 86.9–182.9   |
| WIN_20260409_15_58_00_Pro_0      | True       | 986      | 219     | 217       | 23.0–191.8   | 125.8–140.0  |
| WIN_20260409_15_58_19_Pro (2)_0  | True       | 1414     | 262     | 217       | 34.7–189.4   | 89.5–182.0   |
| WIN_20260409_15_58_19_Pro_0      | True       | 1429     | 264     | 217       | 34.7–191.0   | 89.1–182.0   |
| WIN_20260409_15_58_34_Pro_0      | True       | 1331     | 266     | 222       | 23.0–187.8   | 93.5–181.1   |
| WIN_20260409_15_58_46_Pro_0      | True       | 1397     | 265     | 221       | 23.8–186.3   | 93.9–182.5   |
| WIN_20260409_15_59_10_Pro_0      | True       | 1261     | 267     | 216       | 21.5–178.5   | 87.3–180.2   |
| WIN_20260409_15_59_31_Pro_0      | True       | 1493     | 266     | 222       | 26.2–189.4   | 86.9–175.8   |
| WIN_20260409_15_59_47_Pro (2)_0  | True       | 1457     | 264     | 218       | 33.2–190.2   | 89.5–182.0   |
| WIN_20260409_15_59_47_Pro_0      | True       | 1459     | 263     | 216       | 34.0–190.2   | 89.5–181.6   |

> **หมายเหตุสำคัญ เรื่อง calibration:**
> `calibration.json` ปัจจุบันสร้างโดย auto-detect **tile corners** จากรูป `WIN_20260409_15_58_34`
> แล้ว map ไปยัง `REAL_PTS` ซึ่งแทนมุมของ **working area frame** (182×104 mm)
> ผลคือ G-code mm coordinates จะ **scaled ใหญ่กว่าความเป็นจริงประมาณ 2×** เมื่อเทียบกับขนาด tile จริง (~80×80 mm)
> ต้องทำ **Phase 1 calibration ด้วย pixel coordinates ของกรอบ projector จริงๆ** เพื่อให้ได้ค่า mm ที่แม่นยำ

---

## 🔧 สิ่งที่ต้องทำต่อ (ตามลำดับ)

### 1. Phase 1 Calibration จริง (สำคัญที่สุด — ต้องทำก่อน)

**เหตุผลที่ต้องทำ:** `calibration.json` ปัจจุบัน map จาก tile corners → working area mm ซึ่งสเกลผิด

**ขั้นตอน:**
1. เปิด Projector ให้ฉาย reference frame บนแท่น
2. วางกระเบื้อง reference (ขอบขาวชัด) ในกรอบ
3. ถ่ายรูปด้วยกล้องระบบ → บันทึกเป็น `calibration_ref.jpg`
4. รัน:
   ```bash
   python crack_to_gcode_v2.py --calibrate calibration_ref.jpg
   ```
5. ตรวจสอบ output: pixel corners ที่แสดงควรตรงกับมุมกรอบ projector จริง
6. รัน pipeline อีกครั้ง:
   ```bash
   python crack_to_gcode_v2.py
   ```
7. ตรวจสอบ `X_mm_range` และ `Y_mm_range` ในตาราง:
   - X ควรอยู่ใน **16–198 mm** (ขนาด working area จริง)
   - Y ควรอยู่ใน **82–186 mm**
   - ถ้าค่าเกินช่วงนี้มาก → ปรับ `PIXEL_PTS_MANUAL` ด้วย corners ที่แม่นยำกว่า

**หรือ: ระบุ pixel corners ด้วยตนเอง (แม่นยำกว่า)**
1. เปิดรูป calibration ใน image viewer (เช่น Preview บน Mac)
2. จด pixel (x, y) ของ 4 มุมกรอบ projector (ไม่ใช่กระเบื้อง แต่เป็นกรอบ!)
3. แก้ไขใน `crack_to_gcode_v2.py` บรรทัดประมาณ 57:
   ```python
   PIXEL_PTS_MANUAL = [
       [px_top_left,     py_top_left    ],
       [px_bottom_left,  py_bottom_left ],
       [px_top_right,    py_top_right   ],
       [px_bottom_right, py_bottom_right],
   ]
   ```
4. รัน `python crack_to_gcode_v2.py --calibrate-manual`

---

### 2. Integration กับ dual_controller.py

**เป้าหมาย:** ส่ง G-code จาก `Output/<name>.txt` เข้าเครื่องจริงอัตโนมัติ

**ขั้นตอน:**
1. ตรวจสอบว่ามีไฟล์ `dual_controller.py` ในโปรเจกต์
2. ค้นหา function ที่ใช้อ่านและส่ง G-code เช่น `run_file()` หรือ `send_gcode()`
3. เพิ่ม integration ใน `crack_to_gcode_v2.py` หรือสร้าง script ใหม่:
   ```python
   from dual_controller import run_file
   run_file("Output/WIN_20260409_15_58_34_Pro_0.txt")
   ```
4. ตรวจสอบ COM port: `ls /dev/tty.*` (Mac) หรือ Device Manager (Windows)
5. แก้ไข COM port ใน `dual_controller.py` ให้ตรงกับเครื่อง

---

### 3. Full End-to-End Test

**เป้าหมาย:** ยืนยันว่าระบบทำงานครบ loop จากรูปถ่าย → กาวไหลตาม crack

**ขั้นตอน:**
1. ทำ calibration จริง (ข้อ 1 ด้านบน) ให้ผ่านก่อน
2. วางกระเบื้อง crack จริงในกรอบ projector
3. ถ่ายรูป → บันทึกใน `Data/Data_no_point/`
4. รัน:
   ```bash
   python crack_to_gcode_v2.py
   ```
5. เปิดดู `Output/<name>_debug/<name>_3_overlay.png` ยืนยันเส้นเขียวตรงกับ crack
6. ส่ง G-code เข้าเครื่องผ่าน `dual_controller.py`
7. ตรวจสอบว่ากาวออกตรงกับเส้น crack จริง

**เกณฑ์ผ่าน:**
- กาวครอบคลุม crack ≥ 90% ของความยาว
- ไม่มีกาวเกินขอบกระเบื้อง
- ไม่มี G-code error / alarm บนเครื่อง

---

## 📁 ไฟล์ทั้งหมดในโปรเจกต์ตอนนี้

| ไฟล์/Folder                    | คำอธิบาย                                                                     |
|--------------------------------|------------------------------------------------------------------------------|
| `crack_to_gcode_v2.py`         | สคริปต์หลัก: Phase 1 calibration + Phase 2 crack detection → G-code        |
| `calibration.json`             | Homography matrix H (auto-generated, ต้องการ re-calibrate ด้วย data จริง) |
| `MANUAL.md`                    | คู่มือภาษาไทยสำหรับผู้ใช้งาน                                                |
| `PROGRESS.md`                  | ไฟล์นี้ — บันทึก progress + สิ่งที่ต้องทำต่อ                               |
| `Data/Data_no_point/`          | รูปกระเบื้อง crack จากกล้องระบบ (16 ใบ, ทดสอบแล้วทั้งหมด)                  |
| `Data/Data_point/`             | รูป calibration จากระบบเก่า (ใช้อ้างอิงเท่านั้น ไม่ได้ใช้ใน pipeline)      |
| `Output/`                      | G-code .txt + debug images (สร้างอัตโนมัติ ไม่ต้อง commit)                  |
| `Output/<name>.txt`            | G-code file สำหรับแต่ละ tile (G28 + G0 travel + G1 dispense)               |
| `Output/<name>_debug/*_1_tile.png`    | Cropped tile image                                                  |
| `Output/<name>_debug/*_2_mask.png`    | Binary crack mask (crack = ขาว)                                     |
| `Output/<name>_debug/*_3_overlay.png` | Skeleton สีเขียว overlay บน tile                                   |
