"""
Update scores/ensembles/018_furusato_flute_quartet.musicxml (Fl.1, Fl.2, Alto Fl., Bass Fl.)
so that [A] (m.5-20), [C] (m.25-40), and [E] (m.45-60) match the corrected lead sheet
scores/leadsheets/018_furusato.musicxml note-for-note with matching harmonies.
Preserves Intro (m.1-4), [B] (m.21-24), and [D] (m.41-44) plus all instrument transpositions.
"""

from __future__ import annotations

import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LS_XML = ROOT / "scores" / "leadsheets" / "018_furusato.musicxml"
ENS_XML = ROOT / "scores" / "ensembles" / "018_furusato_flute_quartet.musicxml"

NOTE_TO_PC = {
    "C": 0, "C#": 1, "Db": 1, "D": 2, "D#": 3, "Eb": 3,
    "E": 4, "Fb": 4, "E#": 5, "F": 5, "F#": 6, "Gb": 6,
    "G": 7, "G#": 8, "Ab": 8, "A": 9, "A#": 10, "Bb": 10,
    "B": 11, "Cb": 11, "B#": 0,
}
FLAT_SPELL = ["C", "Db", "D", "Eb", "E", "F", "Gb", "G", "Ab", "A", "Bb", "B"]
SHARP_SPELL = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
TYPE_MAP = {72: ("half", True), 48: ("half", False), 36: ("quarter", True), 24: ("quarter", False), 12: ("eighth", False)}


def n2m(name: str) -> int:
    if name == "R":
        return -1
    if len(name) >= 3 and name[1] in ("#", "b"):
        return (int(name[2:]) + 1) * 12 + NOTE_TO_PC[name[:2]]
    return (int(name[1:]) + 1) * 12 + NOTE_TO_PC[name[0]]


def b(*items):
    return [(n2m(p) if p != "R" else -1, d) for p, d in items]


def read_leadsheet():
    part = ET.parse(LS_XML).getroot().find("part")
    bars = []
    for m in part.findall("measure"):
        ev = []
        for n in m.findall("note"):
            dur = int(n.findtext("duration"))
            if n.find("rest") is not None:
                ev.append((-1, dur))
            else:
                p = n.find("pitch")
                midi = (int(p.findtext("octave")) + 1) * 12 + NOTE_TO_PC[p.findtext("step")] + int(p.findtext("alter") or 0)
                ev.append((midi, dur))
        bars.append(ev)
    return bars


def tr(bars, semis: int):
    return [[(m + semis if m >= 0 else -1, d) for m, d in bar] for bar in bars]


def replace_measure_notes(measure_el: ET.Element, events: list[tuple[int, int]], use_flat: bool):
    # Preserve attributes, directions, barline; replace only <note> elements
    keep_before = []
    keep_after = []
    seen_note = False
    for child in list(measure_el):
        if child.tag == "note":
            seen_note = True
        elif child.tag == "barline" or seen_note:
            keep_after.append(child)
        else:
            keep_before.append(child)
        measure_el.remove(child)

    for el in keep_before:
        measure_el.append(el)

    spell = FLAT_SPELL if use_flat else SHARP_SPELL
    for midi, dur in events:
        typ, dot = TYPE_MAP[dur]
        note = ET.Element("note")
        if midi < 0:
            ET.SubElement(note, "rest")
        else:
            nm = spell[midi % 12]
            oc = midi // 12 - 1
            pitch = ET.SubElement(note, "pitch")
            ET.SubElement(pitch, "step").text = nm[0]
            if len(nm) == 2:
                ET.SubElement(pitch, "alter").text = "-1" if nm[1] == "b" else "1"
            ET.SubElement(pitch, "octave").text = str(oc)
        ET.SubElement(note, "duration").text = str(dur)
        ET.SubElement(note, "voice").text = "1"
        ET.SubElement(note, "type").text = typ
        if dot:
            ET.SubElement(note, "dot")
        measure_el.append(note)

    for el in keep_after:
        measure_el.append(el)


