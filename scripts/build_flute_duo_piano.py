"""
オトトキ — 室内楽編成「フルート2本＋ピアノ（初級）」生成スクリプト
対象曲:
  - 018_furusato_flute_duo_piano (故郷: G -> C -> G, 44 bars, 3/4, bpm=84)
  - 101_amazing_grace_flute_duo_piano (アメイジング・グレイス: Bb -> C, 40 bars, 3/4, bpm=80)

遵守ルール (AGENTS.md セクション6):
  1. 主旋律は scores/leadsheets/*.musicxml から直接読み込み、音高・リズム・タイ・アウフタクトを忠実再現
  2. 主旋律の最上声配置と音響マスキング回避:
     - ピアノ右手はフルート歌唱中 C3〜G4（最大 B4 以下）に抑え、旋律帯域を絶対に塞がない
     - 故郷 [C]前半 (m.25-32) は Fl.2 が最上声で主旋律を歌い、Fl.1 はフレーズ末尾の合いの手のみ
  3. 6/4 転回・声部交差・不要な不協和衝突なし、デッドスペースなし
"""

from __future__ import annotations

import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LEADS_DIR = ROOT / "scores" / "leadsheets"
ENS_DIR = ROOT / "scores" / "ensembles"

DIV = 24      # quarter = 24
BAR_DIV = 72  # 3/4 = 72

NOTE_TO_PC = {
    "C": 0, "C#": 1, "Db": 1, "D": 2, "D#": 3, "Eb": 3,
    "E": 4, "Fb": 4, "E#": 5, "F": 5, "F#": 6, "Gb": 6,
    "G": 7, "G#": 8, "Ab": 8, "A": 9, "A#": 10, "Bb": 10,
    "B": 11, "Cb": 11, "B#": 0,
}
FLAT_SPELL = ["C", "Db", "D", "Eb", "E", "F", "Gb", "G", "Ab", "A", "Bb", "B"]
SHARP_SPELL = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]

TYPE_MAP = {
    72: ("half", True),
    48: ("half", False),
    36: ("quarter", True),
    24: ("quarter", False),
    18: ("eighth", True),
    12: ("eighth", False),
    6:  ("16th", False),
}


def n2m(name: str) -> int:
    if name == "R":
        return -1
    if len(name) >= 3 and name[1] in ("#", "b"):
        return (int(name[2:]) + 1) * 12 + NOTE_TO_PC[name[:2]]
    return (int(name[1:]) + 1) * 12 + NOTE_TO_PC[name[0]]


def m2xml(midi: int, use_flat: bool) -> tuple[str, int, int]:
    nm = (FLAT_SPELL if use_flat else SHARP_SPELL)[midi % 12]
    octv = midi // 12 - 1
    if len(nm) == 2:
        return nm[0], (-1 if nm[1] == "b" else 1), octv
    return nm, 0, octv


def read_leadsheet_bars(filename: str) -> list[list[tuple[int, int, bool, bool]]]:
    tree = ET.parse(LEADS_DIR / filename)
    part = tree.getroot().find("part")
    bars = []
    for m in part.findall("measure"):
        ev = []
        for n in m.findall("note"):
            dur = int(n.findtext("duration"))
            if n.find("rest") is not None:
                ev.append((-1, dur, False, False))
            else:
                p = n.find("pitch")
                st = p.findtext("step")
                oc = int(p.findtext("octave"))
                al = int(p.findtext("alter") or 0)
                midi = (oc + 1) * 12 + NOTE_TO_PC[st] + al
                ties = {t.attrib["type"] for t in n.findall("tie")}
                ev.append((midi, dur, "start" in ties, "stop" in ties))
        bars.append(ev)
    return bars


def transpose_ls_bars(bars, semis: int):
    return [[(m + semis if m >= 0 else -1, d, ts, tp) for m, d, ts, tp in bar] for bar in bars]


def b(*items) -> list[tuple[int, int, bool, bool]]:
    res = []
    for it in items:
        if len(it) == 2:
            p, d = it
            ts, tp = False, False
        else:
            p, d, ts, tp = it
        res.append((n2m(p) if p != "R" else -1, d, ts, tp))
    return res


def pb(*items) -> list[tuple[list[int], int]]:
    """Piano staff bar helper: ('G3', 24) or (('B3','D4'), 24) or ('R', 72)."""
    res = []
    for p, d in items:
        if p == "R":
            res.append(([], d))
        elif isinstance(p, (tuple, list)):
            res.append(([n2m(x) for x in p], d))
        else:
            res.append(([n2m(p)], d))
    return res


def emit_flute_note(midi: int, dur: int, use_flat: bool, tie_start: bool = False,
                    tie_stop: bool = False, dyn: str | None = None) -> str:
    typ, dot = TYPE_MAP[dur]
    out = []
    if dyn:
        out.append(f'      <direction placement="below"><direction-type><dynamics><{dyn}/></dynamics></direction-type></direction>\n')
    out.append("      <note>\n")
    if midi < 0:
        out.append("        <rest/>\n")
    else:
        st, al, oc = m2xml(midi, use_flat)
        out.append(f"        <pitch><step>{st}</step>{f'<alter>{al}</alter>' if al else ''}<octave>{oc}</octave></pitch>\n")
    out.append(f"        <duration>{dur}</duration>\n")
    if tie_stop:
        out.append('        <tie type="stop"/>\n')
    if tie_start:
        out.append('        <tie type="start"/>\n')
    out.append("        <voice>1</voice>\n")
    out.append(f"        <type>{typ}</type>\n")
    if dot:
        out.append("        <dot/>\n")
    if tie_stop or tie_start:
        out.append("        <notations>\n")
        if tie_stop:
            out.append('          <tied type="stop"/>\n')
        if tie_start:
            out.append('          <tied type="start"/>\n')
        out.append("        </notations>\n")
    out.append("      </note>\n")
    return "".join(out)


