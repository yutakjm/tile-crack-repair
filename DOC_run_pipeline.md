# อธิบายการทำงาน: run_pipeline.py

## ภาพรวม

สคริปต์นี้คือ **ตัวกลางที่เชื่อม crack detection เข้ากับเครื่องจักร**
รับรูปที่ถ่ายไว้ → วิเคราะห์ crack → สร้าง G-code → ถามผู้ใช้ → ส่งเข้าเครื่อง

---

## ลำดับการทำงาน

```
รัน run_pipeline.py
       │
       ▼
[Block 1] รัน crack_to_gcode_v2.py ในฐานะ subprocess
       │   (ตรวจจับ crack → สร้าง G-code ไฟล์ใน Output/)
       ▼
[Block 2] หา .txt ไฟล์ใน Output/ แล้วแสดงรายการ
       │
       ▼
[Block 3] ถามผู้ใช้: จะส่ง G-code เข้าเครื่องเลยไหม? [y/n]
       │
       ├── n → จบโปรแกรม
       │
       └── y ▼
[Block 4] เชื่อมต่อเครื่อง (DualControllerManager)
       │   เริ่ม read threads ทั้ง Marlin และ Custom firmware
       ▼
[Block 5] manager.run_file() ส่ง G-code ทีละบรรทัด
       │   (routing อัตโนมัติ: G-code→Marlin, M6xxx→Custom)
       ▼
[Block 6] flush_all() รอให้ทุก command เสร็จสิ้น
       │
       ▼
[Block 7] disconnect
```

---

## อธิบายแต่ละ Block

---

### Block 1 — `run_crack_detection()`

```python
result = subprocess.run(
    [sys.executable, "crack_to_gcode_v2.py"],
    cwd=Path(__file__).parent,
)
```

**หน้าที่:** รัน crack detection pipeline แยกเป็น subprocess

**หลักการ:**
- ใช้ `subprocess.run()` แทนการ import โดยตรง เพราะ `crack_to_gcode_v2.py` มี `sys.exit()` และ argument parsing เป็นของตัวเอง — ถ้า import ตรงอาจ conflict กับ argument ของ `run_pipeline.py`
- `sys.executable` — ใช้ Python interpreter ตัวเดียวกับที่กำลังรัน (อยู่ใน `.venv` เดียวกัน)
- `cwd=Path(__file__).parent` — รันใน directory ของโปรเจกต์เสมอ ไม่ว่าจะเรียกจากไหน

**เหตุผลที่ต้องรัน crack_to_gcode_v2.py ก่อน:**
crack_to_gcode_v2.py ทำ 3 สิ่ง: โหลดรูป → ตรวจจับ crack → สร้างไฟล์ G-code
run_pipeline.py ไม่ได้ทำ computer vision เอง แค่เรียกใช้ผลลัพธ์

---

### Block 2 — หา G-code ไฟล์

```python
gcode_files = sorted(OUTPUT_DIR.glob("*.txt"))
```

**หน้าที่:** scan โฟลเดอร์ `Output/` หาไฟล์ `.txt` ที่เพิ่งสร้าง

- `glob("*.txt")` — หาทุกไฟล์ที่ลงท้าย `.txt` ใน Output/
- `sorted()` — เรียงตามชื่อไฟล์ให้ผู้ใช้เลือกได้ง่าย
- ถ้าไม่มีไฟล์เลย → แสดง error และออก (ไม่มีอะไรจะส่ง)

**ทำไมไม่รู้ชื่อไฟล์ล่วงหน้า:** ชื่อไฟล์ G-code มาจากชื่อรูปต้นฉบับ (เช่น `tile.txt` จาก `tile.jpg`) ซึ่ง run_pipeline ไม่รู้ล่วงหน้า จึง scan หาแทน

---

### Block 3 — ถามผู้ใช้

```python
ans = input(f"Run G-code '{target.name}' now? [y/n]: ")
```

**หน้าที่:** หยุดรอการยืนยันก่อนส่งคำสั่งเข้าเครื่องจริง

**เหตุผลที่ต้องมี confirmation:**
- การส่ง G-code เข้าเครื่องเป็นการ irreversible ในทันที (เครื่องเริ่มเคลื่อนที่ทันที)
- ผู้ใช้ควรมีโอกาสตรวจ debug image (`Output/*_debug/`) ก่อนเพื่อยืนยันว่า crack detection ถูกต้อง
- ถ้ามีหลายไฟล์ (หลายกระเบื้อง) ผู้ใช้สามารถเลือกส่งทีละไฟล์ได้

---

### Block 4 — `send_gcode()` ส่วน connect

```python
manager = DualControllerManager()
manager.connect()

for ctrl in [Controller.MARLIN, Controller.CUSTOM]:
    t = threading.Thread(target=manager.read_from_controller, ...)
    t.start()
```

**หน้าที่:** เชื่อมต่อทั้ง 2 controller และเริ่ม read threads

**หลักการ 2 Controller:**

| Controller | COM Port | หน้าที่ |
|-----------|---------|--------|
| Marlin | auto-detect (ตอบ M115) | ควบคุมการเคลื่อนที่ X/Y/Z |
| Custom firmware | port ที่เหลือ | ควบคุมกาว (M6001/M6002/M6003/M6000) |

