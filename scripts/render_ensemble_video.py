"""
オトトキ — アンサンブル譜面追尾動画 (MP4) 生成スクリプト

MuseScore書き出しのページ別 SVG + MusicXML + mix.mp3 から、
演奏中の段（システム）を横幅いっぱいに大きく表示し、
小節ハイライトと滑らかな再生カーソルで追尾する Full HD MP4 を生成します。

使い方:
  python scripts/render_ensemble_video.py 001_haru_ga_kita_flute_quartet --title "春が来た"
"""

from __future__ import annotations

import argparse
import math
import re
import subprocess
import sys
import tempfile
import wave
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path

import imageio_ffmpeg
import numpy as np
from PIL import Image, ImageDraw, ImageFont
from playwright.sync_api import sync_playwright

ROOT_DIR = Path(__file__).resolve().parent.parent
ENSEMBLES_DIR = ROOT_DIR / "scores" / "ensembles"
OUT_DIR = ROOT_DIR / "videos"

W, H = 1920, 1080
FPS = 30
HEADER_H = 104
FOOTER_H = 68
STAGE_PAD_X = 36
STAGE_PAD_Y = 24
STAGE_H = H - HEADER_H - FOOTER_H

BG_COLOR = (251, 250, 247)       # #fbfaf7
CARD_BG = (255, 255, 255)
SOFT_OVAL = (244, 236, 229)      # soft warm beige matching youtube_banner_ototoki
INK = (24, 24, 27)               # #18181b
INK_MUTED = (113, 113, 122)      # #71717a
ACCENT = (180, 83, 9)            # #b45309
ACCENT_SOFT = (217, 155, 102)
ACCENT_FILL = (180, 83, 9, 26)
LINE_COLOR = (228, 228, 231)     # #e4e4e7
STAFF_LINE = (226, 222, 217)

INTRO_SEC = 5.5
OUTRO_SEC = 5.0
SAMPLE_RATE = 44100
MUSESCORE_EXE = Path(r"C:\Program Files\MuseScore 4\bin\MuseScore4.exe")


@dataclass
class MeasureBox:
    measure_num: int          # 1-indexed
    page_idx: int             # 0-indexed
    sys_idx: int              # 0-indexed within page
    x0: float
    x1: float
    y0: float                 # system top (svg coords)
    y1: float                 # system bottom (svg coords)
    sys_x0: float             # crop left (svg coords)
    sys_x1: float             # crop right (svg coords)
    start_sec: float
    end_sec: float


def load_font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = [
        r"C:\Windows\Fonts\YuGothB.ttc" if bold else r"C:\Windows\Fonts\YuGothM.ttc",
        r"C:\Windows\Fonts\meiryob.ttc" if bold else r"C:\Windows\Fonts\meiryo.ttc",
        r"C:\Windows\Fonts\msgothic.ttc",
    ]
    for p in candidates:
        if Path(p).exists():
            try:
                return ImageFont.truetype(p, size)
            except Exception:
                pass
    return ImageFont.load_default()


def parse_path_bbox(d: str) -> tuple[float, float, float, float] | None:
    tokens = re.findall(r"[MLmlZzHhVvCcSsQqTt]|[-+]?\d*\.?\d+(?:[eE][-+]?\d+)?", d)
    xs, ys = [], []
    cx = cy = 0.0
    cmd = None
    i = 0
    while i < len(tokens):
        t = tokens[i]
        if t in "MLmlZzHhVvCcSsQqTt":
            cmd = t
            i += 1
            continue
        if cmd == "M":
            cx, cy = float(tokens[i]), float(tokens[i + 1])
            i += 2
            cmd = "L"
        elif cmd == "m":
            cx += float(tokens[i])
            cy += float(tokens[i + 1])
            i += 2
            cmd = "l"
        elif cmd == "L":
            cx, cy = float(tokens[i]), float(tokens[i + 1])
            i += 2
        elif cmd == "l":
            cx += float(tokens[i])
            cy += float(tokens[i + 1])
            i += 2
        elif cmd == "H":
            cx = float(tokens[i])
            i += 1
        elif cmd == "h":
            cx += float(tokens[i])
            i += 1
        elif cmd == "V":
            cy = float(tokens[i])
            i += 1
        elif cmd == "v":
            cy += float(tokens[i])
            i += 1
        elif cmd == "C":
            for k in (0, 2, 4):
                xs.append(float(tokens[i + k]))
                ys.append(float(tokens[i + k + 1]))
            cx, cy = float(tokens[i + 4]), float(tokens[i + 5])
            i += 6
            continue
        elif cmd == "c":
            for k in (0, 2, 4):
                xs.append(cx + float(tokens[i + k]))
                ys.append(cy + float(tokens[i + k + 1]))
            cx += float(tokens[i + 4])
            cy += float(tokens[i + 5])
            i += 6
            continue
        elif cmd in ("S", "Q"):
            for k in (0, 2):
                xs.append(float(tokens[i + k]))
                ys.append(float(tokens[i + k + 1]))
            cx, cy = float(tokens[i + 2]), float(tokens[i + 3])
            i += 4
            continue
        elif cmd in ("s", "q"):
            for k in (0, 2):
                xs.append(cx + float(tokens[i + k]))
                ys.append(cy + float(tokens[i + k + 1]))
            cx += float(tokens[i + 2])
            cy += float(tokens[i + 3])
            i += 4
            continue
        elif cmd == "T":
            cx, cy = float(tokens[i]), float(tokens[i + 1])
            i += 2
        elif cmd == "t":
            cx += float(tokens[i])
            cy += float(tokens[i + 1])
            i += 2
        else:
            i += 1
            continue
        xs.append(cx)
        ys.append(cy)
    if not xs:
        return None
    return min(xs), min(ys), max(xs), max(ys)


def parse_musicxml_timing(xml_path: Path) -> tuple[list[tuple[float, float]], float]:
    """Return list of (start_sec, end_sec) for each measure and nominal BPM."""
    tree = ET.parse(xml_path)
    root = tree.getroot()
    part = root.find("part")
    assert part is not None, "No <part> found in MusicXML"

    bpm = 120.0
    beats = 4
    beat_type = 4
    timings: list[tuple[float, float]] = []
    cur = 0.0

    for m in part.findall("measure"):
        for el in m.iter():
            if el.tag == "sound" and "tempo" in el.attrib:
                bpm = float(el.attrib["tempo"])
            elif el.tag == "time":
                b_txt = el.findtext("beats")
                bt_txt = el.findtext("beat-type")
                if b_txt and bt_txt:
                    beats = int(b_txt)
                    beat_type = int(bt_txt)
        quarter_notes = beats * (4.0 / beat_type)
        dur = quarter_notes * (60.0 / bpm)
        timings.append((cur, cur + dur))
        cur += dur

    return timings, bpm


def get_audio_duration(audio_path: Path) -> float:
    ff = imageio_ffmpeg.get_ffmpeg_exe()
    r = subprocess.run([ff, "-i", str(audio_path)], capture_output=True, text=True)
    m = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", r.stderr)
    if not m:
        raise RuntimeError(f"Could not read duration of {audio_path}")
    h, mn, s = map(float, m.groups())
    return h * 3600 + mn * 60 + s


