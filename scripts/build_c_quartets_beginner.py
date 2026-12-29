"""
オトトキ — 基本編成「普通のフルート4本（C管×4・初級）」ゼロから再構築スクリプト

絶対ルール:
  1. 既存特殊管4重奏のアレンジは一切参考にしない
  2. 主旋律は必ず scores/leadsheets/018_furusato.musicxml / 101_amazing_grace.musicxml から
     プログラムで直接読み込み、音程・リズム・タイ・アウフタクトを100%正確に再現する
  3. デッドスペース（無意味な白玉放置）を作らない:
     主旋律がロングトーンや休符で止まる箇所は、対旋律(Fl.2)・リズム刻み/アルペジオ(Fl.3)・
     合いの手/ウォーキングベース(Fl.4)が音楽を途切れさせず繋ぐ（意図的な間を除く）
  4. 全パートC管実音記譜、初級向け音域 (D4〜G6 中心、C4連発回避)、6/4和音・声部交差ゼロ
"""

from __future__ import annotations

import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LEADS_DIR = ROOT / "scores" / "leadsheets"
ENS_DIR = ROOT / "scores" / "ensembles"

DIV = 24  # quarter = 24 divisions
BAR_DIV = 72  # 3/4 = 72 divisions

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


def m2name(midi: int, use_flat: bool) -> str:
    st, al, oc = m2xml(midi, use_flat)
    return f"{st}{'b' if al == -1 else '#' if al == 1 else ''}{oc}"


def read_leadsheet_bars(filename: str) -> list[list[tuple[int, int, bool, bool]]]:
    """Read lead sheet MusicXML bars as list of (midi_or_-1, dur, tie_start, tie_stop)."""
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


def transpose_ls_bars(bars: list[list[tuple[int, int, bool, bool]]], semis: int) -> list[list[tuple[int, int, bool, bool]]]:
    out = []
    for bar in bars:
        out.append([(m + semis if m >= 0 else -1, d, ts, tp) for m, d, ts, tp in bar])
    return out


def b(*items) -> list[tuple[int, int, bool, bool]]:
    """Helper for manual accompaniment bars: ('G4', 24) -> (midi, 24, False, False)."""
    res = []
    for it in items:
        if len(it) == 2:
            p, d = it
            ts, tp = False, False
        else:
            p, d, ts, tp = it
        res.append((n2m(p) if p != "R" else -1, d, ts, tp))
    return res


def emit_event(midi: int, dur: int, use_flat: bool, tie_start: bool = False,
               tie_stop: bool = False, dyn: str | None = None, breath: bool = False) -> str:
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
    if tie_stop and midi >= 0:
        out.append('        <tie type="stop"/>\n')
    if tie_start and midi >= 0:
        out.append('        <tie type="start"/>\n')
    out.append(f"        <voice>1</voice><type>{typ}</type>{'<dot/>' if dot else ''}\n")
    nots = []
    if tie_stop and midi >= 0:
        nots.append('<tied type="stop"/>')
    if tie_start and midi >= 0:
        nots.append('<tied type="start"/>')
    if breath and midi >= 0:
        nots.append('<articulations><breath-mark/></articulations>')
    if nots:
        out.append(f"        <notations>{''.join(nots)}</notations>\n")
    out.append("      </note>\n")
    return "".join(out)


