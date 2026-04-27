# อธิบายการทำงาน: capture_tile.py

## ภาพรวม

สคริปต์นี้ทำหน้าที่ **เตรียมเครื่องและถ่ายรูปกระเบื้อง** ก่อนส่งรูปเข้า pipeline ตรวจจับ crack
ลำดับการทำงานหลักคือ: **เลื่อนเครื่องไปตำแหน่งถ่ายรูป → เปิดกล้อง → ถ่ายรูป → บันทึกไฟล์**

---

## ลำดับการทำงาน

```
รัน capture_tile.py
       │
       ▼
[Block 1] เชื่อมต่อเครื่อง (DualControllerManager)
       │
       ▼
[Block 2] ส่ง G28 → G90 → G1 Y200 → M400 ไปที่ Marlin
       │   รอจนเครื่องถึงตำแหน่งจริง (pending buffer ว่าง)
       ▼
[Block 3] disconnect Marlin
       │
       ▼
[Block 4] เปิดกล้อง (OpenCV VideoCapture)
       │
       ▼
[Block 5] loop แสดง preview
       │
       ├── กด SPACE → rotate 180° → บันทึก tile.jpg (ทับไฟล์เดิม)
       │
       └── กด ESC → ออกจากโปรแกรม
```

---

## อธิบายแต่ละ Block

---

### Block 1 — Constants และ Imports

```python
OUTPUT_DIR = Path("Data/Data_no_point")
MOVE_Y     = 200      # mm
MOVE_FEED  = 3000     # mm/min
```

**หน้าที่:** กำหนดค่าคงที่ที่ใช้ทั้งโปรแกรม

- `OUTPUT_DIR` — โฟลเดอร์ที่บันทึกรูปถ่าย ซึ่งเป็น input ของ crack detection pipeline
- `MOVE_Y = 200` — ตำแหน่ง Y ที่เครื่องจะวิ่งไปก่อนถ่ายรูป (ตำแหน่งที่กล้องมองเห็นกระเบื้องชัด)
- `MOVE_FEED = 3000` — ความเร็วในการเคลื่อนที่ไปตำแหน่ง (mm/min)

**เหตุผล:** แยก config ออกมาด้านบนเพื่อให้ปรับค่าได้ง่ายโดยไม่ต้องแก้ในเนื้อโค้ด

---

### Block 2 — ฟังก์ชัน `marlin_move_y()`

```python
def marlin_move_y(y_mm, feed):
    manager = DualControllerManager()   # สร้าง manager
    manager.connect()                   # auto-detect COM port แล้วเปิด serial
    # เริ่ม read thread
    # ส่งคำสั่ง: G28 → G90 → G1 Y200 → M400
    # รอ pending buffer ว่าง
    manager.disconnect()
```

**หน้าที่:** สั่งให้เครื่องวิ่งไปตำแหน่ง Y200 แล้วรอจนถึงจริงๆ ก่อนถ่ายรูป

**หลักการทำงานภายใน:**

1. **`DualControllerManager()`** — สร้าง manager ที่รู้จัก 2 controller: Marlin (การเคลื่อนที่) และ Custom firmware (กาว)

2. **`connect()`** — scan COM ports ทั้งหมด ส่ง M115 ไปแต่ละ port เพื่อระบุว่าอันไหนคือ Marlin จากนั้นเปิด serial connection

3. **Read Thread** — เปิด thread แยกไว้คอยอ่าน response จาก Marlin ตลอดเวลา เมื่อได้รับ `ok` จะ pop คำสั่งออกจาก pending buffer
   - เหตุผลที่ใช้ thread แยก: serial อ่านแบบ blocking ถ้าทำใน main thread จะหยุดส่งคำสั่งใหม่ไม่ได้

4. **ลำดับคำสั่ง G-code ที่ส่ง:**
   - `G28` — Home เครื่อง (ให้รู้ตำแหน่งเริ่มต้นก่อนเสมอ)
   - `G90` — เปลี่ยนเป็น absolute positioning mode (พิกัดคือตำแหน่งจริง ไม่ใช่ relative)
   - `G1 Y200 F3000` — เคลื่อนไป Y=200 mm ด้วยความเร็ว 3000 mm/min
   - `M400` — Marlin จะตอบ `ok` ก็ต่อเมื่อ moves ทั้งหมดเสร็จสิ้นแล้ว (synchronization)