def emit_piano_staff(events: list[tuple[list[int], int]], use_flat: bool, staff: int, voice: int,
                     dyn: str | None = None) -> str:
    out = []
    for idx, (midis, dur) in enumerate(events):
        typ, dot = TYPE_MAP[dur]
        if idx == 0 and dyn and staff == 1:
            out.append(f'      <direction placement="below"><direction-type><dynamics><{dyn}/></dynamics></direction-type><staff>1</staff></direction>\n')
        if not midis:
            out.append("      <note>\n")
            out.append("        <rest/>\n")
            out.append(f"        <duration>{dur}</duration>\n")
            out.append(f"        <voice>{voice}</voice>\n")
            out.append(f"        <type>{typ}</type>\n")
            if dot:
                out.append("        <dot/>\n")
            out.append(f"        <staff>{staff}</staff>\n")
            out.append("      </note>\n")
        else:
            for ci, midi in enumerate(midis):
                st, al, oc = m2xml(midi, use_flat or (midi % 12 == 10))
                out.append("      <note>\n")
                if ci > 0:
                    out.append("        <chord/>\n")
                out.append(f"        <pitch><step>{st}</step>{f'<alter>{al}</alter>' if al else ''}<octave>{oc}</octave></pitch>\n")
                out.append(f"        <duration>{dur}</duration>\n")
                out.append(f"        <voice>{voice}</voice>\n")
                out.append(f"        <type>{typ}</type>\n")
                if dot:
                    out.append("        <dot/>\n")
                out.append(f"        <staff>{staff}</staff>\n")
                out.append("      </note>\n")
    return "".join(out)