def write_c_quartet(
    slug: str,
    title: str,
    subtitle: str,
    composer: str,
    lyricist: str,
    tempo: int,
    fl1: list[list[tuple[int, int, bool, bool]]],
    fl2: list[list[tuple[int, int, bool, bool]]],
    fl3: list[list[tuple[int, int, bool, bool]]],
    fl4: list[list[tuple[int, int, bool, bool]]],
    keys: dict[int, int],
    rehearsals: dict[int, str],
    dynamics: dict[int, str],
    use_flat_by_key: dict[int, bool],
    breath_bars: set[int],
) -> None:
    n_bars = len(fl1)
    assert len(fl2) == len(fl3) == len(fl4) == n_bars
    for idx in range(n_bars):
        for name, part in [("fl1", fl1), ("fl2", fl2), ("fl3", fl3), ("fl4", fl4)]:
            tot = sum(d for _, d, _, _ in part[idx])
            assert tot == BAR_DIV, f"{slug} {name} m.{idx+1}: {tot} != {BAR_DIV}"
            for m, _, _, _ in part[idx]:
                if m >= 0:
                    assert 60 <= m <= 93, f"{slug} {name} m.{idx+1} out of range MIDI {m}"

    def render_part(pid, bars, dyns, rehs, with_tempo=False):
        out = [f'  <part id="{pid}">\n']
        cur_flat = use_flat_by_key.get(keys[1], keys[1] < 0)
        for i, bar in enumerate(bars):
            mnum = i + 1
            out.append(f'    <measure number="{mnum}">\n')
            if mnum > 1 and (mnum - 1) % 4 == 0:
                out.append('      <print new-system="yes"/>\n')
            if mnum == 1:
                out.append(
                    f"      <attributes><divisions>{DIV}</divisions>"
                    f"<key><fifths>{keys[1]}</fifths><mode>major</mode></key>"
                    f"<time><beats>3</beats><beat-type>4</beat-type></time>"
                    f"<clef><sign>G</sign><line>2</line></clef></attributes>\n"
                )
                if with_tempo:
                    out.append(
                        f'      <direction placement="above"><direction-type><metronome>'
                        f'<beat-unit>quarter</beat-unit><per-minute>{tempo}</per-minute>'
                        f'</metronome></direction-type><sound tempo="{tempo}"/></direction>\n'
                    )
            elif mnum in keys:
                cur_flat = use_flat_by_key.get(keys[mnum], keys[mnum] < 0)
                out.append(f'      <attributes><key><fifths>{keys[mnum]}</fifths><mode>major</mode></key></attributes>\n')
            if mnum in rehs:
                out.append(
                    f'      <direction placement="above"><direction-type>'
                    f'<rehearsal font-weight="bold" font-size="12">{rehs[mnum]}</rehearsal>'
                    f'</direction-type></direction>\n'
                )
            dyn_m = dyns.get(mnum)
            for ei, (m, d, ts, tp) in enumerate(bar):
                is_br = (ei == len(bar) - 1) and (mnum in breath_bars) and (m >= 0) and (not ts)
                out.append(emit_event(m, d, cur_flat, ts, tp, dyn=dyn_m if ei == 0 else None, breath=is_br))
            if mnum == n_bars:
                out.append('      <barline location="right"><bar-style>light-heavy</bar-style></barline>\n')
            out.append("    </measure>\n")
        out.append("  </part>\n")
        return "".join(out)

    header = f"""<?xml version="1.0" encoding="utf-8"?>
<!DOCTYPE score-partwise PUBLIC "-//Recordare//DTD MusicXML 4.0 Partwise//EN" "http://www.musicxml.org/dtd/partwise.dtd">
<score-partwise version="4.0">
  <work><work-title>{title}</work-title></work>
  <identification>
    <creator type="composer">{composer}</creator>
    <creator type="lyricist">{lyricist}</creator>
    <rights>Public Domain (PD)</rights>
    <encoding><software>MusicXML C-Flute Quartet (LeadSheet Exact)</software></encoding>
  </identification>
  <defaults>
    <scaling><millimeters>5.0</millimeters><tenths>40</tenths></scaling>
    <page-layout>
      <page-height>1683.36</page-height><page-width>1190.88</page-width>
      <page-margins type="both"><left-margin>70</left-margin><right-margin>70</right-margin><top-margin>70</top-margin><bottom-margin>70</bottom-margin></page-margins>
    </page-layout>
  </defaults>
  <credit page="1"><credit-words default-x="595" default-y="1615" justify="center" valign="top" font-size="21" font-weight="bold">{title}</credit-words></credit>
  <credit page="1"><credit-words default-x="595" default-y="1576" justify="center" valign="top" font-size="10.5">{subtitle}</credit-words></credit>
  <credit page="1"><credit-words default-x="1120" default-y="1542" justify="right" valign="top" font-size="9.5">作曲: {composer}</credit-words></credit>
  <credit page="1"><credit-words default-x="70" default-y="1542" justify="left" valign="top" font-size="9.5">Public Domain (PD)</credit-words></credit>
  <part-list>
    <part-group type="start" number="1"><group-symbol>bracket</group-symbol><group-barline>yes</group-barline></part-group>
    <score-part id="P1"><part-name>Flute 1</part-name><part-abbreviation>Fl. 1</part-abbreviation><score-instrument id="P1-I1"><instrument-name>Flute</instrument-name><instrument-sound>wind.flutes.flute</instrument-sound></score-instrument><midi-instrument id="P1-I1"><midi-channel>1</midi-channel><midi-program>74</midi-program><volume>112</volume><pan>-30</pan></midi-instrument></score-part>
    <score-part id="P2"><part-name>Flute 2</part-name><part-abbreviation>Fl. 2</part-abbreviation><score-instrument id="P2-I1"><instrument-name>Flute</instrument-name><instrument-sound>wind.flutes.flute</instrument-sound></score-instrument><midi-instrument id="P2-I1"><midi-channel>2</midi-channel><midi-program>74</midi-program><volume>92</volume><pan>-10</pan></midi-instrument></score-part>
    <score-part id="P3"><part-name>Flute 3</part-name><part-abbreviation>Fl. 3</part-abbreviation><score-instrument id="P3-I1"><instrument-name>Flute</instrument-name><instrument-sound>wind.flutes.flute</instrument-sound></score-instrument><midi-instrument id="P3-I1"><midi-channel>3</midi-channel><midi-program>74</midi-program><volume>84</volume><pan>15</pan></midi-instrument></score-part>
    <score-part id="P4"><part-name>Flute 4</part-name><part-abbreviation>Fl. 4</part-abbreviation><score-instrument id="P4-I1"><instrument-name>Flute</instrument-name><instrument-sound>wind.flutes.flute</instrument-sound></score-instrument><midi-instrument id="P4-I1"><midi-channel>4</midi-channel><midi-program>74</midi-program><volume>82</volume><pan>30</pan></midi-instrument></score-part>
    <part-group type="stop" number="1"/>
  </part-list>
"""
    xml_text = (
        header
        + render_part("P1", fl1, dynamics, rehearsals, with_tempo=True)
        + render_part("P2", fl2, dynamics, {})
        + render_part("P3", fl3, dynamics, {})
        + render_part("P4", fl4, dynamics, {})
        + "</score-partwise>\n"
    )
    out_path = ENS_DIR / f"{slug}.musicxml"
    out_path.write_text(xml_text, encoding="utf-8")
    ET.parse(out_path)

    root = ET.parse(out_path).getroot()
    rngs = []
    for pid, lb in [("P1","Fl1"), ("P2","Fl2"), ("P3","Fl3"), ("P4","Fl4")]:
        ns = []
        for n in root.find(f"part[@id='{pid}']").findall(".//note"):
            p = n.find("pitch")
            if p is not None:
                st = p.findtext("step"); oc = int(p.findtext("octave")); al = int(p.findtext("alter") or 0)
                ns.append(((oc+1)*12 + NOTE_TO_PC[st] + al, f"{st}{'#' if al==1 else 'b' if al==-1 else ''}{oc}"))
        ns.sort()
        rngs.append(f"{lb}:{ns[0][1]}-{ns[-1][1]}")
    print(f"OK {slug} ({n_bars} bars, 3/4, bpm={tempo}) | {' | '.join(rngs)}")


