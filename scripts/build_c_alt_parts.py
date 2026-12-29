"""
オトトキ — 看板10曲（特殊管入り四重奏）用 C管代替パート（Flute 3 / Flute 4 in C）一括生成スクリプト

wind-band-educator & orchestrator-classical-pro 監修ルール:
  1. 全パートを実音 MIDI に正規化 (Alto: -5, Bass: -12)
  2. 小節単位で Fl.4 (旧Bass) >= C4 (推奨 D4 以上) かつ Fl.4 <= Fl.3 となるよう最適オクターブ探索
  3. 声部交差（6/4和音化）を回避し、Fl.3 <= Fl.2 を優先
  4. 曲別例外ルール:
     - 空虚五度・完全5度（荒城の月・さくらさくら）: Bass+12 時は Alto も +12 して完全5度関係を維持
     - Altoソロ（冬景色 m.29-44 / 埴生の宿 m.41-48 / 赤とんぼ m.13-20）: Fl.3 を G4-G5 帯に置き Fl.4 が下に留まる
     - カノン導入（冬景色 m.1-8）: Bass・Alto とも +12 して段差維持
  5. 出力: scores/ensembles/alt_c/<slug>_c_alt.musicxml （C管 Fl.3 & Fl.4 2段組代替パート譜）
"""

from __future__ import annotations

import copy
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ENS_DIR = ROOT / "scores" / "ensembles"
ALT_DIR = ENS_DIR / "alt_c"

NOTE_TO_PC = {
    "C": 0, "C#": 1, "Db": 1, "D": 2, "D#": 3, "Eb": 3,
    "E": 4, "Fb": 4, "E#": 5, "F": 5, "F#": 6, "Gb": 6,
    "G": 7, "G#": 8, "Ab": 8, "A": 9, "A#": 10, "Bb": 10,
    "B": 11, "Cb": 11, "B#": 0,
}
FLAT_SPELL = ["C", "Db", "D", "Eb", "E", "F", "Gb", "G", "Ab", "A", "Bb", "B"]
SHARP_SPELL = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]

SONG_TITLES = {
    "001_haru_ga_kita_flute_quartet": "春が来た",
    "018_furusato_flute_quartet": "故郷",
    "042_kojo_no_tsuki_flute_quartet": "荒城の月",
    "041_hana_flute_quartet": "花",
    "016_fuyugeshiki_flute_quartet": "冬景色",
    "084_hanyu_no_yado_flute_quartet": "埴生の宿",
    "068_hamabe_no_uta_flute_quartet": "浜辺の歌",
    "048_akatombo_flute_quartet": "赤とんぼ",
    "101_amazing_grace_flute_quartet": "アメイジング・グレイス",
    "086_sakura_sakura_flute_quartet": "さくらさくら",
}


def note_to_midi(note_el: ET.Element) -> int | None:
    p = note_el.find("pitch")
    if p is None:
        return None
    st = p.findtext("step")
    oc = int(p.findtext("octave"))
    al = int(p.findtext("alter") or 0)
    return (oc + 1) * 12 + NOTE_TO_PC[st] + al


def set_note_midi(note_el: ET.Element, midi: int, use_flat: bool) -> None:
    p = note_el.find("pitch")
    if p is None:
        return
    nm = (FLAT_SPELL if use_flat else SHARP_SPELL)[midi % 12]
    octv = midi // 12 - 1
    step = nm[0]
    alter = -1 if (len(nm) == 2 and nm[1] == "b") else (1 if (len(nm) == 2 and nm[1] == "#") else 0)
    p.find("step").text = step
    al_el = p.find("alter")
    if alter != 0:
        if al_el is None:
            al_el = ET.SubElement(p, "alter")
        al_el.text = str(alter)
    elif al_el is not None:
        p.remove(al_el)
    p.find("octave").text = str(octv)


def is_solo_bar(slug: str, mnum: int) -> bool:
    if slug == "016_fuyugeshiki_flute_quartet" and 29 <= mnum <= 44:
        return True
    if slug == "084_hanyu_no_yado_flute_quartet" and 41 <= mnum <= 48:
        return True
    if slug == "048_akatombo_flute_quartet" and 13 <= mnum <= 20:
        return True
    return False