def main():
    ls_G = read_leadsheet()  # 16 bars in G (D4-E5)
    mel_G = tr(ls_G, 12)     # D5-E6
    mel_Bb = tr(ls_G, 15)    # F5-G6

    # Fl.2 harmony under Fl.1 in G (concert pitch)
    fl2_G = [
        b(("B4", 24), ("D5", 24), ("B4", 24)),
        b(("F#5", 36), ("G5", 12), ("F#5", 24)),
        b(("G5", 24), ("G5", 24), ("E5", 24)),
        b(("B5", 48), ("B4", 12), ("D5", 12)),
        b(("E5", 24), ("G5", 24), ("C6", 24)),
        b(("G5", 36), ("A5", 12), ("G5", 24)),
        b(("F#5", 24), ("F#5", 24), ("D5", 24)),
        b(("B4", 48), ("B4", 12), ("D5", 12)),
        b(("F#5", 12), ("E5", 12), ("F#5", 24), ("C5", 24)),
        b(("B4", 12), ("C5", 12), ("D5", 24), ("D5", 24)),
        b(("E5", 12), ("D5", 12), ("E5", 24), ("G5", 24)),
        b(("B5", 12), ("A5", 12), ("G5", 24), ("B4", 12), ("D5", 12)),
        b(("B5", 24), ("B5", 24), ("B5", 24)),
        b(("D5", 36), ("F#5", 12), ("G5", 24)),
        b(("E5", 24), ("E5", 24), ("F#5", 24)),
        b(("B4", 48), ("B4", 12), ("D5", 12)),
    ]

    # Alto Flute inner arpeggio in G (CONCERT pitch; written pitch is +5 semitones!)
    alto_G_concert = [
        b(("G4", 24), ("B4", 12), ("D5", 12), ("B4", 24)),
        b(("C5", 24), ("D5", 12), ("F#5", 12), ("D5", 24)),
        b(("D5", 24), ("B4", 12), ("D5", 12), ("G4", 24)),
        b(("G4", 24), ("B4", 12), ("D5", 12), ("B4", 24)),
        b(("G4", 24), ("C5", 12), ("E5", 12), ("C5", 24)),
        b(("D5", 24), ("B4", 12), ("D5", 12), ("G4", 24)),
        b(("C5", 24), ("D5", 12), ("C5", 12), ("A4", 24)),
        b(("B4", 24), ("D5", 12), ("B4", 12), ("G4", 24)),
        b(("C5", 24), ("D5", 12), ("C5", 12), ("A4", 24)),
        b(("G4", 24), ("B4", 12), ("D5", 12), ("B4", 24)),
        b(("G4", 24), ("C5", 12), ("E5", 12), ("C5", 24)),
        b(("D5", 24), ("B4", 12), ("D5", 12), ("G4", 24)),
        b(("G4", 24), ("B4", 12), ("D5", 12), ("B4", 24)),
        b(("B4", 24), ("D5", 12), ("B4", 12), ("G4", 24)),
        b(("G4", 24), ("A4", 12), ("C5", 12), ("D5", 24)),
        b(("D5", 24), ("B4", 12), ("D5", 12), ("G4", 24)),
    ]

    # Bass Flute bassline in G (CONCERT pitch; written pitch is +12 semitones!)
    bass_G_concert = [
        b(("G3", 48), ("D4", 24)),
        b(("D3", 48), ("A3", 24)),
        b(("G3", 48), ("C4", 24)),
        b(("G3", 48), ("D4", 24)),
        b(("C4", 48), ("G3", 24)),
        b(("G3", 48), ("D4", 24)),
        b(("D3", 48), ("F#3", 24)),
        b(("G3", 48), ("D4", 24)),
        b(("D3", 48), ("A3", 24)),
        b(("G3", 48), ("D4", 24)),
        b(("C4", 48), ("G3", 24)),
        b(("G3", 48), ("D4", 24)),
        b(("G3", 48), ("B3", 24)),
        b(("G3", 48), ("D4", 24)),
        b(("C4", 48), ("D4", 24)),
        b(("G3", 48), ("D3", 24)),
    ]

    tree = ET.parse(ENS_XML)
    root = tree.getroot()
    parts = root.findall("part")
    p1_m, p2_m, p3_m, p4_m = [p.findall("measure") for p in parts]

    # Apply to [A] m.5-20 (idx 4..19, G), [C] m.25-40 (idx 24..39, Bb), [E] m.45-60 (idx 44..59, G)
    sections = [
        (4,  False, mel_G,  fl2_G,              tr(alto_G_concert, 5), tr(bass_G_concert, 12)),
        (24, True,  mel_Bb, tr(fl2_G, 3),       tr(alto_G_concert, 8), tr(bass_G_concert, 15)),
        (44, False, mel_G,  fl2_G,              tr(alto_G_concert, 5), tr(bass_G_concert, 12)),
    ]
    for start_idx, use_flat, s1, s2, s3, s4 in sections:
        for i in range(16):
            mi = start_idx + i
            replace_measure_notes(p1_m[mi], s1[i], use_flat)
            replace_measure_notes(p2_m[mi], s2[i], use_flat)
            replace_measure_notes(p3_m[mi], s3[i], use_flat)
            replace_measure_notes(p4_m[mi], s4[i], use_flat)

    ET.indent(tree, space="  ")
    tree.write(ENS_XML, encoding="utf-8", xml_declaration=True)
    print("UPDATED_SPECIAL_QUARTET_018")


if __name__ == "__main__":
    main()
