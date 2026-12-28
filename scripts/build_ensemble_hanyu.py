"""
オトトキ — 埴生の宿（Home! Sweet Home!）フルート四重奏 MusicXML 生成スクリプト

構成: 全60小節 / 4/4拍子 / ♩=76 / 調性 F → D♭ → F（ヘ長調 → 変ニ長調(♭VI) → ヘ長調）
編成: Flute 1 / Flute 2 / Alto Flute (in G) / Bass Flute

既存5曲（春が来た・故郷・荒城の月・花・冬景色）と被らない設計:
  - 調性: 初のヘ長調 (F) 〜 ♭VI 変ニ長調 (D♭) のロマン派的遠隔転調
  - Intro: 教会鐘・オルゴール風の静謐なコラール導入 (F → Dm7 → B♭M7 → C7)
  - [A] 1番 (F): Fl.1 温かい中〜高音域メロディ + Fl.2 3度/6度ハモリ + Alto 内声 + Bass 深低音
  - [B] 転調ブリッジ (F → D♭): 同主短調借用 Fm7 → G♭M7 → A♭7
  - [C] 2番 (D♭): Fl.2主旋律 → Alto Flute朗々ソロ(上2声アルペジオ光のカーテン) → Fl.1高音クライマックス
  - [D] Coda (D♭ → F): C7sus4 → C7 → F(add9) の半音階的回帰と静かな余韻

使い方:
  python scripts/build_ensemble_hanyu.py
"""

from __future__ import annotations

import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT_XML = ROOT / "scores" / "ensembles" / "084_hanyu_no_yado_flute_quartet.musicxml"

DIV = 24          # quarter note = 24 divisions
BAR_DIV = 96      # 4/4 = 96 divisions

NOTE_TO_PC = {
    "C": 0, "C#": 1, "Db": 1, "D": 2, "D#": 3, "Eb": 3,
    "E": 4, "Fb": 4, "E#": 5, "F": 5, "F#": 6, "Gb": 6,
    "G": 7, "G#": 8, "Ab": 8, "A": 9, "A#": 10, "Bb": 10,
    "B": 11, "Cb": 11, "B#": 0,
}

# Spelling tables for F major (-1) and Db major (-5)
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
    """Convert pitch name like 'C5', 'Bb4', 'Db6' to MIDI number."""
    if name == "R":
        return -1
    if len(name) >= 3 and name[1] in ("#", "b"):
        pc = NOTE_TO_PC[name[:2]]
        octv = int(name[2:])
    else:
        pc = NOTE_TO_PC[name[0]]
        octv = int(name[1:])
    return (octv + 1) * 12 + pc


def m2xml(midi: int, use_flat: bool = True) -> tuple[str, int, int]:
    """Return (step, alter, octave) from MIDI number."""
    names = FLAT_SPELL if use_flat else SHARP_SPELL
    nm = names[midi % 12]
    octv = midi // 12 - 1
    if len(nm) == 2:
        step = nm[0]
        alter = -1 if nm[1] == "b" else 1
    else:
        step = nm
        alter = 0
    return step, alter, octv