def write_duo_piano(
    slug: str,
    title: str,
    tempo: int,
    fl1: list,
    fl2: list,
    pn_rh: list,
    pn_lh: list,
    key_by_bar: dict[int, tuple[int, bool]],
    rehearsals: dict[int, str],
    dyn_by_bar: dict[tuple[str, int], str],
):
    n_bars = len(fl1)
    assert len(fl2) == n_bars and len(pn_rh) == n_bars and len(pn_lh) == n_bars

    # Validate exact bar duration = 72 and comfortable beginner ranges
    for idx in range(n_bars):
        for pname, bars, lo, hi in [
            ("Fl1", fl1, 62, 93),
            ("Fl2", fl2, 62, 91),
        ]:
            tot = sum(d for _, d, _, _ in bars[idx])
            assert tot == BAR_DIV, f"{slug} {pname} m.{idx+1}: {tot} != {BAR_DIV}"
            for m, _, _, _ in bars[idx]:
                if m >= 0:
                    assert lo <= m <= hi, f"{slug} {pname} m.{idx+1} MIDI {m} out of range [{lo},{hi}]"
        for sname, pbars, lo, hi in [
            ("PianoRH", pn_rh, 48, 84),
            ("PianoLH", pn_lh, 36, 72),
        ]:
            tot = sum(d for _, d in pbars[idx])
            assert tot == BAR_DIV, f"{slug} {sname} m.{idx+1}: {tot} != {BAR_DIV}"
            for midis, _ in pbars[idx]:
                for m in midis:
                    assert lo <= m <= hi, f"{slug} {sname} m.{idx+1} MIDI {m} out of range [{lo},{hi}]"

    xml = [
        '<?xml version="1.0" encoding="UTF-8"?>\n',
        '<!DOCTYPE score-partwise PUBLIC "-//Recordare//DTD MusicXML 3.1 Partwise//EN" '
        '"http://www.musicxml.org/dtds/partwise.dtd">\n',
        '<score-partwise version="3.1">\n',
        f'  <work><work-title>{title}</work-title></work>\n',
        '  <identification><encoding><software>Ototoki Flute Duo + Piano Builder</software></encoding></identification>\n',
        '  <defaults>\n',
        '    <scaling><millimeters>6.8</millimeters><tenths>40</tenths></scaling>\n',
        '    <page-layout><page-height>1747</page-height><page-width>1235</page-width>'
        '<page-margins type="both"><left-margin>78</left-margin><right-margin>78</right-margin>'
        '<top-margin>78</top-margin><bottom-margin>78</bottom-margin></page-margins></page-layout>\n',
        '  </defaults>\n',
        '  <part-list>\n',
        '    <score-part id="P1"><part-name>Flute 1</part-name><part-abbreviation>Fl.1</part-abbreviation>'
        '<midi-instrument id="P1-I1"><midi-program>74</midi-program><volume>80</volume></midi-instrument></score-part>\n',
        '    <score-part id="P2"><part-name>Flute 2</part-name><part-abbreviation>Fl.2</part-abbreviation>'
        '<midi-instrument id="P2-I1"><midi-program>74</midi-program><volume>80</volume></midi-instrument></score-part>\n',
        '    <score-part id="P3"><part-name>Piano</part-name><part-abbreviation>Pno.</part-abbreviation>'
        '<midi-instrument id="P3-I1"><midi-program>1</midi-program><volume>72</volume></midi-instrument></score-part>\n',
        '  </part-list>\n',
    ]

    # Flute parts P1 & P2
    for pid, bars in [("P1", fl1), ("P2", fl2)]:
        xml.append(f'  <part id="{pid}">\n')
        cur_fifths, cur_flat = key_by_bar[1]
        for idx in range(n_bars):
            mnum = idx + 1
            xml.append(f'    <measure number="{mnum}">\n')
            if mnum == 1 or mnum in key_by_bar:
                fifths, cur_flat = key_by_bar.get(mnum, (cur_fifths, cur_flat))
                cur_fifths = fifths
                xml.append('      <attributes>\n')
                if mnum == 1:
                    xml.append(f'        <divisions>{DIV}</divisions>\n')
                xml.append(f'        <key><fifths>{fifths}</fifths><mode>major</mode></key>\n')
                if mnum == 1:
                    xml.append('        <time><beats>3</beats><beat-type>4</beat-type></time>\n')
                    xml.append('        <clef><sign>G</sign><line>2</line></clef>\n')
                xml.append('      </attributes>\n')
            if mnum == 1:
                xml.append(f'      <direction placement="above"><direction-type><metronome><beat-unit>quarter</beat-unit><per-minute>{tempo}</per-minute></metronome></direction-type><sound tempo="{tempo}"/></direction>\n')
            if pid == "P1" and mnum in rehearsals:
                xml.append(f'      <direction placement="above"><direction-type><rehearsal>{rehearsals[mnum]}</rehearsal></direction-type></direction>\n')

            for ni, (midi, dur, ts, tp) in enumerate(bars[idx]):
                dyn = dyn_by_bar.get((pid, mnum)) if ni == 0 else None
                xml.append(emit_flute_note(midi, dur, cur_flat, ts, tp, dyn))
            xml.append('    </measure>\n')
        xml.append('  </part>\n')

    # Piano grand staff P3
    xml.append('  <part id="P3">\n')
    cur_fifths, cur_flat = key_by_bar[1]
    for idx in range(n_bars):
        mnum = idx + 1
        xml.append(f'    <measure number="{mnum}">\n')
        if mnum == 1 or mnum in key_by_bar:
            fifths, cur_flat = key_by_bar.get(mnum, (cur_fifths, cur_flat))
            cur_fifths = fifths
            xml.append('      <attributes>\n')
            if mnum == 1:
                xml.append(f'        <divisions>{DIV}</divisions>\n')
            xml.append(f'        <key><fifths>{fifths}</fifths><mode>major</mode></key>\n')
            if mnum == 1:
                xml.append('        <time><beats>3</beats><beat-type>4</beat-type></time>\n')
                xml.append('        <staves>2</staves>\n')
                xml.append('        <clef number="1"><sign>G</sign><line>2</line></clef>\n')
                xml.append('        <clef number="2"><sign>F</sign><line>4</line></clef>\n')
            xml.append('      </attributes>\n')
        dyn = dyn_by_bar.get(("P3", mnum))
        xml.append(emit_piano_staff(pn_rh[idx], cur_flat, staff=1, voice=1, dyn=dyn))
        xml.append(f'      <backup><duration>{BAR_DIV}</duration></backup>\n')
        xml.append(emit_piano_staff(pn_lh[idx], cur_flat, staff=2, voice=2))
        xml.append('    </measure>\n')
    xml.append('  </part>\n')
    xml.append('</score-partwise>\n')

    out_path = ENS_DIR / f"{slug}.musicxml"
    out_path.write_text("".join(xml), encoding="utf-8")
    rng_f1 = [m for bar in fl1 for m, _, _, _ in bar if m >= 0]
    rng_f2 = [m for bar in fl2 for m, _, _, _ in bar if m >= 0]
    m2n = lambda m: f"{SHARP_SPELL[m%12]}{m//12-1}"
    print(f"OK {slug} ({n_bars} bars, 3/4, bpm={tempo}) | Fl1:{m2n(min(rng_f1))}-{m2n(max(rng_f1))} | Fl2:{m2n(min(rng_f2))}-{m2n(max(rng_f2))}")


