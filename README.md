# Tile Crack Detection & Hot Glue Automation System

ระบบตรวจจับรอยแตกบนกระเบื้องด้วย Computer Vision และควบคุมหัวจ่ายกาวร้อนอัตโนมัติผ่าน CNC

---

## ภาพรวมระบบ

```
ถ่ายรูปกระเบื้อง → ตรวจจับรอยแตก → สร้าง G-code → ส่งเข้าเครื่อง CNC → จ่ายกาวตามแนวรอยแตก
```

ระบบแบ่งเป็น 3 ขั้นตอนหลัก:

1. **capture_tile.py** — เลื่อนเครื่องไปตำแหน่งถ่ายรูป แล้วบันทึกภาพกระเบื้อง
2. **crack_to_gcode_v2.py** — วิเคราะห์รอยแตกจากภาพ แปลงพิกัด pixel → mm → สร้าง G-code
3. **run_pipeline.py** — รันทั้งสองขั้นตอนต่อกัน แล้วส่ง G-code เข้าเครื่อง

---

## Hardware ที่ใช้

| อุปกรณ์ | หน้าที่ |
|---------|--------|
| CNC (Marlin firmware) | ควบคุมการเคลื่อนที่ X/Y/Z |
| Custom firmware (Arduino) | ควบคุมหัวจ่ายกาวร้อน |
| USB Camera | ถ่ายภาพกระเบื้อง |

### การเชื่อมต่อ

- Marlin: USB COM port (auto-detect ด้วย M115)
- Custom firmware: COM port ที่เหลือ (auto-detect)
- Camera: USB (default index 0)

---

## Software Requirements

```
Python 3.10+
opencv-python
numpy
scikit-image
scipy
pyserial
```

ติดตั้ง dependencies:

```bash
pip install opencv-python numpy scikit-image scipy pyserial
```

---

## การใช้งาน

### ขั้นตอนที่ 1 — Calibration (ทำครั้งเดียว)

ก่อนใช้งานต้องทำ Homography calibration เพื่อแปลง pixel → machine coordinate (mm)

แก้ค่าใน `crack_to_gcode_v2.py`:

```python
# พิกัดจุดอ้างอิง 4 มุม กระเบื้อง (mm จากพิกัดเครื่อง)
REAL_PTS = np.array([
    [70.80, 178.81],   # มุม TL
    [ 68.58,  92.27],  # มุม BL
    [157.70, 177.39],  # มุม TR
    [156.23,  91.50],  # มุม BR
], dtype=np.float32)

# พิกัด pixel ของจุดอ้างอิง 4 มุม ในภาพจากกล้อง
PIXEL_PTS_MANUAL = [[440, 243], [434, 479], [676, 246], [672, 481]]
```

ผลลัพธ์ Homography matrix จะถูกบันทึกใน `calibration.json`

---

### ขั้นตอนที่ 2 — ถ่ายรูปกระเบื้อง

```bash
python capture_tile.py
```

เครื่องจะวิ่งไปตำแหน่ง Y=200 mm แล้วเปิดหน้าต่าง preview กล้อง

| ปุ่ม | การทำงาน |
|-----|---------|
| SPACE | ถ่ายรูปและบันทึก (ทับไฟล์เดิม) |
| ESC | ออกจากโปรแกรม |

รูปจะถูกบันทึกที่ `Data/Data_no_point/tile.jpg`

**Options:**

```bash
python capture_tile.py --no-move        # ข้ามการเลื่อนเครื่อง (ทดสอบกล้องอย่างเดียว)
python capture_tile.py --camera 1       # เปลี่ยน index กล้อง
python capture_tile.py --name crack_01  # กำหนดชื่อไฟล์
```

---

### ขั้นตอนที่ 3 — รัน Pipeline เต็ม

```bash
python run_pipeline.py
```

ระบบจะ:
1. รัน crack detection → สร้าง G-code ใน `Output/`
2. แสดงรายการไฟล์ G-code ที่สร้างได้
3. ถามยืนยันก่อนส่งเข้าเครื่อง (`[y/n]`)
4. ส่ง G-code → เครื่องวิ่งและจ่ายกาวตามแนวรอยแตก

**Options:**

```bash
python run_pipeline.py --no-send   # รัน crack detection เท่านั้น ไม่ส่งเครื่อง
```

---

### รัน Crack Detection เพียงอย่างเดียว

```bash
python crack_to_gcode_v2.py
```

ผลลัพธ์:
- `Output/tile.txt` — G-code file
- `Output/tile_debug/` — ภาพ debug (crop, mask, skeleton, overlay)

---

### ทดสอบระบบกาว

```bash
python test_glue.py
```

กด Enter ทีละขั้นตอน: ไปตำแหน่งกลาง → เปิดกาว → ปิดกาว → กลับบ้าน

---

## โครงสร้างโปรแกรม