# ============================================================
# 11. 故郷（普通のフルート4本・初級）: リードシート 018_furusato 完全準拠 (44 bars)
# ============================================================
def build_furusato_c():
    ls_G = read_leadsheet_bars("018_furusato.musicxml")  # 16 bars in G major (D4-E5)
    mel_G_hi = transpose_ls_bars(ls_G, 12)  # D5-E6
    mel_C_mid = transpose_ls_bars(ls_G, 5)  # G4-A5 (C major for Fl.2!)
    mel_C_hi = transpose_ls_bars(ls_G, 17)  # G5-A6 (C major for Fl.1!)

    # Rich rhythmic/counterpoint/fill accompaniment for 16-bar Verse in G (matching true Furusato harmony)
    # Melody (mel_G_hi):
    #   m.1: G5 G5 G5 (G)         m.2: A5. B5 A5 (D7)     m.3: B5 B5 C6 (G->C)   m.4: D6(48) R(24) (G)
    #   m.5: C6 D6 E6 (C)         m.6: B5. C6 B5 (G)      m.7: A5 A5 F#5 (D7)    m.8: G5(48) R(24) (G)
    #   m.9: A5 G5 A5 D5 (D7)     m.10: G5 A5 B5 B5 (G)   m.11: C6 B5 C6 E6 (C)  m.12: D6 C6 B5(24) R(24) (G)
    #   m.13: D6 D6 D6 (G)        m.14: G5. A5 B5 (G)     m.15: C6 C6 A5 (D7)    m.16: G5(48) R(24) (G)
    harm_G = [
        b(("B4", 24), ("D5", 24), ("B4", 24)),                         # m.1: G
        b(("F#5", 36), ("G5", 12), ("F#5", 24)),                       # m.2: D7
        b(("G5", 24), ("G5", 24), ("E5", 24)),                         # m.3: G->C
        b(("B5", 48), ("B4", 12), ("D5", 12)),                         # m.4: fill!
        b(("E5", 24), ("G5", 24), ("C6", 24)),                         # m.5: C
        b(("G5", 36), ("A5", 12), ("G5", 24)),                         # m.6: G
        b(("F#5", 24), ("F#5", 24), ("D5", 24)),                       # m.7: D7
        b(("B4", 48), ("B4", 12), ("D5", 12)),                         # m.8: fill!
        b(("F#5", 12), ("E5", 12), ("F#5", 24), ("C5", 24)),           # m.9: D7
        b(("B4", 12), ("C5", 12), ("D5", 24), ("D5", 24)),             # m.10: G
        b(("E5", 12), ("D5", 12), ("E5", 24), ("G5", 24)),             # m.11: C
        b(("B5", 12), ("A5", 12), ("G5", 24), ("B4", 12), ("D5", 12)), # m.12: G fill!
        b(("B5", 24), ("B5", 24), ("B5", 24)),                         # m.13: G
        b(("D5", 36), ("F#5", 12), ("G5", 24)),                        # m.14: G
        b(("E5", 24), ("E5", 24), ("F#5", 24)),                        # m.15: C->D7
        b(("B4", 48), ("B4", 12), ("D5", 12)),                         # m.16: G fill!
    ]
    # Active waltz arpeggio & moving inner voice for Fl.3
    fl3_G = [
        b(("G4", 24), ("B4", 12), ("D5", 12), ("B4", 24)),             # m.1 G
        b(("C5", 24), ("D5", 12), ("F#5", 12), ("D5", 24)),            # m.2 D7
        b(("D5", 24), ("B4", 12), ("D5", 12), ("G4", 24)),             # m.3 G
        b(("G4", 24), ("B4", 12), ("D5", 12), ("B4", 24)),             # m.4 G
        b(("G4", 24), ("C5", 12), ("E5", 12), ("C5", 24)),             # m.5 C
        b(("D5", 24), ("B4", 12), ("D5", 12), ("G4", 24)),             # m.6 G
        b(("C5", 24), ("D5", 12), ("C5", 12), ("A4", 24)),             # m.7 D7
        b(("B4", 24), ("D5", 12), ("B4", 12), ("G4", 24)),             # m.8 G
        b(("C5", 24), ("D5", 12), ("C5", 12), ("A4", 24)),             # m.9 D7
        b(("G4", 24), ("B4", 12), ("D5", 12), ("B4", 24)),             # m.10 G
        b(("G4", 24), ("C5", 12), ("E5", 12), ("C5", 24)),             # m.11 C
        b(("D5", 24), ("B4", 12), ("D5", 12), ("G4", 24)),             # m.12 G
        b(("G4", 24), ("B4", 12), ("D5", 12), ("B4", 24)),             # m.13 G
        b(("B4", 24), ("D5", 12), ("B4", 12), ("G4", 24)),             # m.14 G
        b(("G4", 24), ("A4", 12), ("C5", 12), ("D5", 24)),             # m.15 C->D7
        b(("D5", 24), ("B4", 12), ("D5", 12), ("G4", 24)),             # m.16 G
    ]
    # Walking / rhythmic bass for Fl.4 (D4-E5, no 6/4 inversions)
    fl4_G = [
        b(("G4", 24), ("D4", 24), ("B4", 24)),                         # m.1 G
        b(("D4", 24), ("F#4", 24), ("A4", 24)),                        # m.2 D7
        b(("G4", 24), ("D4", 24), ("E4", 24)),                         # m.3 G->C
        b(("G4", 24), ("B4", 24), ("D4", 24)),                         # m.4 G
        b(("E4", 24), ("G4", 24), ("E4", 24)),                         # m.5 C
        b(("G4", 24), ("B4", 24), ("D4", 24)),                         # m.6 G
        b(("D4", 24), ("F#4", 24), ("A4", 24)),                        # m.7 D7
        b(("G4", 24), ("D4", 24), ("G4", 24)),                         # m.8 G
        b(("D4", 24), ("F#4", 24), ("A4", 24)),                        # m.9 D7
        b(("G4", 24), ("B4", 24), ("D4", 24)),                         # m.10 G
        b(("E4", 24), ("G4", 24), ("C5", 24)),                         # m.11 C
        b(("G4", 24), ("B4", 24), ("D4", 24)),                         # m.12 G
        b(("G4", 24), ("B4", 24), ("D4", 24)),                         # m.13 G
        b(("G4", 24), ("B4", 24), ("D4", 24)),                         # m.14 G
        b(("E4", 24), ("D4", 24), ("F#4", 24)),                        # m.15 C->D7
        b(("G4", 24), ("D4", 24), ("G4", 24)),                         # m.16 G
    ]

    fl1, fl2, fl3, fl4 = [], [], [], []
    # Intro (m.1-4, G): Call & response between Fl.2/3/4 and Fl.1 pickup into [A]
    fl1 += [b(("R", 72)), b(("R", 72)), b(("D5", 24), ("G5", 24), ("B5", 24)), b(("A5", 48), ("D5", 24))]
    fl2 += [b(("B4", 24), ("D5", 24), ("G5", 24)), b(("F#5", 48), ("E5", 24)), b(("D5", 48), ("G5", 24)), b(("F#5", 48), ("R", 24))]
    fl3 += [b(("G4", 24), ("B4", 12), ("D5", 12), ("B4", 24)), b(("A4", 24), ("C5", 12), ("E5", 12), ("C5", 24)), b(("B4", 24), ("D5", 12), ("G5", 12), ("D5", 24)), b(("C5", 24), ("D5", 12), ("A4", 12), ("D5", 24))]
    fl4 += [b(("G4", 48), ("D4", 24)), b(("F#4", 48), ("D4", 24)), b(("E4", 48), ("B4", 24)), b(("D4", 48), ("A4", 24))]

    # [A] Verse 1 (m.5-20, G): exact lead sheet melody on Fl.1
    fl1 += mel_G_hi
    fl2 += harm_G
    fl3 += fl3_G
    fl4 += fl4_G

    # [B] Bridge (m.21-24, G -> Dm7 -> G7 -> C): active dialogue
    fl1 += [b(("B5", 24), ("A5", 24), ("G5", 24)), b(("F5", 24), ("E5", 24), ("D5", 24)), b(("G5", 48), ("F5", 24)), b(("D5", 48), ("R", 24))]
    fl2 += [b(("G5", 48), ("E5", 24)), b(("A5", 24), ("G5", 24), ("F5", 24)), b(("D5", 24), ("E5", 24), ("D5", 24)), b(("B4", 48), ("G4", 24))]
    fl3 += [b(("D5", 24), ("G4", 12), ("B4", 12), ("D5", 24)), b(("A4", 24), ("D5", 12), ("F5", 12), ("D5", 24)), b(("B4", 24), ("D5", 12), ("G5", 12), ("F5", 24)), b(("G4", 24), ("B4", 12), ("D5", 12), ("B4", 24))]
    fl4 += [b(("G4", 48), ("E4", 24)), b(("D4", 48), ("A4", 24)), b(("G4", 48), ("D4", 24)), b(("G4", 48), ("D4", 24))]

    # [C] Verse 2 (m.25-40, C major):
    # m.25-32: Fl.2 sings exact lead sheet melody in C (B4-A5) as the TOP voice!
    #          Fl.1 rests during Fl.2's vocal phrase and answers with delicate fills at phrase endings (m.28, m.32)
    #          Fl.3 & Fl.4 stay strictly BELOW Fl.2 (E4-E5 / C4-G4) so Fl.2 is never masked!
    # m.33-40: Fl.1 takes exact lead sheet melody (G4-G5) on top, Fl.2 harmonizes 3rd/6th BELOW Fl.1, Fl.3/4 support below!
    harm_C = []
    for bar in harm_G:
        b_h = []
        for m, d, ts, tp in bar:
            nm = m - 7 if m is not None else None  # transpose down a 5th so Fl.2 stays 3rd/6th below Fl.1's mel_C_mid
            if nm is not None and nm < 64:  # keep >= E4 (64)
                nm += 12
            b_h.append((nm, d, ts, tp))
        harm_C.append(b_h)

    # Shift fl3_C and fl4_C down an octave from G->C(+5) => G->C(-7) so they stay cleanly in D4-E5 / C4-B4 below melody!
    fl3_C = []
    for bar in fl3_G:
        b_low = []
        for m, d, ts, tp in bar:
            nm = m - 7 if m is not None else None
            if nm is not None and nm < 62:  # keep >= D4 (62)
                nm += 12
            b_low.append((nm, d, ts, tp))
        fl3_C.append(b_low)

    fl4_C = []
    for bar in fl4_G:
        b_low = []
        for m, d, ts, tp in bar:
            nm = m - 7 if m is not None else None
            if nm is not None and nm < 60:  # keep >= C4 (60)
                nm += 12
            b_low.append((nm, d, ts, tp))
        fl4_C.append(b_low)

    # Fl.1 in m.25-32: intentional breathing space during Fl.2's main phrase, gentle echo fills at m.28 & m.32
    counter_C_top = [
        b(("R", 72)),                                                  # m.25: let Fl.2 sing clearly on top
        b(("R", 72)),                                                  # m.26
        b(("R", 48), ("G5", 24)),                                      # m.27: gentle pickup into m.28 fill
        b(("A5", 24), ("G5", 12), ("A5", 12), ("B5", 24)),             # m.28: phrase-end answer
        b(("R", 72)),                                                  # m.29: let Fl.2 sing clearly on top
        b(("R", 72)),                                                  # m.30
        b(("R", 48), ("G5", 24)),                                      # m.31: gentle pickup into m.32 fill
        b(("R", 24), ("E5", 24), ("G5", 24)),                          # m.32: gentle handoff to Fl.1 at m.33
    ]

    for i in range(16):
        if i < 8:
            fl1.append(counter_C_top[i])
            fl2.append(mel_C_mid[i])
        else:
            # Keep beginner range comfortable (G4-G5 on Fl.1, harmonizing 3rd/6th below on Fl.2)
            fl1.append(mel_C_mid[i])
            hc = harm_C[i] if i != 15 else b(("E4", 24), ("G4", 24), ("C5", 12), ("E5", 12))
            fl2.append(hc)
        fl3.append(fl3_C[i])
        fl4.append(fl4_C[i])

    # [D] Coda (m.41-44, G major): flowing call-and-response into open chord
    fl1 += [b(("B5", 24), ("A5", 24), ("G5", 24)), b(("E5", 24), ("F#5", 24), ("A5", 24)), b(("G5", 72)), b(("G5", 72))]
    fl2 += [b(("G5", 48), ("D5", 24)), b(("C5", 48), ("D5", 24)), b(("D5", 24), ("B4", 24), ("D5", 24)), b(("D5", 72))]
    fl3 += [b(("D5", 24), ("B4", 12), ("D5", 12), ("G4", 24)), b(("A4", 24), ("C5", 12), ("A4", 12), ("F#4", 24)), b(("G4", 24), ("B4", 12), ("D5", 12), ("B4", 24)), b(("B4", 72))]
    fl4 += [b(("G4", 48), ("D4", 24)), b(("D4", 48), ("D4", 24)), b(("G4", 48), ("D4", 24)), b(("G4", 72))]

    write_c_quartet(
        slug="018_furusato_c_flute_quartet",
        title="故郷（普通のフルート4本・初級）",
        subtitle="リードシート原曲完全準拠・対旋律＆掛け合い付き Cフルート四重奏",
        composer="岡野貞一 (1878-1941)", lyricist="高野辰之 (1876-1947)",
        tempo=84,
        fl1=fl1, fl2=fl2, fl3=fl3, fl4=fl4,
        keys={1: 1, 25: 0, 41: 1},
        rehearsals={1: "Intro", 5: "A", 21: "B", 25: "C", 41: "D"},
        dynamics={1: "p", 5: "mp", 13: "mf", 21: "mp", 25: "mp", 33: "mf", 41: "p", 44: "pp"},
        use_flat_by_key={1: False, 0: False},
        breath_bars={8, 12, 16, 20, 28, 32, 36, 40},
    )


