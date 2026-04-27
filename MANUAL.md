# คู่มือการใช้งานระบบตรวจจับรอยแตกและสร้าง G-code (Tile Crack Detection Pipeline)

---

## 1. ภาพรวมระบบ

### เครื่องทำอะไร?
ระบบนี้ควบคุมเครื่อง **3-axis glue dispenser** (คล้ายเครื่องพิมพ์ 3 มิติ) ให้ยิงกาวตามรอยแตกของกระเบื้องโดยอัตโนมัติ โดยใช้กล้องถ่ายรูปกระเบื้อง → วิเคราะห์รอยแตกด้วย Computer Vision → สร้างคำสั่ง G-code → ส่งให้เครื่องเคลื่อนที่ตามเส้น crack

**ช่วง axis ของเครื่อง:** X: 0–260 mm, Y: 0–260 mm, Z: 0–260 mm

---

### 2 Phase ของ Workflow

```
Phase 1 — Calibration (ทำครั้งเดียวหลังติดตั้งกล้อง)
  └─ วางกระเบื้อง reference บนแท่น → ถ่ายรูป → บันทึก pixel corners
     → คำนวณ Homography Matrix H → บันทึกเป็น calibration.json

Phase 2 — Per-tile Processing (ทำทุกครั้งที่มีกระเบื้องใหม่)
  └─ วางกระเบื้อง crack ในกรอบ projector → ถ่ายรูป → รัน pipeline
     → ได้ G-code (.txt) + ภาพ debug → ส่ง G-code เข้าเครื่อง
```

---

## 2. สิ่งที่ต้องเตรียม

### 2.1 Dependencies (ติดตั้งด้วย pip)

```bash
pip install opencv-python scikit-image networkx numpy
```

| Package         | เวอร์ชันแนะนำ | หมายเหตุ                              |
|-----------------|---------------|---------------------------------------|
| opencv-python   | ≥ 4.7         | ประมวลผลภาพ + Homography              |
| scikit-image    | ≥ 0.20        | Skeletonize crack path                |
| networkx        | ≥ 3.0         | Graph traversal สำหรับ ordered path  |
| numpy           | ≥ 1.24        | คำนวณ matrix                         |

### 2.2 โครงสร้าง Folder ที่ถูกต้อง

```
project/
├── crack_to_gcode_v2.py     ← สคริปต์หลัก
├── calibration.json         ← ผล Phase 1 (ห้ามลบหรือแก้ไขเอง)
├── MANUAL.md                ← คู่มือนี้
├── PROGRESS.md              ← บันทึก progress
├── Data/
│   ├── Data_no_point/       ← รูปกระเบื้อง crack ที่จะประมวลผล (.jpg/.png)
│   └── Data_point/          ← รูป calibration reference (เก็บไว้อ้างอิง)
└── Output/                  ← G-code + debug images (สร้างอัตโนมัติ)
    ├── <filename>.txt
    └── <filename>_debug/
        ├── <filename>_1_tile.png
        ├── <filename>_2_mask.png
        └── <filename>_3_overlay.png
```

### 2.3 Hardware ที่ต้องเชื่อมต่อ

| อุปกรณ์   | รายละเอียด                                                       |
|-----------|------------------------------------------------------------------|
| กล้อง     | ติดตั้งตรงบนแท่น ถ่ายภาพ 1280×720 px มองลงบนกระเบื้อง          |
| Projector | ฉายกรอบอ้างอิง (reference frame) บนแท่นเพื่อวางกระเบื้องถูกตำแหน่ง |
| เครื่อง   | ต่อผ่าน COM port เข้าคอมพิวเตอร์ (ใช้ `dual_controller.py`)    |

---

## 3. Phase 1 — Calibration (ทำครั้งเดียว)

### ทำเมื่อไหร่?
- ติดตั้งกล้องใหม่ หรือเคลื่อนย้ายกล้อง
- เคลื่อนย้ายเครื่องหรือเปลี่ยนตำแหน่งแท่น
- `calibration.json` หายหรือเสียหาย

