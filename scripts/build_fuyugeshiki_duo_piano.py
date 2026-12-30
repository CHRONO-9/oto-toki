"""
オトトキ — 016 冬景色（フルート2本＋ピアノ・初級）生成＆音源ミキシングスクリプト
- 主旋律は scores/leadsheets/016_fuyugeshiki.musicxml から忠実に読み込み
- Fl.1 / Fl.2 の主旋律交代とフレーズ間の「合いの手（対旋律）」を重視
- MuseScore 4 で PDF / ページ別 SVG / パート別ステム (fl1, fl2, piano) を書き出し
- ffmpeg で主旋律追従型ダイナミック・ミキシング (mix.mp3) ＋ 区間別 volumedetect 検証を実行
"""

from __future__ import annotations

import re
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

import imageio_ffmpeg

sys.path.insert(0, str(Path(__file__).resolve().parent))
from build_flute_duo_piano import (  # noqa: E402
    ENS_DIR,
    ROOT,
    b,
    pb,
    read_leadsheet_bars,
    transpose_ls_bars,
    write_duo_piano,
)

MUSESCORE_EXE = Path(r"C:\Program Files\MuseScore 4\bin\MuseScore4.exe")
SLUG = "016_fuyugeshiki_flute_duo_piano"
TEMPO = 80
BAR_SEC = 3.0 * (60.0 / TEMPO)  # 2.25s per bar


