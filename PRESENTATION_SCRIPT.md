# สคริปต์นำเสนอ — ระบบ Hot Glue Automation for Tile Crack Repair

---

## 0. บทนำ (Opening)

> "โปรเจกต์นี้คือระบบซ่อมรอยร้าวบนกระเบื้องแบบอัตโนมัติ
> โดยใช้กล้องถ่ายรูปกระเบื้อง ประมวลผลด้วย Computer Vision หา crack
> แล้วสั่งให้เครื่อง CNC ฉีดกาวร้อนตามแนวรอยร้าวนั้นโดยอัตโนมัติ
> โดยที่คนแทบไม่ต้องทำอะไรเลยหลังจากวางกระเบื้องลงไป"

---

## 1. ปัญหาและแรงจูงใจ

**ปัญหา:**
- กระเบื้องเซรามิกที่มีรอยร้าว ถ้าปล่อยทิ้งไว้จะลุกลามและแตกหักได้
- การซ่อมด้วยมือต้องอาศัยช่างที่มีทักษะ ใช้เวลานาน และได้ผลลัพธ์ที่ไม่สม่ำเสมอ

**เป้าหมาย:**
- สร้างระบบที่ตรวจจับรอยร้าวได้เองและฉีดกาวได้แม่นยำโดยไม่ต้องพึ่งคน
- ลด human error และเพิ่ม throughput ในกระบวนการซ่อม

---

## 2. ภาพรวมระบบ (System Architecture)

```
┌──────────────┐     ┌──────────────────┐     ┌────────────────────┐
│   กล้อง USB  │────▶│  Computer Vision  │────▶│  G-code Generator  │
│  (1280×720)  │     │  crack detection  │     │  crack_to_gcode    │
└──────────────┘     └──────────────────┘     └────────────────────┘
                                                         │
                              ┌──────────────────────────┘
                              ▼
                    ┌──────────────────┐
                    │  dual_controller  │
                    │  (2 COM ports)    │
                    └────────┬─────────┘
                             │
               ┌─────────────┴─────────────┐
               ▼                           ▼
    ┌──────────────────┐       ┌──────────────────────┐
    │  Marlin Firmware  │       │  Custom Firmware      │
    │  (CNC Movement)   │       │  (Glue Dispenser)     │
    │  G0, G1, G28     │       │  M6001/M6002/M6003    │
    └──────────────────┘       └──────────────────────┘
```

**องค์ประกอบหลัก 3 ส่วน:**
1. **Vision** — กล้อง + OpenCV ตรวจจับ crack
2. **Planning** — แปลง crack เป็น G-code path
3. **Execution** — ส่ง G-code เข้าเครื่องผ่าน Serial

---

## 3. Hardware Setup

### เครื่องจักร
- **CNC 3-axis** ควบคุมด้วย Marlin firmware (เหมือน 3D printer)
  - X: 0–260 mm, Y: 0–260 mm, Z: 0–260 mm
  - Home position: X=260, Y=260, Z=260
- **หัวฉีดกาวร้อน** ติดตั้งบน Z-axis ควบคุมด้วย Custom firmware
  - Heater relay: M6001 (ON) / M6000 (OFF)
  - Solenoid valve: M6003 (เปิด) / M6002 (ปิด)

### การสื่อสาร
- **COM port 2 เส้น** เชื่อมต่อ PC กับทั้ง 2 controller พร้อมกัน (baudrate 115200)
- **กล้อง USB** ติดตั้งกลับหัว (ดังนั้นรูปต้อง rotate 180° ก่อนประมวลผล)

### Coordinate System
```
กล้องมองเห็น (image)          เครื่อง (machine)
─────────────────────          ─────────────────────
pixel (px, py)          ──▶    mm (X_mm, Y_mm)
ซ้าย-ขวา = px           ──▶    Y axis ของเครื่อง
บน-ล่าง  = py           ──▶    X axis ของเครื่อง
(กล้องหมุน 90° จากเครื่อง)
```

---

## 4. Workflow ทั้งระบบ

### ขั้นตอนที่ 1 — เตรียมกระเบื้อง (`capture_tile.py`)

```
วางกระเบื้อง → รัน capture_tile.py
→ เครื่อง home (G28) แล้ววิ่งไป Y200 (ตำแหน่งถ่ายรูป)
→ เปิด camera preview
→ กด SPACE ถ่ายรูป (หมุน 180°)
→ บันทึก Data/Data_no_point/tile.jpg
```

**เหตุผลที่ต้องเคลื่อนเครื่องก่อน:**
กล้องติดอยู่กับตัวเครื่อง ถ้าหัวฉีดอยู่ผิดตำแหน่งจะบัง field of view

---

### ขั้นตอนที่ 2 — ตรวจจับ Crack (`crack_to_gcode_v2.py`)

นี่คือ core ของระบบ ทำงาน 6 ขั้น:

#### 2.1 Calibration — แปลง Pixel → mm