def choose_octave_shifts(
    slug: str,
    mnum: int,
    fl2_midis: list[int],
    alto_sound: list[int],
    bass_sound: list[int],
) -> tuple[int, int]:
    """Return (alto_shift_semitones, bass_shift_semitones) from sounding pitches."""
    # Exception 1: Fuyugeshiki canon intro (m.1-8)
    if slug == "016_fuyugeshiki_flute_quartet" and 1 <= mnum <= 8:
        return 12, 12
    # Exception 2: Open fifths pieces -> keep 5th spacing above Bass
    if slug in ("042_kojo_no_tsuki_flute_quartet", "086_sakura_sakura_flute_quartet"):
        b_min = min(bass_sound) if bass_sound else 60
        b_sh = 12 if b_min < 60 else 0
        a_min = min(alto_sound) if alto_sound else 67
        a_sh = 12 if (b_sh == 12 or a_min < 62) else 0
        return a_sh, b_sh

    fl2_min = min(fl2_midis) if fl2_midis else 72
    best = (0, 12)
    best_score = 10**9

    # Candidate shifts: 0 or +12 (or +24 if bass is very low)
    b_cands = [0, 12] if (bass_sound and min(bass_sound) >= 60) else [12, 24]
    a_cands = [0, 12]

    for b_sh in b_cands:
        b_vals = [m + b_sh for m in bass_sound]
        if b_vals and min(b_vals) < 60:  # hard limit: Fl.4 >= C4 (60)
            continue
        for a_sh in a_cands:
            a_vals = [m + a_sh for m in alto_sound]
            if a_vals and min(a_vals) < 60:  # hard limit: Fl.3 >= C4 (60)
                continue

            score = 0
            # Penalize C4 (60) & C#4 (61) in Fl.4 so beginners aren't forced on lowest notes
            for m in b_vals:
                if m < 62:
                    score += 8
                if m > 79:  # > G5 gets too high for Fl.4
                    score += 20
            # Penalize voice crossing (Fl.4 > Fl.3 -> 6/4 inversion risk!)
            if b_vals and a_vals and min(a_vals) < min(b_vals):
                score += 100
            if b_vals and a_vals and max(b_vals) > min(a_vals):
                score += 35
            # Penalize Fl.3 going too high (> C6=84) or colliding above Fl.2
            if a_vals:
                if max(a_vals) > 84:
                    score += 30
                if not is_solo_bar(slug, mnum) and max(a_vals) > fl2_min + 2:
                    score += 10
            # Alto solo bars: keep Fl.3 in singing G4-G5 (67-79) and well above Fl.4
            if is_solo_bar(slug, mnum) and a_vals:
                if min(a_vals) < 67:
                    score += 25
                if b_vals and min(a_vals) <= max(b_vals):
                    score += 80

            if score < best_score:
                best_score = score
                best = (a_sh, b_sh)
    return best