```
crack_to_gcode_v2.py     # Computer vision pipeline: ตรวจ crack → G-code
capture_tile.py          # ถ่ายรูปกระเบื้อง + เลื่อนเครื่อง
run_pipeline.py          # รัน pipeline ทั้งหมดต่อกัน
dual_controller.py       # Serial communication: Marlin + Custom firmware
test_glue.py             # ทดสอบระบบกาวทีละขั้น
sync.txt                 # Cross-controller sync barrier (M114 + flush)
calibration.json         # Homography matrix H (pixel → mm)
Data/Data_no_point/      # Input: รูปกระเบื้อง
Output/                  # Output: G-code files + debug images
```

---

## หลักการทำงาน (Technical Overview)

### 1. Crack Detection Pipeline

```
ภาพ RGB
  → Grayscale + Gaussian blur
  → Adaptive threshold → binary mask
  → Morphological cleaning (close + open)
  → Crop ด้วย TILE_MARGIN_PX (ตัดขอบกระเบื้องทิ้ง)
  → Skeletonization (ลดเป็นเส้น 1 pixel)
  → Connected components → เลือก crack ที่ใหญ่ที่สุด
  → เรียงลำดับจุดตาม skeleton path
  → Homography transform: pixel → mm
  → สร้าง G-code
```

### 2. Coordinate Mapping

กล้องติดตั้งตั้งฉากกับเครื่อง แกนภาพสัมพันธ์กับแกนเครื่องดังนี้:

| แกนภาพ | แกนเครื่อง |
|--------|----------|
| แนวตั้ง (py) | แกน X |
| แนวนอน (px) | แกน Y |

Homography matrix H แปลง `[px, py]` → `[X_mm, Y_mm]` ในพิกัดเครื่อง

### 3. Dual Controller Routing

G-code แต่ละบรรทัดถูก route อัตโนมัติ:

| คำสั่ง | ไปที่ |
|-------|------|
| G0, G1, G28, M≤1000 | Marlin (การเคลื่อนที่) |
| M6000–M6003 | Custom firmware (กาว) |
| `run sync.txt` | Sync barrier (รอ Marlin หยุดก่อน) |

### 4. G-code Structure ที่สร้าง

```gcode
G28                    ; Home
run sync.txt           ; Sync
M6001 P100             ; เปิด heater
G4 P20000              ; รอ warmup 20 วิ
G0 X.. Y..             ; ไปจุดเริ่ม crack
G0 Z8                  ; ลด Z
run sync.txt
M6003                  ; เปิด solenoid (กาวออก)
G4 P1000               ; Prime
G1 X.. Y.. F200        ; Ramp-up ช้า (5 จุดแรก)
G1 X.. Y.. F500        ; ความเร็วปกติ
...
run sync.txt
M6002                  ; ปิด solenoid (~3mm ก่อนปลาย)
G4 P800                ; รอ pressure ลด
G1 X.. Y..             ; Wipe ไปปลาย crack
G0 Z15                 ; ยก Z
run sync.txt
M6000                  ; ปิด heater
G28                    ; Home
```

### 5. Glue Quality Parameters

| Parameter | ค่า | ความหมาย |
|-----------|-----|---------|
| `HEATER_WARMUP_MS` | 20000 | รอ heater อุ่น (ms) |
| `GLUE_PRIME_MS` | 1000 | รอกาวไหลก่อนเดิน (ms) |
| `FEED_DISPENSE_START` | 200 | ความเร็วช่วง ramp-up (mm/min) |
| `DISPENSE_RAMP_PTS` | 5 | จำนวนจุด ramp-up |
| `FEED_DISPENSE` | 500 | ความเร็วปกติ (mm/min) |
| `GLUE_CUTOFF_MM` | 3.0 | ปิดกาวก่อนปลาย (mm) |
| `GLUE_SETTLE_MS` | 800 | รอ pressure ลดหลังปิด (ms) |
| `Z_DISPENSE` | 8.0 | ความสูงจ่ายกาว (mm) |
| `Z_TRAVEL` | 15.0 | ความสูง travel (mm) |

---

## Custom Firmware M-codes

| คำสั่ง | ความหมาย |
|-------|---------|
| `M6001 P<power>` | เปิด heater (P = กำลัง 0–100%) |
| `M6000` | ปิด heater |
| `M6003` | เปิด solenoid (กาวออก) |
| `M6002` | ปิด solenoid (กาวหยุด) |

---

## ไฟล์ Documentation

| ไฟล์ | เนื้อหา |
|-----|--------|
| `DOC_capture_tile.md` | อธิบาย capture_tile.py ทุก block |
| `DOC_run_pipeline.md` | อธิบาย run_pipeline.py ทุก block |
| `PRESENTATION_SCRIPT.md` | Script สำหรับ present ให้อาจารย์ |
| `MANUAL.md` | คู่มือการใช้งาน |