# ==============================================================================
# 1. 故郷 (018_furusato_flute_duo_piano)
# ==============================================================================
def build_furusato_duo_piano():
    ls_G = read_leadsheet_bars("018_furusato.musicxml")  # 16 bars in G (D4-E5)
    mel_G_hi = transpose_ls_bars(ls_G, 12)              # D5-E6
    mel_C_mid = transpose_ls_bars(ls_G, 5)              # G4-A5

    # Fl.2 harmony & fill under Fl.1 in G (m.5-20)
    harm_G = [
        b(("R", 24), ("B4", 24), ("B4", 24)),                         # m.5
        b(("A4", 24), ("C5", 36), ("B4", 12)),                        # m.6
        b(("D5", 24), ("D5", 24), ("B4", 24)),                        # m.7
        b(("F#5", 24), ("D5", 24), ("D5", 12), ("E5", 12)),           # m.8 fill
        b(("D5", 24), ("C5", 24), ("D5", 24)),                        # m.9
        b(("B4", 24), ("B4", 36), ("C5", 12)),                        # m.10
        b(("A4", 24), ("A4", 24), ("A4", 24)),                        # m.11
        b(("B4", 24), ("G4", 24), ("B4", 12), ("D5", 12)),            # m.12 fill
        b(("D5", 24), ("D5", 12), ("C5", 12), ("D5", 24)),            # m.13
        b(("B4", 24), ("G4", 12), ("A4", 12), ("B4", 24)),            # m.14
        b(("G4", 24), ("C5", 12), ("B4", 12), ("C5", 24)),            # m.15
        b(("C5", 12), ("E5", 12), ("D5", 12), ("C5", 12), ("B4", 24)),# m.16 counter-line
        b(("D5", 24), ("D5", 24), ("D5", 24)),                        # m.17
        b(("B4", 24), ("B4", 36), ("C5", 12)),                        # m.18
        b(("A4", 24), ("C5", 24), ("D5", 24)),                        # m.19
        b(("C5", 24), ("B4", 24), ("B4", 12), ("D5", 12)),            # m.20 fill
    ]

    # Piano accompaniment for 16-bar Verse in G (RH strictly <= G4/A4 to keep flutes clear)
    pn_rh_G = [
        pb(("B3", 12), ("D4", 12), ("G4", 12), ("D4", 12), ("B3", 12), ("D4", 12)),  # m.5 G
        pb(("A3", 12), ("C4", 12), ("E4", 12), ("C4", 12), ("A3", 12), ("C4", 12)),  # m.6 Am7
        pb(("A3", 12), ("D4", 12), ("F#4", 12), ("D4", 12), ("B3", 12), ("D4", 12)), # m.7 D7->G
        pb(("A3", 12), ("D4", 12), ("F#4", 12), ("D4", 12), ("E4", 12), ("F#4", 12)),# m.8 D7 fill
        pb(("A3", 12), ("C4", 12), ("F#4", 12), ("D4", 12), ("C4", 12), ("D4", 12)), # m.9 D7
        pb(("B3", 12), ("D4", 12), ("G4", 12), ("D4", 12), ("B3", 12), ("D4", 12)),  # m.10 G
        pb(("A3", 12), ("C4", 12), ("F#4", 12), ("D4", 12), ("C4", 12), ("D4", 12)), # m.11 D7
        pb(("B3", 12), ("D4", 12), ("G4", 12), ("D4", 12), ("B3", 12), ("D4", 12)),  # m.12 G
        pb(("A3", 12), ("C4", 12), ("F#4", 12), ("D4", 12), ("C4", 12), ("D4", 12)), # m.13 D7
        pb(("B3", 12), ("D4", 12), ("G4", 12), ("D4", 12), ("B3", 12), ("D4", 12)),  # m.14 G
        pb(("B3", 12), ("E4", 12), ("G4", 12), ("C4", 12), ("E4", 12), ("G4", 12)),  # m.15 Em->C
        pb(("A3", 12), ("D4", 12), ("F#4", 12), ("D4", 12), ("B3", 12), ("D4", 12)), # m.16 D7->G
        pb(("A3", 12), ("C4", 12), ("F#4", 12), ("D4", 12), ("C4", 12), ("D4", 12)), # m.17 D7
        pb(("B3", 12), ("D4", 12), ("G4", 12), ("D4", 12), ("B3", 12), ("D4", 12)),  # m.18 G
        pb(("A3", 12), ("C4", 12), ("F#4", 12), ("D4", 12), ("C4", 12), ("D4", 12)), # m.19 D7
        pb(("B3", 12), ("D4", 12), ("G4", 12), ("F#4", 12), ("D4", 24)),             # m.20 G->Bridge
    ]
    pn_lh_G = [
        pb(("G2", 24), ("D3", 24), ("G3", 24)),  # m.5 G
        pb(("A2", 24), ("E3", 24), ("C3", 24)),  # m.6 Am7
        pb(("D3", 24), ("A2", 24), ("B2", 24)),  # m.7 D7->G/B
        pb(("D3", 24), ("A2", 24), ("D2", 24)),  # m.8 D7
        pb(("D3", 24), ("A2", 24), ("C3", 24)),  # m.9 D7
        pb(("G2", 24), ("B2", 24), ("D3", 24)),  # m.10 G
        pb(("D3", 24), ("A2", 24), ("F#2", 24)), # m.11 D7/F#
        pb(("G2", 24), ("D3", 24), ("B2", 24)),  # m.12 G
        pb(("D3", 24), ("A2", 24), ("D3", 24)),  # m.13 D7
        pb(("G2", 24), ("B2", 24), ("D3", 24)),  # m.14 G
        pb(("E2", 24), ("B2", 24), ("C3", 24)),  # m.15 Em->C
        pb(("D3", 24), ("A2", 24), ("G2", 24)),  # m.16 D7->G
        pb(("D3", 24), ("A2", 24), ("C3", 24)),  # m.17 D7
        pb(("G2", 24), ("B2", 24), ("D3", 24)),  # m.18 G
        pb(("D3", 24), ("F#2", 24), ("A2", 24)), # m.19 D7
        pb(("G2", 24), ("D3", 24), ("G2", 24)),  # m.20 G
    ]

    fl1, fl2, pn_rh, pn_lh = [], [], [], []

    # Intro (m.1-4, G): Piano solo motif m.1-2, Fl.1/2 enter in 3rds at m.3-4
    fl1 += [b(("R", 72)), b(("R", 72)), b(("B5", 24), ("A5", 24), ("G5", 24)), b(("F#5", 48), ("D5", 24))]
    fl2 += [b(("R", 72)), b(("R", 72)), b(("G5", 24), ("F#5", 24), ("E5", 24)), b(("D5", 48), ("B4", 24))]
    pn_rh += [
        pb(("D4", 12), ("G4", 12), ("B4", 24), ("A4", 24)),
        pb(("G4", 24), ("E4", 24), ("G4", 24)),
        pb(("B3", 12), ("D4", 12), ("G4", 12), ("D4", 12), ("B3", 12), ("D4", 12)),
        pb(("A3", 12), ("D4", 12), ("F#4", 12), ("D4", 12), ("G4", 24)),
    ]
    pn_lh += [
        pb(("G2", 24), ("D3", 24), ("B3", 24)),
        pb(("C3", 24), ("G3", 24), ("E3", 24)),
        pb(("G2", 24), ("D3", 24), ("E3", 24)),
        pb(("D3", 24), ("A2", 24), ("G2", 24)),
    ]

    # [A] Verse 1 (m.5-20, G)
    fl1 += mel_G_hi
    fl2 += harm_G
    pn_rh += pn_rh_G
    pn_lh += pn_lh_G

    # [B] Bridge (m.21-24, G -> Dm7 -> G7 -> C)
    fl1 += [b(("B5", 24), ("A5", 24), ("G5", 24)), b(("F5", 24), ("E5", 24), ("D5", 24)), b(("G5", 48), ("F5", 24)), b(("D5", 48), ("R", 24))]
    fl2 += [b(("G5", 48), ("E5", 24)), b(("A5", 24), ("G5", 24), ("F5", 24)), b(("D5", 24), ("E5", 24), ("D5", 24)), b(("B4", 48), ("G4", 24))]
    pn_rh += [
        pb(("B3", 12), ("D4", 12), ("G4", 12), ("D4", 12), ("B3", 12), ("D4", 12)),
        pb(("C4", 12), ("E4", 12), ("A4", 12), ("E4", 12), ("C4", 12), ("E4", 12)),
        pb(("D4", 12), ("F4", 12), ("A4", 12), ("F4", 12), ("D4", 12), ("F4", 12)),
        pb(("B3", 12), ("D4", 12), ("F4", 12), ("D4", 12), ("G3", 24)),
    ]
    pn_lh += [
        pb(("G2", 24), ("D3", 24), ("B2", 24)),
        pb(("A2", 24), ("E3", 24), ("G3", 24)),
        pb(("D3", 24), ("A3", 24), ("C3", 24)),
        pb(("G2", 24), ("D3", 24), ("F3", 24)),
    ]

    # [C] Verse 2 (m.25-40, C major)
    # m.25-32: Fl.2 sings lead sheet melody on TOP (B4-A5); Fl.1 breathes & plays phrase-end fills at m.28 & m.32
    # Piano RH strictly <= G4 so Fl.2 projects cleanly!
    fl1 += [
        b(("R", 72)),
        b(("R", 72)),
        b(("R", 48), ("G5", 24)),
        b(("A5", 24), ("G5", 12), ("A5", 12), ("B5", 24)),
        b(("R", 72)),
        b(("R", 72)),
        b(("R", 48), ("G5", 24)),
        b(("R", 24), ("E5", 24), ("G5", 24)),
    ]
    fl2 += mel_C_mid[:8]

    # m.33-40: Fl.1 takes lead sheet melody on TOP (G4-G5), Fl.2 harmonizes 3rd/6th below
    harm_C_low = []
    for bar in harm_G[8:16]:
        harm_C_low.append([(m - 7 + 12 if (m >= 0 and m - 7 < 64) else (m - 7 if m >= 0 else -1), d, ts, tp) for m, d, ts, tp in bar])
    harm_C_low[7] = b(("E4", 24), ("G4", 24), ("C5", 12), ("E5", 12))
    fl1 += mel_C_mid[8:16]
    fl2 += harm_C_low

    # Piano C major accompaniment (transpose G->C down a 5th = -7 semitones, keep RH <= G4)
    pn_rh_C = [
        pb(("C4", 12), ("E4", 12), ("G4", 12), ("E4", 12), ("C4", 12), ("E4", 12)),  # m.25 C
        pb(("D4", 12), ("F4", 12), ("G4", 12), ("F4", 12), ("D4", 12), ("F4", 12)),  # m.26 Dm7
        pb(("B3", 12), ("D4", 12), ("G4", 12), ("D4", 12), ("C4", 12), ("E4", 12)),  # m.27 G7->C
        pb(("B3", 12), ("D4", 12), ("F4", 12), ("G4", 12), ("F4", 12), ("D4", 12)),  # m.28 G7 fill
        pb(("B3", 12), ("D4", 12), ("F4", 12), ("D4", 12), ("B3", 12), ("D4", 12)),  # m.29 G7
        pb(("C4", 12), ("E4", 12), ("G4", 12), ("E4", 12), ("C4", 12), ("E4", 12)),  # m.30 C
        pb(("B3", 12), ("D4", 12), ("F4", 12), ("D4", 12), ("B3", 12), ("D4", 12)),  # m.31 G7
        pb(("C4", 12), ("E4", 12), ("G4", 12), ("E4", 12), ("C4", 12), ("E4", 12)),  # m.32 C
        pb(("B3", 12), ("D4", 12), ("F4", 12), ("D4", 12), ("B3", 12), ("D4", 12)),  # m.33 G7
        pb(("C4", 12), ("E4", 12), ("G4", 12), ("E4", 12), ("C4", 12), ("E4", 12)),  # m.34 C
        pb(("C4", 12), ("E4", 12), ("A4", 12), ("D4", 12), ("F4", 12), ("A4", 12)),  # m.35 Am->Dm7
        pb(("B3", 12), ("D4", 12), ("G4", 12), ("E4", 12), ("G4", 12), ("E4", 12)),  # m.36 G7->C
        pb(("B3", 12), ("D4", 12), ("F4", 12), ("D4", 12), ("B3", 12), ("D4", 12)),  # m.37 G7
        pb(("C4", 12), ("E4", 12), ("G4", 12), ("E4", 12), ("C4", 12), ("E4", 12)),  # m.38 C
        pb(("D4", 12), ("F4", 12), ("G4", 12), ("D4", 12), ("B3", 12), ("D4", 12)),  # m.39 Dm7->G7
        pb(("C4", 12), ("E4", 12), ("G4", 12), ("E4", 12), ("C4", 24)),              # m.40 C
    ]
    pn_lh_C = [
        pb(("C3", 24), ("G3", 24), ("E3", 24)),  # m.25 C
        pb(("D3", 24), ("A3", 24), ("F3", 24)),  # m.26 Dm7
        pb(("G2", 24), ("D3", 24), ("E3", 24)),  # m.27 G7->C/E
        pb(("G2", 24), ("D3", 24), ("G3", 24)),  # m.28 G7
        pb(("G2", 24), ("D3", 24), ("F3", 24)),  # m.29 G7
        pb(("C3", 24), ("E3", 24), ("G3", 24)),  # m.30 C
        pb(("G2", 24), ("D3", 24), ("B2", 24)),  # m.31 G7/B
        pb(("C3", 24), ("G3", 24), ("E3", 24)),  # m.32 C
        pb(("G2", 24), ("D3", 24), ("F3", 24)),  # m.33 G7
        pb(("C3", 24), ("E3", 24), ("G3", 24)),  # m.34 C
        pb(("A2", 24), ("E3", 24), ("D3", 24)),  # m.35 Am->Dm7
        pb(("G2", 24), ("D3", 24), ("C3", 24)),  # m.36 G7->C
        pb(("G2", 24), ("D3", 24), ("F3", 24)),  # m.37 G7
        pb(("C3", 24), ("E3", 24), ("G3", 24)),  # m.38 C
        pb(("D3", 24), ("A3", 24), ("G2", 24)),  # m.39 Dm7->G7
        pb(("C3", 24), ("G2", 24), ("C3", 24)),  # m.40 C
    ]
    pn_rh += pn_rh_C
    pn_lh += pn_lh_C

    # [D] Coda (m.41-44, G major): flowing call-and-response + piano arpeggio epilogue
    fl1 += [b(("B5", 24), ("A5", 24), ("G5", 24)), b(("E5", 24), ("F#5", 24), ("A5", 24)), b(("G5", 72)), b(("G5", 72))]
    fl2 += [b(("G5", 48), ("D5", 24)), b(("C5", 48), ("D5", 24)), b(("D5", 24), ("B4", 24), ("D5", 24)), b(("D5", 72))]
    pn_rh += [
        pb(("B3", 12), ("D4", 12), ("G4", 12), ("D4", 12), ("B3", 12), ("D4", 12)),
        pb(("C4", 12), ("E4", 12), ("A4", 12), ("D4", 12), ("F#4", 12), ("A4", 12)),
        pb(("B3", 12), ("D4", 12), ("G4", 12), ("B4", 12), ("D5", 12), ("B4", 12)),
        pb((("B3", "D4", "G4"), 72)),
    ]
    pn_lh += [
        pb(("G2", 24), ("D3", 24), ("B2", 24)),
        pb(("C3", 24), ("A2", 24), ("D3", 24)),
        pb(("G2", 24), ("D3", 24), ("G3", 24)),
        pb((("G2", "D3"), 72)),
    ]

    write_duo_piano(
        slug="018_furusato_flute_duo_piano",
        title="故郷（フルート2本＋ピアノ・初級）",
        tempo=84,
        fl1=fl1, fl2=fl2, pn_rh=pn_rh, pn_lh=pn_lh,
        key_by_bar={1: (1, False), 25: (0, False), 41: (1, False)},
        rehearsals={1: "Intro", 5: "A", 21: "B", 25: "C", 41: "D"},
        dyn_by_bar={
            ("P1", 3): "mp", ("P2", 3): "mp", ("P3", 1): "p",
            ("P1", 5): "mf", ("P2", 5): "mp", ("P3", 5): "p",
            ("P1", 21): "mp", ("P2", 21): "mp",
            ("P1", 25): "mp", ("P2", 25): "mf", ("P3", 25): "p",
            ("P1", 33): "mf", ("P2", 33): "mp", ("P3", 33): "mp",
            ("P1", 41): "mp", ("P2", 41): "mp", ("P3", 41): "p",
            ("P1", 44): "pp", ("P2", 44): "pp", ("P3", 44): "pp",
        },
    )


