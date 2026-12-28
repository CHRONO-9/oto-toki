"""
オトトキ — フルート四重奏 第7〜10曲（浜辺の歌・赤とんぼ・アメイジング・グレイス・さくらさくら）
MusicXML 一括生成スクリプト

鉄則:
  - Bass Flute: 必ず記譜 C4〜E5（実音 C3〜E4）に収める
  - Alto Flute (in G): 記譜 +5半音 / <transpose><diatonic>-3</diatonic><chromatic>-5</chromatic></transpose>
  - Fl.1 / Fl.2 の音量バランス: Fl.1=112, Fl.2=90, Alto=78, Bass=76
  - 全小節の拍数合計を自動 assert
"""

from __future__ import annotations

import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ENSEMBLES_DIR = ROOT / "scores" / "ensembles"

DIV = 24  # quarter note = 24 divisions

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
    out = []
    for p, d in events:
        if p == "R":
            out.append(("R", d))
        else:
            out.append((m2name(n2m(p) + semis, use_flat), d))
    return out


def b(*items) -> list[tuple[str, int]]:
    return list(items)


def emit_event(midi: int, dur: int, use_flat: bool, dyn: str | None = None,
               tie_start: bool = False, tie_stop: bool = False) -> str:
    if dur not in TYPE_MAP:
        parts, rem = [], dur
        for d in (96, 72, 48, 36, 24, 18, 12, 6):
            while rem >= d:
                parts.append(d)
                rem -= d
        assert rem == 0, f"Unsupported duration {dur}"
        chunks = []
        for idx, pd in enumerate(parts):
            chunks.append(
                emit_event(
                    midi, pd, use_flat,
                    dyn=dyn if idx == 0 else None,
                    tie_start=tie_start or (idx < len(parts) - 1 and midi >= 0),
                    tie_stop=tie_stop or (idx > 0 and midi >= 0),
                )
            )
        return "".join(chunks)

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
    if nots:
        out.append(f"        <notations>{''.join(nots)}</notations>\n")
    out.append("      </note>\n")
    return "".join(out)


