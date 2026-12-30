"""
Build web-ready wide.svg assets and inject wideScore metadata into js/ensembles-data.js.
Reuses videos/_cache/<slug>/wide/page-1.svg (or generates if missing).
"""

from __future__ import annotations

import json
import re
import shutil
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from render_ensemble_video import (  # noqa: E402
    ENSEMBLES_DIR,
    ROOT_DIR,
    export_wide_svg,
    extract_systems_from_svg,
    parse_musicxml_timing,
    parse_path_bbox,
)

ENSEMBLES_JS = ROOT_DIR / "js" / "ensembles-data.js"
CACHE_ROOT = ROOT_DIR / "videos" / "_cache"
PAGES_ROOT = ENSEMBLES_DIR / "pages"


def compute_wide_meta(slug: str) -> dict:
    xml_path = ENSEMBLES_DIR / f"{slug}.musicxml"
    timings, _ = parse_musicxml_timing(xml_path)
    cache_dir = CACHE_ROOT / slug
    wide_svg = export_wide_svg(xml_path, cache_dir, len(timings))

    dest_dir = PAGES_ROOT / slug
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest_svg = dest_dir / "wide.svg"
    shutil.copy2(wide_svg, dest_svg)

    vb_size, systems = extract_systems_from_svg(wide_svg)
    assert len(systems) == 1, f"{slug}: expected 1 system, got {len(systems)}"
    sys_info = systems[0]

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

    bar_xs = list(sys_info["bar_xs"])
    if len(bar_xs) >= 2 and sys_info["first_note_x"] is not None:
        bar_xs[0] = max(bar_xs[0] + 10.0, min(sys_info["first_note_x"], bar_xs[1] - 40.0))

    assert len(bar_xs) - 1 == len(timings), f"{slug}: bar count {len(bar_xs)-1} != timings {len(timings)}"

    return {
        "svg": f"scores/ensembles/pages/{slug}/wide.svg",
        "vb": [round(crop_x0, 1), round(crop_y0, 1), round(crop_x1 - crop_x0, 1), round(crop_y1 - crop_y0, 1)],
        "staffY": [round(sys_info["y0"], 1), round(sys_info["y1"], 1)],
        "barXs": [round(x, 1) for x in bar_xs],
        "timings": [[round(t0, 3), round(t1, 3)] for t0, t1 in timings],
    }


def main() -> None:
    text = ENSEMBLES_JS.read_text(encoding="utf-8")
    slugs = re.findall(r'^\s*id:\s*"([^"]+)"', text, re.MULTILINE)
    print(f"Found {len(slugs)} ensembles in {ENSEMBLES_JS.name}")

    for slug in slugs:
        meta = compute_wide_meta(slug)
        wide_json = json.dumps(meta, ensure_ascii=False)
        # Replace existing wideScore line or insert right before systems:
        pattern_existing = rf'(^\s*id:\s*"{re.escape(slug)}"[\s\S]*?^\s*wideScore:\s*).*?(,?\s*\n)'
        if re.search(pattern_existing, text, re.MULTILINE):
            text = re.sub(
                pattern_existing,
                lambda m: f"{m.group(1)}{wide_json}{m.group(2)}",
                text,
                count=1,
                flags=re.MULTILINE,
            )
        else:
            pattern_insert = rf'(^\s*id:\s*"{re.escape(slug)}"[\s\S]*?)(^\s*systems:\s*)'
            text = re.sub(
                pattern_insert,
                lambda m: f"{m.group(1)}    wideScore: {wide_json},\n{m.group(2)}",
                text,
                count=1,
                flags=re.MULTILINE,
            )
        print(f"  OK: {slug} ({len(meta['timings'])} bars)")

    ENSEMBLES_JS.write_text(text, encoding="utf-8")
    print("Updated js/ensembles-data.js")


if __name__ == "__main__":
    main()