def convert_to_c_alt(src_xml: Path, out_xml: Path) -> dict:
    slug = src_xml.stem
    tree = ET.parse(src_xml)
    root = tree.getroot()

    # Update title/subtitle
    wt = root.find(".//work-title")
    ja_title = SONG_TITLES.get(slug, slug)
    if wt is not None:
        wt.text = f"{ja_title} — C管代替パート譜（Flute 3 / Flute 4 in C）"
    for cw in root.findall(".//credit-words"):
        if cw.text and "（フルート四重奏）" in cw.text:
            cw.text = f"{ja_title}（C管代替パート譜：Fl.3 / Fl.4）"
        elif cw.text and "/" in cw.text and ("編曲" in cw.text or "アレンジ" in cw.text):
            cw.text = "特殊管（Alto / Bass）がない場合に普通のCフルートで吹ける代替パート譜"

    # Keep only P3 (renamed Flute 3 in C) and P4 (renamed Flute 4 in C) in part-list
    plist = root.find("part-list")
    p3_sp = plist.find("score-part[@id='P3']")
    p4_sp = plist.find("score-part[@id='P4']")
    for child in list(plist):
        plist.remove(child)
    grp_start = ET.Element("part-group", {"type": "start", "number": "1"})
    ET.SubElement(grp_start, "group-symbol").text = "bracket"
    ET.SubElement(grp_start, "group-barline").text = "yes"
    plist.append(grp_start)

    p3_sp.find("part-name").text = "Flute 3 (in C / Alto代替)"
    p3_sp.find("part-abbreviation").text = "Fl. 3"
    p3_sp.find("score-instrument/instrument-name").text = "Flute"
    p3_sp.find("score-instrument/instrument-sound").text = "wind.flutes.flute"
    p4_sp.find("part-name").text = "Flute 4 (in C / Bass代替)"
    p4_sp.find("part-abbreviation").text = "Fl. 4"
    p4_sp.find("score-instrument/instrument-name").text = "Flute"
    p4_sp.find("score-instrument/instrument-sound").text = "wind.flutes.flute"
    plist.append(p3_sp)
    plist.append(p4_sp)
    plist.append(ET.Element("part-group", {"type": "stop", "number": "1"}))

    p1 = root.find("part[@id='P1']")
    p2 = root.find("part[@id='P2']")
    p3 = root.find("part[@id='P3']")
    p4 = root.find("part[@id='P4']")

    p1_ms = p1.findall("measure")
    p2_ms = p2.findall("measure")
    p3_ms = p3.findall("measure")
    p4_ms = p4.findall("measure")

    cur_fifths = 0
    crossings = 0
    p3_all, p4_all = [], []

    for idx in range(len(p3_ms)):
        m1, m2, m3, m4 = p1_ms[idx], p2_ms[idx], p3_ms[idx], p4_ms[idx]
        mnum = idx + 1

        # Concert key from P1 (same as C tube!)
        f_el = m1.find(".//attributes/key/fifths")
        if f_el is not None:
            cur_fifths = int(f_el.text)
            # Copy concert key & tempo/rehearsal cleanly to P3/P4
            for pm in (m3, m4):
                kf = pm.find(".//attributes/key/fifths")
                if kf is not None:
                    kf.text = str(cur_fifths)
                tr = pm.find(".//attributes/transpose")
                if tr is not None:
                    pm.find(".//attributes").remove(tr)

        # Copy tempo/rehearsal from P1 to P3 if missing on P3
        for dir_el in m1.findall("direction"):
            if dir_el.find(".//metronome") is not None or dir_el.find(".//rehearsal") is not None:
                # avoid duplicates if P3 already has rehearsal
                has_reh = m3.find(".//rehearsal") is not None
                has_met = m3.find(".//metronome") is not None
                if (dir_el.find(".//rehearsal") is not None and not has_reh) or (dir_el.find(".//metronome") is not None and not has_met):
                    m3.insert(0, copy.deepcopy(dir_el))

        use_flat = cur_fifths < 0
        fl2_midis = [note_to_midi(n) for n in m2.findall("note") if note_to_midi(n) is not None]
        alto_sound = [note_to_midi(n) - 5 for n in m3.findall("note") if note_to_midi(n) is not None]
        bass_sound = [note_to_midi(n) - 12 for n in m4.findall("note") if note_to_midi(n) is not None]

        a_sh, b_sh = choose_octave_shifts(slug, mnum, fl2_midis, alto_sound, bass_sound)

        m3_vals, m4_vals = [], []
        for n in m3.findall("note"):
            sm = note_to_midi(n)
            if sm is not None:
                nm = (sm - 5) + a_sh
                set_note_midi(n, nm, use_flat)
                m3_vals.append(nm)
                p3_all.append(nm)
        for n in m4.findall("note"):
            sm = note_to_midi(n)
            if sm is not None:
                nm = (sm - 12) + b_sh
                set_note_midi(n, nm, use_flat)
                m4_vals.append(nm)
                p4_all.append(nm)
        if m3_vals and m4_vals and min(m3_vals) < min(m4_vals):
            crossings += 1

    # Remove P1 and P2 from <score-partwise>, keep P3 and P4
    root.remove(p1)
    root.remove(p2)

    out_xml.parent.mkdir(parents=True, exist_ok=True)
    tree.write(out_xml, encoding="utf-8", xml_declaration=True)
    return {
        "slug": slug,
        "bars": len(p3_ms),
        "fl3_min": min(p3_all), "fl3_max": max(p3_all),
        "fl4_min": min(p4_all), "fl4_max": max(p4_all),
        "crossings": crossings,
    }


def main() -> None:
    ALT_DIR.mkdir(parents=True, exist_ok=True)
    for xml_path in sorted(ENS_DIR.glob("*_flute_quartet.musicxml")):
        out_xml = ALT_DIR / f"{xml_path.stem}_c_alt.musicxml"
        info = convert_to_c_alt(xml_path, out_xml)
        print(
            f"ALT_C_OK {info['slug']:<34} bars={info['bars']:<2} "
            f"Fl3=[{info['fl3_min']}..{info['fl3_max']}] "
            f"Fl4=[{info['fl4_min']}..{info['fl4_max']}] "
            f"crossings={info['crossings']}"
        )


if __name__ == "__main__":
    main()