```python
H, _ = cv2.findHomography(pixel_pts, real_pts)
```

- วัด 4 มุมของกระเบื้องในภาพ (pixel) และในเครื่องจริง (mm)
- คำนวณ **Homography matrix H** — matrix 3×3 ที่แปลงพิกัดระหว่าง 2 ระนาบ
- บันทึกเป็น `calibration.json` ทำครั้งเดียวใช้ได้ตลอด

**ทำไมต้อง Homography ไม่ใช่ simple scale:**
- กล้องไม่ได้ตั้งฉากสมบูรณ์ มี perspective distortion
- Homography แก้ distortion ได้แม้กล้องเอียง

#### 2.2 Tile Detection — หากระเบื้องในรูป

```python
gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
_, thresh = cv2.threshold(gray, 200, 255, cv2.THRESH_BINARY)
contours, _ = cv2.findContours(thresh, ...)
```

- แปลงรูปเป็น grayscale
- Threshold > 200: ขอบขาวของกระเบื้องจะกลายเป็นขาว พื้นหลังดำ
- หา contour ที่ใหญ่ที่สุดและใกล้เคียงสี่เหลี่ยม → นั่นคือกระเบื้อง
- Crop ออกมา + ตัดขอบ 12px ทิ้ง

#### 2.3 Crack Detection — หา crack ในกระเบื้อง

```python
_, crack_mask = cv2.threshold(gray, 80, 255, cv2.THRESH_BINARY_INV)
kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (3, 3))
crack_mask = cv2.morphologyEx(crack_mask, cv2.MORPH_CLOSE, kernel)
```

- Threshold < 80: pixel มืดคือ crack (crack มีสีเข้มกว่าพื้นกระเบื้อง)
- Morphological Close: ปิด gap เล็กๆ ใน crack ที่ขาดหาย
- ลบ blob เล็กกว่า 200 px ทิ้ง (noise)

#### 2.4 Skeletonization — ลดเป็นเส้นกลาง 1 pixel

```python
from skimage.morphology import skeletonize
skeleton = skeletonize(crack_mask > 0)
```

- crack mask มีความกว้างหลาย pixel
- Skeletonization ลดให้เหลือ 1-pixel centerline
- เหตุผล: หัวฉีดกาวควรวิ่งตามแกนกลาง crack ไม่ใช่ขอบ

#### 2.5 Path Ordering — เรียงจุดเป็นเส้นทาง

```python
# DFS จาก endpoint ของ skeleton graph
path = extract_ordered_path(skeleton)
```

- Skeleton คือ graph ที่ node = pixel, edge = adjacency 8 ทิศทาง
- หา endpoint (pixel ที่มีเพื่อนบ้านแค่ 1 ตัว)
- DFS จาก endpoint → ได้ path ที่เรียงต่อเนื่อง
- เหตุผล: ถ้าไม่เรียง หัวฉีดจะกระโดดไปมาระหว่างจุดสุ่ม

#### 2.6 Pixel → mm + G-code

```python
mm_path = cv2.perspectiveTransform(pixel_path, H)
```

- ใช้ Homography matrix H แปลงทุก pixel ใน path → mm พิกัดเครื่อง
- สร้าง G-code file พร้อม glue control commands

---

### ขั้นตอนที่ 3 — G-code Structure

G-code ที่สร้างมี logic การฉีดกาวที่ออกแบบมาแก้ปัญหาจริงจากการทดสอบ:

```gcode
G28                  ; home ก่อนเสมอ
run sync.txt         ; sync (รอ Marlin หยุด)
M6001 P100           ; เปิด heater (Custom firmware)
G4 P20000            ; รอ 20 วิ ให้กาวอุ่น

G0 X.. Y..           ; ไปจุดเริ่ม crack
G0 Z8                ; ลด nozzle

run sync.txt
M6003                ; เปิด solenoid (เริ่มไหล)
G4 P1000             ; รอ 1 วิ ให้กาวไหลถึงหัว [แก้ปัญหา delay]

G1 X.. Y.. F200      ; 5 จุดแรก ช้า [แก้ปัญหา pressure unstable]
G1 X.. Y.. F500      ; ความเร็วปกติ
...
G1 X.. Y.. F500      ; หยุดก่อนปลาย 3mm

run sync.txt
M6002                ; ปิด solenoid [แก้ปัญหา glue stringing]
G4 P800              ; รอ pressure ลด

G1 X.. Y.. F500      ; wipe ไปปลาย crack (ดึงสาย)
G0 Z15               ; ยก nozzle
run sync.txt
M6000                ; ปิด heater
G28
```

---

### ขั้นตอนที่ 4 — ส่ง G-code (`run_pipeline.py`)

```python
manager = DualControllerManager()
manager.connect()      # auto-detect 2 COM ports
manager.run_file(gcode_path)  # routing อัตโนมัติ
manager.flush_all()    # รอเครื่องทำเสร็จ
```