def extract_systems_from_svg(svg_path: Path, staves_per_sys: int = 4) -> tuple[tuple[float, float], list[dict]]:
    tree = ET.parse(svg_path)
    root = tree.getroot()
    vb = [float(x) for x in root.attrib["viewBox"].split()]
    vb_w, vb_h = vb[2], vb[3]

    staffs = []
    barlines = []
    for el in root.iter():
        cls = el.attrib.get("class", "")
        tag = el.tag.split("}")[-1]
        if cls == "StaffLines" and tag == "polyline":
            pts = [tuple(map(float, pt.split(","))) for pt in el.attrib["points"].strip().split()]
            xs = [q[0] for q in pts]
            ys = [q[1] for q in pts]
            staffs.append((min(xs), min(ys), max(xs), max(ys)))
        elif cls == "BarLine" and tag == "path":
            bb = parse_path_bbox(el.attrib.get("d", ""))
            if bb:
                barlines.append(bb)
        elif cls == "BarLine" and tag == "polyline":
            pts = [tuple(map(float, pt.split(","))) for pt in el.attrib["points"].strip().split()]
            xs = [q[0] for q in pts]
            ys = [q[1] for q in pts]
            barlines.append((min(xs), min(ys), max(xs), max(ys)))

    uniq_staffs: list[list[float]] = []
    for s in sorted(staffs, key=lambda x: x[1]):
        if not uniq_staffs or s[1] - uniq_staffs[-1][3] > 30:
            uniq_staffs.append(list(s))
        else:
            uniq_staffs[-1] = [
                min(uniq_staffs[-1][0], s[0]),
                min(uniq_staffs[-1][1], s[1]),
                max(uniq_staffs[-1][2], s[2]),
                max(uniq_staffs[-1][3], s[3]),
            ]

    systems = []
    for i in range(0, len(uniq_staffs), staves_per_sys):
        grp = uniq_staffs[i : i + staves_per_sys]
        sx0 = min(g[0] for g in grp)
        sy0 = min(g[1] for g in grp)
        sx1 = max(g[2] for g in grp)
        sy1 = max(g[3] for g in grp)

        xs = []
        for b in barlines:
            cy = (b[1] + b[3]) / 2
            if sy0 - 25 <= cy <= sy1 + 25:
                xs.append((b[0] + b[2]) / 2)
        xs_uniq: list[float] = []
        for x in sorted(xs):
            if not xs_uniq or x - xs_uniq[-1] > 25:
                xs_uniq.append(x)

        # Find first notehead/rest x after clef/key/time for first measure playhead accuracy
        note_xs_first = []
        if len(xs_uniq) >= 2:
            m0_left, m0_right = xs_uniq[0], xs_uniq[1]
            for el in root.iter():
                cls = el.attrib.get("class", "")
                if cls in ("Note", "Rest"):
                    bb = parse_path_bbox(el.attrib.get("d", ""))
                    if bb:
                        cx = (bb[0] + bb[2]) / 2
                        cy = (bb[1] + bb[3]) / 2
                        if sy0 - 40 <= cy <= sy1 + 40 and m0_left + 15 <= cx <= m0_right - 5:
                            note_xs_first.append(cx)

        systems.append(
            {
                "x0": sx0,
                "y0": sy0,
                "x1": sx1,
                "y1": sy1,
                "bar_xs": xs_uniq,
                "first_note_x": min(note_xs_first) - 18 if note_xs_first else None,
            }
        )
    return (vb_w, vb_h), systems


def rasterize_svgs(svg_paths: list[Path], cache_dir: Path, scale: float = 1.0) -> list[Image.Image]:
    """Render each page SVG at crisp high resolution using Playwright (Chromium)."""
    cache_dir.mkdir(parents=True, exist_ok=True)
    imgs: list[Image.Image] = []
    with sync_playwright() as p:
        browser = p.chromium.launch()
        for idx, sp in enumerate(svg_paths):
            png_path = cache_dir / f"page-{idx + 1}.png"
            if not png_path.exists():
                tree = ET.parse(sp)
                vb = [float(x) for x in tree.getroot().attrib["viewBox"].split()]
                pw = int(round(vb[2] * scale))
                ph = int(round(vb[3] * scale))
                page = browser.new_page(viewport={"width": pw, "height": ph}, device_scale_factor=1)
                svg_text = sp.read_text(encoding="utf-8")
                html = (
                    "<!doctype html><html><head><style>"
                    "html,body{margin:0;padding:0;background:#fff;overflow:hidden;}"
                    f"svg{{width:{pw}px;height:{ph}px;display:block;}}"
                    "</style></head><body>"
                    f"{svg_text}"
                    "</body></html>"
                )
                page.set_content(html, wait_until="load")
                page.screenshot(path=str(png_path), full_page=False)
                page.close()
            imgs.append(Image.open(png_path).convert("RGB"))
        browser.close()
    return imgs


def export_wide_svg(xml_path: Path, cache_dir: Path, n_measures: int, staves_per_sys: int = 4) -> Path:
    """Export a single-system continuous wide SVG from MusicXML via MuseScore 4."""
    if not MUSESCORE_EXE.exists():
        raise RuntimeError(f"MuseScore 4 not found at {MUSESCORE_EXE}")

    wide_dir = cache_dir / "wide"
    wide_dir.mkdir(parents=True, exist_ok=True)
    svg_page1 = wide_dir / "page-1.svg"
    if svg_page1.exists() and svg_page1.stat().st_mtime >= xml_path.stat().st_mtime:
        return svg_page1

    # Remove old wide SVGs if regenerating
    for old in wide_dir.glob("page-*.svg"):
        old.unlink()

    width_tenths = max(20000, n_measures * 450)
    height_tenths = max(1200, staves_per_sys * 300)

    for attempt in range(3):
        tree = ET.parse(xml_path)
        root = tree.getroot()
        for c in list(root.findall("credit")):
            root.remove(c)
        for part in root.findall("part"):
            for m in part.findall("measure"):
                for pr in list(m.findall("print")):
                    pr.attrib.pop("new-system", None)
                    pr.attrib.pop("new-page", None)
                    if not pr.attrib and len(pr) == 0:
                        m.remove(pr)

        pl = root.find("./defaults/page-layout")
        if pl is not None:
            pw_el = pl.find("page-width")
            ph_el = pl.find("page-height")
            if pw_el is not None:
                pw_el.text = str(width_tenths)
            if ph_el is not None:
                ph_el.text = str(height_tenths)

        tmp_xml = wide_dir / "wide.musicxml"
        tree.write(tmp_xml, encoding="utf-8", xml_declaration=True)
        svg_out = wide_dir / "page.svg"
        r = subprocess.run([str(MUSESCORE_EXE), "-o", str(svg_out), str(tmp_xml)], capture_output=True, text=True)
        if r.returncode != 0:
            raise RuntimeError(f"MuseScore 4 failed: {r.stderr}")

        pages = sorted(wide_dir.glob("page-*.svg"))
        if len(pages) == 1:
            _, systems = extract_systems_from_svg(pages[0], staves_per_sys=staves_per_sys)
            if len(systems) == 1:
                return pages[0]
        # Widen and retry if it wrapped onto multiple systems or pages
        for old in pages:
            old.unlink()
        width_tenths = int(width_tenths * 1.6)

    raise RuntimeError("Failed to export single-system wide SVG from MuseScore 4")


def rasterize_wide_strip(
    svg_path: Path,
    cache_dir: Path,
    crop_x0: float,
    crop_y0: float,
    crop_x1: float,
    crop_y1: float,
    target_height: int,
) -> tuple[Image.Image, float]:
    """Rasterize a wide single-system SVG into a crisp horizontal strip PNG using chunked viewBox."""
    strip_path = cache_dir / "wide" / "strip.png"
    svg_w = crop_x1 - crop_x0
    svg_h = crop_y1 - crop_y0
    scale = target_height / svg_h
    total_px_w = max(1, int(round(svg_w * scale)))

    if strip_path.exists() and strip_path.stat().st_mtime >= svg_path.stat().st_mtime:
        cached = Image.open(strip_path).convert("RGB")
        if cached.height == target_height and abs(cached.width - total_px_w) <= 2:
            return cached, scale

    svg_text = svg_path.read_text(encoding="utf-8")
    # Strip existing viewBox/width/height attributes on root <svg> so we can tile cleanly
    svg_body = re.sub(r'(<svg\b[^>]*?)\s+(?:viewBox|width|height)="[^"]*"', r"\1", svg_text, count=3)

    strip = Image.new("RGB", (total_px_w, target_height), (255, 255, 255))
    chunk_px = 4096
    tmp_chunk = cache_dir / "wide" / "_chunk.png"

    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": chunk_px, "height": target_height}, device_scale_factor=1)
        x_px = 0
        while x_px < total_px_w:
            cw = min(chunk_px, total_px_w - x_px)
            if cw != chunk_px:
                page.set_viewport_size({"width": cw, "height": target_height})
            vx0 = crop_x0 + x_px / scale
            vw = cw / scale
            paged_svg = re.sub(
                r"<svg\b",
                f'<svg viewBox="{vx0:.4f} {crop_y0:.4f} {vw:.4f} {svg_h:.4f}" preserveAspectRatio="none"',
                svg_body,
                count=1,
            )
            html = (
                "<!doctype html><html><head><style>"
                "html,body{margin:0;padding:0;background:#fff;overflow:hidden;}"
                f"svg{{width:{cw}px;height:{target_height}px;display:block;}}"
                "</style></head><body>"
                f"{paged_svg}"
                "</body></html>"
            )
            page.set_content(html, wait_until="load")
            page.screenshot(path=str(tmp_chunk), full_page=False)
            tile = Image.open(tmp_chunk).convert("RGB")
            strip.paste(tile, (x_px, 0))
            x_px += cw
        browser.close()

    if tmp_chunk.exists():
        tmp_chunk.unlink()
    strip.save(strip_path)
    return strip, scale