# ============================================================
# 12. アメイジング・グレイス（普通のフルート4本・初級）: リードシート 101_amazing_grace 完全準拠
# ============================================================
def build_amazing_grace_c():
    # Lead sheet is 17 bars in G (pickup D4 in m.1, then 16 bars, m.8-9 tied, m.16-17 tied)
    ls_G = read_leadsheet_bars("101_amazing_grace.musicxml")
    # Bb major (+15 semis from G4=67 -> Bb5=82, pickup D4=62 -> F5=77)
    mel_Bb_full = transpose_ls_bars(ls_G, 15)
    # C major (+17 semis from G4=67 -> C6=84, pickup D4=62 -> G5=79)
    mel_C_full = transpose_ls_bars(ls_G, 17)

    # Note: mel_Bb_full[0] is pickup (24 div: F5), mel_Bb_full[16] is ending hold (48 div: Bb5)
    # We place Intro m.1-4 so that m.4 has 48 div harmony + 24 div pickup F5!
    # Then m.5..19 = mel_Bb_full[1..15], and m.20 = mel_Bb_full[16] (48 div) + rest/bridge!
    # Wait: let's inspect mel_Bb_full[15] and [16]: [15] is Bb5(72)[start], [16] is Bb5(48)[stop].
    # So at m.20 (last bar of [A]), Fl.1 holds Bb5(48)[stop] + R(24), while Fl.2/3/4 play moving bridge!

    # Countermelodies & flowing 8th-note inner voices for 15 bars of Bb (m.5-19)
    harm_Bb_body = [
        b(("D5", 48), ("F5", 24)),                                     # m.5 (Bb)
        b(("F5", 48), ("Eb5", 24)),                                    # m.6 (Bb7/F7)
        b(("D5", 24), ("Eb5", 24), ("C5", 24)),                        # m.7 (Eb) - moving!
        b(("Bb4", 24), ("D5", 24), ("F5", 24)),                        # m.8 (Bb/F) - active!
        b(("D5", 48), ("F5", 24)),                                     # m.9 (Bb)
        b(("G5", 48), ("E5", 24)),                                     # m.10 (Gm)
        b(("F5", 24), ("A5", 24), ("D5", 24)),                         # m.11 (Dm7: F natural! no F# vs F6 clash!)
        b(("F5", 24), ("Eb5", 24), ("D5", 24)),                        # m.12 (F7) counter-line during Fl.1 hold!
        b(("F5", 48), ("D5", 24)),                                     # m.13 (Bb)
        b(("F5", 48), ("Eb5", 24)),                                    # m.14 (Bb7)
        b(("D5", 24), ("Eb5", 24), ("C5", 24)),                        # m.15 (Eb)
        b(("Bb4", 24), ("D5", 24), ("A4", 24)),                        # m.16 (Bb/F)
        b(("D5", 48), ("G5", 24)),                                     # m.17 (Gm)
        b(("F5", 24), ("Eb5", 24), ("C5", 24)),                        # m.18 (F7)
        b(("D5", 48), ("F5", 24)),                                     # m.19 (Bb hold)
    ]
    fl3_Bb_body = [
        b(("Bb4", 24), ("D5", 12), ("F5", 12), ("D5", 24)),
        b(("Bb4", 24), ("D5", 12), ("C5", 12), ("A4", 24)),
        b(("Bb4", 24), ("G4", 12), ("Bb4", 12), ("Eb5", 24)),
        b(("F4", 24), ("Bb4", 12), ("D5", 12), ("Bb4", 24)),
        b(("Bb4", 24), ("D5", 12), ("F5", 12), ("D5", 24)),
        b(("G4", 24), ("Bb4", 12), ("D5", 12), ("Bb4", 24)),
        b(("A4", 24), ("D5", 12), ("F5", 12), ("D5", 24)),             # m.11 Dm7 (F natural!)
        b(("C5", 24), ("Eb5", 12), ("C5", 12), ("A4", 24)),
        b(("Bb4", 24), ("D5", 12), ("F5", 12), ("D5", 24)),
        b(("Bb4", 24), ("D5", 12), ("C5", 12), ("A4", 24)),
        b(("Bb4", 24), ("G4", 12), ("Bb4", 12), ("Eb5", 24)),
        b(("F4", 24), ("Bb4", 12), ("F4", 12), ("C5", 24)),
        b(("G4", 24), ("Bb4", 12), ("D5", 12), ("Bb4", 24)),
        b(("A4", 24), ("C5", 12), ("Eb5", 12), ("C5", 24)),
        b(("D5", 24), ("Bb4", 12), ("D5", 12), ("F5", 24)),
    ]
    fl4_Bb_body = [
        b(("Bb4", 48), ("D4", 24)),
        b(("Bb4", 48), ("D4", 24)),                                    # m.6/24 beat 3 = 3rd (D4) -> no 6/4!
        b(("Eb4", 48), ("G4", 24)),
        b(("Bb4", 48), ("F4", 24)),
        b(("Bb4", 48), ("D4", 24)),
        b(("G4", 48), ("D4", 24)),
        b(("D4", 24), ("F4", 24), ("A4", 24)),                         # m.11 Dm7 (F natural!)
        b(("F4", 48), ("Eb4", 24)),
        b(("D4", 48), ("Bb4", 24)),
        b(("Bb4", 48), ("D4", 24)),                                    # m.14/32 beat 3 = 3rd (D4) -> no 6/4!
        b(("Eb4", 48), ("G4", 24)),
        b(("Bb4", 48), ("F4", 24)),
        b(("G4", 48), ("Eb4", 24)),
        b(("F4", 48), ("F4", 24)),
        b(("Bb4", 48), ("D4", 24)),                                    # m.19/37 beat 3 = 3rd (D4) -> no 6/4!
    ]

    fl1, fl2, fl3, fl4 = [], [], [], []
    # Intro (m.1-4, Bb): m.4 ends with exact lead sheet pickup F5(24) on Fl.1!
    fl1 += [b(("R", 72)), b(("R", 72)), b(("R", 72)), (b(("R", 48)) + mel_Bb_full[0])]
    fl2 += [b(("D5", 48), ("F5", 24)), b(("Eb5", 48), ("G5", 24)), b(("F5", 48), ("Eb5", 24)), b(("D5", 48), ("R", 24))]
    fl3 += [b(("Bb4", 24), ("D5", 12), ("F5", 12), ("D5", 24)), b(("G4", 24), ("Bb4", 12), ("Eb5", 12), ("Bb4", 24)), b(("A4", 24), ("C5", 12), ("Eb5", 12), ("C5", 24)), b(("Bb4", 24), ("F4", 24), ("R", 24))]
    fl4 += [b(("Bb4", 48), ("F4", 24)), b(("Eb4", 48), ("G4", 24)), b(("F4", 48), ("F4", 24)), b(("Bb4", 48), ("R", 24))]

    # [A] Verse 1 (m.5-19 = body 15 bars, m.20 = tied hold 48 + 24 rest)
    fl1 += mel_Bb_full[1:16]
    fl1.append(mel_Bb_full[16] + b(("R", 24)))  # m.20: Bb5(48)[stop] + R(24)
    fl2 += harm_Bb_body
    fl2.append(b(("D5", 24), ("F5", 24), ("Bb5", 24)))  # m.20 fill into Bridge!
    fl3 += fl3_Bb_body
    fl3.append(b(("Bb4", 24), ("D5", 12), ("F5", 12), ("D5", 24)))
    fl4 += fl4_Bb_body
    fl4.append(b(("Bb4", 48), ("G4", 24)))

    # [B] Bridge (m.21-22, Bb -> G7 -> C): m.22 ends with exact pickup G5(24) for C major!
    fl1 += [b(("R", 72)), (b(("R", 48)) + mel_C_full[0])]
    fl2 += [b(("G5", 48), ("F5", 24)), b(("D5", 24), ("B5", 24), ("R", 24))]
    fl3 += [b(("D5", 24), ("G5", 12), ("F5", 12), ("D5", 24)), b(("B4", 24), ("F5", 12), ("D5", 12), ("R", 24))]
    fl4 += [b(("G4", 48), ("D4", 24)), b(("G4", 48), ("R", 24))]

    # [C] Verse 2 (m.23-37 = body 15 bars in C major, m.38 = tied hold 48 + 24 rest)
    fl1 += mel_C_full[1:16]
    fl1.append(mel_C_full[16] + b(("R", 24)))  # m.38: C6(48)[stop] + R(24)
    harm_C_body = [transpose_ls_bars([x], 2)[0] for x in harm_Bb_body]
    fl3_C_body = [transpose_ls_bars([x], 2)[0] for x in fl3_Bb_body]
    fl4_C_body = [transpose_ls_bars([x], 2)[0] for x in fl4_Bb_body]
    # Protect C4 in Fl.4: keep C4 only at m.38/40
    for idx in range(len(fl4_C_body)):
        fl4_C_body[idx] = [(m + 12 if m == 60 else m, d, ts, tp) for m, d, ts, tp in fl4_C_body[idx]]

    fl2 += harm_C_body
    fl2.append(b(("E5", 24), ("G5", 24), ("C6", 24)))
    fl3 += fl3_C_body
    fl3.append(b(("C5", 24), ("E5", 12), ("G5", 12), ("E5", 24)))
    fl4 += fl4_C_body
    fl4.append(b(("C5", 48), ("A4", 24)))

    # [D] Coda Amen (m.39-40, F -> C open spacing)
    fl1 += [b(("A5", 48), ("G5", 24)), b(("C6", 72))]
    fl2 += [b(("F5", 24), ("C5", 24), ("D5", 24)), b(("E5", 72))]
    fl3 += [b(("C5", 24), ("A4", 12), ("C5", 12), ("B4", 24)), b(("G4", 72))]
    fl4 += [b(("F4", 48), ("G4", 24)), b(("C4", 72))]

    write_c_quartet(
        slug="101_amazing_grace_c_flute_quartet",
        title="アメイジング・グレイス（普通のフルート4本・初級）",
        subtitle="リードシート原曲完全準拠・対旋律＆アルペジオ付き Cフルート四重奏",
        composer="Traditional / J. Newton", lyricist="John Newton (1725-1807)",
        tempo=80,
        fl1=fl1, fl2=fl2, fl3=fl3, fl4=fl4,
        keys={1: -2, 23: 0},
        rehearsals={1: "Intro", 5: "A", 21: "B", 23: "C", 39: "D"},
        dynamics={1: "p", 5: "mp", 13: "mf", 21: "mp", 23: "mf", 31: "f", 39: "p", 40: "pp"},
        use_flat_by_key={-2: True, 0: False},
        breath_bars={8, 12, 16, 20, 26, 30, 34, 38},
    )


if __name__ == "__main__":
    build_furusato_c()
    build_amazing_grace_c()
