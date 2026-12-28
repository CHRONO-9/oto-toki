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
import re
import subprocess
import sys
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path

import imageio_ffmpeg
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
INK = (24, 24, 27)               # #18181b
INK_MUTED = (113, 113, 122)      # #71717a
ACCENT = (180, 83, 9)            # #b45309
ACCENT_FILL = (180, 83, 9, 26)
LINE_COLOR = (228, 228, 231)     # #e4e4e7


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
    tokens = re.findall(r"[MLmlZzHhVv]|[-+]?\d*\.?\d+(?:[eE][-+]?\d+)?", d)
    xs, ys = [], []
    cx = cy = 0.0
    cmd = None
    i = 0
    while i < len(tokens):
        t = tokens[i]
        if t in "MLmlZzHhVv":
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


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    parser = argparse.ArgumentParser(description="Render ensemble score-following MP4")
    parser.add_argument("slug", help="e.g. 001_haru_ga_kita_flute_quartet")
    parser.add_argument("--title", default=None, help="Japanese display title")
    parser.add_argument("--subtitle", default="フルート四重奏（Fl.1 / Fl.2 / Alto / Bass）")
    parser.add_argument("--fps", type=int, default=FPS)
    parser.add_argument("--audio", default="mix.mp3", help="Audio file inside audio/<slug>/")
    parser.add_argument("--out", type=Path, default=None)
    args = parser.parse_args()

    slug = args.slug
    xml_path = ENSEMBLES_DIR / f"{slug}.musicxml"
    audio_path = ENSEMBLES_DIR / "audio" / slug / args.audio
    svg_paths = sorted((ENSEMBLES_DIR / "pages" / slug).glob("page-*.svg"))
    assert xml_path.exists(), f"Missing {xml_path}"
    assert audio_path.exists(), f"Missing {audio_path}"
    assert svg_paths, f"No SVGs found for {slug}"

    title = args.title or slug
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    out_path = args.out or (OUT_DIR / f"{slug}_score.mp4")

    timings, bpm = parse_musicxml_timing(xml_path)
    total_audio_sec = get_audio_duration(audio_path)
    print(f"Song: {title} | Measures: {len(timings)} | BPM: {bpm:.0f} | Audio: {total_audio_sec:.2f}s | Music end: {timings[-1][1]:.2f}s")

    # Build measure boxes across all pages/systems
    measures: list[MeasureBox] = []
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
    cache_dir = ROOT_DIR / "videos" / "_cache" / slug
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

    font_title = load_font(38, bold=True)
    font_sub = load_font(22, bold=False)
    font_meta = load_font(26, bold=True)
    font_foot = load_font(20, bold=False)

    total_frames = int(round(total_audio_sec * args.fps))
    ff = imageio_ffmpeg.get_ffmpeg_exe()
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
    print(f"Encoding {total_frames} frames ({args.fps} fps) -> {out_path} ...")
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    assert proc.stdin is not None

    def find_measure(t: float) -> MeasureBox:
        for mb in measures:
            if t < mb.end_sec:
                return mb
        return measures[-1]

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
        meta_txt = f"M. {mb.measure_num:02d} / {len(measures)}   |   ♩= {int(round(bpm))}"
        bbox = md.textbbox((0, 0), meta_txt, font=font_meta)
        md.text((W - 48 - (bbox[2] - bbox[0]), 36), meta_txt, font=font_meta, fill=ACCENT)

        # Static Footer frame + brand
        md.rectangle([0, H - FOOTER_H, W, H], fill=CARD_BG)
        md.line([0, H - FOOTER_H, W, H - FOOTER_H], fill=LINE_COLOR, width=2)
        bar_x0, bar_x1 = 48, W - 260
        bar_y = H - FOOTER_H // 2
        md.rounded_rectangle([bar_x0, bar_y - 4, bar_x1, bar_y + 4], radius=4, fill=LINE_COLOR)
        brand = "オトトキ"
        bb = md.textbbox((0, 0), brand, font=font_foot)
        md.text((W - 48 - (bb[2] - bb[0]), bar_y - 12), brand, font=font_foot, fill=INK_MUTED)

        frame_cache_by_measure[mb.measure_num] = (m_img, sx0, sx1, sy0, sy1)

    bar_x0, bar_x1 = 48, W - 260
    bar_y = H - FOOTER_H // 2
    total_time_str = fmt_time(total_audio_sec)

    for fi in range(total_frames):
        t = fi / args.fps
        mb = find_measure(t)
        m_img, sx0, sx1, sy0, sy1 = frame_cache_by_measure[mb.measure_num]
        frame = m_img.copy()
        d = ImageDraw.Draw(frame)

        prog_m = min(1.0, max(0.0, (t - mb.start_sec) / max(0.001, mb.end_sec - mb.start_sec)))
        px = sx0 + (sx1 - sx0) * prog_m
        d.rectangle([px - 2, sy0 - 4, px + 2, sy1 + 4], fill=ACCENT)

        overall_prog = min(1.0, max(0.0, t / total_audio_sec))
        fill_x = bar_x0 + (bar_x1 - bar_x0) * overall_prog
        d.rounded_rectangle([bar_x0, bar_y - 4, max(bar_x0 + 6, fill_x), bar_y + 4], radius=4, fill=ACCENT)
        d.text((bar_x1 + 24, bar_y - 12), f"{fmt_time(t)} / {total_time_str}", font=font_foot, fill=INK)

        proc.stdin.write(frame.tobytes())

        if fi % (args.fps * 20) == 0:
            print(f"  progress: {fi}/{total_frames} frames ({overall_prog * 100:.0f}%)")

    proc.stdin.close()
    ret = proc.wait()
    if ret != 0:
        raise RuntimeError(f"ffmpeg exited with code {ret}")
    size_mb = out_path.stat().st_size / (1024 * 1024)
    print(f"DONE: {out_path} ({size_mb:.2f} MB)")


if __name__ == "__main__":
    main()