def build_score() -> Path:
    mel_G = read_leadsheet_bars("016_fuyugeshiki.musicxml")
    mel_G_hi = transpose_ls_bars(mel_G, 12)   # D5 - E6 (Verse 1: Fl.1)
    mel_C = transpose_ls_bars(mel_G, 5)       # G4 - A5 (Verse 2: Fl.2 / Fl.1)

    # Fl.2 harmony & call-and-response fill-ins for Verse 1 (G major, m.5-20)
    harm_G = [
        b(("B4", 24), ("D5", 24), ("G5", 24)),                    # m.5 (sagi-ri ki-yuru)
        b(("B5", 36), ("A5", 12), ("G5", 24)),                    # m.6 (counter-line below D6)
        b(("F#5", 36), ("G5", 12), ("F#5", 12), ("D5", 12)),      # m.7
        b(("B4", 24), ("A4", 12), ("B4", 12), ("C5", 12), ("A4", 12)),  # m.8 fill-in!
        b(("B4", 24), ("D5", 24), ("F#5", 24)),                   # m.9
        b(("G5", 36), ("F#5", 12), ("D5", 24)),                   # m.10
        b(("G5", 36), ("F#5", 12), ("E5", 12), ("D5", 12)),       # m.11
        b(("B4", 24), ("B4", 12), ("D5", 12), ("G5", 12), ("D5", 12)),  # m.12 fill-in!
        b(("F#5", 48), ("B4", 24)),                               # m.13
        b(("E5", 12), ("F#5", 12), ("G5", 12), ("A5", 12), ("B5", 24)),  # m.14
        b(("C6", 36), ("B5", 12), ("A5", 12), ("G5", 12)),        # m.15
        b(("F#5", 24), ("F#4", 12), ("A4", 12), ("C5", 12), ("A4", 12)), # m.16 fill-in!
        b(("G5", 24), ("F#5", 24), ("E5", 24)),                   # m.17
        b(("B4", 36), ("C5", 12), ("B4", 24)),                    # m.18
        b(("G5", 36), ("F#5", 12), ("E5", 12), ("D5", 12)),       # m.19
        b(("B4", 24), ("B4", 24), ("D5", 24)),                    # m.20 fill-in -> bridge
    ]

    # Piano accompaniment for Verse 1 (G major, m.5-20) — warm breathing waltz, RH <= G4
    pn_rh_G = [
        pb((("B3", "D4"), 48), ("G4", 24)),
        pb((("B3", "D4"), 48), ("G4", 24)),
        pb((("C4", "F#4"), 48), ("D4", 24)),
        pb((("C4", "F#4"), 24), ("D4", 24), ("A3", 24)),
        pb((("C4", "F#4"), 48), ("D4", 24)),
        pb((("B3", "D4"), 48), ("G4", 24)),
        pb((("C4", "E4"), 24), ("D4", 24), ("C4", 24)),
        pb((("B3", "D4"), 48), ("G4", 24)),
        pb((("C4", "F#4"), 48), ("D4", 24)),
        pb((("B3", "D4"), 24), ("G4", 24), ("D4", 24)),
        pb((("C4", "E4"), 24), ("G4", 24), (("B3", "D4"), 24)),
        pb((("C4", "F#4"), 48), ("D4", 24)),
        pb((("B3", "D4"), 24), ("G4", 24), (("B3", "E4"), 24)),
        pb((("B3", "D4"), 48), (("B3", "E4"), 24)),
        pb((("C4", "E4"), 24), ("G4", 24), (("C4", "F#4"), 24)),
        pb((("B3", "D4"), 48), ("G4", 24)),
    ]
    pn_lh_G = [
        pb(("G2", 48), ("D3", 24)),
        pb(("G2", 48), ("D3", 24)),
        pb(("D3", 48), ("A3", 24)),
        pb(("D3", 48), ("A3", 24)),
        pb(("D3", 48), ("A3", 24)),
        pb(("G2", 48), ("D3", 24)),
        pb(("C3", 48), ("D3", 24)),
        pb(("G2", 48), ("D3", 24)),
        pb(("D3", 48), ("A3", 24)),
        pb(("G2", 48), ("B2", 24)),
        pb(("C3", 48), ("B2", 24)),
        pb(("D3", 48), ("A3", 24)),
        pb(("G2", 48), ("E2", 24)),
        pb(("B2", 48), ("E3", 24)),
        pb(("C3", 48), ("D3", 24)),
        pb(("G2", 48), ("D3", 24)),
    ]

    fl1, fl2, pn_rh, pn_lh = [], [], [], []

    # [Intro] m.1-4 (G major): Fl.2 leads, Fl.1 answers
    fl1 += [
        b(("R", 72)),
        b(("R", 72)),
        b(("B5", 24), ("A5", 24), ("G5", 24)),
        b(("F#5", 48), ("R", 24)),
    ]
    fl2 += [
        b(("D5", 48), ("B4", 24)),
        b(("A4", 48), ("G4", 24)),
        b(("G4", 48), ("R", 24)),
        b(("D4", 48), ("R", 24)),
    ]
    pn_rh += [
        pb(("B3", 12), ("D4", 12), ("G4", 24), ("D4", 24)),
        pb(("B3", 12), ("E4", 12), ("G4", 24), ("E4", 24)),
        pb((("C4", "E4"), 48), ("G4", 24)),
        pb((("C4", "F#4"), 48), ("D4", 24)),
    ]
    pn_lh += [
        pb(("G2", 48), ("D3", 24)),
        pb(("E2", 48), ("B2", 24)),
        pb(("C3", 48), ("E3", 24)),
        pb(("D3", 48), ("A3", 24)),
    ]

    # [A] Verse 1 m.5-20 (G major): Fl.1 melody, Fl.2 harmony & fill-ins
    fl1 += mel_G_hi
    fl2 += harm_G
    pn_rh += pn_rh_G
    pn_lh += pn_lh_G

    # [B] Modulation Bridge m.21-24 (G -> Em -> Am7 -> Dm7 -> G7 -> C)
    fl1 += [
        b(("G5", 48), ("R", 24)),
        b(("E5", 24), ("C5", 24), ("A4", 24)),
        b(("R", 72)),
        b(("R", 24), ("G5", 24), ("F5", 24)),
    ]
    fl2 += [
        b(("B4", 24), ("E5", 24), ("G5", 24)),
        b(("A5", 48), ("R", 24)),
        b(("F5", 48), ("D5", 24)),
        b(("B4", 48), ("R", 24)),
    ]
    pn_rh += [
        pb((("B3", "E4"), 48), ("G4", 24)),
        pb((("C4", "E4"), 48), ("G4", 24)),
        pb((("C4", "F4"), 48), ("A4", 24)),
        pb((("B3", "F4"), 48), ("G4", 24)),
    ]
    pn_lh += [
        pb(("E2", 48), ("B2", 24)),
        pb(("A2", 48), ("E3", 24)),
        pb(("D3", 48), ("A3", 24)),
        pb(("G2", 48), ("D3", 24)),
    ]

    # [C] Verse 2 m.25-40 (C major)
    # m.25-32: Fl.2 sings melody (G4-A5), Fl.1 rests & plays tasteful fill-ins at phrase gaps (m.28, m.32)
    fl1 += [
        b(("R", 72)),
        b(("R", 72)),
        b(("R", 72)),
        b(("R", 24), ("D5", 24), ("G5", 24)),   # m.28 fill-in
        b(("R", 72)),
        b(("R", 72)),
        b(("R", 72)),
        b(("R", 24), ("E5", 12), ("G5", 12), ("C6", 24)),  # m.32 fill-in -> handoff to Fl.1
    ]
    fl2 += mel_C[0:8]

    # m.33-40: Fl.1 takes melody (C major, G4-A5), Fl.2 harmonizes below + fill-ins
    fl1 += mel_C[8:16]
    fl2 += [
        b(("B4", 48), ("G4", 24)),              # m.33
        b(("E4", 12), ("F4", 12), ("G4", 12), ("A4", 12), ("B4", 24)),  # m.34
        b(("C5", 36), ("B4", 12), ("A4", 12), ("G4", 12)),              # m.35
        b(("D4", 24), ("G4", 12), ("B4", 12), ("D5", 12), ("B4", 12)),  # m.36 fill-in
        b(("G4", 24), ("F4", 24), ("E4", 24)),  # m.37
        b(("G4", 36), ("A4", 12), ("G4", 24)),  # m.38
        b(("E4", 36), ("F4", 12), ("E4", 12), ("D4", 12)),              # m.39
        b(("E4", 48), ("R", 24)),               # m.40
    ]

    # Piano for Verse 2 (C major, transpose pn_rh_G / pn_lh_G by +5 semitones)
    pn_rh += [[([m + 5 for m in midis], d) for midis, d in bar] for bar in pn_rh_G]
    pn_lh += [[([m + 5 for m in midis], d) for midis, d in bar] for bar in pn_lh_G]

    # [D] Coda m.41-44 (C -> Fmaj7 -> D7/F# -> G)
    fl1 += [
        b(("A5", 48), ("F5", 24)),
        b(("F#5", 48), ("R", 24)),
        b(("B5", 48), ("A5", 24)),
        b(("G5", 72)),
    ]
    fl2 += [
        b(("C5", 48), ("A4", 24)),
        b(("R", 24), ("A4", 24), ("D5", 24)),
        b(("D5", 48), ("C5", 24)),
        b(("B4", 72)),
    ]
    pn_rh += [
        pb((("A3", "C4", "E4"), 48), ("F4", 24)),
        pb((("C4", "D4", "F#4"), 48), ("A4", 24)),
        pb((("B3", "D4"), 24), ("G4", 24), ("D4", 24)),
        pb((("B3", "D4", "G4"), 72)),
    ]
    pn_lh += [
        pb(("F2", 48), ("C3", 24)),
        pb(("F#2", 48), ("D3", 24)),
        pb(("G2", 48), ("D3", 24)),
        pb((("G2", "D3", "G3"), 72)),
    ]

    write_duo_piano(
        slug=SLUG,
        title="冬景色（フルート2本＋ピアノ・初級）",
        tempo=TEMPO,
        fl1=fl1,
        fl2=fl2,
        pn_rh=pn_rh,
        pn_lh=pn_lh,
        key_by_bar={1: (1, False), 25: (0, False), 42: (1, False)},
        rehearsals={1: "Intro", 5: "A", 21: "B", 25: "C", 41: "D"},
        dyn_by_bar={
            ("P2", 1): "mp", ("P3", 1): "p",
            ("P1", 3): "mp",
            ("P1", 5): "mf", ("P2", 5): "mp", ("P3", 5): "p",
            ("P1", 21): "mp", ("P2", 21): "mp", ("P3", 21): "mp",
            ("P2", 25): "mf", ("P1", 28): "mp", ("P3", 25): "p",
            ("P1", 33): "mf", ("P2", 33): "mp",
            ("P1", 41): "mp", ("P2", 41): "mp", ("P3", 41): "p",
            ("P1", 44): "pp", ("P2", 44): "pp", ("P3", 44): "pp",
        },
    )
    return ENS_DIR / f"{SLUG}.musicxml"