**Cross-controller Synchronization:**

ปัญหา: Marlin และ Custom firmware ทำงานอิสระจากกัน
- ถ้าส่ง `M6003` ไป Custom ขณะ Marlin ยังเดินอยู่ → กาวออกผิดตำแหน่ง

วิธีแก้: `run sync.txt` = ส่ง `M114` ไป Marlin แล้วรอ buffer ว่าง
- Marlin ตอบ `ok` ของ M114 ก็ต่อเมื่อ moves ทั้งหมดเสร็จ
- ดังนั้น `run sync.txt` = barrier ที่รับประกันว่า Marlin หยุดก่อน Custom command

---

## 5. ปัญหาที่พบและวิธีแก้ (Technical Challenges)

| ปัญหา | สาเหตุ | วิธีแก้ |
|-------|--------|--------|
| G-code พิกัดผิด 90° | camera หมุน 90° จากแกนเครื่อง | PIXEL_PTS_MANUAL วัดจากภาพจริง, REAL_PTS วัดจากเครื่องจริง |
| X-axis กลับด้าน | ลำดับ TL/BL/TR/BR ใน PIXEL_PTS_MANUAL สลับ | วัด 4 มุมใหม่ตามลำดับที่ถูกต้อง |
| Custom firmware detect ไม่ได้ | Custom ไม่ตอบ M115 | แก้ auto_detect: ถ้าหา Marlin เจอแล้ว port ที่เหลือ = Custom |
| กาวออก delay ~1 วิ | pressure ยังไม่ build up | G4 P1000 หลัง M6003 รอก่อนเดิน |
| กาวเล็กลงเรื่อยๆ | เดินเร็วกว่าอัตราไหลกาว | ลด FEED_DISPENSE จาก 1000 → 500 mm/min |
| กาวยืดตอนยก nozzle | pressure คงค้างในหัว | ปิด solenoid ก่อนปลาย 3mm + G4 P800 + wipe |
| กาวสะดุด ~1 วิหลังเริ่ม | ฟองอากาศในระบบ | ramp-up speed: 5 จุดแรกใช้ 200 mm/min |

---

## 6. ผลลัพธ์

**Pipeline สำเร็จ 100%:** รูปทุกรูปที่ทดสอบผ่านการ detect crack และสร้าง G-code ได้

**ตัวอย่าง output จาก 1 tile:**
- Crack pixels: ~1,400 px
- Skeleton: ~265 px (1-pixel centerline)
- G-code points: ~220 จุด
- X range: 70–157 mm, Y range: 92–178 mm (อยู่ในขอบเขตเครื่อง)

**Debug output:**
- `_1_tile.png` — crop ของกระเบื้อง
- `_2_mask.png` — binary crack mask
- `_3_overlay.png` — skeleton (เขียว) ทับบนรูปต้นฉบับ

---

## 7. Demo Flow (สำหรับ present สด)

```
1. รัน:  python capture_tile.py
         → เครื่องวิ่งไป Y200
         → กด SPACE ถ่ายรูป

2. รัน:  python run_pipeline.py --no-send
         → ดู Output/tile_debug/_3_overlay.png ยืนยัน skeleton ถูก

3. รัน:  python run_pipeline.py
         → ยืนยัน [y]
         → เครื่องเริ่มทำงาน: home → warm up → ฉีดกาวตาม crack

4. ดูผลลัพธ์: กาวตรงตาม crack บนกระเบื้อง
```

---

## 8. สรุปและ Future Work

**สิ่งที่ทำสำเร็จ:**
- ระบบ end-to-end ตั้งแต่ถ่ายรูปจนกาวออก ทำงานอัตโนมัติ
- Calibration แม่นยำด้วย Homography
- Cross-controller sync ที่เชื่อถือได้
- แก้ปัญหา glue quality จากการทดสอบจริง (delay, stringing, uneven flow)

**งานที่ยังทำได้อีก:**
- เพิ่ม camera feedback หลังฉีดกาวเพื่อ verify coverage
- ปรับ FEED_DISPENSE แบบ adaptive ตามความกว้าง crack
- รองรับหลาย tile ต่อเนื่องอัตโนมัติ (batch mode)

---

## 9. โครงสร้างไฟล์

```
Mechatronics_VS/
├── capture_tile.py          ← ถ่ายรูปกระเบื้อง + เคลื่อนเครื่อง
├── crack_to_gcode_v2.py     ← Computer Vision + G-code generator
├── run_pipeline.py          ← เชื่อม detection กับเครื่องจักร
├── dual_controller.py       ← Serial communication (Marlin + Custom)
├── test_glue.py             ← ทดสอบระบบกาวทีละขั้นตอน
├── calibration.json         ← Homography matrix H
├── sync.txt                 ← M114 + flush (cross-controller sync)
├── Data/Data_no_point/      ← รูปกระเบื้อง input
└── Output/                  ← G-code + debug images output
```
