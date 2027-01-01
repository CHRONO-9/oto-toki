"""
オトトキ — アンサンブル動画 再生数順 YouTube Shorts 自動作成＆アップロードスクリプト

使い方:
  # 現在の公開動画の再生数ランキングを表示
  python scripts/upload_shorts_youtube.py --list-views

  # 再生数上位 N 曲の Shorts 動画を生成＆アップロード
  python scripts/upload_shorts_youtube.py --top 5
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import urllib.request
from pathlib import Path

from googleapiclient.errors import HttpError
from googleapiclient.http import MediaFileUpload

sys.path.insert(0, str(Path(__file__).resolve().parent))
from upload_ensemble_youtube import (  # noqa: E402
    ROOT_DIR,
    VIDEOS_DIR,
    get_youtube_service,
    load_uploaded_ids,
    parse_ensembles_metadata,
)

SHORTS_IDS_JSON = ROOT_DIR / "scripts" / "ensemble_shorts_ids.json"

# Per-song highlight clip (30-45s) emphasizing modulation / melody handoff
HIGHLIGHTS: dict[str, tuple[int, int, str]] = {
    "001_haru_ga_kita_flute_quartet": (13, 28, "C→G 転調＆Fl.2主旋律＋オブリガート！"),
    "018_furusato_flute_quartet": (21, 36, "G→C 転調＆パート交代の掛け合い！"),
    "042_kojo_no_tsuki_flute_quartet": (13, 28, "ロ短調→ニ短調 転調＆幻想的な対旋律！"),
    "041_hana_flute_quartet": (17, 32, "G→C 転調＆隅田川の揺れるアルペジオ！"),
    "016_fuyugeshiki_flute_quartet": (25, 42, "Alto独奏＆ホ長調へ鮮やかな転調！"),
    "084_hanyu_no_yado_flute_quartet": (21, 36, "変ニ長調(♭VI)転調＆温かなコラール！"),
    "068_hamabe_no_uta_flute_quartet": (13, 28, "6/8拍子 波のアルペジオ＆転調！"),
    "048_akatombo_flute_quartet": (13, 26, "Altoソロ＆変ト長調(♭III)転調！"),
    "101_amazing_grace_flute_quartet": (21, 36, "B♭→C→D 段階的ステップアップ転調！"),
    "086_sakura_sakura_flute_quartet": (13, 28, "都節音階＆波紋アルペジオの和風響き！"),
    "018_furusato_c_flute_quartet": (21, 36, "C管4本で澄んで響く転調＆掛け合い！"),
    "101_amazing_grace_c_flute_quartet": (21, 36, "B♭→C 転調＆透明な開離コラール！"),
    "018_furusato_flute_duo_piano": (21, 36, "G→C 転調＆Fl.2主旋律・ピアノ伴奏！"),
    "101_amazing_grace_flute_duo_piano": (21, 36, "B♭→C 転調＆賛美歌風コラール！"),
    "016_fuyugeshiki_flute_duo_piano": (21, 36, "転調＆Fl.2とFl.1の主旋律交代・合いの手！"),
}


def fetch_view_count(video_id: str) -> int:
    url = f"https://www.youtube.com/watch?v={video_id}"
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    try:
        html = urllib.request.urlopen(req, timeout=10).read().decode("utf-8", errors="ignore")
        m = re.search(r'"viewCount":"(\d+)"', html)
        return int(m.group(1)) if m else 0
    except Exception:
        return 0


def load_shorts_ids() -> dict[str, dict]:
    if SHORTS_IDS_JSON.exists():
        return json.loads(SHORTS_IDS_JSON.read_text(encoding="utf-8"))
    return {}


def save_shorts_ids(data: dict[str, dict]) -> None:
    SHORTS_IDS_JSON.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def upload_short_one(youtube, item: dict, video_path: Path, full_url: str, privacy: str) -> str:
    yt_title = f"{item['fullTitle']} #Shorts | オトトキ"[:100]
    page_url = f"https://oto-toki.com/{item['pageUrl']}?utm_source=youtube&utm_medium=shorts&utm_campaign=ensemble"
    description = (
        f"「{item['fullTitle']}」の見どころショートです（楽譜スクロール付き）。\n"
        f"編成：{item['instrumentation']}\n\n"
        f"▼ フル版動画は画面下の「関連動画」またはこちらから\n{full_url}\n\n"
        f"▼ 無料PDF楽譜・パート別ミュート・テンポ調整プレイヤー（プロフィールリンク／検索「オトトキ」）\n"
        f"{page_url}\n\n"
        f"#Shorts #フルート #フルート四重奏 #楽譜 #オトトキ\n"
    )
    body = {
        "snippet": {
            "title": yt_title,
            "description": description,
            "tags": ["Shorts", "オトトキ", "フルート", "フルート四重奏", "楽譜", "アンサンブル"],
            "categoryId": "10",
        },
        "status": {
            "privacyStatus": privacy,
            "selfDeclaredMadeForKids": False,
        },
    }
    media = MediaFileUpload(str(video_path), chunksize=-1, resumable=True, mimetype="video/mp4")
    request = youtube.videos().insert(part="snippet,status", body=body, media_body=media)
    response = None
    while response is None:
        status, response = request.next_chunk()
        if status:
            print(f"    uploading... {int(status.progress() * 100)}%")
    return response["id"]


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    parser = argparse.ArgumentParser(description="Create & upload YouTube Shorts ranked by view count")
    parser.add_argument("--list-views", action="store_true", help="Only print view count ranking")
    parser.add_argument("--top", type=int, default=5, help="Number of top-viewed videos to process")
    parser.add_argument("--privacy", default="public", choices=["private", "unlisted", "public"])
    parser.add_argument("--skip-upload", action="store_true")
    args = parser.parse_args()

    items_by_id = {it["id"]: it for it in parse_ensembles_metadata()}
    uploaded_full = load_uploaded_ids()

    ranked = []
    for slug, info in uploaded_full.items():
        vid = info.get("youtubeId")
        if not vid or slug not in items_by_id:
            continue
        views = fetch_view_count(vid)
        ranked.append((views, slug, vid, info.get("url", f"https://youtu.be/{vid}")))

    ranked.sort(key=lambda x: (-x[0], items_by_id[x[1]].get("number", 99)))

    print("=== YouTube View Count Ranking ===")
    for idx, (views, slug, vid, url) in enumerate(ranked, 1):
        print(f"  {idx:2d}. {views:5d} views | {slug} ({items_by_id[slug]['fullTitle']}) | {url}")

    if args.list_views:
        return

    shorts_done = load_shorts_ids()
    youtube = None if args.skip_upload else get_youtube_service()

    targets = ranked[: args.top]
    for idx, (views, slug, vid, full_url) in enumerate(targets, 1):
        item = items_by_id[slug]
        shorts_path = VIDEOS_DIR / f"{slug}_shorts.mp4"
        sb, eb, cap = HIGHLIGHTS.get(slug, (1, 16, "オトトキ アンサンブル楽譜スクロール"))
        print(f"\n[{idx}/{len(targets)}] {slug} ({views} views) -> bars {sb}-{eb}")

        if not shorts_path.exists():
            cmd = [
                sys.executable,
                str(ROOT_DIR / "scripts" / "render_ensemble_video.py"),
                slug,
                "--title", item["shortTitle"],
                "--subtitle", item["videoSubtitle"],
                "--shorts",
                "--start-bar", str(sb),
                "--end-bar", str(eb),
                "--caption", cap,
                "--out", str(shorts_path),
            ]
            subprocess.run(cmd, check=True)
        else:
            print(f"  Using existing {shorts_path.name}")

        if args.skip_upload:
            continue
        if slug in shorts_done:
            print(f"  Already uploaded Short: {shorts_done[slug]['url']} (skipping)")
            continue

        try:
            svid = upload_short_one(youtube, item, shorts_path, full_url, args.privacy)
            shorts_done[slug] = {
                "youtubeId": svid,
                "url": f"https://youtube.com/shorts/{svid}",
                "title": item["fullTitle"],
                "viewsAtCreation": views,
            }
            save_shorts_ids(shorts_done)
            print(f"  Uploaded Short: https://youtube.com/shorts/{svid}")
        except HttpError as e:
            err_str = str(e)
            if "quotaExceeded" in err_str or "uploadLimitExceeded" in err_str:
                print(f"  [STOP UPLOAD] YouTube API quota/limit reached: {e}")
                break
            else:
                print(f"  [ERROR] Upload failed for {slug}: {e}")


if __name__ == "__main__":
    main()