def render_assets_and_audio(xml_path: Path) -> None:
    pdf_path = ENS_DIR / "pdf" / f"{SLUG}.pdf"
    pages_dir = ENS_DIR / "pages" / SLUG
    audio_dir = ENS_DIR / "audio" / SLUG
    pdf_path.parent.mkdir(parents=True, exist_ok=True)
    pages_dir.mkdir(parents=True, exist_ok=True)
    audio_dir.mkdir(parents=True, exist_ok=True)

    print("Exporting PDF and page SVGs via MuseScore 4...")
    subprocess.run([str(MUSESCORE_EXE), "-o", str(pdf_path), str(xml_path)], check=True)
    for old in pages_dir.glob("page-*.svg"):
        old.unlink()
    subprocess.run([str(MUSESCORE_EXE), "-o", str(pages_dir / "page.svg"), str(xml_path)], check=True)

    ff = imageio_ffmpeg.get_ffmpeg_exe()
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        stem_wavs = {}
        for pid, sname in [("P1", "fl1"), ("P2", "fl2"), ("P3", "piano")]:
            tree = ET.parse(xml_path)
            root = tree.getroot()
            for part in root.findall("part"):
                if part.attrib["id"] == pid:
                    continue
                for meas in part.findall("measure"):
                    for note in list(meas.findall("note")):
                        if note.find("chord") is not None:
                            meas.remove(note)
                            continue
                        for tag in ("pitch", "tie", "notations"):
                            el = note.find(tag)
                            if el is not None:
                                note.remove(el)
                        if note.find("rest") is None:
                            note.insert(0, ET.Element("rest"))
            solo_xml = tmp / f"{sname}.musicxml"
            tree.write(solo_xml, encoding="utf-8", xml_declaration=True)
            wav_p = tmp / f"{sname}.wav"
            print(f"Rendering stem {sname}...")
            subprocess.run([str(MUSESCORE_EXE), "-o", str(wav_p), str(solo_xml)], check=True)
            stem_wavs[sname] = wav_p

            mp3_p = audio_dir / f"{sname}.mp3"
            subprocess.run([ff, "-y", "-i", str(wav_p), "-b:a", "128k", str(mp3_p)], check=True, capture_output=True)

        # Dynamic melody-following mix (AGENTS.md Sec 6.3):
        # m.1-24: Intro + Verse 1 + Bridge (Fl.1 main from m.3, Fl.2 leads m.1-2)
        # m.25-32 (54.0s - 72.0s): Fl.2 leads melody -> boost Fl.2, duck Fl.1
        # m.33-44 (72.0s - end): Fl.1 leads melody -> boost Fl.1, duck Fl.2
        t_intro_end = 2 * BAR_SEC     # 4.5s
        t_v2_start = 24 * BAR_SEC     # 54.0s
        t_v2_mid = 32 * BAR_SEC       # 72.0s

        fl1_vol = (
            f"volume='if(lt(t,{t_intro_end:.2f}),0.80,"
            f"if(lt(t,{t_v2_start:.2f}),1.35,"
            f"if(lt(t,{t_v2_mid:.2f}),0.75,2.20)))':eval=frame"
        )
        fl2_vol = (
            f"volume='if(lt(t,{t_intro_end:.2f}),1.30,"
            f"if(lt(t,{t_v2_start:.2f}),0.80,"
            f"if(lt(t,{t_v2_mid:.2f}),1.85,0.75)))':eval=frame"
        )
        pn_vol = "volume=0.55"

        mix_mp3 = audio_dir / "mix.mp3"
        print("Mixing stems with melody-following dynamic gain...")
        subprocess.run(
            [
                ff, "-y",
                "-i", str(stem_wavs["fl1"]),
                "-i", str(stem_wavs["fl2"]),
                "-i", str(stem_wavs["piano"]),
                "-filter_complex",
                f"[0:a]{fl1_vol}[a0];[1:a]{fl2_vol}[a1];[2:a]{pn_vol}[a2];[a0][a1][a2]amix=inputs=3:duration=longest:normalize=0,alimiter=limit=0.95[out]",
                "-map", "[out]",
                "-b:a", "128k",
                str(mix_mp3),
            ],
            check=True,
            capture_output=True,
        )

        # Verify section volumes via volumedetect (AGENTS.md Sec 6.3)
        for label, ss, dur in [("Verse1 (Fl.1 lead)", 9.0, 18.0), ("Verse2-A (Fl.2 lead)", 54.0, 18.0), ("Verse2-B (Fl.1 lead)", 72.0, 18.0)]:
            res = []
            for sname in ("fl1", "fl2", "piano"):
                r = subprocess.run(
                    [ff, "-ss", str(ss), "-t", str(dur), "-i", str(audio_dir / f"{sname}.mp3"), "-af", "volumedetect", "-f", "null", "-"],
                    capture_output=True, text=True,
                )
                m = re.search(r"mean_volume:\s*([-\d.]+)\s*dB", r.stderr)
                res.append(f"{sname}={m.group(1) if m else '?'}dB")
            print(f"  volumedetect [{label}]: " + ", ".join(res))