### ขั้นตอน Step-by-Step

**Option A — Auto-detect (แนะนำ)**

1. เปิด Projector ให้ฉายกรอบ reference บนแท่น
2. วางกระเบื้อง reference (ที่มีขอบขาวชัดเจน) ในกรอบ
3. ถ่ายรูปด้วยกล้องระบบ บันทึกเป็น `calibration_ref.jpg`
4. รันคำสั่ง:
   ```bash
   python crack_to_gcode_v2.py --calibrate calibration_ref.jpg
   ```
5. ระบบจะแสดง pixel corners ที่ตรวจพบ และบันทึก `calibration.json`

**Option B — Manual (กรณี auto-detect ล้มเหลว)**

1. เปิดรูป calibration ด้วย image viewer ใดก็ได้
2. สังเกต pixel (x, y) ของมุมกรอบ reference ทั้ง 4 มุม:
   - top-left, bottom-left, top-right, bottom-right
3. แก้ไขบรรทัดนี้ใน `crack_to_gcode_v2.py`:
   ```python
   # บรรทัดประมาณ 57
   PIXEL_PTS_MANUAL = [
       [px_tl, py_tl],   # top-left
       [px_bl, py_bl],   # bottom-left
       [px_tr, py_tr],   # top-right
       [px_br, py_br],   # bottom-right
   ]
   ```
   ตัวอย่าง:
   ```python
   PIXEL_PTS_MANUAL = [[631, 210], [631, 472], [876, 210], [876, 472]]
   ```
4. รันคำสั่ง:
   ```bash
   python crack_to_gcode_v2.py --calibrate-manual
   ```

### วิธีตรวจสอบว่า calibration.json ถูกต้อง

เปิด `calibration.json` และดู `pixel_pts`:
```json
{
  "pixel_pts": [[650, 211], [650, 446], [883, 211], [883, 446]],
  "real_pts":  [[16, 186],  [16, 82],  [198, 186], [198, 82]]
}
```

ตรวจสอบ:
- ✅ pixel corners อยู่ในช่วง 0–1280 (x) และ 0–720 (y)
- ✅ สี่เหลี่ยมที่ได้จาก pixel corners เป็นรูปสี่เหลี่ยมใกล้เคียงกัน (w ≈ h)
- ✅ หลังรัน pipeline: X_mm_range และ Y_mm_range อยู่ใน 16–198 mm และ 82–186 mm ตามลำดับ

---

## 4. Phase 2 — การใช้งานประจำวัน

### ขั้นตอน Step-by-Step

**1. วางกระเบื้อง**
- เปิด Projector ให้ฉายกรอบ
- วางกระเบื้อง crack **ภายในกรอบ** ที่ projector แสดง
- ตรวจสอบว่ากระเบื้องอยู่แน่น ไม่ขยับ

**2. ถ่ายรูปและบันทึก**
- ถ่ายรูปด้วยกล้องระบบ → บันทึกเป็น `.jpg` หรือ `.png`
- วางไฟล์รูปใน `Data/Data_no_point/`
- ชื่อไฟล์แนะนำ: `tile_001.jpg`, `tile_002.jpg`, ...

**3. รัน Pipeline**
```bash
python crack_to_gcode_v2.py
```

Pipeline จะประมวลผลทุกรูปใน `Data/Data_no_point/` โดยอัตโนมัติ

**4. อ่าน Summary Table**

ตัวอย่าง output:
```
filename                 tile  crack_px  skel_px  gcode_pts  X_mm_range    Y_mm_range
WIN_20260409_15_58_34    True      1331      266        222   23.0–187.8    93.5–181.1
```

