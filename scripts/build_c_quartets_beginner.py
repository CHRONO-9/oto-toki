"""
オトトキ — 基本編成「普通のフルート4本（C管×4・初級）」生成スクリプト
第1弾:
  11. 故郷（Cフルート4本・初級）: 全44小節 / 3/4 / ♩=84 / G → C → G
  12. アメイジング・グレイス（Cフルート4本・初級）: 全40小節 / 3/4 / ♩=80 / B♭ → C

orchestrator-classical-pro & wind-band-educator 設計:
  - 全パートC管（移調なし）
  - 3声＋1本休み、第5音省略 (Root+3rd+7th)、開離配置（団子・6/4和音回避）
  - 初級者向け音域（D4〜G6 以内、Fl.4 は D4〜E5 中心、C4連発回避）
"""

from __future__ import annotations

import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ENS_DIR = ROOT / "scores" / "ensembles"

DIV = 24  # quarter = 24 divisions

NOTE_TO_PC = {
    "C": 0, "C#": 1, "Db": 1, "D": 2, "D#": 3, "Eb": 3,
    "E": 4, "Fb": 4, "E#": 5, "F": 5, "F#": 6, "Gb": 6,
    "G": 7, "G#": 8, "Ab": 8, "A": 9, "A#": 10, "Bb": 10,
    "B": 11, "Cb": 11, "B#": 0,
}
FLAT_SPELL = ["C", "Db", "D", "Eb", "E", "F", "Gb", "G", "Ab", "A", "Bb", "B"]
SHARP_SPELL = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]