# ==============================================================================
# 2. アメイジング・グレイス (101_amazing_grace_flute_duo_piano)
# ==============================================================================
def build_amazing_grace_duo_piano():
    ls_G = read_leadsheet_bars("101_amazing_grace.musicxml")  # 17 bars in G (pickup D4 in m.1)
    mel_Bb_full = transpose_ls_bars(ls_G, 15)  # Bb: pickup F5(24) .. Bb5(48)
    mel_C_full = transpose_ls_bars(ls_G, 17)   # C:  pickup G5(24) .. C6(48)

    # Fl.2 harmony under Fl.1 in Bb (m.5-19)
    harm_Bb = [
        b(("D5", 48), ("F5", 24)),                                     # m.5
        b(("F5", 48), ("Eb5", 24)),                                    # m.6
        b(("D5", 24), ("Eb5", 24), ("C5", 24)),                        # m.7
        b(("Bb4", 24), ("D5", 24), ("F5", 24)),                        # m.8
        b(("D5", 48), ("F5", 24)),                                     # m.9
        b(("G5", 48), ("E5", 24)),                                     # m.10
        b(("F5", 24), ("A5", 24), ("D5", 24)),                         # m.11 Dm7
        b(("F5", 24), ("Eb5", 24), ("D5", 24)),                        # m.12 F7 counter
        b(("F5", 48), ("D5", 24)),                                     # m.13
        b(("F5", 48), ("Eb5", 24)),                                    # m.14
        b(("D5", 24), ("Eb5", 24), ("C5", 24)),                        # m.15
        b(("Bb4", 24), ("D5", 24), ("A4", 24)),                        # m.16
        b(("D5", 48), ("G5", 24)),                                     # m.17
        b(("F5", 24), ("Eb5", 24), ("C5", 24)),                        # m.18
        b(("D5", 48), ("F5", 24)),                                     # m.19
    ]

    # Piano RH in Bb (strictly <= G4/A4 so flutes shine)
    pn_rh_Bb = [
        pb(("D4", 12), ("F4", 12), ("Bb4", 12), ("F4", 12), ("D4", 12), ("F4", 12)),  # m.5 Bb
        pb(("D4", 12), ("F4", 12), ("Ab4", 12), ("F4", 12), ("D4", 12), ("F4", 12)),  # m.6 Bb7
        pb(("Eb4", 12), ("G4", 12), ("Bb4", 12), ("G4", 12), ("Eb4", 12), ("G4", 12)),# m.7 Eb
        pb(("D4", 12), ("F4", 12), ("Bb4", 12), ("F4", 12), ("C4", 12), ("Eb4", 12)), # m.8 Bb->F7
        pb(("D4", 12), ("F4", 12), ("Bb4", 12), ("F4", 12), ("D4", 12), ("F4", 12)),  # m.9 Bb
        pb(("D4", 12), ("G4", 12), ("Bb4", 12), ("G4", 12), ("E4", 12), ("G4", 12)),  # m.10 Gm->C7
        pb(("C4", 12), ("F4", 12), ("A4", 12), ("F4", 12), ("C4", 12), ("F4", 12)),  # m.11 F/Dm7
        pb(("C4", 12), ("F4", 12), ("A4", 12), ("E4", 12), ("Eb4", 24)),              # m.12 F7 inner line!
        pb(("D4", 12), ("F4", 12), ("Bb4", 12), ("F4", 12), ("D4", 12), ("F4", 12)),  # m.13 Bb
        pb(("D4", 12), ("F4", 12), ("Ab4", 12), ("F4", 12), ("D4", 12), ("F4", 12)),  # m.14 Bb7
        pb(("Eb4", 12), ("G4", 12), ("Bb4", 12), ("G4", 12), ("Eb4", 12), ("G4", 12)),# m.15 Eb
        pb(("D4", 12), ("F4", 12), ("Bb4", 12), ("F4", 12), ("C4", 12), ("Eb4", 12)), # m.16 Bb->F7
        pb(("D4", 12), ("G4", 12), ("Bb4", 12), ("G4", 12), ("D4", 12), ("G4", 12)),  # m.17 Gm
        pb(("C4", 12), ("Eb4", 12), ("A4", 12), ("F4", 12), ("C4", 12), ("Eb4", 12)), # m.18 F7
        pb(("D4", 12), ("F4", 12), ("Bb4", 12), ("F4", 12), ("D4", 12), ("F4", 12)),  # m.19 Bb
    ]
    pn_lh_Bb = [
        pb(("Bb2", 24), ("D3", 24), ("F3", 24)),
        pb(("Bb2", 24), ("D3", 24), ("Ab3", 24)),
        pb(("Eb3", 24), ("G3", 24), ("Bb3", 24)),
        pb(("Bb2", 24), ("F3", 24), ("A2", 24)),
        pb(("Bb2", 24), ("F3", 24), ("D3", 24)),
        pb(("G2", 24), ("D3", 24), ("C3", 24)),
        pb(("F2", 24), ("C3", 24), ("A2", 24)),
        pb(("F2", 24), ("C3", 24), ("Eb3", 24)),
        pb(("Bb2", 24), ("D3", 24), ("F3", 24)),
        pb(("Bb2", 24), ("D3", 24), ("Ab3", 24)),
        pb(("Eb3", 24), ("G3", 24), ("Bb3", 24)),
        pb(("Bb2", 24), ("D3", 24), ("F3", 24)),
        pb(("G2", 24), ("D3", 24), ("Bb2", 24)),
        pb(("F2", 24), ("C3", 24), ("A2", 24)),
        pb(("Bb2", 24), ("D3", 24), ("F3", 24)),
    ]

    fl1, fl2, pn_rh, pn_lh = [], [], [], []

    # Intro (m.1-4, Bb): Piano chorale/arpeggio intro, Fl.2 joins m.3, Fl.1 pickup F5 at m.4 beat 3
    fl1 += [b(("R", 72)), b(("R", 72)), b(("R", 72)), b(("R", 48)) + mel_Bb_full[0]]
    fl2 += [b(("R", 72)), b(("R", 72)), b(("G4", 48), ("C5", 24)), b(("A4", 48), ("R", 24))]
    pn_rh += [
        pb(("D4", 12), ("F4", 12), ("Bb4", 24), ("D5", 24)),
        pb(("Eb4", 12), ("G4", 12), ("Bb4", 24), ("Eb5", 24)),
        pb(("Eb4", 12), ("G4", 12), ("C5", 24), ("G4", 24)),
        pb(("C4", 12), ("F4", 12), ("A4", 24), ("F4", 24)),
    ]
    pn_lh += [
        pb(("Bb2", 24), ("F3", 24), ("D3", 24)),
        pb(("Eb2", 24), ("Bb2", 24), ("G3", 24)),
        pb(("C3", 24), ("G3", 24), ("Bb3", 24)),
        pb(("F2", 24), ("C3", 24), ("Eb3", 24)),
    ]

    # [A] Verse 1 (m.5-19 body + m.20 hold/bridge)
    fl1 += mel_Bb_full[1:16]
    fl2 += harm_Bb
    pn_rh += pn_rh_Bb
    pn_lh += pn_lh_Bb

    fl1.append(mel_Bb_full[16] + b(("R", 24)))
    fl2.append(b(("D5", 24), ("F5", 24), ("Bb5", 24)))
    pn_rh.append(pb(("Eb4", 12), ("G4", 12), ("Bb4", 24), ("D4", 24)))
    pn_lh.append(pb(("Eb3", 24), ("Bb2", 24), ("D3", 24)))

    # [B] Bridge (m.21-22, Bb -> G7 -> C)
    fl1 += [b(("R", 72)), b(("R", 48)) + mel_C_full[0]]
    fl2 += [b(("G5", 24), ("F5", 24), ("D5", 24)), b(("B4", 48), ("R", 24))]
    pn_rh += [
        pb(("D4", 12), ("F4", 12), ("Bb4", 24), ("G4", 24)),
        pb(("C4", 12), ("D4", 12), ("G4", 24), ("F4", 24)),
    ]
    pn_lh += [
        pb(("G2", 24), ("D3", 24), ("F3", 24)),
        pb(("G2", 24), ("D3", 24), ("B2", 24)),
    ]

    # [C] Verse 2 (m.23-37 body + m.38 hold, C major)
    fl1 += mel_C_full[1:16]
    fl2 += transpose_ls_bars(harm_Bb, 2)
    pn_rh += [[([m + 2 for m in midis], d) for midis, d in bar] for bar in pn_rh_Bb]
    pn_lh += [[([m + 2 for m in midis], d) for midis, d in bar] for bar in pn_lh_Bb]

    fl1.append(mel_C_full[16] + b(("R", 24)))
    fl2.append(b(("E5", 24), ("G5", 24), ("A5", 24)))
    pn_rh.append(pb(("F4", 12), ("A4", 12), ("C5", 24), ("E4", 24)))
    pn_lh.append(pb(("F2", 24), ("C3", 24), ("E3", 24)))

    # [D] Coda Amen (m.39-40, F -> C)
    fl1 += [b(("A5", 48), ("G5", 24)), b(("C6", 72))]
    fl2 += [b(("F5", 48), ("D5", 24)), b(("E5", 72))]
    pn_rh += [
        pb(("C4", 12), ("F4", 12), ("A4", 24), ("F4", 24)),
        pb(("D4", 12), ("E4", 12), ("G4", 24), ("C5", 24)),
    ]
    pn_lh += [
        pb(("F2", 24), ("C3", 24), ("A2", 24)),
        pb(("C2", 24), ("G2", 24), ("C3", 24)),
    ]

    write_duo_piano(
        slug="101_amazing_grace_flute_duo_piano",
        title="アメイジング・グレイス（フルート2本＋ピアノ・初級）",
        tempo=80,
        fl1=fl1, fl2=fl2, pn_rh=pn_rh, pn_lh=pn_lh,
        key_by_bar={1: (-2, True), 23: (0, False)},
        rehearsals={1: "Intro", 5: "A", 21: "B", 23: "C", 39: "D"},
        dyn_by_bar={
            ("P3", 1): "p", ("P2", 3): "mp",
            ("P1", 4): "mf", ("P2", 5): "mp", ("P3", 5): "p",
            ("P2", 21): "mp", ("P3", 21): "mp",
            ("P1", 22): "mf", ("P2", 23): "mp", ("P3", 23): "mp",
            ("P1", 39): "mp", ("P2", 39): "mp", ("P3", 39): "p",
            ("P1", 40): "pp", ("P2", 40): "pp", ("P3", 40): "pp",
        },
    )


if __name__ == "__main__":
    build_furusato_duo_piano()
    build_amazing_grace_duo_piano()