def emit_event(midi: int, dur: int, use_flat: bool = True, dyn: str | None = None,
               tie_start: bool = False, tie_stop: bool = False,
               slur_start: bool = False, slur_stop: bool = False) -> str:
    """Emit a single MusicXML <note> (splitting non-standard durations with ties if needed)."""
    if dur not in TYPE_MAP:
        # Split greedily
        parts = []
        rem = dur
        for d in (96, 72, 48, 36, 24, 18, 12, 6):
            while rem >= d:
                parts.append(d)
                rem -= d
        assert rem == 0, f"Unsupported duration {dur}"
        chunks = []
        for idx, pd in enumerate(parts):
            ts = tie_start or (idx < len(parts) - 1 and midi >= 0)
            tp = tie_stop or (idx > 0 and midi >= 0)
            chunks.append(
                emit_event(
                    midi, pd, use_flat,
                    dyn=dyn if idx == 0 else None,
                    tie_start=ts, tie_stop=tp,
                    slur_start=slur_start if idx == 0 else False,
                    slur_stop=slur_stop if idx == len(parts) - 1 else False,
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
        step, alter, octv = m2xml(midi, use_flat)
        out.append("        <pitch>\n")
        out.append(f"          <step>{step}</step>\n")
        if alter != 0:
            out.append(f"          <alter>{alter}</alter>\n")
        out.append(f"          <octave>{octv}</octave>\n")
        out.append("        </pitch>\n")
    out.append(f"        <duration>{dur}</duration>\n")
    if tie_stop and midi >= 0:
        out.append('        <tie type="stop"/>\n')
    if tie_start and midi >= 0:
        out.append('        <tie type="start"/>\n')
    out.append("        <voice>1</voice>\n")
    out.append(f"        <type>{typ}</type>\n")
    if dot:
        out.append("        <dot/>\n")
    nots = []
    if tie_stop and midi >= 0:
        nots.append('<tied type="stop"/>')
    if tie_start and midi >= 0:
        nots.append('<tied type="start"/>')
    if slur_start and midi >= 0:
        nots.append('<slur type="start" number="1"/>')
    if slur_stop and midi >= 0:
        nots.append('<slur type="stop" number="1"/>')
    if nots:
        out.append(f"        <notations>{''.join(nots)}</notations>\n")
    out.append("      </note>\n")
    return "".join(out)


def check_bar(events: list[tuple[str, int]], label: str) -> None:
    total = sum(d for _, d in events)
    assert total == BAR_DIV, f"Bar {label} duration mismatch: {total} != {BAR_DIV} ({events})"


def b(*items) -> list[tuple[str, int]]:
    """Shorthand: b(('F5', 24), ('A5', 24), ('A5', 12), ...)"""
    return list(items)


def transpose_bar(events: list[tuple[str, int]], semis: int) -> list[tuple[str, int]]:
    """Transpose concert-pitch bar events by semitones."""
    res = []
    for p, d in events:
        if p == "R":
            res.append(("R", d))
        else:
            midi = n2m(p) + semis
            st, al, oc = m2xml(midi, use_flat=True)
            nm = f"{st}{'b' if al == -1 else '#' if al == 1 else ''}{oc}"
            res.append((nm, d))
    return res


def build_score_data():
    """
    Build all 60 measures in CONCERT pitch for 4 parts:
      fl1, fl2, alto, bass
    Each bar is a list of (pitch_str_or_R, duration_in_divisions).
    """
    # --- Core 24-bar melody in F major (concert pitch: F5 = MIDI 77) ---
    # Beat-aligned cleanly in 4/4 (every bar sums to 96 divisions = 4 quarters)
    Q, H, E, DQ, DH, W = 24, 48, 12, 36, 72, 96

    mel_F = [
        # A1 (m.1-8)
        b(("F5", Q), ("A5", Q), ("A5", E), ("Bb5", E), ("Bb5", Q)),     # 1: F -> Bb
        b(("Bb5", E), ("C6", E), ("C6", Q), ("C6", Q), ("A5", Q)),      # 2: C7 -> F
        b(("C6", Q), ("Bb5", Q), ("A5", Q), ("Bb5", Q)),                # 3: C7
        b(("G5", Q), ("A5", H), ("R", Q)),                              # 4: F
        b(("F5", Q), ("A5", Q), ("A5", E), ("Bb5", E), ("Bb5", Q)),     # 5: F -> Bb
        b(("Bb5", E), ("C6", E), ("C6", Q), ("C6", Q), ("A5", Q)),      # 6: C7 -> F
        b(("C6", Q), ("Bb5", Q), ("Bb5", E), ("A5", E), ("Bb5", Q)),    # 7: Bb -> C7
        b(("G5", Q), ("F5", H), ("R", Q)),                              # 8: F
        # B (m.9-16) "帰る家路の / 夢にさえ"
        b(("C6", Q), ("F6", Q), ("F6", E), ("E6", E), ("D6", Q)),       # 9: F -> Bb
        b(("D6", E), ("C6", E), ("C6", Q), ("C6", Q), ("G5", Q)),       # 10: C7 -> F
        b(("C6", Q), ("Bb5", Q), ("A5", Q), ("Bb5", Q)),                # 11: C7
        b(("G5", Q), ("A5", H), ("R", Q)),                              # 12: F
        b(("C6", Q), ("F6", Q), ("F6", E), ("E6", E), ("D6", Q)),       # 13: F -> Bb
        b(("D6", E), ("C6", E), ("C6", Q), ("C6", Q), ("A5", Q)),       # 14: C7 -> F
        b(("C6", Q), ("Bb5", Q), ("Bb5", E), ("A5", E), ("Bb5", Q)),    # 15: Bb -> C7
        b(("G5", Q), ("F5", H), ("R", Q)),                              # 16: F
        # C (m.17-24) "ホーム・スイート・ホーム" refrain
        b(("F5", Q), ("C6", H), ("C6", Q)),                             # 17: F
        b(("Bb5", H), ("G5", Q), ("G5", Q)),                            # 18: C7
        b(("F5", H), ("G5", Q), ("G5", Q)),                             # 19: F -> C7
        b(("A5", H), ("R", H)),                                         # 20: F
        b(("C6", Q), ("F6", Q), ("F6", E), ("E6", E), ("D6", Q)),       # 21: F -> Bb
        b(("D6", E), ("C6", E), ("C6", Q), ("C6", Q), ("A5", Q)),       # 22: C7 -> F
        b(("C6", Q), ("C6", Q), ("D6", Q), ("Bb5", Q)),                 # 23: C7 -> Bb
        b(("G5", Q), ("F5", H), ("R", Q)),                              # 24: F
    ]

    # Harmonizing Fl.2 (gentle 3rds / 6ths / counter) in F major
    harm_F = [
        b(("A4", Q), ("F5", Q), ("F5", E), ("G5", E), ("G5", Q)),
        b(("G5", E), ("A5", E), ("G5", Q), ("E5", Q), ("F5", Q)),
        b(("A5", Q), ("G5", Q), ("F5", Q), ("G5", Q)),
        b(("E5", Q), ("F5", H), ("R", Q)),
        b(("A4", Q), ("F5", Q), ("F5", E), ("G5", E), ("G5", Q)),
        b(("G5", E), ("A5", E), ("G5", Q), ("E5", Q), ("F5", Q)),
        b(("A5", Q), ("G5", Q), ("G5", E), ("F5", E), ("E5", Q)),
        b(("E5", Q), ("C5", H), ("R", Q)),
        b(("A5", Q), ("A5", Q), ("A5", E), ("G5", E), ("F5", Q)),
        b(("F5", E), ("E5", E), ("E5", Q), ("E5", Q), ("E5", Q)),
        b(("A5", Q), ("G5", Q), ("F5", Q), ("E5", Q)),
        b(("E5", Q), ("F5", H), ("R", Q)),
        b(("A5", Q), ("A5", Q), ("A5", E), ("G5", E), ("F5", Q)),
        b(("F5", E), ("E5", E), ("E5", Q), ("E5", Q), ("F5", Q)),
        b(("A5", Q), ("G5", Q), ("G5", E), ("F5", E), ("E5", Q)),
        b(("E5", Q), ("C5", H), ("R", Q)),
        b(("C5", Q), ("A5", H), ("A5", Q)),
        b(("G5", H), ("E5", Q), ("E5", Q)),
        b(("C5", H), ("E5", Q), ("E5", Q)),
        b(("F5", H), ("C5", Q), ("R", Q)),
        b(("A5", Q), ("A5", Q), ("A5", E), ("G5", E), ("F5", Q)),
        b(("F5", E), ("E5", E), ("E5", Q), ("E5", Q), ("F5", Q)),
        b(("E5", Q), ("E5", Q), ("F5", Q), ("G5", Q)),
        b(("E5", Q), ("C5", H), ("R", Q)),
    ]

    # Alto Flute inner voice (CONCERT pitch, warm C4-C5) in F major
    alto_F = [
        b(("F4", H), ("D4", H)),
        b(("E4", H), ("F4", H)),
        b(("E4", Q), ("G4", Q), ("F4", Q), ("E4", Q)),
        b(("C4", Q), ("F4", H), ("R", Q)),
        b(("C4", H), ("D4", H)),
        b(("E4", H), ("F4", Q), ("C4", Q)),
        b(("F4", Q), ("D4", Q), ("E4", Q), ("C4", Q)),
        b(("C4", Q), ("A3", H), ("R", Q)),
        b(("F4", H), ("F4", H)),
        b(("E4", Q), ("G4", Q), ("F4", Q), ("E4", Q)),
        b(("E4", H), ("G4", H)),
        b(("C4", Q), ("F4", H), ("R", Q)),
        b(("F4", H), ("F4", H)),
        b(("E4", H), ("F4", H)),
        b(("F4", Q), ("D4", Q), ("E4", Q), ("C4", Q)),
        b(("C4", Q), ("A3", H), ("R", Q)),
        b(("C4", Q), ("F4", H), ("F4", Q)),
        b(("E4", H), ("C4", H)),
        b(("C4", H), ("E4", H)),
        b(("F4", Q), ("C4", Q), ("F4", Q), ("R", Q)),
        b(("F4", H), ("F4", H)),
        b(("E4", H), ("F4", H)),
        b(("E4", Q), ("G4", Q), ("F4", Q), ("D4", Q)),
        b(("C4", Q), ("A3", H), ("R", Q)),
    ]

    # Bass Flute (CONCERT pitch, deep F3-C4; written +12 semitones => F4-C5, true Bass Flute range!)
    bass_F = [
        b(("F3", H), ("Bb3", H)),
        b(("C4", H), ("F3", H)),
        b(("C4", H), ("C4", H)),
        b(("C4", Q), ("F3", H), ("R", Q)),
        b(("F3", H), ("Bb3", H)),
        b(("C4", H), ("F3", H)),
        b(("Bb3", H), ("C4", H)),
        b(("C4", Q), ("F3", H), ("R", Q)),
        b(("F3", H), ("Bb3", H)),
        b(("C4", H), ("F3", H)),
        b(("C4", H), ("C4", H)),
        b(("C4", Q), ("F3", H), ("R", Q)),
        b(("F3", H), ("Bb3", H)),
        b(("C4", H), ("F3", H)),
        b(("Bb3", H), ("C4", H)),
        b(("C4", Q), ("F3", H), ("R", Q)),
        b(("F3", DH), ("F3", Q)),
        b(("C4", H), ("C4", H)),
        b(("F3", H), ("C4", H)),
        b(("F3", H), ("R", H)),
        b(("F3", H), ("Bb3", H)),
        b(("C4", H), ("F3", H)),
        b(("C4", H), ("Bb3", H)),
        b(("C4", Q), ("F3", H), ("R", Q)),
    ]

    # --- Build full 60 bars ---
    fl1: list[list[tuple[str, int]]] = []
    fl2: list[list[tuple[str, int]]] = []
    alto: list[list[tuple[str, int]]] = []
    bass: list[list[tuple[str, int]]] = []

    # Intro (m.1-4, F major: bell-like chorale F -> Dm7 -> BbM7 -> C7)
    fl1 += [
        b(("R", H), ("C5", Q), ("F5", Q)),
        b(("A5", DH), ("G5", Q)),
        b(("F5", H), ("D5", H)),
        b(("E5", H), ("G5", H)),
    ]
    fl2 += [
        b(("R", W)),
        b(("F5", DH), ("E5", Q)),
        b(("D5", H), ("Bb4", H)),
        b(("C5", H), ("E5", H)),
    ]
    alto += [
        b(("A4", W)),
        b(("A4", W)),
        b(("F4", H), ("F4", H)),
        b(("G4", H), ("Bb4", H)),
    ]
    bass += [
        b(("F3", W)),
        b(("D3", W)),
        b(("Bb3", W)),
        b(("C4", W)),
    ]

    # [A] Verse 1 (m.5-28, F major)
    fl1 += mel_F
    fl2 += harm_F
    alto += alto_F
    bass += bass_F

    # [B] Modulation bridge (m.29-32, F -> Fm7 -> GbM7 -> Ab7 -> Db)
    fl1 += [
        b(("F5", H), ("Ab5", H)),
        b(("Ab5", H), ("Gb5", H)),
        b(("Gb5", Q), ("F5", Q), ("Eb5", H)),
        b(("Eb5", H), ("Ab5", Q), ("Ab5", Q)),
    ]
    fl2 += [
        b(("C5", H), ("Eb5", H)),
        b(("F5", H), ("Db5", H)),
        b(("Db5", H), ("Bb4", H)),
        b(("C5", H), ("Eb5", H)),
    ]
    alto += [
        b(("A4", H), ("Ab4", H)),
        b(("Ab4", H), ("Ab4", H)),
        b(("Gb4", H), ("Gb4", H)),
        b(("Gb4", H), ("Gb4", H)),
    ]
    bass += [
        b(("F3", H), ("F3", H)),
        b(("F3", H), ("Eb3", H)),
        b(("Gb3", H), ("Gb3", H)),
        b(("Ab3", H), ("Ab3", H)),
    ]

    # [C] Verse 2 (m.33-56, Db major = F major transposed -4 semitones)
    mel_Db = [transpose_bar(x, -4) for x in mel_F]
    harm_Db = [transpose_bar(x, -4) for x in harm_F]
    alto_Db = [transpose_bar(x, -4) for x in alto_F]
    bass_Db = [transpose_bar(x, -4) for x in bass_F]

    # Ensure Alto Flute written pitch never drops below C4 (concert G3 = MIDI 55)
    for bi, bar in enumerate(alto_Db):
        fixed = []
        for p, d in bar:
            if p != "R" and n2m(p) < 55:
                st, al, oc = m2xml(n2m(p) + 12, use_flat=True)
                p = f"{st}{'b' if al == -1 else '#' if al == 1 else ''}{oc}"
            fixed.append((p, d))
        alto_Db[bi] = fixed

    for i in range(24):
        if i < 8:
            # m.33-40: Fl.2 sings melody! Fl.1 floats delicate upper harmony (+12 above harm_Db)
            fl1.append(transpose_bar(harm_Db[i], 0))
            fl2.append(mel_Db[i])
            alto.append(alto_Db[i])
            bass.append(bass_Db[i])
        elif i < 16:
            # m.41-48: Alto Flute sings the soaring melody! (concert Db4-Db5)
            # Fl.1 & Fl.2 weave airy 8th-note curtain on chord tones
            alto.append(transpose_bar(mel_Db[i], -12))
            fl1.append(transpose_bar(mel_Db[i], 0) if i in (12, 13, 14, 15) else b(("Ab5", Q), ("F5", Q), ("Db5", Q), ("F5", Q)))
            fl2.append(transpose_bar(harm_Db[i], 0))
            bass.append(bass_Db[i])
        else:
            # m.49-56: Climax! Fl.1 takes the shining upper octave, full quartet blooms
            fl1.append(transpose_bar(mel_Db[i], 0))
            fl2.append(transpose_bar(harm_Db[i], 0))
            alto.append(alto_Db[i])
            bass.append(bass_Db[i])

    # [D] Coda (m.57-60, Db -> C7sus4 -> C7 -> F(add9))
    fl1 += [
        b(("Ab5", H), ("G5", H)),
        b(("F5", H), ("E5", H)),
        b(("G5", H), ("F5", H)),
        b(("F5", W)),
    ]
    fl2 += [
        b(("F5", H), ("E5", H)),
        b(("C5", H), ("Bb4", H)),
        b(("C5", H), ("A4", H)),
        b(("A4", W)),
    ]
    alto += [
        b(("Db4", H), ("C4", H)),
        b(("Bb3", H), ("G3", H)),
        b(("A3", H), ("G3", H)),
        b(("G3", W)),
    ]
    bass += [
        b(("Db4", H), ("C4", H)),
        b(("C4", H), ("C4", H)),
        b(("C4", H), ("F3", H)),
        b(("F3", W)),
    ]

    assert len(fl1) == len(fl2) == len(alto) == len(bass) == 60
    for idx in range(60):
        check_bar(fl1[idx], f"fl1 m.{idx + 1}")
        check_bar(fl2[idx], f"fl2 m.{idx + 1}")
        check_bar(alto[idx], f"alto m.{idx + 1}")
        check_bar(bass[idx], f"bass m.{idx + 1}")
        for p, _ in alto[idx]:
            if p != "R":
                assert n2m(p) + 5 >= 60, f"Alto written < C4 at m.{idx+1}: {p}"
        for p, _ in bass[idx]:
            if p != "R":
                assert n2m(p) + 12 >= 60, f"Bass written < C4 at m.{idx+1}: {p}"

    return fl1, fl2, alto, bass


def part_xml(
    part_id: str,
    bars: list[list[tuple[str, int]]],
    key_schedule: dict[int, int],
    transpose_xml: str,
    transpose_semis: int,
    rehearsals: dict[int, str],
    dynamics: dict[int, str],
    include_tempo: bool = False,
) -> str:
    out = [f'  <part id="{part_id}">\n']
    for i, raw_bar in enumerate(bars):
        mnum = i + 1
        out.append(f'    <measure number="{mnum}">\n')
        if mnum > 1 and (mnum - 1) % 4 == 0:
            out.append('      <print new-system="yes"/>\n')
        if mnum == 1:
            out.append("      <attributes>\n")
            out.append(f"        <divisions>{DIV}</divisions>\n")
            out.append(f"        <key><fifths>{key_schedule[1]}</fifths><mode>major</mode></key>\n")
            out.append("        <time><beats>4</beats><beat-type>4</beat-type></time>\n")
            out.append("        <clef><sign>G</sign><line>2</line></clef>\n")
            if transpose_xml:
                out.append(f"        {transpose_xml}\n")
            out.append("      </attributes>\n")
            if include_tempo:
                out.append('      <direction placement="above">\n')
                out.append('        <direction-type><metronome><beat-unit>quarter</beat-unit><per-minute>76</per-minute></metronome></direction-type>\n')
                out.append('        <sound tempo="76"/>\n')
                out.append('      </direction>\n')
        elif mnum in key_schedule:
            out.append(f'      <attributes><key><fifths>{key_schedule[mnum]}</fifths><mode>major</mode></key></attributes>\n')

        if mnum in rehearsals:
            out.append(
                f'      <direction placement="above"><direction-type>'
                f'<rehearsal font-weight="bold" font-size="12">{rehearsals[mnum]}</rehearsal>'
                f'</direction-type></direction>\n'
            )

        written_bar = transpose_bar(raw_bar, transpose_semis) if transpose_semis else raw_bar
        dyn_m = dynamics.get(mnum)
        for ev_idx, (p, d) in enumerate(written_bar):
            midi = n2m(p) if p != "R" else -1
            out.append(emit_event(midi, d, use_flat=True, dyn=dyn_m if ev_idx == 0 else None))
        if mnum == 60:
            out.append('      <barline location="right"><bar-style>light-heavy</bar-style></barline>\n')
        out.append("    </measure>\n")
    out.append("  </part>\n")
    return "".join(out)


def main() -> None:
    fl1, fl2, alto, bass = build_score_data()

    rehearsals = {
        1: "Intro",
        5: "A",
        29: "B",
        33: "C",
        57: "D",
    }
    dynamics = {
        1: "p",
        5: "mp",
        13: "mf",
        21: "mf",
        29: "mp",
        33: "mp",
        41: "mf",
        49: "f",
        57: "p",
        60: "pp",
    }

    # Concert key schedule: m.1 = F (-1), m.33 = Db (-5), m.57 = F (-1)
    concert_keys = {1: -1, 33: -5, 57: -1}
    # Alto Flute (in G) written +5 semitones => fifths + 1: F->C (0), Db->Ab (-4)
    alto_keys = {1: 0, 33: -4, 57: 0}

    header = """<?xml version="1.0" encoding="utf-8"?>
<!DOCTYPE score-partwise PUBLIC "-//Recordare//DTD MusicXML 4.0 Partwise//EN" "http://www.musicxml.org/dtd/partwise.dtd">
<score-partwise version="4.0">
  <work><work-title>埴生の宿（フルート四重奏）</work-title></work>
  <identification>
    <creator type="composer">ヘンリー・ローリー・ビショップ (1786-1855)</creator>
    <creator type="lyricist">里見義 訳詞</creator>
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
  <credit page="1"><credit-words default-x="595" default-y="1615" justify="center" valign="top" font-size="21" font-weight="bold">埴生の宿（フルート四重奏）</credit-words></credit>
  <credit page="1"><credit-words default-x="595" default-y="1576" justify="center" valign="top" font-size="10.5">Home! Sweet Home! / コラール導入＆変ニ長調（♭VI）転調・Alto独奏付きコンサート編曲</credit-words></credit>
  <credit page="1"><credit-words default-x="1120" default-y="1542" justify="right" valign="top" font-size="9.5">作曲: H. R. Bishop / 訳詞: 里見義</credit-words></credit>
  <credit page="1"><credit-words default-x="70" default-y="1542" justify="left" valign="top" font-size="9.5">Public Domain (PD)</credit-words></credit>
  <part-list>
    <part-group type="start" number="1"><group-symbol>bracket</group-symbol><group-barline>yes</group-barline></part-group>
    <score-part id="P1">
      <part-name>Flute 1</part-name><part-abbreviation>Fl. 1</part-abbreviation>
      <score-instrument id="P1-I1"><instrument-name>Flute</instrument-name><instrument-sound>wind.flutes.flute</instrument-sound></score-instrument>
      <midi-instrument id="P1-I1"><midi-channel>1</midi-channel><midi-program>74</midi-program><volume>112</volume><pan>-30</pan></midi-instrument>
    </score-part>
    <score-part id="P2">
      <part-name>Flute 2</part-name><part-abbreviation>Fl. 2</part-abbreviation>
      <score-instrument id="P2-I1"><instrument-name>Flute</instrument-name><instrument-sound>wind.flutes.flute</instrument-sound></score-instrument>
      <midi-instrument id="P2-I1"><midi-channel>2</midi-channel><midi-program>74</midi-program><volume>90</volume><pan>-10</pan></midi-instrument>
    </score-part>
    <score-part id="P3">
      <part-name>Alto Flute (in G)</part-name><part-abbreviation>A. Fl.</part-abbreviation>
      <score-instrument id="P3-I1"><instrument-name>Alto Flute</instrument-name><instrument-sound>wind.flutes.flute.alto</instrument-sound></score-instrument>
      <midi-instrument id="P3-I1"><midi-channel>3</midi-channel><midi-program>74</midi-program><volume>78</volume><pan>15</pan></midi-instrument>
    </score-part>
    <score-part id="P4">
      <part-name>Bass Flute</part-name><part-abbreviation>B. Fl.</part-abbreviation>
      <score-instrument id="P4-I1"><instrument-name>Bass Flute</instrument-name><instrument-sound>wind.flutes.flute.bass</instrument-sound></score-instrument>
      <midi-instrument id="P4-I1"><midi-channel>4</midi-channel><midi-program>74</midi-program><volume>76</volume><pan>30</pan></midi-instrument>
    </score-part>
    <part-group type="stop" number="1"/>
  </part-list>
"""

    xml_text = (
        header
        + part_xml("P1", fl1, concert_keys, "", 0, rehearsals, dynamics, include_tempo=True)
        + part_xml("P2", fl2, concert_keys, "", 0, {}, dynamics)
        + part_xml("P3", alto, alto_keys, "<transpose><diatonic>-3</diatonic><chromatic>-5</chromatic></transpose>", 5, {}, dynamics)
        + part_xml("P4", bass, concert_keys, "<transpose><diatonic>0</diatonic><chromatic>0</chromatic><octave-change>-1</octave-change></transpose>", 12, {}, dynamics)
        + "</score-partwise>\n"
    )

    OUT_XML.write_text(xml_text, encoding="utf-8")
    # Validate well-formed XML
    ET.parse(OUT_XML)
    print(f"WROTE & VALIDATED: {OUT_XML} (60 bars, F -> Db -> F)")


if __name__ == "__main__":
    main()