if __name__ == "__main__":
    import json
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from render_ensemble_video import extract_systems_from_svg

    if "--register-only" not in sys.argv:
        xml_p = build_score()
        render_assets_and_audio(xml_p)

    # Register in js/ensembles-data.js if not present
    edata = ROOT / "js" / "ensembles-data.js"
    txt = edata.read_text(encoding="utf-8")
    if f'id: "{SLUG}"' not in txt:
        svgs = sorted((ENS_DIR / "pages" / SLUG).glob("page-*.svg"))
        systems, pages, bar_cur = [], [], 1
        for sp in svgs:
            p_start = bar_cur
            vb, syss = extract_systems_from_svg(sp, staves_per_sys=4)
            for s in syss:
                nb = len(s["bar_xs"]) - 1
                systems.append({
                    "img": f"scores/ensembles/pages/{SLUG}/{sp.name}",
                    "vb": [0, round(s["y0"] - 90, 1), round(vb[0], 1), round(s["y1"] - s["y0"] + 180, 1)],
                    "startBar": bar_cur,
                    "endBar": bar_cur + nb - 1,
                    "barXs": [round(x, 1) for x in s["bar_xs"]],
                })
                bar_cur += nb
            pages.append({"img": f"scores/ensembles/pages/{SLUG}/{sp.name}", "startBar": p_start, "endBar": bar_cur - 1})

        stems_list = [
            {"key": "fl1", "label": "Flute 1（主旋律・合いの手）", "url": f"scores/ensembles/audio/{SLUG}/fl1.mp3?v=20261230b"},
            {"key": "fl2", "label": "Flute 2（対旋律・合いの手・2番主旋律）", "url": f"scores/ensembles/audio/{SLUG}/fl2.mp3?v=20261230b"},
            {"key": "piano", "label": "Piano（アルペジオ伴奏・ベース）", "url": f"scores/ensembles/audio/{SLUG}/piano.mp3?v=20261230b"},
        ]
        sections_list = [
            {"start": 1, "label": "Intro", "key": "ト長調 (G)"},
            {"start": 5, "label": "[A] 1番", "key": "ト長調 (G)"},
            {"start": 21, "label": "[B] 転調ブリッジ", "key": "G → C"},
            {"start": 25, "label": "[C] 2番（主旋律交代）", "key": "ハ長調 (C)"},
            {"start": 41, "label": "[D] Coda", "key": "ト長調 (G)"},
        ]
        entry = (
            f'  ,{{\n'
            f'    id: "{SLUG}",\n'
            f'    pageUrl: "ensemble-016-fuyugeshiki-duo-piano.html",\n'
            f'    number: 15,\n'
            f'    difficulty: "初級",\n'
            f'    stars: 1,\n'
            f'    formation: "Fl.2本＋ピアノ",\n'
            f'    title: "冬景色（フルート2本＋ピアノ・初級）",\n'
            f'    subtitle: "主旋律交代＆フレーズ間の合いの手で歌う室内楽アレンジ",\n'
            f'    composer: "文部省唱歌",\n'
            f'    lyricist: "文部省唱歌",\n'
            f'    instrumentation: "Flute 1 / Flute 2 / Piano",\n'
            f'    keys: "G → C → G",\n'
            f'    time: "3/4",\n'
            f'    beats: 3,\n'
            f'    tempo: 80,\n'
            f'    measures: 44,\n'
            f'    durationLabel: "約1分42秒",\n'
            f'    pdf: "scores/ensembles/pdf/{SLUG}.pdf?v=20261230b",\n'
            f'    xml: "scores/ensembles/{SLUG}.musicxml",\n'
            f'    mixAudio: "scores/ensembles/audio/{SLUG}/mix.mp3?v=20261230b",\n'
            f'    stems: {json.dumps(stems_list, ensure_ascii=False)},\n'
            f'    pages: {json.dumps(pages, ensure_ascii=False)},\n'
            f'    systems: {json.dumps(systems, ensure_ascii=False)},\n'
            f'    sections: {json.dumps(sections_list, ensure_ascii=False)},\n'
            f'    arrangementNote: "4小節ごとのフレーズ末尾の余白に Fl.2（2番前半は Fl.1）が合いの手（フィルイン）を入れ、掛け合いながら進む初級室内楽アレンジです。2番前半（m.25-32）は Fl.2 が最上声で主旋律を歌います。",\n'
            f'    practiceTip: "m.8・m.12・m.16・m.28・m.32 の合いの手は、主旋律の最後の音を聴いてから軽やかに受け継ぐと美しい掛け合いになります。"\n'
            f'  }}\n'
            f'];\n'
        )
        assert txt.rstrip().endswith("];")
        txt = txt[: txt.rfind("];")] + entry
        edata.write_text(txt, encoding="utf-8")
        print(f"Registered {SLUG} in js/ensembles-data.js ({bar_cur - 1} bars)")
    print("DONE!")