def write_quartet(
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
    alto: list[list[tuple[str, int]]],
    bass: list[list[tuple[str, int]]],
    concert_keys: dict[int, int],   # mnum -> fifths
    rehearsals: dict[int, str],
    dynamics: dict[int, str],
    use_flat_by_key: dict[int, bool],
) -> None:
    n_bars = len(fl1)
    assert len(fl2) == len(alto) == len(bass) == n_bars
    bar_div = int(round(DIV * beats * (4.0 / beat_type)))

    for idx in range(n_bars):
        for name, part in [("fl1", fl1), ("fl2", fl2), ("alto", alto), ("bass", bass)]:
            tot = sum(d for _, d in part[idx])
            assert tot == bar_div, f"{slug} {name} m.{idx+1}: {tot} != {bar_div} ({part[idx]})"

    # Clamp/verify bass concert pitch >= C3 (written >= C4)
    for idx, bar in enumerate(bass):
        for p, _ in bar:
            if p != "R":
                m = n2m(p)
                assert m >= 48, f"{slug} bass m.{idx+1} too low: {p} (MIDI {m} < C3=48)"

    alto_keys = {m: f + 1 for m, f in concert_keys.items()}

    def render_part(pid, bars, keys, tx_xml, tx_semis, rehs, dyns, with_tempo=False):
        out = [f'  <part id="{pid}">\n']
        cur_flat = use_flat_by_key.get(keys[1], keys[1] < 0)
        for i, raw_bar in enumerate(bars):
            mnum = i + 1
            out.append(f'    <measure number="{mnum}">\n')
            if mnum > 1 and (mnum - 1) % 4 == 0:
                out.append('      <print new-system="yes"/>\n')
            if mnum == 1:
                out.append(
                    f"      <attributes><divisions>{DIV}</divisions>"
                    f"<key><fifths>{keys[1]}</fifths><mode>major</mode></key>"
                    f"<time><beats>{beats}</beats><beat-type>{beat_type}</beat-type></time>"
                    f"<clef><sign>G</sign><line>2</line></clef>{tx_xml}</attributes>\n"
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
            wbar = transpose_bar(raw_bar, tx_semis, cur_flat) if tx_semis else raw_bar
            use_fl = True if (slug == "068_hamabe_no_uta_flute_quartet" and pid == "P3" and 22 <= mnum <= 40) else cur_flat
            if tx_semis:
                wbar = transpose_bar(raw_bar, tx_semis, use_fl)
            dyn_m = dyns.get(mnum)
            for ei, (p, d) in enumerate(wbar):
                out.append(emit_event(n2m(p) if p != "R" else -1, d, use_fl, dyn=dyn_m if ei == 0 else None))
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
    <encoding><software>MusicXML Flute Quartet</software></encoding>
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
    <score-part id="P2"><part-name>Flute 2</part-name><part-abbreviation>Fl. 2</part-abbreviation><score-instrument id="P2-I1"><instrument-name>Flute</instrument-name><instrument-sound>wind.flutes.flute</instrument-sound></score-instrument><midi-instrument id="P2-I1"><midi-channel>2</midi-channel><midi-program>74</midi-program><volume>90</volume><pan>-10</pan></midi-instrument></score-part>
    <score-part id="P3"><part-name>Alto Flute (in G)</part-name><part-abbreviation>A. Fl.</part-abbreviation><score-instrument id="P3-I1"><instrument-name>Alto Flute</instrument-name><instrument-sound>wind.flutes.flute.alto</instrument-sound></score-instrument><midi-instrument id="P3-I1"><midi-channel>3</midi-channel><midi-program>74</midi-program><volume>78</volume><pan>15</pan></midi-instrument></score-part>
    <score-part id="P4"><part-name>Bass Flute</part-name><part-abbreviation>B. Fl.</part-abbreviation><score-instrument id="P4-I1"><instrument-name>Bass Flute</instrument-name><instrument-sound>wind.flutes.flute.bass</instrument-sound></score-instrument><midi-instrument id="P4-I1"><midi-channel>4</midi-channel><midi-program>74</midi-program><volume>76</volume><pan>30</pan></midi-instrument></score-part>
    <part-group type="stop" number="1"/>
  </part-list>
"""
    xml_text = (
        header
        + render_part("P1", fl1, concert_keys, "", 0, rehearsals, dynamics, with_tempo=True)
        + render_part("P2", fl2, concert_keys, "", 0, {}, dynamics)
        + render_part("P3", alto, alto_keys, "<transpose><diatonic>-3</diatonic><chromatic>-5</chromatic></transpose>", 5, {}, dynamics)
        + render_part("P4", bass, concert_keys, "<transpose><diatonic>0</diatonic><chromatic>0</chromatic><octave-change>-1</octave-change></transpose>", 12, {}, dynamics)
        + "</score-partwise>\n"
    )
    out_path = ENSEMBLES_DIR / f"{slug}.musicxml"
    out_path.write_text(xml_text, encoding="utf-8")
    ET.parse(out_path)

    # Report written pitch ranges
    root = ET.parse(out_path).getroot()
    rngs = []
    for pid, lb in [("P1","Fl1"), ("P2","Fl2"), ("P3","Alto"), ("P4","Bass")]:
        ns = []
        for n in root.find(f"part[@id='{pid}']").findall(".//note"):
            p = n.find("pitch")
            if p is not None:
                st = p.findtext("step"); oc = int(p.findtext("octave")); al = int(p.findtext("alter") or 0)
                ns.append(((oc+1)*12 + {"C":0,"D":2,"E":4,"F":5,"G":7,"A":9,"B":11}[st] + al, f"{st}{'#' if al==1 else 'b' if al==-1 else ''}{oc}"))
        ns.sort()
        rngs.append(f"{lb}:{ns[0][1]}-{ns[-1][1]}")
    print(f"OK {slug} ({n_bars} bars, {beats}/{beat_type}, bpm={tempo}) | {' | '.join(rngs)}")


# ============================================================
# #7 浜辺の歌 (068_hamabe_no_uta) — 6/8拍子, D -> F -> D (44 bars)
# ============================================================
def build_hamabe():
    # 6/8 => 72 div/bar (dotted-quarter = 36, quarter = 24, eighth = 12, 16th = 6)
    Q, E, S, DQ, DH = 24, 12, 6, 36, 72
    mel_D = [
        b(("A4", Q), ("D5", S), ("E5", S), ("F#5", Q), ("E5", S), ("D5", S)),
        b(("E5", Q), ("B4", E), ("D5", Q), ("C#5", S), ("B4", S)),
        b(("A4", Q), ("D5", E), ("F#5", Q), ("E5", S), ("D5", S)),
        b(("E5", DQ), ("E5", E), ("E5", E), ("A4", E)),
        b(("A4", Q), ("D5", S), ("E5", S), ("F#5", Q), ("E5", S), ("D5", S)),
        b(("E5", Q), ("B4", E), ("D5", Q), ("C#5", S), ("B4", S)),
        b(("A4", Q), ("F#5", E), ("A4", Q), ("E5", E)),
        b(("D5", DQ), ("D5", Q), ("R", E)),
        b(("A5", Q), ("E5", E), ("A5", Q), ("F#5", E)),
        b(("A5", DQ), ("F#5", Q), ("B5", E)),
        b(("B5", Q), ("G5", E), ("D5", Q), ("E5", E)),
        b(("A5", DQ), ("A5", Q), ("A4", E)),
        b(("A4", Q), ("D5", S), ("E5", S), ("F#5", Q), ("E5", S), ("D5", S)),
        b(("E5", Q), ("B4", E), ("D5", Q), ("C#5", S), ("B4", S)),
        b(("A4", Q), ("F#5", E), ("A4", Q), ("E5", E)),
        b(("D5", DQ), ("D5", DQ)),
    ]
    # Wave-like 8th-note arpeggios for Fl.2 / Alto in D
    arp_D = [
        b(("F#4", E), ("A4", E), ("D5", E), ("F#4", E), ("A4", E), ("D5", E)),
        b(("G4", E), ("B4", E), ("D5", E), ("G4", E), ("A4", E), ("C#5", E)),
        b(("F#4", E), ("A4", E), ("D5", E), ("F#4", E), ("A4", E), ("D5", E)),
        b(("A4", E), ("C#5", E), ("E5", E), ("G4", E), ("A4", E), ("C#5", E)),
    ] * 4
    alto_D = [
        b(("D4", DQ), ("A4", DQ)), b(("G4", DQ), ("A4", DQ)), b(("D4", DQ), ("A4", DQ)), b(("A4", DQ), ("G4", DQ)),
        b(("D4", DQ), ("A4", DQ)), b(("G4", DQ), ("A4", DQ)), b(("D4", DQ), ("A4", DQ)), b(("F#4", DH)),
        b(("A4", DQ), ("C#5", DQ)), b(("D4", DQ), ("B4", DQ)), b(("G4", DQ), ("B4", DQ)), b(("A4", DH)),
        b(("D4", DQ), ("A4", DQ)), b(("G4", DQ), ("A4", DQ)), b(("D4", DQ), ("A4", DQ)), b(("F#4", DH)),
    ]
    bass_D = [
        b(("D3", DH)), b(("G3", DQ), ("A3", DQ)), b(("D3", DH)), b(("A3", DH)),
        b(("D3", DH)), b(("G3", DQ), ("A3", DQ)), b(("D3", DQ), ("A3", DQ)), b(("D3", DH)),
        b(("A3", DH)), b(("D3", DQ), ("B3", DQ)), b(("G3", DH)), b(("A3", DH)),
        b(("D3", DH)), b(("G3", DQ), ("A3", DQ)), b(("D3", DQ), ("A3", DQ)), b(("D3", DH)),
    ]

    fl1, fl2, alto, bass = [], [], [], []
    # Intro (4 bars: ocean waves)
    fl1 += [b(("R", DH)), b(("R", DH)), b(("F#5", DQ), ("E5", DQ)), b(("D5", DH))]
    fl2 += [b(("D5", E), ("F#5", E), ("A5", E), ("F#5", E), ("D5", E), ("A4", E))] * 4
    alto += [b(("D4", DH)), b(("G4", DH)), b(("D4", DH)), b(("A4", DH))]
    bass += [b(("D3", DH)), b(("G3", DH)), b(("D3", DH)), b(("A3", DH))]
    # [A] Verse 1 (16 bars, D)
    fl1 += mel_D
    fl2 += arp_D
    alto += alto_D
    bass += bass_D
    # [B] Bridge D -> F (4 bars: D -> Dm -> Bb -> C7)
    fl1 += [b(("D5", DH)), b(("F5", DH)), b(("Bb5", DQ), ("A5", DQ)), b(("G5", DQ), ("C5", DQ))]
    fl2 += [b(("A4", DH)), b(("A4", DH)), b(("D5", DQ), ("F5", DQ)), b(("E5", DH))]
    alto += [b(("F#4", DH)), b(("F4", DH)), b(("F4", DH)), b(("E4", DH))]
    bass += [b(("D3", DH)), b(("D3", DH)), b(("Bb3", DH)), b(("C4", DH))]
    # [C] Verse 2 (16 bars, F = D + 3 semitones)
    for i in range(16):
        fl1.append(transpose_bar(mel_D[i], 3, True))
        fl2.append(transpose_bar(arp_D[i], 3, True))
        alto.append(transpose_bar(alto_D[i], 3, True))
        bass.append(transpose_bar(bass_D[i], 3, True))
    # [D] Coda F -> D (4 bars)
    fl1 += [b(("F5", DH)), b(("E5", DH)), b(("F#5", DQ), ("E5", DQ)), b(("D5", DH))]
    fl2 += [b(("C5", DH)), b(("C#5", DH)), b(("D5", DQ), ("A4", DQ)), b(("F#4", DH))]
    alto += [b(("A4", DH)), b(("G4", DH)), b(("A4", DH)), b(("D4", DH))]
    bass += [b(("F3", DH)), b(("A3", DH)), b(("A3", DH)), b(("D3", DH))]

    write_quartet(
        slug="068_hamabe_no_uta_flute_quartet",
        title="浜辺の歌（フルート四重奏）",
        subtitle="初の6/8拍子 / 波のアルペジオ＆短3度上・ヘ長調転調付きコンサート編曲",
        composer="成田為三 (1893-1945)",
        lyricist="林古渓 (1875-1947)",
        beats=6, beat_type=8, tempo=76,
        fl1=fl1, fl2=fl2, alto=alto, bass=bass,
        concert_keys={1: 2, 25: -1, 41: 2},
        rehearsals={1: "Intro", 5: "A", 21: "B", 25: "C", 41: "D"},
        dynamics={1: "p", 5: "mp", 13: "mf", 21: "mp", 25: "mf", 33: "f", 41: "p", 44: "pp"},
        use_flat_by_key={2: False, -1: True, 0: True},
    )


# ============================================================
# #8 赤とんぼ (048_akatombo) — 3/4拍子, Eb -> Gb -> Eb (40 bars)
# ============================================================
def build_akatombo():
    # 3/4 => 72 div/bar
    Q, E, H, DH = 24, 12, 48, 72
    mel_Eb = [
        b(("Bb4", E), ("Eb5", E), ("Eb5", 36), ("F5", E)),
        b(("G5", E), ("Bb5", E), ("Eb6", E), ("C6", E), ("Bb5", Q)),
        b(("C6", E), ("Eb5", E), ("Eb5", Q), ("F5", Q)),
        b(("G5", H), ("R", Q)),
        b(("G5", E), ("C6", E), ("Bb5", 36), ("C6", E)),
        b(("Eb6", E), ("C6", E), ("Bb5", E), ("C6", E), ("Bb5", E), ("G5", E)),
        b(("Bb5", E), ("G5", E), ("Eb5", E), ("G5", E), ("F5", E), ("Eb5", E)),
        b(("Eb5", H), ("R", Q)),
    ]
    harm_Eb = [
        b(("G4", E), ("Bb4", E), ("Bb4", 36), ("D5", E)),
        b(("Eb5", E), ("G5", E), ("Bb5", E), ("Ab5", E), ("G5", Q)),
        b(("Ab5", E), ("C5", E), ("Bb4", Q), ("D5", Q)),
        b(("Eb5", H), ("R", Q)),
        b(("Eb5", E), ("Ab5", E), ("G5", 36), ("Ab5", E)),
        b(("Bb5", E), ("Ab5", E), ("G5", E), ("Ab5", E), ("G5", E), ("Eb5", E)),
        b(("G5", E), ("Eb5", E), ("C5", E), ("Eb5", E), ("D5", E), ("Bb4", E)),
        b(("Bb4", H), ("R", Q)),
    ]
    alto_Eb = [
        b(("G4", DH)), b(("G4", H), ("F4", Q)), b(("Ab4", H), ("Ab4", Q)), b(("Bb4", H), ("R", Q)),
        b(("G4", H), ("Ab4", Q)), b(("G4", DH)), b(("Eb4", H), ("D4", Q)), b(("Eb4", H), ("R", Q)),
    ]
    bass_Eb = [
        b(("Eb3", DH)), b(("Eb3", H), ("C3", Q)), b(("Ab3", H), ("Bb3", Q)), b(("Eb3", H), ("R", Q)),
        b(("Eb3", H), ("Ab3", Q)), b(("Eb3", DH)), b(("C3", H), ("Bb3", Q)), b(("Eb3", H), ("R", Q)),
    ]

    fl1, fl2, alto, bass = [], [], [], []
    # Intro (4 bars)
    fl1 += [b(("R", DH)), b(("R", DH)), b(("G5", H), ("F5", Q)), b(("Eb5", DH))]
    fl2 += [b(("Bb4", DH)), b(("C5", DH)), b(("Eb5", H), ("D5", Q)), b(("Bb4", DH))]
    alto += [b(("G4", DH)), b(("Ab4", DH)), b(("G4", DH)), b(("G4", DH))]
    bass += [b(("Eb3", DH)), b(("Ab3", DH)), b(("Bb3", DH)), b(("Eb3", DH))]
    # [A] Verse 1 (8 bars, Eb)
    fl1 += mel_Eb; fl2 += harm_Eb; alto += alto_Eb; bass += bass_Eb
    # [B] Verse 2 (8 bars, Eb — Alto Flute Solo!)
    for i in range(8):
        fl1.append(harm_Eb[i])
        fl2.append(b(("Eb5", Q), ("G5", Q), ("Bb5", Q)) if i % 2 == 0 else b(("F5", Q), ("Ab5", Q), ("C5", Q)))
        alto.append(transpose_bar(mel_Eb[i], -12, True))
        bass.append(bass_Eb[i])
    # [C] Bridge Eb -> Gb (4 bars: Eb -> Ebm -> Cb -> Db7)
    fl1 += [b(("Eb5", DH)), b(("Gb5", DH)), b(("Cb5", DH)), b(("Db5", DH))]
    fl2 += [b(("Bb4", DH)), b(("Bb4", DH)), b(("Eb5", DH)), b(("F5", DH))]
    alto += [b(("G4", DH)), b(("Gb4", DH)), b(("Gb4", DH)), b(("F4", DH))]
    bass += [b(("Eb3", DH)), b(("Eb3", DH)), b(("B3", DH)), b(("Db4", DH))]
    # [D] Verse 3 (8 bars, Gb = Eb + 3 semitones)
    for i in range(8):
        fl1.append(transpose_bar(mel_Eb[i], 3, True))
        fl2.append(transpose_bar(harm_Eb[i], 3, True))
        alto.append(transpose_bar(alto_Eb[i], 3, True))
        bass.append(transpose_bar(bass_Eb[i], 3, True))
    # [E] Return & Coda Gb -> Eb (8 bars)
    fl1 += [
        b(("Gb5", DH)), b(("F5", DH)), b(("Eb5", DH)), b(("D5", DH)),
        b(("G5", H), ("F5", Q)), b(("Eb5", H), ("D5", Q)), b(("Eb5", DH)), b(("Eb5", DH)),
    ]
    fl2 += [
        b(("Db5", DH)), b(("D5", DH)), b(("Bb4", DH)), b(("Bb4", DH)),
        b(("Eb5", H), ("D5", Q)), b(("Bb4", H), ("Ab4", Q)), b(("G4", DH)), b(("G4", DH)),
    ]
    alto += [
        b(("Bb4", DH)), b(("Bb4", DH)), b(("G4", DH)), b(("F4", DH)),
        b(("G4", DH)), b(("F4", DH)), b(("G4", DH)), b(("G4", DH)),
    ]
    bass += [
        b(("Gb3", DH)), b(("Bb3", DH)), b(("C3", DH)), b(("Bb3", DH)),
        b(("Eb3", DH)), b(("Bb3", DH)), b(("Eb3", DH)), b(("Eb3", DH)),
    ]

    write_quartet(
        slug="048_akatombo_flute_quartet",
        title="赤とんぼ（フルート四重奏）",
        subtitle="夕暮れの叙情 / Alto Fluteソロ＆変ト長調（♭III）転調付きコンサート編曲",
        composer="山田耕筰 (1886-1965)",
        lyricist="三木露風 (1889-1964)",
        beats=3, beat_type=4, tempo=76,
        fl1=fl1, fl2=fl2, alto=alto, bass=bass,
        concert_keys={1: -3, 25: -6, 33: -3},
        rehearsals={1: "Intro", 5: "A", 13: "B", 21: "C", 25: "D", 33: "E"},
        dynamics={1: "p", 5: "mp", 13: "mp", 21: "mp", 25: "mf", 33: "p", 40: "pp"},
        use_flat_by_key={-3: True, -6: True},
    )


# ============================================================
# #9 アメイジング・グレイス (101_amazing_grace) — 3/4, Bb -> C -> D (60 bars)
# ============================================================
def build_amazing_grace():
    Q, E, H, DH = 24, 12, 48, 72
    mel_Bb = [
        b(("R", H), ("F4", Q)),
        b(("Bb4", H), ("D5", E), ("Bb4", E)),
        b(("D5", H), ("C5", Q)),
        b(("Bb4", H), ("G4", Q)),
        b(("F4", H), ("F4", Q)),
        b(("Bb4", H), ("D5", E), ("Bb4", E)),
        b(("D5", H), ("C5", Q)),
        b(("F5", DH)),
        b(("F5", H), ("D5", Q)),
        b(("F5", H), ("D5", E), ("Bb4", E)),
        b(("D5", H), ("C5", Q)),
        b(("Bb4", H), ("G4", Q)),
        b(("F4", H), ("F4", Q)),
        b(("Bb4", H), ("D5", E), ("Bb4", E)),
        b(("D5", H), ("C5", Q)),
        b(("Bb4", DH)),
    ]
    harm_Bb = [
        b(("R", H), ("D4", Q)),
        b(("D4", H), ("F4", Q)),
        b(("F4", H), ("Eb4", Q)),
        b(("D4", H), ("Eb4", Q)),
        b(("D4", H), ("D4", Q)),
        b(("D4", H), ("F4", Q)),
        b(("F4", H), ("Eb4", Q)),
        b(("A4", DH)),
        b(("A4", H), ("F4", Q)),
        b(("Bb4", H), ("F4", Q)),
        b(("F4", H), ("Eb4", Q)),
        b(("D4", H), ("Eb4", Q)),
        b(("D4", H), ("D4", Q)),
        b(("D4", H), ("F4", Q)),
        b(("F4", H), ("Eb4", Q)),
        b(("D4", DH)),
    ]
    alto_Bb = [
        b(("R", DH)),
        b(("Bb3", DH)), b(("Bb3", H), ("A3", Q)), b(("G3", H), ("Bb3", Q)), b(("Bb3", DH)),
        b(("Bb3", DH)), b(("Bb3", H), ("A3", Q)), b(("C4", DH)),
        b(("C4", H), ("Bb3", Q)), b(("D4", H), ("Bb3", Q)), b(("Bb3", H), ("A3", Q)), b(("G3", H), ("Bb3", Q)),
        b(("Bb3", DH)), b(("Bb3", DH)), b(("Bb3", H), ("A3", Q)), b(("F3", DH)),
    ]
    bass_Bb = [
        b(("R", DH)),
        b(("Bb3", DH)), b(("Bb3", H), ("F3", Q)), b(("G3", H), ("Eb3", Q)), b(("Bb3", DH)),
        b(("Bb3", DH)), b(("Bb3", H), ("F3", Q)), b(("F3", DH)),
        b(("F3", H), ("Bb3", Q)), b(("Bb3", DH)), b(("Bb3", H), ("F3", Q)), b(("G3", H), ("Eb3", Q)),
        b(("Bb3", DH)), b(("Bb3", DH)), b(("F3", DH)), b(("Bb3", DH)),
    ]

    fl1, fl2, alto, bass = [], [], [], []
    # Intro (4 bars, Bb)
    fl1 += [b(("R", DH)), b(("F5", DH)), b(("Eb5", DH)), b(("D5", DH))]
    fl2 += [b(("Bb4", DH)), b(("D5", DH)), b(("C5", DH)), b(("Bb4", DH))]
    alto += [b(("F4", DH)), b(("F4", DH)), b(("F4", DH)), b(("F4", DH))]
    bass += [b(("Bb3", DH)), b(("Bb3", DH)), b(("F3", DH)), b(("Bb3", DH))]
    # [A] Verse 1 (16 bars, Bb) — lift Fl.1 up 1 octave for soaring flute glow
    for i in range(16):
        fl1.append(transpose_bar(mel_Bb[i], 12, True))
        fl2.append(transpose_bar(harm_Bb[i], 12, True))
        alto.append(transpose_bar(alto_Bb[i], 12, True))
        bass.append(bass_Bb[i])
    # Bridge Bb -> C (2 bars: Bb -> G7)
    fl1 += [b(("D5", DH)), b(("F5", DH))]
    fl2 += [b(("Bb4", DH)), b(("B4", DH))]
    alto += [b(("F4", DH)), b(("D4", DH))]
    bass += [b(("Bb3", DH)), b(("G3", DH))]
    # [B] Verse 2 (16 bars, C = Bb + 2)
    for i in range(16):
        fl1.append(transpose_bar(mel_Bb[i], 14, False))
        fl2.append(transpose_bar(harm_Bb[i], 14, False))
        alto.append(transpose_bar(alto_Bb[i], 14, False))
        bass.append(transpose_bar(bass_Bb[i], 2, False))
    # Bridge C -> D (2 bars: C -> A7)
    fl1 += [b(("E5", DH)), b(("G5", DH))]
    fl2 += [b(("C5", DH)), b(("C#5", DH))]
    alto += [b(("G4", DH)), b(("E4", DH))]
    bass += [b(("C3", DH)), b(("A3", DH))]
    # [C] Verse 3 Climax (16 bars, D = Bb + 4)
    for i in range(16):
        fl1.append(transpose_bar(mel_Bb[i], 16, False))
        fl2.append(transpose_bar(harm_Bb[i], 16, False))
        alto.append(transpose_bar(alto_Bb[i], 16, False))
        bass.append(transpose_bar(bass_Bb[i], 4, False))
    # [D] Coda Amen (4 bars, D: G -> D -> G -> D)
    fl1 += [b(("G5", DH)), b(("F#5", DH)), b(("G5", DH)), b(("F#5", DH))]
    fl2 += [b(("D5", DH)), b(("D5", DH)), b(("B4", DH)), b(("A4", DH))]
    alto += [b(("B4", DH)), b(("A4", DH)), b(("G4", DH)), b(("F#4", DH))]
    bass += [b(("G3", DH)), b(("D3", DH)), b(("G3", DH)), b(("D3", DH))]

    write_quartet(
        slug="101_amazing_grace_flute_quartet",
        title="アメイジング・グレイス（フルート四重奏）",
        subtitle="賛美歌 / B♭ → C → D 段階的ステップアップ転調コンサート編曲",
        composer="Traditional / J. Newton",
        lyricist="John Newton (1725-1807)",
        beats=3, beat_type=4, tempo=82,
        fl1=fl1, fl2=fl2, alto=alto, bass=bass,
        concert_keys={1: -2, 23: 0, 41: 2},
        rehearsals={1: "Intro", 5: "A", 23: "B", 41: "C", 57: "D"},
        dynamics={1: "p", 5: "mp", 23: "mf", 41: "f", 57: "p", 60: "pp"},
        use_flat_by_key={-2: True, 0: False, 2: False},
    )


# ============================================================
# #10 さくらさくら (086_sakura_sakura) — 4/4, Miyako-bushi Am -> Em -> Am (40 bars)
# ============================================================
def build_sakura():
    Q, E, H, W = 24, 12, 48, 96
    mel_A = [
        b(("A5", Q), ("A5", Q), ("B5", H)),
        b(("A5", Q), ("A5", Q), ("B5", H)),
        b(("A5", Q), ("B5", Q), ("C6", Q), ("B5", Q)),
        b(("A5", Q), ("B5", E), ("A5", E), ("F5", H)),
        b(("E5", Q), ("C5", Q), ("E5", Q), ("F5", Q)),
        b(("E5", Q), ("E5", E), ("C5", E), ("B4", H)),
        b(("A5", Q), ("B5", Q), ("C6", Q), ("B5", Q)),
        b(("A5", Q), ("B5", E), ("A5", E), ("F5", H)),
        b(("E5", Q), ("C5", Q), ("E5", Q), ("F5", Q)),
        b(("E5", Q), ("E5", E), ("C5", E), ("B4", H)),
        b(("A5", Q), ("A5", Q), ("B5", H)),
        b(("A5", Q), ("A5", Q), ("B5", H)),
        b(("E5", Q), ("F5", Q), ("B5", E), ("A5", E), ("F5", Q)),
        b(("E5", H), ("E5", Q), ("R", Q)),
    ]
    # Open 5ths & floating koto-like ripples
    ripple_A = [b(("A4", E), ("E5", E), ("A4", E), ("E5", E), ("A4", E), ("E5", E), ("F5", E), ("E5", E))]
    fl1, fl2, alto, bass = [], [], [], []
    # Intro (4 bars: temple bell open fifths E-B / A-E)
    fl1 += [b(("R", W)), b(("R", W)), b(("E6", H), ("B5", H)), b(("A5", W))]
    fl2 += [b(("R", W)), b(("E5", W)), b(("E5", H), ("F5", H)), b(("E5", W))]
    alto += [b(("A4", W)), b(("A4", W)), b(("A4", W)), b(("A4", W))]
    bass += [b(("E3", W)), b(("E3", W)), b(("A3", W)), b(("A3", W))]
    # [A] Verse 1 (14 bars, Am Miyako-bushi)
    fl1 += mel_A
    fl2 += [b(("E5", H), ("E5", H)) if i in (0, 1, 10, 11) else b(("A4", Q), ("E5", Q), ("F5", Q), ("E5", Q)) for i in range(14)]
    alto += [b(("A4", W)) if i % 2 == 0 else b(("E4", W)) for i in range(14)]
    bass += [b(("A3", W)) if i % 2 == 0 else b(("E3", W)) for i in range(14)]
    # [B] Interlude (4 bars: falling petals)
    fl1 += [b(("E6", Q), ("C6", Q), ("B5", Q), ("A5", Q)), b(("F5", H), ("E5", H)), b(("B5", Q), ("C6", Q), ("E6", H)), b(("B5", W))]
    fl2 += ripple_A * 4
    alto += [b(("A4", H), ("F4", H)), b(("E4", W)), b(("A4", H), ("E4", H)), b(("E4", W))]
    bass += [b(("A3", W)), b(("F3", W)), b(("E3", W)), b(("B3", W))]
    # [C] Verse 2 (14 bars, Em Miyako-bushi = -5 semitones, Alto & Fl.2 weave)
    for i in range(14):
        fl1.append(transpose_bar(mel_A[i], -5, False))
        fl2.append(transpose_bar(ripple_A[0], -5, False))
        alto.append(b(("E4", W)) if i % 2 == 0 else b(("B3", W)))
        bass.append(b(("E3", W)) if i % 2 == 0 else b(("B3", W)))
    # [D] Coda (4 bars: return to Am, dissolving mist)
    fl1 += [b(("A5", Q), ("A5", Q), ("B5", H)), b(("E5", H), ("F5", H)), b(("E5", W)), b(("A5", W))]
    fl2 += [b(("E5", W)), b(("C5", W)), b(("B4", W)), b(("E5", W))]
    alto += [b(("A4", W)), b(("A4", W)), b(("E4", W)), b(("A4", W))]
    bass += [b(("A3", W)), b(("A3", W)), b(("E3", W)), b(("A3", W))]

    write_quartet(
        slug="086_sakura_sakura_flute_quartet",
        title="さくらさくら（フルート四重奏）",
        subtitle="日本古謡 / 都節音階・空虚五度＆波紋アルペジオによる幻想的和風編曲",
        composer="日本古謡 (Traditional)",
        lyricist="日本古謡",
        beats=4, beat_type=4, tempo=72,
        fl1=fl1, fl2=fl2, alto=alto, bass=bass,
        concert_keys={1: 0, 23: 1, 37: 0},
        rehearsals={1: "Intro", 5: "A", 19: "B", 23: "C", 37: "D"},
        dynamics={1: "p", 5: "mp", 19: "p", 23: "mf", 37: "p", 40: "pp"},
        use_flat_by_key={0: False, 1: False},
    )


if __name__ == "__main__":
    build_hamabe()
    build_akatombo()
    build_amazing_grace()
    build_sakura()