def build_system_canvas(
    page_img: Image.Image,
    vb_size: tuple[float, float],
    crop_svg: tuple[float, float, float, float],
) -> tuple[Image.Image, dict]:
    """Crop one system from the rendered page and fit cleanly into the video stage."""
    vb_w, vb_h = vb_size
    sx = page_img.width / vb_w
    sy = page_img.height / vb_h
    cx0, cy0, cx1, cy1 = crop_svg
    cx0 = max(0, cx0)
    cy0 = max(0, cy0)
    cx1 = min(vb_w, cx1)
    cy1 = min(vb_h, cy1)

    px0, py0 = int(round(cx0 * sx)), int(round(cy0 * sy))
    px1, py1 = int(round(cx1 * sx)), int(round(cy1 * sy))
    cropped = page_img.crop((px0, py0, px1, py1))

    max_w = W - STAGE_PAD_X * 2
    max_h = STAGE_H - STAGE_PAD_Y * 2
    ratio = min(max_w / cropped.width, max_h / cropped.height)
    new_w = int(round(cropped.width * ratio))
    new_h = int(round(cropped.height * ratio))
    resized = cropped.resize((new_w, new_h), Image.Resampling.LANCZOS)

    dest_x = (W - new_w) // 2
    dest_y = HEADER_H + (STAGE_H - new_h) // 2

    canvas = Image.new("RGB", (W, H), BG_COLOR)
    draw = ImageDraw.Draw(canvas)
    # Soft white card behind the score crop
    pad = 14
    draw.rounded_rectangle(
        [dest_x - pad, dest_y - pad, dest_x + new_w + pad, dest_y + new_h + pad],
        radius=12,
        fill=CARD_BG,
        outline=LINE_COLOR,
        width=2,
    )
    canvas.paste(resized, (dest_x, dest_y))

    mapping = {
        "cx0": cx0,
        "cy0": cy0,
        "scale_x": (new_w / cropped.width) * sx,
        "scale_y": (new_h / cropped.height) * sy,
        "dest_x": dest_x,
        "dest_y": dest_y,
    }
    return canvas, mapping


