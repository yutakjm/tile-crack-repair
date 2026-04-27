#!/usr/bin/env python3
"""
Tile Crack Detection and G-code Generation Pipeline
====================================================
crack_to_gcode_v2.py

Usage
-----
  # Phase 2 — process all tiles in Data/Data_no_point/
  python crack_to_gcode_v2.py

  # Phase 1 — generate calibration.json from a reference image
  python crack_to_gcode_v2.py --calibrate <image_path>

  # Phase 1 — with manual corner coordinates (edit PIXEL_PTS_MANUAL below)
  python crack_to_gcode_v2.py --calibrate-manual
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

import cv2
import numpy as np
from skimage.morphology import skeletonize

sys.stdout.reconfigure(encoding='utf-8')

# ─── FILE PATHS ───────────────────────────────────────────────────────────────
CALIBRATION_FILE = Path("calibration.json")
DATA_DIR         = Path("Data/Data_no_point")
OUTPUT_DIR       = Path("Output")

# ─── PHASE 1: CALIBRATION DATA ───────────────────────────────────────────────
# Real-world (machine mm) coordinates of the 4 working-area frame corners.
# Order: [top-left, bottom-left, top-right, bottom-right]
REAL_PTS = np.array([
    [65.25, 181.03],   # top-left     (X_mm, Y_mm)  <- X flipped
    [ 66.36, 95.20],   # bottom-left                <- X flipped
    [150.72,  182.90],   # top-right                  <- X flipped
    [ 152.56,  96.26],   # bottom-right               <- X flipped
], dtype=np.float32)

# Optional: hard-code pixel coordinates if auto-detection fails.
# Set to None to use auto-detection from the calibration image.
# Example: PIXEL_PTS_MANUAL = [[631,210],[631,472],[876,210],[876,472]]
PIXEL_PTS_MANUAL = [[425, 237], [428, 471], [657, 231], [662, 468]]

# ─── DETECTION PARAMETERS ─────────────────────────────────────────────────────
CRACK_THRESHOLD  = 80     # grayscale below this → crack (dark on gray tile)
MORPH_CLOSE_K    = 3      # kernel size for morphological gap-filling
MIN_AREA_PX      = 200    # ignore blobs smaller than this (noise removal)
TILE_MARGIN_PX   = 12      # pixels to trim from detected tile edge (white border)
MIN_TILE_AREA    = 10000  # minimum contour area to be considered a tile
MIN_SQUARE_RATIO = 0.7    # w/h ratio threshold for squareness check

# ─── G-CODE PARAMETERS ────────────────────────────────────────────────────────
FEED_DISPENSE  = 500     # mm/min — speed while tracing crack (ช้าลงให้กาวทันไหล)
FEED_TRAVEL    = 12000   # mm/min — speed while repositioning
Z_DISPENSE     = 8.0    # mm — Z height during glue dispensing
Z_TRAVEL       = 15.0    # mm — Z height during travel moves
X_MIN, X_MAX   = 0.0, 260.0
Y_MIN, Y_MAX   = 0.0, 260.0

# ─── GLUE DISPENSER PARAMETERS ────────────────────────────────────────────────
HEATER_WARMUP_MS  = 23000  # ms — dwell หลัง heater ON ก่อนเริ่มเดิน
GLUE_PRIME_MS     = 1000   # ms — dwell หลัง M6003 รอกาวไหลถึงหัว (เพิ่มขึ้นเพื่อไล่ฟอง)
FEED_DISPENSE_START = 200  # mm/min — ความเร็วช้าใน N จุดแรก (ramp-up)
DISPENSE_RAMP_PTS = 5      # จำนวนจุดแรกที่ใช้ความเร็ว FEED_DISPENSE_START
GLUE_CUTOFF_MM    = 3.0    # mm — หยุดกาวก่อนปลาย crack เท่านี้ (ป้องกันยืด)
GLUE_SETTLE_MS    = 800    # ms — dwell หลัง M6002 รอ pressure ลดก่อนยก Z

# ══════════════════════════════════════════════════════════════════════════════
# PHASE 1 — CALIBRATION
# ══════════════════════════════════════════════════════════════════════════════

def detect_frame_corners(image: np.ndarray) -> np.ndarray | None:
    """
    Auto-detect the 4 corners of the white-bordered tile / reference frame.

    Strategy: threshold for bright pixels → find largest near-square contour
    → return its axis-aligned bounding-box corners ordered as
    [top-left, bottom-left, top-right, bottom-right].

    Returns float32 array (4, 2) or None on failure.
    """
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    _, thresh = cv2.threshold(gray, 200, 255, cv2.THRESH_BINARY)
    contours, _ = cv2.findContours(thresh, cv2.RETR_EXTERNAL,
                                   cv2.CHAIN_APPROX_SIMPLE)
    best, best_area = None, 0
    for cnt in contours:
        area = cv2.contourArea(cnt)
        if area < MIN_TILE_AREA:
            continue
        x, y, w, h = cv2.boundingRect(cnt)
        ratio = min(w, h) / max(w, h)
        if ratio >= MIN_SQUARE_RATIO and area > best_area:
            best, best_area = (x, y, w, h), area

    if best is None:
        return None

    x, y, w, h = best
    return np.array([
        [x,     y    ],   # top-left
        [x,     y + h],   # bottom-left
        [x + w, y    ],   # top-right
        [x + w, y + h],   # bottom-right
    ], dtype=np.float32)


def generate_calibration(cal_image_path: Path | None = None) -> np.ndarray:
    """
    Compute homography H from pixel coords → machine mm coords and save
    calibration.json.  Never overwrites an existing calibration.json during
    normal Phase 2 runs — only called explicitly via --calibrate flags.
    """
    if PIXEL_PTS_MANUAL is not None:
        pixel_pts = np.array(PIXEL_PTS_MANUAL, dtype=np.float32)
        print("Using PIXEL_PTS_MANUAL (hard-coded corner coordinates).")
        for name, pt in zip(["top-left", "bottom-left", "top-right", "bottom-right"],
                             pixel_pts):
            print(f"  {name:12s}: pixel ({pt[0]:.0f}, {pt[1]:.0f})")

    elif cal_image_path is not None:
        img = cv2.imread(str(cal_image_path))
        if img is None:
            sys.exit(f"ERROR: cannot read calibration image: {cal_image_path}")
        pixel_pts = detect_frame_corners(img)
        if pixel_pts is None:
            print("ERROR: auto-detection of frame corners failed.")
            print("  → Set PIXEL_PTS_MANUAL in the script with actual corner pixel "
                  "coordinates and rerun with --calibrate-manual.")
            sys.exit(1)
        print(f"Auto-detected corners from '{cal_image_path.name}':")
        for name, pt in zip(["top-left", "bottom-left", "top-right", "bottom-right"],
                             pixel_pts):
            print(f"  {name:12s}: pixel ({pt[0]:.0f}, {pt[1]:.0f})")

    else:
        sys.exit("ERROR: no calibration image and PIXEL_PTS_MANUAL is not set.")

    H, _ = cv2.findHomography(pixel_pts, REAL_PTS)
    if H is None:
        sys.exit("ERROR: findHomography failed — check pixel / real point pairs.")

    cal = {
        "H":         H.tolist(),
        "pixel_pts": pixel_pts.tolist(),
        "real_pts":  REAL_PTS.tolist(),
        "note":      ("pixel_pts are the 4 tile/frame corner pixels in the full "
                      "1280×720 camera image; real_pts are the corresponding "
                      "machine mm coordinates (X_mm, Y_mm).")
    }
    CALIBRATION_FILE.write_text(json.dumps(cal, indent=2))
    print(f"\nCalibration saved -> {CALIBRATION_FILE}")
    return H


def load_calibration() -> np.ndarray:
    """
    Load and return the 3×3 homography matrix from calibration.json.
    Exits with instructions if the file does not exist.
    """
    if not CALIBRATION_FILE.exists():
        print("\n" + "═" * 60)
        print("ERROR: calibration.json not found!")
        print("═" * 60)
        print("\nPhase 1 calibration must be completed before processing tiles.")
        print("\nHow to generate calibration.json")
        print("─" * 38)
        print("Option A — auto-detect from a reference image:")
        print("  1. Place the reference tile (with visible white border) on the bed.")
        print("  2. Capture a camera image (1280×720).")
        print("  3. Run:")
        print("       python crack_to_gcode_v2.py --calibrate <image.jpg>")
        print("\nOption B — manually specify the 4 corner pixels:")
        print("  1. Open a calibration image in any viewer and note the pixel (x,y)")
        print("     of each corner of the projected working-area frame:")
        print("       top-left, bottom-left, top-right, bottom-right")
        print("  2. Edit PIXEL_PTS_MANUAL in this script, e.g.:")
        print("       PIXEL_PTS_MANUAL = [[631,210],[631,472],[876,210],[876,472]]")
        print("  3. Run:")
        print("       python crack_to_gcode_v2.py --calibrate-manual")
        print()
        sys.exit(1)

    cal = json.loads(CALIBRATION_FILE.read_text())
    H   = np.array(cal["H"], dtype=np.float64)
    print(f"Loaded calibration -> {CALIBRATION_FILE}")
    return H


# ══════════════════════════════════════════════════════════════════════════════
# PHASE 2 — TILE DETECTION
# ══════════════════════════════════════════════════════════════════════════════

def detect_tile_roi(image: np.ndarray) -> tuple[int, int, int, int] | None:
    """
    Find the largest near-square white-bordered contour in the image.
    Returns (x, y, w, h) bounding box or None.
    """
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    _, thresh = cv2.threshold(gray, 200, 255, cv2.THRESH_BINARY)
    contours, _ = cv2.findContours(thresh, cv2.RETR_EXTERNAL,
                                   cv2.CHAIN_APPROX_SIMPLE)
    best, best_area = None, 0
    for cnt in contours:
        area = cv2.contourArea(cnt)
        if area < MIN_TILE_AREA:
            continue
        x, y, w, h = cv2.boundingRect(cnt)
        ratio = min(w, h) / max(w, h)
        if ratio >= MIN_SQUARE_RATIO and area > best_area:
            best, best_area = (x, y, w, h), area
    return best


# ══════════════════════════════════════════════════════════════════════════════
# CRACK DETECTION
# ══════════════════════════════════════════════════════════════════════════════

def detect_crack(tile_img: np.ndarray) -> np.ndarray:
    """
    Return a binary crack mask (crack = 255) from a cropped tile image.

    Pipeline:
      1. Grayscale → threshold < CRACK_THRESHOLD → binary (crack = white)
      2. Morphological close (MORPH_CLOSE_K × MORPH_CLOSE_K) → fill gaps
      3. Remove blobs smaller than MIN_AREA_PX → noise removal
    """
    gray = cv2.cvtColor(tile_img, cv2.COLOR_BGR2GRAY)
    _, mask = cv2.threshold(gray, CRACK_THRESHOLD, 255, cv2.THRESH_BINARY_INV)

    kernel = cv2.getStructuringElement(cv2.MORPH_RECT,
                                       (MORPH_CLOSE_K, MORPH_CLOSE_K))
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, kernel)

    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL,
                                   cv2.CHAIN_APPROX_SIMPLE)
    filtered = np.zeros_like(mask)
    for cnt in contours:
        if cv2.contourArea(cnt) >= MIN_AREA_PX:
            cv2.drawContours(filtered, [cnt], -1, 255, cv2.FILLED)

    return filtered


# ══════════════════════════════════════════════════════════════════════════════
# SKELETON PATH EXTRACTION
# ══════════════════════════════════════════════════════════════════════════════

def extract_ordered_path(skeleton: np.ndarray) -> list[tuple[int, int]]:
    """
    Extract an ordered pixel path from a skeleton image using an 8-connected
    graph DFS traversal.

    Steps:
      1. Build adjacency dict from all skeleton pixels (8-connected).
      2. Find degree-1 nodes (endpoints) — start DFS from the first one.
      3. DFS produces an ordered list of (px, py) tuples.
      4. Any disconnected sub-components are appended in order.

    Returns list of (px, py) tuples (tile-local coordinates).
    """
    ys, xs = np.where(skeleton > 0)
    if len(xs) == 0:
        return []

    pixel_set = set(zip(xs.tolist(), ys.tolist()))

    # Build 8-connected adjacency
    adj: dict[tuple, list] = {p: [] for p in pixel_set}
    for x, y in pixel_set:
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                if dx == 0 and dy == 0:
                    continue
                nb = (x + dx, y + dy)
                if nb in pixel_set:
                    adj[(x, y)].append(nb)

    # Endpoints: degree-1 nodes
    endpoints = [p for p, nbrs in adj.items() if len(nbrs) == 1]
    if not endpoints:
        endpoints = [next(iter(pixel_set))]

    visited: list[tuple[int, int]] = []
    seen: set[tuple] = set()

    def _dfs(start: tuple) -> None:
        stack = [start]
        while stack:
            cur = stack.pop()
            if cur in seen:
                continue
            seen.add(cur)
            visited.append(cur)
            # Push unvisited neighbours; reverse so smallest-index is processed first
            unvisited = [n for n in adj[cur] if n not in seen]
            stack.extend(reversed(unvisited))

    _dfs(endpoints[0])

    # Handle disconnected fragments (branching artefacts)
    for p in pixel_set:
        if p not in seen:
            _dfs(p)

    return visited


# ══════════════════════════════════════════════════════════════════════════════
# COORDINATE CONVERSION & PATH SIMPLIFICATION
# ══════════════════════════════════════════════════════════════════════════════

def pixels_to_mm(
    path_pixels: list[tuple[int, int]],
    tile_x: int, tile_y: int,
    H: np.ndarray,
) -> list[list[float]]:
    """
    Convert tile-local pixel coordinates to machine mm via the homography H.

    1. Add tile offset (mx, my) to get full-image pixel coordinates.
    2. Apply H with cv2.perspectiveTransform.
    3. Clamp X and Y to [0, 260] mm.

    Returns list of [X_mm, Y_mm].
    """
    if not path_pixels:
        return []

    pts = np.array(
        [[px + tile_x, py + tile_y] for px, py in path_pixels],
        dtype=np.float32,
    ).reshape(-1, 1, 2)

    mm = cv2.perspectiveTransform(pts, H).reshape(-1, 2)
    mm[:, 0] = np.clip(mm[:, 0], X_MIN, X_MAX)
    mm[:, 1] = np.clip(mm[:, 1], Y_MIN, Y_MAX)
    return mm.tolist()


def simplify_path(mm_path: list[list[float]], min_dist: float = 0.5) -> list[list[float]]:
    """
    Remove consecutive points closer than min_dist mm.
    Keeps spatial shape while reducing G-code verbosity.
    """
    if not mm_path:
        return []
    out = [mm_path[0]]
    for pt in mm_path[1:]:
        dx = pt[0] - out[-1][0]
        dy = pt[1] - out[-1][1]
        if dx * dx + dy * dy >= min_dist * min_dist:
            out.append(pt)
    return out


# ══════════════════════════════════════════════════════════════════════════════
# G-CODE OUTPUT
# ══════════════════════════════════════════════════════════════════════════════

def write_gcode(mm_path: list[list[float]], out_path: Path, label: str) -> None:
    """
    Write a complete G-code file for the crack repair path.

    Glue sequence:
      M6001 P100  — heater ON  (Custom firmware, needs sync before)
      M6003       — open solenoid / start dispensing  (needs sync before)
      M6002       — close solenoid / stop dispensing  (needs sync before)
      M6000       — heater OFF  (needs sync before)

    The run_pipeline.py sender handles cross-controller synchronisation
    (M114 + Marlin buffer flush) automatically before every M6xxx command.
    """
    lines = [
        f"; Crack repair G-code — {label}",
        "",
        "; ── SETUP ────────────────────────────────────────",
        "G28",
        "run sync.txt",
        "M6001 P100",                       # heater ON
        f"G4 P{HEATER_WARMUP_MS}",          # wait for warmup
        f"G0 Z{Z_TRAVEL:.1f} F{FEED_TRAVEL}",
    ]

    if mm_path:
        # แบ่ง path เป็น 2 ส่วน:
        #   main_path  — ส่วนที่ dispense กาว
        #   wipe_path  — ~GLUE_CUTOFF_MM mm สุดท้าย (ปิด solenoid แล้วค่อยเดินต่อ)
        pts = np.array(mm_path)
        dists = np.linalg.norm(np.diff(pts, axis=0), axis=1)
        cum_from_end = np.cumsum(dists[::-1])[::-1]          # distance to end at each seg
        cutoff_idx = int(np.searchsorted(cum_from_end[::-1], GLUE_CUTOFF_MM))
        cutoff_idx = max(1, len(mm_path) - cutoff_idx)       # index ที่จะปิด solenoid
        main_path = mm_path[:cutoff_idx]
        wipe_path = mm_path[cutoff_idx:]

        x0, y0 = mm_path[0]
        lines += [
            "",
            "; ── POSITION ─────────────────────────────────────",
            f"G0 X{x0:.3f} Y{y0:.3f} F{FEED_TRAVEL}",
            f"G0 Z{Z_DISPENSE:.1f} F{FEED_TRAVEL}",
            "",
            "; ── BEGIN DISPENSING ─────────────────────────────",
            "run sync.txt",
            "M6003",                        # open solenoid
            f"G4 P{GLUE_PRIME_MS}",         # รอกาวไหลถึงหัว + ไล่ฟองอากาศ
        ]

        # ramp-up: จุดแรก DISPENSE_RAMP_PTS จุดใช้ FEED_DISPENSE_START (ช้า)
        for i, (x, y) in enumerate(main_path):
            feed = FEED_DISPENSE_START if i < DISPENSE_RAMP_PTS else FEED_DISPENSE
            lines.append(f"G1 X{x:.3f} Y{y:.3f} F{feed}")

        lines += [
            "; ── CLOSE SOLENOID ~3mm before end ───────────────",
            "run sync.txt",
            "M6002",                        # close solenoid ก่อนปลาย crack
            f"G4 P{GLUE_SETTLE_MS}",        # รอ pressure ลดก่อนยก
        ]

        # wipe: เดินต่อถึงปลาย crack จริง (ไม่มีกาว) เพื่อดึงสายกาวขาด
        if wipe_path:
            lines.append("; ── WIPE to end (no glue) ─────────────────────────")
            for x, y in wipe_path:
                lines.append(f"G1 X{x:.3f} Y{y:.3f} F{FEED_DISPENSE}")

        lines.append("; ── END DISPENSING ───────────────────────────────")

    lines += [
        "",
        "; ── TEARDOWN ─────────────────────────────────────",
        f"G0 Z{Z_TRAVEL:.1f} F{FEED_TRAVEL}",
        "run sync.txt",
        "M6000",                            # heater OFF
        "G28",
    ]
    out_path.write_text("\n".join(lines), encoding='utf-8')


# ══════════════════════════════════════════════════════════════════════════════
# PER-IMAGE PIPELINE
# ══════════════════════════════════════════════════════════════════════════════

def process_image(img_path: Path, H: np.ndarray) -> dict:
    """
    Full per-tile pipeline: load → detect tile → crop → detect crack →
    skeletonize → ordered path → mm coords → G-code + debug images.

    Returns a result dict for the summary table.
    """
    name = img_path.stem
    img  = cv2.imread(str(img_path))
    if img is None:
        print(f"  ERROR: cannot read {img_path.name}")
        return _empty_result(name, tile_found=False)

    dbg_dir = OUTPUT_DIR / f"{name}_debug"
    dbg_dir.mkdir(parents=True, exist_ok=True)

    # ── Step 3: auto-detect tile ROI ─────────────────────────────────────────
    roi = detect_tile_roi(img)
    if roi is None:
        print("  WARNING: tile not found — skipping")
        return _empty_result(name, tile_found=False)
    tx, ty, tw, th = roi

    # ── Step 4: crop with margin (exclude white border) ──────────────────────
    mx = tx + TILE_MARGIN_PX
    my = ty + TILE_MARGIN_PX
    mw = tw - 2 * TILE_MARGIN_PX
    mh = th - 2 * TILE_MARGIN_PX
    if mw <= 0 or mh <= 0:
        print("  WARNING: tile too small after margin — skipping")
        return _empty_result(name, tile_found=True)

    tile_img = img[my : my + mh, mx : mx + mw]
    cv2.imwrite(str(dbg_dir / f"{name}_1_tile.png"), tile_img)

    # ── Step 5: crack detection ───────────────────────────────────────────────
    crack_mask = detect_crack(tile_img)
    crack_px   = int(np.sum(crack_mask > 0))
    cv2.imwrite(str(dbg_dir / f"{name}_2_mask.png"), crack_mask)

    if crack_px == 0:
        print("  WARNING: no crack detected — skipping G-code")
        return _empty_result(name, tile_found=True)

    # ── Step 6: skeletonize ───────────────────────────────────────────────────
    skel_bool = skeletonize(crack_mask > 0)
    skeleton  = (skel_bool * 255).astype(np.uint8)
    skel_px   = int(skel_bool.sum())

    # ── Step 7: ordered path ─────────────────────────────────────────────────
    path_px = extract_ordered_path(skeleton)

    # ── Debug overlay (green skeleton on tile) ────────────────────────────────
    overlay = tile_img.copy()
    for px, py in path_px:
        if 0 <= py < overlay.shape[0] and 0 <= px < overlay.shape[1]:
            overlay[py, px] = (0, 255, 0)
    cv2.imwrite(str(dbg_dir / f"{name}_3_overlay.png"), overlay)

    # ── Step 8: pixel → mm ────────────────────────────────────────────────────
    mm_path = pixels_to_mm(path_px, mx, my, H)

    # ── Step 9: simplify ──────────────────────────────────────────────────────
    mm_path = simplify_path(mm_path)

    # ── Step 10: write G-code ─────────────────────────────────────────────────
    gcode_path = OUTPUT_DIR / f"{name}.txt"
    write_gcode(mm_path, gcode_path, name)

    x_vals  = [p[0] for p in mm_path]
    y_vals  = [p[1] for p in mm_path]
    x_range = f"{min(x_vals):.1f}–{max(x_vals):.1f}" if x_vals else "-"
    y_range = f"{min(y_vals):.1f}–{max(y_vals):.1f}" if y_vals else "-"

    print(
        f"  tile {tw}×{th}px | crack {crack_px}px | skel {skel_px}px | "
        f"G-code {len(mm_path)} pts | X {x_range} mm | Y {y_range} mm"
    )

    return {
        "filename":    name,
        "tile_found":  True,
        "crack_px":    crack_px,
        "skeleton_px": skel_px,
        "gcode_pts":   len(mm_path),
        "X_mm_range":  x_range,
        "Y_mm_range":  y_range,
    }


def _empty_result(name: str, tile_found: bool = False) -> dict:
    return {
        "filename":    name,
        "tile_found":  tile_found,
        "crack_px":    0,
        "skeleton_px": 0,
        "gcode_pts":   0,
        "X_mm_range":  "-",
        "Y_mm_range":  "-",
    }


# ══════════════════════════════════════════════════════════════════════════════
# SUMMARY TABLE
# ══════════════════════════════════════════════════════════════════════════════

def print_summary(results: list[dict]) -> None:
    cols = [
        ("filename",    50, "filename"),
        ("tile",         5, "tile_found"),
        ("crack_px",     8, "crack_px"),
        ("skel_px",      7, "skeleton_px"),
        ("gcode_pts",    9, "gcode_pts"),
        ("X_mm_range",  18, "X_mm_range"),
        ("Y_mm_range",  18, "Y_mm_range"),
    ]
    sep   = "  "
    total = sum(w for _, w, _ in cols) + len(sep) * (len(cols) - 1)

    def row(r: dict) -> str:
        parts = []
        for title, width, key in cols:
            val = str(r[key])
            parts.append(f"{val:<{width}}" if key == "filename" else f"{val:>{width}}")
        return sep.join(parts)

    header_parts = []
    for title, width, _ in cols:
        header_parts.append(f"{title:<{width}}" if _ == "filename" else f"{title:>{width}}")
    header = sep.join(header_parts)

    print("\n" + "═" * total)
    print("SUMMARY")
    print("═" * total)
    print(header)
    print("─" * total)
    for r in results:
        print(row(r))
    print("═" * total)
    ok = sum(1 for r in results if r["gcode_pts"] > 0)
    print(f"  {ok}/{len(results)} tiles produced G-code output.\n")


# ══════════════════════════════════════════════════════════════════════════════
# MAIN
# ══════════════════════════════════════════════════════════════════════════════

def main() -> None:
    parser = argparse.ArgumentParser(
        description="Tile crack detection → G-code pipeline"
    )
    parser.add_argument(
        "--calibrate", metavar="IMAGE",
        help="Phase 1: auto-detect corners from IMAGE and save calibration.json",
    )
    parser.add_argument(
        "--calibrate-manual", action="store_true",
        help="Phase 1: use PIXEL_PTS_MANUAL (set in script) and save calibration.json",
    )
    args = parser.parse_args()

    # ── Phase 1 modes ──────────────────────────────────────────────────────────
    if args.calibrate:
        cal_img = Path(args.calibrate)
        if not cal_img.exists():
            sys.exit(f"ERROR: file not found: {cal_img}")
        generate_calibration(cal_image_path=cal_img)
        return

    if args.calibrate_manual:
        if PIXEL_PTS_MANUAL is None:
            sys.exit("ERROR: PIXEL_PTS_MANUAL is None — edit the script first.")
        generate_calibration()
        return

    # ── Phase 2 ────────────────────────────────────────────────────────────────
    H = load_calibration()

    OUTPUT_DIR.mkdir(exist_ok=True)

    images = sorted(DATA_DIR.glob("*.jpg")) + sorted(DATA_DIR.glob("*.png"))
    if not images:
        sys.exit(f"No .jpg/.png images found in {DATA_DIR}/")

    print(f"\nProcessing {len(images)} image(s) from {DATA_DIR}/")
    print("─" * 70)

    results = []
    for img_path in images:
        print(f"\n▸ {img_path.name}")
        results.append(process_image(img_path, H))

    print_summary(results)


if __name__ == "__main__":
    main()