**ทำไมต้องมี read thread แยกสำหรับแต่ละ controller:**
- แต่ละ serial port อ่านแบบ blocking — ถ้าทำใน main thread จะหยุดส่งคำสั่งใหม่
- read thread คอย loop รับ response และเมื่อเห็น `ok` จะ pop คำสั่งออกจาก pending buffer
- pending buffer ใช้ track ว่า controller ยังมี backlog งานอีกไหม

**Error handling:** ถ้า Custom firmware detect ไม่ได้ → ใช้ port ที่เหลือแทน (แก้ใน `auto_detect_ports`) ไม่ crash

---

### Block 5 — `manager.run_file()`

```python
manager.run_file(str(gcode_path))
```

**หน้าที่:** อ่าน G-code ไฟล์ทีละบรรทัดและส่งไปยัง controller ที่ถูกต้อง

**Routing Logic ภายใน `dual_controller.py`:**

```
G-code ทุกบรรทัด
       │
       ├── บรรทัดว่าง / comment (;) → ข้าม
       │
       ├── "run sync.txt" → เปิดไฟล์ sync.txt แล้วรัน:
       │        M114  → ส่งไป Marlin (รอ position report = รู้ว่า Marlin หยุดแล้ว)
       │        flush → รอ pending buffer ทั้งสองว่าง
       │
       ├── M > 1000 (M6000/M6001/M6002/M6003) → Custom firmware
       │
       └── G-code / M ≤ 1000 → Marlin
```

**ทำไม `run sync.txt` ถึงสำคัญ:**
- Marlin และ Custom firmware ทำงานบน 2 serial port แยกกัน ไม่รู้จักกัน
- ถ้าส่ง `G1 X100` ไป Marlin แล้วส่ง `M6003` ไป Custom ทันที Custom อาจเปิดกาวก่อนที่หัวจะถึงตำแหน่ง
- `run sync.txt` บังคับรอให้ Marlin หยุดสนิทก่อนทุกครั้งที่จะส่ง M6xxx

**Buffer Depth = 10:**
- `force_send_command()` รอถ้า pending buffer เต็ม (≥ 10 commands)
- ทำให้สามารถส่งล่วงหน้าได้ 10 คำสั่ง เพื่อไม่ให้เครื่องรอ command ระหว่างทาง

---

### Block 6 — `flush_all()`

```python
manager.flush_all()
```

**หน้าที่:** รอจนกระทั่ง pending buffer ของทั้งสอง controller ว่างหมด

**เหตุผล:** `run_file()` ส่ง command เข้า buffer แล้วออกทันที ไม่ได้รอให้เครื่องทำเสร็จ
`flush_all()` จึงจำเป็นเพื่อให้แน่ใจว่าทุก move รัน complete ก่อนที่โปรแกรมจะ disconnect

ถ้าไม่ flush → `disconnect()` ปิด serial port ขณะเครื่องกำลังเคลื่อนที่อยู่

---

### Block 7 — `--no-send` flag

```python
parser.add_argument("--no-send", action="store_true")
```

**หน้าที่:** รัน crack detection และดู G-code โดยไม่ส่งเข้าเครื่อง

**ใช้เมื่อ:**
- ต้องการดู G-code และ debug image ก่อนตัดสินใจ
- เครื่องไม่ได้ต่ออยู่ (test บน PC เท่านั้น)

---

## G-code ที่สร้างและ Routing

G-code ไฟล์ที่ `crack_to_gcode_v2.py` สร้างมีโครงสร้างดังนี้:

```gcode
G28                    → Marlin  (home)
run sync.txt           → sync ก่อน heater
M6001 P100             → Custom  (heater ON)
G4 P20000              → Marlin  (รอ warmup 20 วิ)
G0 X.. Y.. F12000      → Marlin  (ไปจุดเริ่ม crack)
G0 Z8 F12000           → Marlin  (ลด Z)
run sync.txt           → sync ก่อนเปิดกาว
M6003                  → Custom  (เปิด solenoid)
G4 P3000               → Marlin  (prime รอกาวไหล)
G1 X.. Y.. F200        → Marlin  (จุดแรก ช้า ramp-up)
G1 X.. Y.. F500        → Marlin  (ความเร็วปกติ)
... (ทุกจุด crack)
run sync.txt           → sync ก่อนปิดกาว
M6002                  → Custom  (ปิด solenoid ~3mm ก่อนปลาย)
G4 P800                → Marlin  (รอ pressure ลด)
G1 X.. Y.. F500        → Marlin  (wipe ไปปลาย crack)
G0 Z15 F12000          → Marlin  (ยก Z)
run sync.txt           → sync ก่อนปิด heater
M6000                  → Custom  (heater OFF)
G28                    → Marlin  (home)
```

---

## ไฟล์ที่เกี่ยวข้อง

| ไฟล์ | บทบาท |
|------|------|
| `Data/Data_no_point/tile.jpg` | Input รูปกระเบื้องจาก capture_tile.py |
| `crack_to_gcode_v2.py` | ถูกเรียกเป็น subprocess — ทำ crack detection และสร้าง G-code |
| `Output/tile.txt` | G-code ที่สร้างได้ |
| `Output/tile_debug/` | รูป debug (crop, mask, skeleton overlay) |
| `sync.txt` | ไฟล์ helper: M114 + flush สำหรับ cross-controller sync |
| `dual_controller.py` | จัดการ serial communication กับทั้งสอง controller |
| `calibration.json` | Homography matrix H สำหรับแปลง pixel → mm |