| คอลัมน์      | ความหมาย                                                   |
|--------------|------------------------------------------------------------|
| `tile`       | True = พบกระเบื้อง, False = ไม่พบ (ตรวจ placement ใหม่)  |
| `crack_px`   | จำนวน pixel ที่เป็น crack (ยิ่งมากยิ่งรอยใหญ่)            |
| `skel_px`    | จำนวน pixel ของ skeleton (ความยาวเส้นกลาง crack)          |
| `gcode_pts`  | จำนวนจุดใน G-code (ยิ่งมากยิ่งละเอียด)                   |
| `X_mm_range` | ช่วง X ที่เครื่องจะเคลื่อนที่ (ควรอยู่ใน 0–260 mm)       |
| `Y_mm_range` | ช่วง Y ที่เครื่องจะเคลื่อนที่ (ควรอยู่ใน 0–260 mm)       |

---

## 5. Output ที่ได้

### ไฟล์ใน `Output/`

| ไฟล์                          | รายละเอียด                                              |
|-------------------------------|--------------------------------------------------------|
| `<name>.txt`                  | G-code สำหรับส่งเข้าเครื่อง                           |
| `<name>_debug/<name>_1_tile.png`    | รูปกระเบื้องที่ crop แล้ว (ตัด border ออก)    |
| `<name>_debug/<name>_2_mask.png`    | Binary mask: crack = ขาว, พื้น = ดำ         |
| `<name>_debug/<name>_3_overlay.png` | เส้น skeleton สีเขียวทับบนรูปกระเบื้อง      |

### วิธีอ่าน Debug Images

- **`_1_tile.png`**: ตรวจว่า crop ถูกต้อง ไม่มีขอบขาวเหลือ ถ้า crop ผิด → ปรับ `TILE_MARGIN_PX`
- **`_2_mask.png`**: ตรวจว่า crack ครบและไม่มี noise ขาว ถ้า crack ขาดช่วง → ลด `CRACK_THRESHOLD` หรือเพิ่ม `MORPH_CLOSE_K`
- **`_3_overlay.png`**: ตรวจว่าเส้นเขียวตรงกับ crack จริง นี่คือเส้นที่เครื่องจะยิงกาว

### ตัวอย่าง G-code Output

```gcode
; Crack repair G-code — tile_001
G28
G0 Z20.0 F12000
G0 X23.000 Y181.100 F12000  ; travel to crack start
G0 Z7.0 F12000              ; lower to dispense height
; ─── BEGIN DISPENSING ───
G1 X23.000 Y181.100 F1000
G1 X24.500 Y179.800 F1000
...
; ─── END DISPENSING ───
G0 Z20.0 F12000
G28
```

### วิธีส่ง G-code เข้าเครื่อง

ใช้ `dual_controller.py` (ต้องพัฒนาหรือมีอยู่แล้วในโปรเจกต์):
```python
from dual_controller import run_file
run_file("Output/tile_001.txt")
```

หรือส่งผ่าน serial โดยตรง:
```bash
python dual_controller.py Output/tile_001.txt
```

---

## 6. การแก้ปัญหาเบื้องต้น (Troubleshooting)

### ❌ "Tile not found — skipping"
**สาเหตุ:** ระบบหาขอบกระเบื้องไม่เจอ
**วิธีแก้:**
1. ตรวจสอบแสงสว่าง — ต้องมีคอนทราสต์ระหว่างขอบขาวกับพื้นดำ
2. ตรวจสอบว่ากระเบื้องอยู่ในกรอบ projector
3. ปรับ parameter ใน `crack_to_gcode_v2.py`:
   - ลด `MIN_TILE_AREA = 10000` เป็น `5000` ถ้ากระเบื้องดูเล็กในภาพ
   - ลด `MIN_SQUARE_RATIO = 0.7` เป็น `0.5` ถ้ากระเบื้องไม่สมบูรณ์แบบสี่เหลี่ยม

### ❌ "No crack detected — skipping G-code"
**สาเหตุ:** crack สีไม่เข้มพอ หรือ threshold ผิด
**วิธีแก้:**
1. เพิ่ม `CRACK_THRESHOLD = 80` เป็น `100` หรือ `120` เพื่อจับ crack ที่สีเทาอ่อนกว่า
2. เพิ่ม `MORPH_CLOSE_K = 3` เป็น `5` เพื่อ fill gap ใน crack
3. ลด `MIN_AREA_PX = 200` เป็น `50` เพื่อจับ crack เล็กๆ ด้วย