TYPE_MAP = {
    96: ("whole", False),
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


def transpose_bar(events: list[tuple[str, int]], semis: int, use_flat: bool) -> list[tuple[str, int]]:
    return [("R", d) if p == "R" else (m2name(n2m(p) + semis, use_flat), d) for p, d in events]


def b(*items) -> list[tuple[str, int]]:
    return list(items)


def emit_event(midi: int, dur: int, use_flat: bool, dyn: str | None = None,
               breath: bool = False) -> str:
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
    out.append(f"        <voice>1</voice><type>{typ}</type>{'<dot/>' if dot else ''}\n")
    if breath and midi >= 0:
        out.append("        <notations><articulations><breath-mark/></articulations></notations>\n")
    out.append("      </note>\n")
    return "".join(out)


def write_c_quartet(
    slug: str,
    title: str,
    subtitle: str,
    composer: str,
    lyricist: str,
    beats: int,
    beat_type: int,
    tempo: int,
    fl1: list[list[tuple[str, int]]],
    fl2: list[list[tuple[str, int]]],
    fl3: list[list[tuple[str, int]]],
    fl4: list[list[tuple[str, int]]],
    keys: dict[int, int],
    rehearsals: dict[int, str],
    dynamics: dict[int, str],
    use_flat_by_key: dict[int, bool],
    breath_bars: set[int] | None = None,
) -> None:
    n_bars = len(fl1)
    assert len(fl2) == len(fl3) == len(fl4) == n_bars
    bar_div = int(round(DIV * beats * (4.0 / beat_type)))
    breath_bars = breath_bars or set()

    for idx in range(n_bars):
        for name, part in [("fl1", fl1), ("fl2", fl2), ("fl3", fl3), ("fl4", fl4)]:
            tot = sum(d for _, d in part[idx])
            assert tot == bar_div, f"{slug} {name} m.{idx+1}: {tot} != {bar_div}"
            for p, _ in part[idx]:
                if p != "R":
                    m = n2m(p)
                    assert 60 <= m <= 93, f"{slug} {name} m.{idx+1} out of range: {p} (MIDI {m})"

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
                    f"<time><beats>{beats}</beats><beat-type>{beat_type}</beat-type></time>"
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
            for ei, (p, d) in enumerate(bar):
                is_last_note = (ei == len(bar) - 1) and (mnum in breath_bars) and (p != "R")
                out.append(emit_event(n2m(p) if p != "R" else -1, d, cur_flat, dyn=dyn_m if ei == 0 else None, breath=is_last_note))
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
    <encoding><software>MusicXML C-Flute Quartet</software></encoding>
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
    <score-part id="P3"><part-name>Flute 3</part-name><part-abbreviation>Fl. 3</part-abbreviation><score-instrument id="P3-I1"><instrument-name>Flute</instrument-name><instrument-sound>wind.flutes.flute</instrument-sound></score-instrument><midi-instrument id="P3-I1"><midi-channel>3</midi-channel><midi-program>74</midi-program><volume>82</volume><pan>15</pan></midi-instrument></score-part>
    <score-part id="P4"><part-name>Flute 4</part-name><part-abbreviation>Fl. 4</part-abbreviation><score-instrument id="P4-I1"><instrument-name>Flute</instrument-name><instrument-sound>wind.flutes.flute</instrument-sound></score-instrument><midi-instrument id="P4-I1"><midi-channel>4</midi-channel><midi-program>74</midi-program><volume>80</volume><pan>30</pan></midi-instrument></score-part>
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
    print(f"OK {slug} ({n_bars} bars, {beats}/{beat_type}, bpm={tempo}) | {' | '.join(rngs)}")


# ============================================================
# 11. 故郷（Cフルート4本・初級）: 44 bars / 3/4 / G -> C -> G
# ============================================================
def build_furusato_c():
    Q, E, H, DH = 24, 12, 48, 72
    mel_G = [
        b(("D5", Q), ("D5", Q), ("D5", Q)),
        b(("E5", 36), ("F#5", E), ("E5", Q)),
        b(("G5", Q), ("G5", Q), ("A5", Q)),
        b(("B5", H), ("R", Q)),
        b(("A5", Q), ("B5", Q), ("D6", Q)),
        b(("D6", Q), ("C6", Q), ("B5", Q)),
        b(("A5", Q), ("B5", Q), ("G5", Q)),
        b(("A5", H), ("R", Q)),
        b(("B5", Q), ("B5", Q), ("B5", Q)),
        b(("A5", 36), ("G5", E), ("E5", Q)),
        b(("D5", Q), ("G5", Q), ("B5", Q)),
        b(("A5", H), ("R", Q)),
        b(("B5", Q), ("D6", Q), ("D6", Q)),
        b(("C6", 36), ("B5", E), ("A5", Q)),
        b(("G5", Q), ("A5", Q), ("F#5", Q)),
        b(("G5", H), ("R", Q)),
    ]
    harm_G = [
        b(("B4", Q), ("B4", Q), ("B4", Q)),
        b(("C5", 36), ("D5", E), ("C5", Q)),
        b(("B4", Q), ("D5", Q), ("F#5", Q)),
        b(("G5", H), ("R", Q)),
        b(("F#5", Q), ("G5", Q), ("B5", Q)),
        b(("B5", Q), ("A5", Q), ("G5", Q)),
        b(("F#5", Q), ("G5", Q), ("E5", Q)),
        b(("F#5", H), ("R", Q)),
        b(("G5", Q), ("G5", Q), ("G5", Q)),
        b(("F#5", 36), ("E5", E), ("C5", Q)),
        b(("B4", Q), ("D5", Q), ("G5", Q)),
        b(("F#5", H), ("R", Q)),
        b(("G5", Q), ("B5", Q), ("B5", Q)),
        b(("A5", 36), ("G5", E), ("F#5", Q)),
        b(("D5", Q), ("E5", Q), ("D5", Q)),
        b(("D5", H), ("R", Q)),
    ]
    fl3_G = [
        b(("R", Q), ("G4", Q), ("G4", Q)), b(("R", Q), ("A4", Q), ("A4", Q)),
        b(("R", Q), ("G4", Q), ("C5", Q)), b(("D5", H), ("R", Q)),
        b(("R", Q), ("D5", Q), ("G5", Q)), b(("G5", Q), ("E5", Q), ("D5", Q)),
        b(("D5", Q), ("D5", Q), ("B4", Q)), b(("D5", H), ("R", Q)),
        b(("G5", DH)), b(("E5", DH)), b(("G5", H), ("D5", Q)), b(("D5", H), ("R", Q)),
        b(("G5", DH)), b(("E5", H), ("C5", Q)), b(("B4", H), ("C5", Q)), b(("B4", H), ("R", Q)),
    ]
    fl4_G = [
        b(("G4", H), ("R", Q)), b(("C4", H), ("R", Q)), b(("E4", H), ("D4", Q)), b(("G4", H), ("R", Q)),
        b(("D4", H), ("R", Q)), b(("G4", Q), ("A4", Q), ("G4", Q)), b(("D4", Q), ("G4", Q), ("E4", Q)), b(("D4", H), ("R", Q)),
        b(("G4", H), ("R", Q)), b(("C4", H), ("R", Q)), b(("G4", H), ("G4", Q)), b(("D4", H), ("R", Q)),
        b(("G4", H), ("R", Q)), b(("C4", H), ("D4", Q)), b(("E4", Q), ("C4", Q), ("D4", Q)), b(("G4", H), ("R", Q)),
    ]

    fl1, fl2, fl3, fl4 = [], [], [], []
    # Intro (m.1-4: Fl.1 rests, Fl.2/3/4 chorale)
    fl1 += [b(("R", DH))] * 4
    fl2 += [b(("B5", DH)), b(("A5", DH)), b(("G5", DH)), b(("F#5", DH))]
    fl3 += [b(("D5", DH)), b(("D5", DH)), b(("B4", DH)), b(("C5", DH))]
    fl4 += [b(("G4", DH)), b(("F#4", DH)), b(("E4", DH)), b(("D4", DH))]

    # [A] Verse 1 (m.5-20, G: Fl.2 rests m.5-8)
    for i in range(16):
        fl1.append(mel_G[i])
        fl2.append(b(("R", DH)) if i < 4 else harm_G[i])
        fl3.append(fl3_G[i])
        fl4.append(fl4_G[i])

    # [B] Bridge (m.21-24, G -> Dm7 -> G7 -> C: Fl.1 rests)
    fl1 += [b(("R", DH))] * 4
    fl2 += [b(("G5", DH)), b(("F5", DH)), b(("F5", DH)), b(("D5", DH))]
    fl3 += [b(("B4", DH)), b(("C5", DH)), b(("B4", DH)), b(("B4", DH))]
    fl4 += [b(("G4", DH)), b(("D4", DH)), b(("G4", DH)), b(("G4", DH))]

    # [C] Verse 2 (m.25-40, C major: Fl.2 melody m.25-32, Fl.1 rests m.25-28 then counter)
    mel_C = [transpose_bar(x, 5, False) for x in mel_G]
    harm_C = [transpose_bar(x, 5, False) for x in harm_G]
    fl3_C = [transpose_bar(x, 5, False) for x in fl3_G]
    fl4_C = [transpose_bar(x, 5, False) for x in fl4_G]
    for i in range(16):
        if i < 8:
            fl1.append(b(("R", DH)) if i < 4 else b(("E6", DH)) if i in (4, 6) else b(("D6", DH)))
            fl2.append(transpose_bar(mel_G[i], -7, False))  # G4-A5 comfortable singing range
        else:
            fl1.append(mel_C[i])
            fl2.append(harm_C[i])
        fl3.append(fl3_C[i])
        fl4.append(fl4_C[i] if i not in (14, 15) else (b(("F4", Q), ("E4", Q), ("D4", Q)) if i == 14 else b(("D4", H), ("R", Q))))

    # [D] Coda (m.41-44, G major open spacing: G4 / B4 / D5 / G5)
    fl1 += [b(("B5", H), ("A5", Q)), b(("G5", DH)), b(("G5", DH)), b(("G5", DH))]
    fl2 += [b(("G5", H), ("F#5", Q)), b(("D5", DH)), b(("D5", DH)), b(("D5", DH))]
    fl3 += [b(("R", DH)), b(("R", DH)), b(("B4", DH)), b(("B4", DH))]
    fl4 += [b(("D4", DH)), b(("D4", DH)), b(("G4", DH)), b(("G4", DH))]

    write_c_quartet(
        slug="018_furusato_c_flute_quartet",
        title="故郷（普通のフルート4本・初級）",
        subtitle="特殊管不要・C管4本で澄んで響く開離配置＆3声導入アレンジ",
        composer="岡野貞一 (1878-1941)", lyricist="高野辰之 (1876-1947)",
        beats=3, beat_type=4, tempo=84,
        fl1=fl1, fl2=fl2, fl3=fl3, fl4=fl4,
        keys={1: 1, 25: 0, 41: 1},
        rehearsals={1: "Intro", 5: "A", 21: "B", 25: "C", 41: "D"},
        dynamics={1: "p", 5: "mp", 13: "mf", 21: "mp", 25: "mp", 33: "mf", 41: "p", 44: "pp"},
        use_flat_by_key={1: False, 0: False},
        breath_bars={8, 12, 16, 20, 28, 32, 36, 40},
    )


# ============================================================
# 12. アメイジング・グレイス（Cフルート4本・初級）: 40 bars / 3/4 / Bb -> C
# ============================================================
def build_amazing_grace_c():
    Q, E, H, DH = 24, 12, 48, 72
    mel_Bb = [
        b(("R", H), ("F5", Q)),
        b(("Bb5", H), ("D6", E), ("Bb5", E)),
        b(("D6", H), ("C6", Q)),
        b(("Bb5", H), ("G5", Q)),
        b(("F5", H), ("F5", Q)),
        b(("Bb5", H), ("D6", E), ("Bb5", E)),
        b(("D6", H), ("C6", Q)),
        b(("F6", DH)),
        b(("F6", H), ("D6", Q)),
        b(("F6", H), ("D6", E), ("Bb5", E)),
        b(("D6", H), ("C6", Q)),
        b(("Bb5", H), ("G5", Q)),
        b(("F5", H), ("F5", Q)),
        b(("Bb5", H), ("D6", E), ("Bb5", E)),
        b(("D6", H), ("C6", Q)),
        b(("Bb5", DH)),
    ]
    harm_Bb = [
        b(("R", DH)),
        b(("D5", H), ("F5", Q)), b(("F5", H), ("Eb5", Q)), b(("D5", H), ("Eb5", Q)), b(("D5", H), ("D5", Q)),
        b(("D5", H), ("F5", Q)), b(("F5", H), ("Eb5", Q)), b(("A5", DH)),
        b(("A5", H), ("F5", Q)), b(("Bb5", H), ("F5", Q)), b(("F5", H), ("Eb5", Q)), b(("D5", H), ("Eb5", Q)),
        b(("D5", H), ("D5", Q)), b(("D5", H), ("F5", Q)), b(("F5", H), ("Eb5", Q)), b(("D5", DH)),
    ]
    fl3_Bb = [
        b(("R", DH)),
        b(("Bb4", DH)), b(("Bb4", H), ("A4", Q)), b(("G4", H), ("Bb4", Q)), b(("Bb4", H), ("A4", Q)),
        b(("Bb4", DH)), b(("Bb4", H), ("A4", Q)), b(("C5", DH)),
        b(("C5", H), ("Bb4", Q)), b(("D5", H), ("Bb4", Q)), b(("Bb4", H), ("A4", Q)), b(("G4", H), ("Bb4", Q)),
        b(("Bb4", DH)), b(("Bb4", DH)), b(("Bb4", H), ("A4", Q)), b(("F4", DH)),
    ]
    fl4_Bb = [
        b(("R", DH)),
        b(("Bb4", DH)), b(("F4", H), ("F4", Q)), b(("G4", H), ("Eb4", Q)), b(("Bb4", DH)),
        b(("Bb4", DH)), b(("F4", H), ("F4", Q)), b(("F4", DH)),
        b(("F4", H), ("Bb4", Q)), b(("Bb4", DH)), b(("F4", H), ("F4", Q)), b(("G4", H), ("Eb4", Q)),
        b(("Bb4", DH)), b(("Bb4", DH)), b(("F4", DH)), b(("Bb4", DH)),
    ]

    fl1, fl2, fl3, fl4 = [], [], [], []
    # Intro (m.1-4: Fl.1 rests until m.4 beat 3 pickup? Keep m.1-4 pure chorale + Fl.1 rests m.1-4, pickup in m.5!)
    # Adjust: m.5 is already pickup bar mel_Bb[0], so Intro = 4 bars chorale (Bb -> Eb/Bb -> F7(no5) -> Bb)
    fl1 += [b(("R", DH))] * 4
    fl2 += [b(("D5", DH)), b(("Eb5", DH)), b(("A5", DH)), b(("F5", DH))]
    fl3 += [b(("Bb4", DH)), b(("Bb4", DH)), b(("Eb5", DH)), b(("D5", DH))]
    fl4 += [b(("Bb4", DH)), b(("G4", DH)), b(("F4", DH)), b(("Bb4", DH))]

    # [A] Verse 1 (m.5-20, Bb: Fl.2 rests m.5-12, joins m.13)
    for i in range(16):
        fl1.append(mel_Bb[i])
        fl2.append(b(("R", DH)) if i < 8 else harm_Bb[i])
        fl3.append(fl3_Bb[i])
        fl4.append(fl4_Bb[i])

    # [B] Bridge (m.21-22, Bb -> G7(no5) -> C: Fl.1 rests m.21, pickup G5 at m.22? Wait: mel_C[0] has pickup!)
    fl1 += [b(("R", DH)), b(("R", DH))]
    fl2 += [b(("D5", DH)), b(("B5", DH))]
    fl3 += [b(("Bb4", DH)), b(("F5", DH))]
    fl4 += [b(("Bb4", DH)), b(("G4", DH))]

    # [C] Verse 2 (m.23-38, C major = Bb + 2)
    for i in range(16):
        fl1.append(transpose_bar(mel_Bb[i], 2, False))
        fl2.append(transpose_bar(harm_Bb[i], 2, False))
        fl3.append(b(("R", DH)) if 1 <= i <= 4 else transpose_bar(fl3_Bb[i], 2, False))
        fl4.append(transpose_bar(fl4_Bb[i], 2, False))

    # [D] Coda Amen (m.39-40, F -> C open spacing: C4 / G4 / E5 / C6)
    fl1 += [b(("A5", DH)), b(("C6", DH))]
    fl2 += [b(("F5", DH)), b(("E5", DH))]
    fl3 += [b(("C5", DH)), b(("G4", DH))]
    fl4 += [b(("F4", DH)), b(("C4", DH))]

    write_c_quartet(
        slug="101_amazing_grace_c_flute_quartet",
        title="アメイジング・グレイス（普通のフルート4本・初級）",
        subtitle="特殊管不要・B♭ → C 転調＆第5音省略の透明な開離コラール編曲",
        composer="Traditional / J. Newton", lyricist="John Newton (1725-1807)",
        beats=3, beat_type=4, tempo=80,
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