def fmt_time(sec: float) -> str:
    sec = max(0, sec)
    m = int(sec // 60)
    s = int(sec % 60)
    return f"{m}:{s:02d}"


def _synth_harp_tone(freq: float, dur: float, gain: float = 0.20) -> np.ndarray:
    n = int(round(SAMPLE_RATE * dur))
    t = np.arange(n, dtype=np.float64) / SAMPLE_RATE
    env = np.minimum(1.0, t / 0.012) * np.exp(-3.4 * t / max(dur, 0.2))
    sig = (
        1.00 * np.sin(2 * math.pi * freq * t)
        + 0.32 * np.sin(2 * math.pi * freq * 2 * t) * np.exp(-2.2 * t)
        + 0.10 * np.sin(2 * math.pi * freq * 3 * t) * np.exp(-4.0 * t)
    )
    return (sig / 1.42) * env * gain


def _synth_flute_tone(freq: float, dur: float, attack: float = 0.14, release: float = 0.45, gain: float = 0.15) -> np.ndarray:
    n = int(round(SAMPLE_RATE * dur))
    t = np.arange(n, dtype=np.float64) / SAMPLE_RATE
    vib = 1.0 + 0.003 * np.sin(2 * math.pi * 5.0 * t) * np.minimum(1.0, t / 0.4)
    phase = 2 * math.pi * freq * np.cumsum(vib) / SAMPLE_RATE
    sig = 1.00 * np.sin(phase) + 0.18 * np.sin(2 * phase) + 0.05 * np.sin(3 * phase)
    rng = np.random.default_rng(int(freq * 10))
    breath = rng.normal(0.0, 0.018, n) * np.exp(-t / 0.12)
    env = np.ones(n, dtype=np.float64)
    att_n = min(n, int(round(attack * SAMPLE_RATE)))
    rel_n = min(n, int(round(release * SAMPLE_RATE)))
    if att_n > 0:
        env[:att_n] = np.sin(np.linspace(0, math.pi / 2, att_n))
    if rel_n > 0:
        env[-rel_n:] *= np.cos(np.linspace(0, math.pi / 2, rel_n))
    return ((sig / 1.23) + breath) * env * gain


def _synth_celesta_tone(freq: float, dur: float, gain: float = 0.18) -> np.ndarray:
    n = int(round(SAMPLE_RATE * dur))
    t = np.arange(n, dtype=np.float64) / SAMPLE_RATE
    env = np.minimum(1.0, t / 0.018) * np.exp(-2.8 * t / max(dur, 0.3))
    sig = (
        1.00 * np.sin(2 * math.pi * freq * t)
        + 0.26 * np.sin(2 * math.pi * freq * 2 * t) * np.exp(-2.5 * t)
        + 0.12 * np.sin(2 * math.pi * freq * 4 * t) * np.exp(-6.0 * t)
    )
    return (sig / 1.38) * env * gain


def _add_tone(buf: np.ndarray, tone: np.ndarray, start_sec: float) -> None:
    s = int(round(start_sec * SAMPLE_RATE))
    e = min(len(buf), s + len(tone))
    if e > s:
        buf[s:e] += tone[: e - s]


def synth_intro_jingle_wav(out_wav: Path, duration_sec: float = INTRO_SEC, style: int = 1) -> None:
    """Synthesize one of 4 Ototoki intro jingles (3.0s stereo WAV)."""
    freq = {
        "C4": 261.63,
        "D4": 293.66,
        "E4": 329.63,
        "F4": 349.23,
        "G4": 392.00,
        "A4": 440.00,
        "B4": 493.88,
        "C5": 523.25,
        "D5": 587.33,
        "G5": 783.99,
    }
    n_total = int(round(SAMPLE_RATE * duration_sec))
    buf = np.zeros(n_total, dtype=np.float64)

    if style == 1:
        # 1: Ototoki 4-note motif (G4 -> D5 -> C5 -> G5, harp + flute)
        for t0, note, dur in [(0.20, "G4", 1.2), (0.55, "D5", 1.2), (0.90, "C5", 1.4), (1.25, "G5", 1.7)]:
            _add_tone(buf, _synth_harp_tone(freq[note], dur, gain=0.20), t0)
        _add_tone(buf, _synth_flute_tone(freq["C4"], 1.65, attack=0.25, release=0.65, gain=0.10), 1.25)
        _add_tone(buf, _synth_flute_tone(freq["G5"], 1.60, attack=0.20, release=0.65, gain=0.10), 1.25)
    elif style == 2:
        # 2: Wa-modern pentatonic (D4 -> E4 -> G4 -> A4 -> D5)
        for t0, note, dur in [
            (0.18, "D4", 0.9),
            (0.42, "E4", 0.9),
            (0.66, "G4", 1.0),
            (0.92, "A4", 1.1),
            (1.22, "D5", 1.7),
        ]:
            _add_tone(buf, _synth_flute_tone(freq[note], dur, attack=0.08, release=0.45, gain=0.15), t0)
        _add_tone(buf, _synth_harp_tone(freq["D4"], 1.7, gain=0.14), 1.22)
        _add_tone(buf, _synth_harp_tone(freq["A4"], 1.7, gain=0.11), 1.22)
    elif style == 3:
        # 3: Solo -> Quartet swelling harmony (finishes around 2.45s, leaving ~3.05s breath before music)
        _add_tone(buf, _synth_flute_tone(freq["G4"], 2.15, attack=0.28, release=0.65, gain=0.14), 0.15)
        _add_tone(buf, _synth_flute_tone(freq["E4"], 1.90, attack=0.30, release=0.65, gain=0.13), 0.45)
        _add_tone(buf, _synth_flute_tone(freq["B4"], 1.68, attack=0.30, release=0.65, gain=0.12), 0.72)
        _add_tone(buf, _synth_flute_tone(freq["C4"], 1.50, attack=0.30, release=0.65, gain=0.13), 0.95)
        _add_tone(buf, _synth_flute_tone(freq["D5"], 1.45, attack=0.30, release=0.65, gain=0.10), 1.00)
    elif style == 4:
        # 4: Minimal celesta (F4 -> E4 -> C4+G4+D5)
        _add_tone(buf, _synth_celesta_tone(freq["F4"], 0.85, gain=0.18), 0.25)
        _add_tone(buf, _synth_celesta_tone(freq["E4"], 0.95, gain=0.18), 0.62)
        for note, g in [("C4", 0.16), ("G4", 0.15), ("D5", 0.14)]:
            _add_tone(buf, _synth_celesta_tone(freq[note], 1.90, gain=g), 1.02)
    else:
        raise ValueError(f"Unsupported jingle style: {style}")

    # Smooth tail fade-out over the last 0.35s so it transitions cleanly into the piece
    fade_n = int(round(0.35 * SAMPLE_RATE))
    if 0 < fade_n < n_total:
        buf[-fade_n:] *= np.linspace(1.0, 0.0, fade_n)

    buf = np.clip(buf, -0.9, 0.9)
    pcm = (buf * 32767.0).astype(np.int16)
    stereo = np.column_stack([pcm, pcm]).ravel()
    with wave.open(str(out_wav), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(SAMPLE_RATE)
        wf.writeframes(stereo.tobytes())


def draw_brand_backdrop(img: Image.Image) -> ImageDraw.ImageDraw:
    """Draw Ototoki's signature warm paper backdrop, soft oval, and staff lines."""
    d = ImageDraw.Draw(img)
    # Soft warm oval in center (matching youtube_banner_ototoki.png)
    oval_w, oval_h = 1280, 660
    ox0 = (W - oval_w) // 2
    oy0 = (H - oval_h) // 2
    d.ellipse([ox0, oy0, ox0 + oval_w, oy0 + oval_h], fill=SOFT_OVAL)

    # Delicate 5-line staff across the full width
    staff_center_y = H // 2
    gap = 20
    for i in range(-2, 3):
        y = staff_center_y + i * gap
        d.line([0, y, W, y], fill=STAFF_LINE, width=2)

    # Subtle horizontal accent rules inside the oval
    rule_w = 880
    rx0 = (W - rule_w) // 2
    d.line([rx0, H // 2 - 210, rx0 + rule_w, H // 2 - 210], fill=ACCENT_SOFT, width=2)
    d.line([rx0, H // 2 + 210, rx0 + rule_w, H // 2 + 210], fill=ACCENT_SOFT, width=2)

    # Small diamond/note ornaments on left & right of center
    for dx in (-470, 470):
        cx, cy = W // 2 + dx, H // 2
        d.line([cx, cy - 22, cx, cy + 22], fill=ACCENT_SOFT, width=2)
        d.ellipse([cx - 8, cy - 8, cx + 8, cy + 8], fill=ACCENT_SOFT)
    return d


def draw_centered_text(
    d: ImageDraw.ImageDraw,
    y: int,
    text: str,
    font: ImageFont.FreeTypeFont | ImageFont.ImageFont,
    fill: tuple[int, int, int],
) -> int:
    bbox = d.textbbox((0, 0), text, font=font)
    tw = bbox[2] - bbox[0]
    th = bbox[3] - bbox[1]
    x = (W - tw) // 2 - bbox[0]
    d.text((x, y - bbox[1]), text, font=font, fill=fill)
    return th


def build_intro_card(title: str, subtitle: str, bpm: float) -> Image.Image:
    """Build 1920x1080 Ototoki intro card featuring brand + piece title."""
    img = Image.new("RGB", (W, H), BG_COLOR)
    d = draw_brand_backdrop(img)

    font_kicker = load_font(22, bold=True)
    font_brand = load_font(34, bold=True)
    font_title = load_font(74, bold=True)
    font_sub = load_font(30, bold=False)
    font_url = load_font(24, bold=False)

    draw_centered_text(d, H // 2 - 178, "PRACTICAL MUSIC THEORY & ENSEMBLE LAB", font_kicker, ACCENT)
    draw_centered_text(d, H // 2 - 134, "オ ト ト キ", font_brand, INK)

    # Main piece title
    draw_centered_text(d, H // 2 - 48, title, font_title, INK)
    # Subtitle + tempo
    sub_line = f"{subtitle}   |   ♩= {int(round(bpm))}"
    draw_centered_text(d, H // 2 + 56, sub_line, font_sub, INK_MUTED)

    draw_centered_text(d, H // 2 + 148, "oto-toki.com", font_url, ACCENT)
    return img


def build_outro_card() -> Image.Image:
    """Build 1920x1080 Ototoki ending card (Option B: simple search/site guidance)."""
    img = Image.new("RGB", (W, H), BG_COLOR)
    d = draw_brand_backdrop(img)

    font_kicker = load_font(24, bold=True)
    font_headline = load_font(48, bold=True)
    font_search = load_font(38, bold=True)
    font_sub = load_font(26, bold=False)
    font_url = load_font(26, bold=False)

    draw_centered_text(d, H // 2 - 175, "オトトキ  |  音の仕組みを解き学ぶ、実践音楽理論ラボ", font_kicker, ACCENT)
    draw_centered_text(d, H // 2 - 102, "楽譜のダウンロード・パート別音源はこちら", font_headline, INK)

    # Search pill box: [ 🔍 検索：オトトキ ]
    pill_w, pill_h = 540, 86
    px0 = (W - pill_w) // 2
    py0 = H // 2 - 8
    d.rounded_rectangle(
        [px0, py0, px0 + pill_w, py0 + pill_h],
        radius=pill_h // 2,
        fill=CARD_BG,
        outline=ACCENT,
        width=3,
    )

    # Magnifying glass icon inside pill
    gx, gy = px0 + 52, py0 + pill_h // 2 - 3
    d.ellipse([gx - 13, gy - 13, gx + 13, gy + 13], outline=ACCENT, width=4)
    d.line([gx + 9, gy + 9, gx + 20, gy + 20], fill=ACCENT, width=4)

    pill_text = "検索：オトトキ"
    bbox = d.textbbox((0, 0), pill_text, font=font_search)
    tw = bbox[2] - bbox[0]
    th = bbox[3] - bbox[1]
    tx = px0 + 92 + ((pill_w - 110) - tw) // 2 - bbox[0]
    ty = py0 + (pill_h - th) // 2 - bbox[1]
    d.text((tx, ty), pill_text, font=font_search, fill=INK)

    draw_centered_text(
        d,
        H // 2 + 114,
        "パート別ミュート・テンポ調整プレイヤーで練習できます",
        font_sub,
        INK_MUTED,
    )
    draw_centered_text(d, H // 2 + 162, "https://oto-toki.com", font_url, ACCENT)
    return img


def render_shorts(
    title: str,
    subtitle: str,
    bpm: float,
    fps: int,
    audio_path: Path,
    out_path: Path,
    measures: list[MeasureBox],
    strip_img: Image.Image,
    strip_scale: float,
    crop_x0: float,
    crop_y0: float,
    start_bar: int | None,
    end_bar: int | None,
    caption: str | None,
) -> None:
    """Render a vertical 1080x1920 YouTube Shorts highlight clip with smooth horizontal scroll."""
    SW, SH = 1080, 1920
    sb_idx = max(0, (start_bar or 1) - 1)
    eb_idx = min(len(measures) - 1, (end_bar or len(measures)) - 1)
    if eb_idx < sb_idx:
        eb_idx = len(measures) - 1

    t_clip_start = measures[sb_idx].start_sec
    t_clip_end = measures[eb_idx].end_sec
    clip_dur = max(1.0, t_clip_end - t_clip_start)
    total_frames = int(round(clip_dur * fps))

    view_w = SW - 48
    view_h = strip_img.height
    dest_x = 24
    dest_y = 430

    def draw_c(d: ImageDraw.ImageDraw, y: int, text: str, font, fill) -> None:
        bb = d.textbbox((0, 0), text, font=font)
        tw = bb[2] - bb[0]
        d.text(((SW - tw) // 2 - bb[0], y - bb[1]), text, font=font, fill=fill)

    font_kicker = load_font(20, bold=True)
    font_brand = load_font(28, bold=True)
    font_title = load_font(56, bold=True)
    font_sub = load_font(25, bold=False)
    font_meta = load_font(28, bold=True)
    font_cap = load_font(28, bold=True)
    font_pill = load_font(30, bold=True)
    font_url = load_font(24, bold=False)
    font_time = load_font(22, bold=False)

    shorts_base = Image.new("RGB", (SW, SH), BG_COLOR)
    bd = ImageDraw.Draw(shorts_base)

    # Top header area (y = 70 .. 400)
    bd.rectangle([0, 0, SW, 400], fill=CARD_BG)
    bd.line([0, 400, SW, 400], fill=LINE_COLOR, width=2)
    draw_c(bd, 82, "PRACTICAL MUSIC THEORY & ENSEMBLE LAB", font_kicker, ACCENT)
    draw_c(bd, 118, "オ ト ト キ", font_brand, INK_MUTED)
    draw_c(bd, 178, title, font_title, INK)
    draw_c(bd, 256, subtitle, font_sub, INK_MUTED)

    # Center score card
    pad = 10
    bd.rounded_rectangle(
        [dest_x - pad, dest_y - pad, dest_x + view_w + pad, dest_y + view_h + pad],
        radius=14,
        fill=CARD_BG,
        outline=LINE_COLOR,
        width=2,
    )

    # Bottom guide area (y = 1325 .. 1760; keep bottom 160px clear for Shorts UI)
    if caption:
        cap_w, cap_h = 940, 62
        cx0 = (SW - cap_w) // 2
        cy0 = 1340
        bd.rounded_rectangle([cx0, cy0, cx0 + cap_w, cy0 + cap_h], radius=12, fill=SOFT_OVAL)
        bb = bd.textbbox((0, 0), caption, font=font_cap)
        tw = bb[2] - bb[0]
        th = bb[3] - bb[1]
        bd.text((cx0 + (cap_w - tw) // 2 - bb[0], cy0 + (cap_h - th) // 2 - bb[1]), caption, font=font_cap, fill=ACCENT)

    bar_x0, bar_x1 = 64, SW - 210
    bar_y = 1445
    bd.rounded_rectangle([bar_x0, bar_y - 4, bar_x1, bar_y + 4], radius=4, fill=LINE_COLOR)

    # Search pill + URL
    pill_w, pill_h = 430, 68
    px0 = (SW - pill_w) // 2
    py0 = 1510
    bd.rounded_rectangle([px0, py0, px0 + pill_w, py0 + pill_h], radius=pill_h // 2, fill=CARD_BG, outline=ACCENT, width=3)
    gx, gy = px0 + 44, py0 + pill_h // 2 - 2
    bd.ellipse([gx - 11, gy - 11, gx + 11, gy + 11], outline=ACCENT, width=3)
    bd.line([gx + 8, gy + 8, gx + 17, gy + 17], fill=ACCENT, width=3)
    ptxt = "検索：オトトキ"
    bb = bd.textbbox((0, 0), ptxt, font=font_pill)
    bd.text((px0 + 76 + ((pill_w - 92) - (bb[2] - bb[0])) // 2 - bb[0], py0 + (pill_h - (bb[3] - bb[1])) // 2 - bb[1]), ptxt, font=font_pill, fill=INK)
    draw_c(bd, 1602, "フル版＆無料PDF楽譜は  https://oto-toki.com", font_url, ACCENT)

    def find_m(t: float) -> MeasureBox:
        for mb in measures:
            if t < mb.end_sec:
                return mb
        return measures[-1]

    anchor_x = int(view_w * 0.32)
    max_cam_x = max(0, strip_img.width - view_w)
    staff_sy0 = max(0, int(round((measures[0].y0 - crop_y0) * strip_scale)) - 14)
    staff_sy1 = min(view_h, int(round((measures[0].y1 - crop_y0) * strip_scale)) + 14)
    strip_arr = np.asarray(strip_img)
    shorts_base_arr = np.asarray(shorts_base)
    accent_rgb_u16 = np.array(ACCENT, dtype=np.uint16)

    raw_cams = np.zeros(total_frames, dtype=np.float64)
    for fi in range(total_frames):
        t = t_clip_start + fi / fps
        mb = find_m(t)
        pm = min(1.0, max(0.0, (t - mb.start_sec) / max(0.001, mb.end_sec - mb.start_sec)))
        c_px = ((mb.x0 - crop_x0) + (mb.x1 - mb.x0) * pm) * strip_scale
        raw_cams[fi] = np.clip(c_px - anchor_x, 0.0, float(max_cam_x))

    sigma = max(1.0, 1.2 * fps)
    half_w = int(round(3.0 * sigma))
    kx = np.arange(-half_w, half_w + 1, dtype=np.float64)
    kernel = np.exp(-0.5 * (kx / sigma) ** 2)
    kernel /= kernel.sum()
    padded = np.pad(raw_cams, (half_w, half_w), mode="edge")
    smooth_cams = np.convolve(padded, kernel, mode="valid")
    smooth_cams = np.clip(np.maximum.accumulate(smooth_cams), 0.0, float(max_cam_x))

    ff = imageio_ffmpeg.get_ffmpeg_exe()
    afade = f"afade=t=in:st=0:d=0.35,afade=t=out:st={max(0.0, clip_dur - 0.75):.3f}:d=0.75"
    cmd = [
        ff, "-y",
        "-f", "rawvideo", "-vcodec", "rawvideo", "-pix_fmt", "rgb24",
        "-s", f"{SW}x{SH}", "-r", str(fps), "-i", "-",
        "-ss", f"{t_clip_start:.3f}", "-t", f"{clip_dur:.3f}", "-i", str(audio_path),
        "-af", afade,
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "192k", "-shortest",
        str(out_path),
    ]
    print(f"Encoding Shorts ({SW}x{SH}, {total_frames} frames, {clip_dur:.1f}s, bars {sb_idx+1}-{eb_idx+1}) -> {out_path} ...")
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    assert proc.stdin is not None

    blank = Image.new("RGB", (SW, SH), BG_COLOR)
    fade_in_f = max(1, int(round(0.3 * fps)))
    fade_out_f = max(1, int(round(0.5 * fps)))
    total_dur_str = fmt_time(clip_dur)

    for fi in range(total_frames):
        t = t_clip_start + fi / fps
        t_rel = fi / fps
        mb = find_m(t)
        pm = min(1.0, max(0.0, (t - mb.start_sec) / max(0.001, mb.end_sec - mb.start_sec)))
        mb_px0 = (mb.x0 - crop_x0) * strip_scale
        mb_px1 = (mb.x1 - crop_x0) * strip_scale
        cur_px = mb_px0 + (mb_px1 - mb_px0) * pm
        cam_x = float(smooth_cams[fi])

        cam_xi = int(math.floor(cam_x))
        w1 = int(round((cam_x - cam_xi) * 256))
        w0 = 256 - w1
        if cam_xi + view_w + 1 <= strip_arr.shape[1]:
            a = strip_arr[:, cam_xi : cam_xi + view_w]
            b = strip_arr[:, cam_xi + 1 : cam_xi + view_w + 1]
            sv = ((a.astype(np.uint16) * w0 + b.astype(np.uint16) * w1) >> 8).astype(np.uint8)
        else:
            x_s = max(0, strip_arr.shape[1] - view_w)
            sv = strip_arr[:, x_s : x_s + view_w].copy()

        hx0 = max(0, int(round(mb_px0 - cam_x)))
        hx1 = min(view_w, int(round(mb_px1 - cam_x)))
        if hx1 > hx0 and staff_sy1 > staff_sy0:
            reg = sv[staff_sy0:staff_sy1, hx0:hx1].astype(np.uint16)
            sv[staff_sy0:staff_sy1, hx0:hx1] = ((reg * 228 + accent_rgb_u16 * 28) >> 8).astype(np.uint8)

        frame_arr = shorts_base_arr.copy()
        frame_arr[dest_y : dest_y + view_h, dest_x : dest_x + view_w] = sv
        frame = Image.fromarray(frame_arr)
        d = ImageDraw.Draw(frame)

        meta_txt = f"{mb.measure_num} / {len(measures)}小節   |   ♩= {int(round(bpm))}"
        draw_c(d, 326, meta_txt, font_meta, ACCENT)

        px = dest_x + (cur_px - cam_x)
        px = max(dest_x, min(dest_x + view_w, px))
        d.rectangle([px - 2, dest_y + staff_sy0 - 4, px + 2, dest_y + staff_sy1 + 4], fill=ACCENT)

        prog = min(1.0, max(0.0, t_rel / clip_dur))
        fill_x = bar_x0 + (bar_x1 - bar_x0) * prog
        d.rounded_rectangle([bar_x0, bar_y - 4, max(bar_x0 + 6, fill_x), bar_y + 4], radius=4, fill=ACCENT)
        d.text((bar_x1 + 20, bar_y - 12), f"{fmt_time(t_rel)} / {total_dur_str}", font=font_time, fill=INK)

        if fi < fade_in_f:
            frame = Image.blend(blank, frame, fi / fade_in_f)
        elif fi >= total_frames - fade_out_f:
            frame = Image.blend(frame, blank, (fi - (total_frames - fade_out_f)) / fade_out_f)

        proc.stdin.write(frame.tobytes())

    proc.stdin.close()
    ret = proc.wait()
    if ret != 0:
        raise RuntimeError(f"ffmpeg exited with code {ret}")
    size_mb = out_path.stat().st_size / (1024 * 1024)
    print(f"DONE SHORTS: {out_path} ({size_mb:.2f} MB)")


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    parser = argparse.ArgumentParser(description="Render ensemble score-following MP4")
    parser.add_argument("slug", help="e.g. 001_haru_ga_kita_flute_quartet")
    parser.add_argument("--title", default=None, help="Japanese display title")
    parser.add_argument("--subtitle", default="フルート四重奏（Fl.1 / Fl.2 / Alto / Bass）")
    parser.add_argument("--fps", type=int, default=None, help="Frame rate (default: 30 for system, 60 for scroll)")
    parser.add_argument("--audio", default="mix.mp3", help="Audio file inside audio/<slug>/")
    parser.add_argument("--out", type=Path, default=None)
    parser.add_argument("--no-intro-outro", action="store_true", help="Skip 3s brand intro and outro cards")
    parser.add_argument("--jingle", type=int, default=3, choices=[1, 2, 3, 4], help="Intro jingle style (1-4)")
    parser.add_argument("--mode", choices=["system", "scroll"], default="scroll", help="system=page-by-system, scroll=continuous horizontal scroll")
    parser.add_argument("--shorts", action="store_true", help="Render 1080x1920 vertical YouTube Shorts highlight")
    parser.add_argument("--start-bar", type=int, default=None, help="Start measure (1-indexed) for --shorts")
    parser.add_argument("--end-bar", type=int, default=None, help="End measure (1-indexed) for --shorts")
    parser.add_argument("--caption", default=None, help="Highlight caption text for --shorts")
    args = parser.parse_args()
    if args.shorts:
        args.mode = "scroll"
    if args.fps is None:
        args.fps = 60 if args.mode == "scroll" else FPS

    slug = args.slug
    xml_path = ENSEMBLES_DIR / f"{slug}.musicxml"
    audio_path = ENSEMBLES_DIR / "audio" / slug / args.audio
    assert xml_path.exists(), f"Missing {xml_path}"
    assert audio_path.exists(), f"Missing {audio_path}"

    title = args.title or slug
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    out_path = args.out or (OUT_DIR / f"{slug}_score.mp4")

    timings, bpm = parse_musicxml_timing(xml_path)
    total_audio_sec = get_audio_duration(audio_path)
    print(f"Song: {title} | Measures: {len(timings)} | BPM: {bpm:.0f} | Audio: {total_audio_sec:.2f}s | Music end: {timings[-1][1]:.2f}s")

    cache_dir = ROOT_DIR / "videos" / "_cache" / slug
    font_title = load_font(38, bold=True)
    font_sub = load_font(22, bold=False)
    font_meta = load_font(26, bold=True)
    font_foot = load_font(20, bold=False)

    measures: list[MeasureBox] = []
    if args.mode == "scroll":
        print("Exporting continuous single-system wide SVG via MuseScore 4...")
        wide_svg = export_wide_svg(xml_path, cache_dir, len(timings))
        vb_size, systems = extract_systems_from_svg(wide_svg)
        assert len(systems) == 1, f"Expected 1 system in wide SVG, got {len(systems)}"
        sys_info = systems[0]
        bar_xs = sys_info["bar_xs"]
        wide_root = ET.parse(wide_svg).getroot()
        instr_x0s = []
        for el in wide_root.iter():
            if el.attrib.get("class") == "InstrumentName":
                bb = parse_path_bbox(el.attrib.get("d", ""))
                if bb:
                    instr_x0s.append(bb[0])
        left_ref = min(instr_x0s) - 35.0 if instr_x0s else sys_info["x0"] - 320.0
        crop_x0 = max(0.0, min(sys_info["x0"] - 140.0, left_ref))
        crop_x1 = min(vb_size[0], sys_info["x1"] + 60.0)
        crop_y0 = max(0.0, sys_info["y0"] - 200.0)
        crop_y1 = min(vb_size[1], sys_info["y1"] + 180.0)

        for bi in range(len(bar_xs) - 1):
            if bi >= len(timings):
                break
            x_left = bar_xs[bi]
            x_right = bar_xs[bi + 1]
            if bi == 0 and sys_info["first_note_x"] is not None:
                x_left = max(x_left + 10, min(sys_info["first_note_x"], x_right - 40))
            t0, t1 = timings[bi]
            measures.append(
                MeasureBox(
                    measure_num=bi + 1,
                    page_idx=0,
                    sys_idx=0,
                    x0=x_left,
                    x1=x_right,
                    y0=sys_info["y0"],
                    y1=sys_info["y1"],
                    sys_x0=crop_x0,
                    sys_x1=crop_x1,
                    start_sec=t0,
                    end_sec=t1,
                )
            )
        print(f"Mapped {len(measures)} / {len(timings)} measure boxes in wide SVG.")
        if len(measures) != len(timings):
            raise RuntimeError(f"Measure mismatch in wide SVG: SVG={len(measures)}, MusicXML={len(timings)}")

        view_w = W - STAGE_PAD_X * 2
        view_h = STAGE_H - STAGE_PAD_Y * 2
        print("Rasterizing wide SVG strip via Chromium...")
        strip_img, strip_scale = rasterize_wide_strip(
            wide_svg, cache_dir, crop_x0, crop_y0, crop_x1, crop_y1, view_h
        )
        if args.shorts:
            shorts_out = args.out or (OUT_DIR / f"{slug}_shorts.mp4")
            render_shorts(
                title=title,
                subtitle=args.subtitle,
                bpm=bpm,
                fps=args.fps,
                audio_path=audio_path,
                out_path=shorts_out,
                measures=measures,
                strip_img=strip_img,
                strip_scale=strip_scale,
                crop_x0=crop_x0,
                crop_y0=crop_y0,
                start_bar=args.start_bar,
                end_bar=args.end_bar,
                caption=args.caption,
            )
            return
        dest_x = STAGE_PAD_X
        dest_y = HEADER_H + STAGE_PAD_Y

        scroll_base = Image.new("RGB", (W, H), BG_COLOR)
        sbd = ImageDraw.Draw(scroll_base)
        pad = 10
        sbd.rounded_rectangle(
            [dest_x - pad, dest_y - pad, dest_x + view_w + pad, dest_y + view_h + pad],
            radius=12,
            fill=CARD_BG,
            outline=LINE_COLOR,
            width=2,
        )
        sbd.rectangle([0, 0, W, HEADER_H], fill=CARD_BG)
        sbd.line([0, HEADER_H, W, HEADER_H], fill=LINE_COLOR, width=2)
        sbd.text((48, 18), title, font=font_title, fill=INK)
        sbd.text((48, 66), args.subtitle, font=font_sub, fill=INK_MUTED)
        sbd.rectangle([0, H - FOOTER_H, W, H], fill=CARD_BG)
        sbd.line([0, H - FOOTER_H, W, H - FOOTER_H], fill=LINE_COLOR, width=2)
        bar_x0_f, bar_x1_f = 48, W - 290
        bar_y_f = H - FOOTER_H // 2
        sbd.rounded_rectangle([bar_x0_f, bar_y_f - 4, bar_x1_f, bar_y_f + 4], radius=4, fill=LINE_COLOR)
        brand = "オトトキ"
        bb = sbd.textbbox((0, 0), brand, font=font_foot)
        sbd.text((W - 48 - (bb[2] - bb[0]), bar_y_f - 12), brand, font=font_foot, fill=INK_MUTED)
    else:
        svg_paths = sorted((ENSEMBLES_DIR / "pages" / slug).glob("page-*.svg"))
        assert svg_paths, f"No SVGs found for {slug}"

        # Build measure boxes across all pages/systems
        vb_sizes: list[tuple[float, float]] = []
        m_idx = 0
        for p_idx, sp in enumerate(svg_paths):
            vb_size, systems = extract_systems_from_svg(sp)
            vb_sizes.append(vb_size)
            for s_idx, sys_info in enumerate(systems):
                bar_xs = sys_info["bar_xs"]
                crop_x0 = 35.0
                crop_x1 = min(vb_size[0] - 35.0, sys_info["x1"] + 60.0)
                for bi in range(len(bar_xs) - 1):
                    if m_idx >= len(timings):
                        break
                    x_left = bar_xs[bi]
                    x_right = bar_xs[bi + 1]
                    # Start cursor at first notehead for measure 1 of a system (after clef/key/time)
                    if bi == 0 and sys_info["first_note_x"] is not None:
                        x_left = max(x_left + 10, min(sys_info["first_note_x"], x_right - 40))
                    t0, t1 = timings[m_idx]
                    measures.append(
                        MeasureBox(
                            measure_num=m_idx + 1,
                            page_idx=p_idx,
                            sys_idx=s_idx,
                            x0=x_left,
                            x1=x_right,
                            y0=sys_info["y0"],
                            y1=sys_info["y1"],
                            sys_x0=crop_x0,
                            sys_x1=crop_x1,
                            start_sec=t0,
                            end_sec=t1,
                        )
                    )
                    m_idx += 1

        print(f"Mapped {len(measures)} / {len(timings)} measure boxes across {len(svg_paths)} pages.")
        if len(measures) != len(timings):
            raise RuntimeError(f"Measure mismatch: SVG={len(measures)}, MusicXML={len(timings)}")

        # Render high-res page PNGs
        print("Rendering SVG pages via Chromium...")
        page_imgs = rasterize_svgs(svg_paths, cache_dir, scale=1.0)

        # Pre-build crisp base canvas for each unique (page_idx, sys_idx)
        sys_canvases: dict[tuple[int, int], tuple[Image.Image, dict]] = {}
        for mb in measures:
            key = (mb.page_idx, mb.sys_idx)
            if key not in sys_canvases:
                pad_top = 85.0
                pad_bot = 85.0
                crop_svg = (mb.sys_x0, mb.y0 - pad_top, mb.sys_x1, mb.y1 + pad_bot)
                sys_canvases[key] = build_system_canvas(page_imgs[mb.page_idx], vb_sizes[mb.page_idx], crop_svg)

    total_main_frames = int(round(total_audio_sec * args.fps))
    with_cards = not args.no_intro_outro
    intro_frames = int(round(INTRO_SEC * args.fps)) if with_cards else 0
    outro_frames = int(round(OUTRO_SEC * args.fps)) if with_cards else 0
    total_frames = intro_frames + total_main_frames + outro_frames

    ff = imageio_ffmpeg.get_ffmpeg_exe()
    tmp_dir_obj = tempfile.TemporaryDirectory()
    tmp_dir = Path(tmp_dir_obj.name)

    if with_cards:
        intro_wav = tmp_dir / "intro_jingle.wav"
        synth_intro_jingle_wav(intro_wav, duration_sec=INTRO_SEC, style=args.jingle)
        cmd = [
            ff,
            "-y",
            "-f", "rawvideo",
            "-vcodec", "rawvideo",
            "-pix_fmt", "rgb24",
            "-s", f"{W}x{H}",
            "-r", str(args.fps),
            "-i", "-",
            "-i", str(intro_wav),
            "-i", str(audio_path),
            "-f", "lavfi", "-t", f"{OUTRO_SEC:.3f}", "-i", f"anullsrc=r={SAMPLE_RATE}:cl=stereo",
            "-filter_complex",
            (
                f"[1:a]aresample={SAMPLE_RATE},aformat=sample_fmts=fltp:channel_layouts=stereo[a0];"
                f"[2:a]aresample={SAMPLE_RATE},aformat=sample_fmts=fltp:channel_layouts=stereo[a1];"
                f"[3:a]aformat=sample_fmts=fltp:channel_layouts=stereo[a2];"
                "[a0][a1][a2]concat=n=3:v=0:a=1[aout]"
            ),
            "-map", "0:v",
            "-map", "[aout]",
            "-c:v", "libx264",
            "-preset", "veryfast",
            "-crf", "20",
            "-pix_fmt", "yuv420p",
            "-c:a", "aac",
            "-b:a", "192k",
            "-shortest",
            str(out_path),
        ]
    else:
        cmd = [
            ff,
            "-y",
            "-f", "rawvideo",
            "-vcodec", "rawvideo",
            "-pix_fmt", "rgb24",
            "-s", f"{W}x{H}",
            "-r", str(args.fps),
            "-i", "-",
            "-i", str(audio_path),
            "-c:v", "libx264",
            "-preset", "veryfast",
            "-crf", "20",
            "-pix_fmt", "yuv420p",
            "-c:a", "aac",
            "-b:a", "192k",
            "-shortest",
            str(out_path),
        ]
    print(f"Encoding {total_frames} frames ({args.fps} fps, intro/outro={'ON' if with_cards else 'OFF'}) -> {out_path} ...")
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    assert proc.stdin is not None

    def find_measure(t: float) -> MeasureBox:
        for mb in measures:
            if t < mb.end_sec:
                return mb
        return measures[-1]

    if args.mode == "scroll":
        anchor_x = int(view_w * 0.32)
        max_cam_x = max(0, strip_img.width - view_w)
        staff_sy0 = int(round((measures[0].y0 - crop_y0) * strip_scale)) - 14
        staff_sy1 = int(round((measures[0].y1 - crop_y0) * strip_scale)) + 14
        staff_sy0 = max(0, staff_sy0)
        staff_sy1 = min(view_h, staff_sy1)
        strip_arr = np.asarray(strip_img)
        scroll_base_arr = np.asarray(scroll_base)
        accent_rgb_u16 = np.array(ACCENT, dtype=np.uint16)

        # Precompute smoothed camera trajectory (eliminates bar-width speed jumps + subpixel jitter)
        raw_cams = np.zeros(total_main_frames, dtype=np.float64)
        for fi_m in range(total_main_frames):
            t_m = fi_m / args.fps
            mb_m = find_measure(t_m)
            pm = min(1.0, max(0.0, (t_m - mb_m.start_sec) / max(0.001, mb_m.end_sec - mb_m.start_sec)))
            c_px = ((mb_m.x0 - crop_x0) + (mb_m.x1 - mb_m.x0) * pm) * strip_scale
            raw_cams[fi_m] = np.clip(c_px - anchor_x, 0.0, float(max_cam_x))

        sigma = max(1.0, 1.5 * args.fps)
        half_w = int(round(3.0 * sigma))
        kx = np.arange(-half_w, half_w + 1, dtype=np.float64)
        kernel = np.exp(-0.5 * (kx / sigma) ** 2)
        kernel /= kernel.sum()
        padded = np.pad(raw_cams, (half_w, half_w), mode="edge")
        smooth_cams = np.convolve(padded, kernel, mode="valid")
        smooth_cams = np.clip(np.maximum.accumulate(smooth_cams), 0.0, float(max_cam_x))
    else:
        # Pre-draw static header/footer + measure highlight cache (huge speedup: no per-frame alpha_composite)
        frame_cache_by_measure: dict[int, tuple[Image.Image, float, float, float, float]] = {}
        for mb in measures:
            base, mp = sys_canvases[(mb.page_idx, mb.sys_idx)]
            sx0 = mp["dest_x"] + (mb.x0 - mp["cx0"]) * mp["scale_x"]
            sx1 = mp["dest_x"] + (mb.x1 - mp["cx0"]) * mp["scale_x"]
            sy0 = mp["dest_y"] + (mb.y0 - mp["cy0"]) * mp["scale_y"] - 14
            sy1 = mp["dest_y"] + (mb.y1 - mp["cy0"]) * mp["scale_y"] + 14

            ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
            od = ImageDraw.Draw(ov)
            od.rectangle([sx0, sy0, sx1, sy1], fill=ACCENT_FILL)
            m_img = Image.alpha_composite(base.convert("RGBA"), ov).convert("RGB")
            md = ImageDraw.Draw(m_img)

            # Static Header
            md.rectangle([0, 0, W, HEADER_H], fill=CARD_BG)
            md.line([0, HEADER_H, W, HEADER_H], fill=LINE_COLOR, width=2)
            md.text((48, 18), title, font=font_title, fill=INK)
            md.text((48, 66), args.subtitle, font=font_sub, fill=INK_MUTED)
            meta_txt = f"{mb.measure_num} / {len(measures)}小節   |   ♩= {int(round(bpm))}"
            bbox = md.textbbox((0, 0), meta_txt, font=font_meta)
            md.text((W - 48 - (bbox[2] - bbox[0]), 36), meta_txt, font=font_meta, fill=ACCENT)

            # Static Footer frame + brand
            md.rectangle([0, H - FOOTER_H, W, H], fill=CARD_BG)
            md.line([0, H - FOOTER_H, W, H - FOOTER_H], fill=LINE_COLOR, width=2)
            bar_x0, bar_x1 = 48, W - 290
            bar_y = H - FOOTER_H // 2
            md.rounded_rectangle([bar_x0, bar_y - 4, bar_x1, bar_y + 4], radius=4, fill=LINE_COLOR)
            brand = "オトトキ"
            bb = md.textbbox((0, 0), brand, font=font_foot)
            md.text((W - 48 - (bb[2] - bb[0]), bar_y - 12), brand, font=font_foot, fill=INK_MUTED)

            frame_cache_by_measure[mb.measure_num] = (m_img, sx0, sx1, sy0, sy1)

    bar_x0, bar_x1 = 48, W - 290
    bar_y = H - FOOTER_H // 2
    total_time_str = fmt_time(total_audio_sec)

    def render_main_frame(fi_main: int) -> Image.Image:
        t = fi_main / args.fps
        mb = find_measure(t)
        prog_m = min(1.0, max(0.0, (t - mb.start_sec) / max(0.001, mb.end_sec - mb.start_sec)))

        if args.mode == "scroll":
            mb_px0 = (mb.x0 - crop_x0) * strip_scale
            mb_px1 = (mb.x1 - crop_x0) * strip_scale
            cur_px = mb_px0 + (mb_px1 - mb_px0) * prog_m
            cam_x = float(smooth_cams[min(fi_main, len(smooth_cams) - 1)])

            # Fast numpy uint16 subpixel horizontal slice
            cam_xi = int(math.floor(cam_x))
            w1 = int(round((cam_x - cam_xi) * 256))
            w0 = 256 - w1
            if cam_xi + view_w + 1 <= strip_arr.shape[1]:
                a = strip_arr[:, cam_xi : cam_xi + view_w]
                b = strip_arr[:, cam_xi + 1 : cam_xi + view_w + 1]
                sv = ((a.astype(np.uint16) * w0 + b.astype(np.uint16) * w1) >> 8).astype(np.uint8)
            else:
                x_s = max(0, strip_arr.shape[1] - view_w)
                sv = strip_arr[:, x_s : x_s + view_w].copy()

            hx0 = max(0, int(round(mb_px0 - cam_x)))
            hx1 = min(view_w, int(round(mb_px1 - cam_x)))
            if hx1 > hx0 and staff_sy1 > staff_sy0:
                reg = sv[staff_sy0:staff_sy1, hx0:hx1].astype(np.uint16)
                sv[staff_sy0:staff_sy1, hx0:hx1] = ((reg * 228 + accent_rgb_u16 * 28) >> 8).astype(np.uint8)

            frame_arr = scroll_base_arr.copy()
            frame_arr[dest_y : dest_y + view_h, dest_x : dest_x + view_w] = sv
            frame = Image.fromarray(frame_arr)
            d = ImageDraw.Draw(frame)

            # Header measure counter
            meta_txt = f"{mb.measure_num} / {len(measures)}小節   |   ♩= {int(round(bpm))}"
            bbox = d.textbbox((0, 0), meta_txt, font=font_meta)
            d.text((W - 48 - (bbox[2] - bbox[0]), 36), meta_txt, font=font_meta, fill=ACCENT)

            # Playhead cursor
            px = dest_x + (cur_px - cam_x)
            px = max(dest_x, min(dest_x + view_w, px))
            d.rectangle([px - 2, dest_y + staff_sy0 - 4, px + 2, dest_y + staff_sy1 + 4], fill=ACCENT)
        else:
            m_img, sx0, sx1, sy0, sy1 = frame_cache_by_measure[mb.measure_num]
            frame = m_img.copy()
            d = ImageDraw.Draw(frame)
            px = sx0 + (sx1 - sx0) * prog_m
            d.rectangle([px - 2, sy0 - 4, px + 2, sy1 + 4], fill=ACCENT)

        overall_prog = min(1.0, max(0.0, t / total_audio_sec))
        fill_x = bar_x0 + (bar_x1 - bar_x0) * overall_prog
        d.rounded_rectangle([bar_x0, bar_y - 4, max(bar_x0 + 6, fill_x), bar_y + 4], radius=4, fill=ACCENT)
        d.text((bar_x1 + 24, bar_y - 12), f"{fmt_time(t)} / {total_time_str}", font=font_foot, fill=INK)
        return frame

    if with_cards:
        blank_bg = Image.new("RGB", (W, H), BG_COLOR)
        intro_card = build_intro_card(title, args.subtitle, bpm)
        outro_card = build_outro_card()
        first_main = render_main_frame(0)
        last_main = render_main_frame(max(0, total_main_frames - 1))

        fade_in_f = max(1, int(round(0.4 * args.fps)))
        xfade_f = max(1, int(round(0.5 * args.fps)))
        fade_out_f = max(1, int(round(0.4 * args.fps)))

        for i in range(intro_frames):
            if i < fade_in_f:
                frame = Image.blend(blank_bg, intro_card, i / fade_in_f)
            elif i >= intro_frames - xfade_f:
                alpha = (i - (intro_frames - xfade_f)) / xfade_f
                frame = Image.blend(intro_card, first_main, alpha)
            else:
                frame = intro_card
            proc.stdin.write(frame.tobytes())

    for fi in range(total_main_frames):
        frame = render_main_frame(fi)
        proc.stdin.write(frame.tobytes())

        if fi % (args.fps * 20) == 0:
            overall_prog = min(1.0, max(0.0, (fi / args.fps) / total_audio_sec))
            print(f"  progress: {fi}/{total_main_frames} frames ({overall_prog * 100:.0f}%)")

    if with_cards:
        for i in range(outro_frames):
            if i < xfade_f:
                frame = Image.blend(last_main, outro_card, i / xfade_f)
            elif i >= outro_frames - fade_out_f:
                alpha = (i - (outro_frames - fade_out_f)) / fade_out_f
                frame = Image.blend(outro_card, blank_bg, alpha)
            else:
                frame = outro_card
            proc.stdin.write(frame.tobytes())

    proc.stdin.close()
    ret = proc.wait()
    tmp_dir_obj.cleanup()
    if ret != 0:
        raise RuntimeError(f"ffmpeg exited with code {ret}")
    size_mb = out_path.stat().st_size / (1024 * 1024)
    print(f"DONE: {out_path} ({size_mb:.2f} MB)")


if __name__ == "__main__":
    main()