### ❌ G-code X/Y อยู่นอกช่วงที่คาดไว้ (ผิดตำแหน่ง)
**สาเหตุ:** calibration.json ไม่ถูกต้อง
**วิธีแก้:**
1. ตรวจสอบ `calibration.json` → ดู `pixel_pts` ว่า corners สอดคล้องกับตำแหน่งกรอบจริง
2. รัน Phase 1 ใหม่:
   ```bash
   python crack_to_gcode_v2.py --calibrate <รูป_calibration_ใหม่.jpg>
   ```
3. หากใช้ `PIXEL_PTS_MANUAL` ตรวจสอบลำดับมุม: `[TL, BL, TR, BR]`

### ❌ COM port ไม่เจอ (ตอนส่ง G-code เข้าเครื่อง)
**สาเหตุ:** เครื่องไม่ได้ต่อสาย USB หรือ driver ไม่ถูก
**วิธีแก้:**
1. Mac/Linux: `ls /dev/tty.*` หา port ที่ขึ้น เช่น `/dev/tty.usbserial-XXXX`
2. Windows: เปิด Device Manager → Ports (COM & LPT) → ดูหมายเลข COM
3. แก้ไข COM port ใน `dual_controller.py` ตามที่หาได้

---

## 7. Parameters ที่ปรับได้

แก้ไขได้ในส่วน **CONFIGURATION** ของ `crack_to_gcode_v2.py` (บรรทัดประมาณ 40–60)

### Detection Parameters

| Parameter        | ค่า default | ความหมาย                                     | เมื่อไหร่ควรปรับ                              |
|------------------|-------------|----------------------------------------------|-----------------------------------------------|
| `CRACK_THRESHOLD`| `80`        | pixel grayscale < ค่านี้ = crack (สีเข้ม)   | crack สีเทา → เพิ่ม; มี noise → ลด           |
| `MORPH_CLOSE_K`  | `3`         | ขนาด kernel morphological close (px)         | crack ขาดช่วง → เพิ่มเป็น 5 หรือ 7          |
| `MIN_AREA_PX`    | `200`       | ขนาด blob ต่ำสุดที่ถือว่าเป็น crack (px²)   | มี noise เล็กๆ → เพิ่ม; crack เล็ก → ลด     |
| `TILE_MARGIN_PX` | `8`         | ตัดขอบกระเบื้อง (border ขาว) ออกกี่ px       | ขอบขาวกว้างกว่านี้ → เพิ่ม                   |
| `MIN_TILE_AREA`  | `10000`     | พื้นที่ contour ต่ำสุดที่ถือว่าเป็น tile (px²) | กระเบื้องดูเล็กในภาพ → ลด                 |
| `MIN_SQUARE_RATIO`| `0.7`      | อัตราส่วน w/h ต่ำสุดสำหรับการตรวจ tile      | tile เบี้ยว/ถ่ายเอียง → ลด                   |

### G-code Parameters

| Parameter      | ค่า default | ความหมาย                              | เมื่อไหร่ควรปรับ                           |
|----------------|-------------|---------------------------------------|---------------------------------------------|
| `FEED_DISPENSE`| `1000`      | ความเร็วขณะยิงกาว (mm/min)           | กาวออกน้อย → ลด; กาวออกมาก → เพิ่ม        |
| `FEED_TRAVEL`  | `12000`     | ความเร็วขณะเคลื่อนย้าย (mm/min)      | ปรับตามความสามารถของเครื่อง                |
| `Z_DISPENSE`   | `7.0`       | ความสูง Z ขณะยิงกาว (mm)             | กาวไม่ติดกระเบื้อง → ลด; ยิงเกิน → เพิ่ม  |
| `Z_TRAVEL`     | `20.0`      | ความสูง Z ขณะเคลื่อนย้าย (mm)        | ปกติไม่ต้องแก้ไข                           |