5. **รอ pending buffer ว่าง** — loop รอจน `marlin_pending` เป็น empty ซึ่งหมายถึง M400 ได้รับ `ok` แล้ว = เครื่องหยุดนิ่งจริงๆ ที่ Y200
   - เหตุผล: ถ้าเปิดกล้องก่อนเครื่องถึงที่ รูปจะเบลอจากการสั่น

6. **`disconnect()`** — ปิด serial เพื่อให้ port ว่างก่อนขั้นตอนถัดไป (run_pipeline.py จะต้องเปิดใหม่)

**Error handling:** ถ้า Custom firmware ไม่ได้ต่ออยู่ จะ catch exception แล้วใช้ Marlin อย่างเดียวต่อไป (ไม่ crash)

---

### Block 3 — `main()` ส่วนรับ argument

```python
parser.add_argument("--camera",  default=0)
parser.add_argument("--no-move", action="store_true")
parser.add_argument("--name",    default=None)
```

**หน้าที่:** รับ option จาก command line

| Option | ความหมาย |
|--------|---------|
| `--camera 1` | เปลี่ยน index กล้อง (ถ้ามีหลายกล้อง) |
| `--no-move` | ข้ามการเคลื่อนที่ เหมาะสำหรับทดสอบกล้องโดยไม่ต้องต่อเครื่อง |
| `--name crack_01` | กำหนดชื่อไฟล์ที่บันทึก (default: `tile.jpg`) |

---

### Block 4 — เปิดกล้อง

```python
cap = cv2.VideoCapture(args.camera, cv2.CAP_DSHOW)
cap.set(cv2.CAP_PROP_FRAME_WIDTH,  1280)
cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 720)
```

**หน้าที่:** เปิด camera device และตั้งค่า resolution

- `CAP_DSHOW` — ใช้ DirectShow backend บน Windows (เสถียรกว่า default)
- ตั้ง resolution 1280×720 เพื่อให้ตรงกับที่ calibration ทำไว้ (homography matrix H คำนวณจากรูปขนาดนี้)

**เหตุผลที่ต้อง match resolution:** ถ้าถ่ายรูปด้วย resolution ต่างจากตอน calibrate พิกัด pixel จะผิด → G-code พิกัดผิด

---

### Block 5 — Preview Loop

```python
while True:
    ret, frame = cap.read()      # อ่าน frame จากกล้อง
    cv2.imshow("Camera Preview", preview)
    key = cv2.waitKey(1) & 0xFF

    if key == 27:   # ESC
        break
    elif key == 32: # SPACE
        rotated = cv2.rotate(frame, cv2.ROTATE_180)
        cv2.imwrite(out_path, rotated)
```

**หน้าที่:** แสดง live preview และรอผู้ใช้กดถ่ายรูป

**หลักการ:**
- `cap.read()` — อ่าน 1 frame ต่อ loop iteration (~30 fps)
- `cv2.waitKey(1)` — รอ 1ms แล้วเช็ค keyboard (จำเป็นสำหรับให้ OpenCV update หน้าต่าง)

**เมื่อกด SPACE:**
1. `cv2.ROTATE_180` — หมุนรูป 180° เพราะกล้องติดตั้งกลับหัว (ทำให้ภาพตรงกับทิศทางเครื่อง)
2. บันทึกเป็น `tile.jpg` — **ทับไฟล์เดิมทุกครั้ง** (design choice: มีรูปเดียวเสมอ ไม่สะสม)
3. แสดง flash สีแดง 400ms เพื่อยืนยันว่าบันทึกแล้ว

---

## Flow รวม (ทำไมถึงต้องทำตามลำดับนี้)

```
G28 → G1 Y200 → รอหยุด → disconnect → เปิดกล้อง → ถ่าย
```

1. **G28 ก่อน G1** — ถ้าไม่ home Marlin จะไม่รู้ตำแหน่งปัจจุบัน อาจเคลื่อนที่ผิดพลาด
2. **รอหยุดก่อนเปิดกล้อง** — เครื่องสั่นขณะเคลื่อนที่ รูปเบลอ
3. **disconnect ก่อน run_pipeline** — COM port เปิดได้แค่ process เดียว ถ้าไม่ปิดจะ conflict

---

## ไฟล์ Output

| ไฟล์ | คำอธิบาย |
|------|---------|
| `Data/Data_no_point/tile.jpg` | รูปกระเบื้องที่ถ่าย หมุน 180° แล้ว ใช้เป็น input ของ run_pipeline.py |
