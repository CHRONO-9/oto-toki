"""
オトトキ — アンサンブル楽譜追い動画 YouTube 一括レンダリング＆アップロードスクリプト

使い方:
  # 既存動画（または指定曲）を再生成して YouTube にアップロード
  python scripts/upload_ensemble_youtube.py --all --render

  # 既に再生成済みの動画のみ YouTube にアップロード（未アップロード分のみ）
  python scripts/upload_ensemble_youtube.py --all
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError
from googleapiclient.http import MediaFileUpload

ROOT_DIR = Path(__file__).resolve().parent.parent
ENSEMBLES_JS = ROOT_DIR / "js" / "ensembles-data.js"
VIDEOS_DIR = ROOT_DIR / "videos"
IDS_JSON = ROOT_DIR / "scripts" / "ensemble_youtube_ids.json"
CLIENT_SECRETS = ROOT_DIR / "scripts" / "client_secrets.json"
TOKEN_PATH = ROOT_DIR / "scripts" / "youtube_token.json"

SCOPES = ["https://www.googleapis.com/auth/youtube.upload"]


def parse_ensembles_metadata() -> list[dict]:
    """Extract ordered ensemble metadata from js/ensembles-data.js."""
    text = ENSEMBLES_JS.read_text(encoding="utf-8")
    blocks = re.split(r"\n  ,?\s*\{\s*\n", text)
    items: list[dict] = []
    for blk in blocks:
        m_id = re.search(r'^\s*id:\s*"([^"]+)"', blk, re.MULTILINE)
        if not m_id:
            continue
        def grab(key: str) -> str:
            m = re.search(rf'^\s*{key}:\s*"([^"]+)"', blk, re.MULTILINE)
            return m.group(1) if m else ""

        full_title = grab("title")
        short_title = re.sub(r"（[^）]*）$", "", full_title).strip() or full_title
        inst = grab("instrumentation")
        if "Piano" in inst:
            video_sub = "フルート2本＋ピアノ（Fl.1 / Fl.2 / Piano）"
        elif "すべてC管" in inst:
            video_sub = "フルート四重奏（すべてC管 / Fl.1〜4）"
        else:
            video_sub = "フルート四重奏（Fl.1 / Fl.2 / Alto / Bass）"

        items.append(
            {
                "id": m_id.group(1),
                "pageUrl": grab("pageUrl"),
                "fullTitle": full_title,
                "shortTitle": short_title,
                "subtitle": grab("subtitle"),
                "instrumentation": inst,
                "videoSubtitle": video_sub,
            }
        )
    return items


def get_youtube_service():
    creds = None
    if TOKEN_PATH.exists():
        creds = Credentials.from_authorized_user_file(str(TOKEN_PATH), SCOPES)
    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            if not CLIENT_SECRETS.exists():
                raise FileNotFoundError(f"Missing {CLIENT_SECRETS}")
            flow = InstalledAppFlow.from_client_secrets_file(str(CLIENT_SECRETS), SCOPES)
            creds = flow.run_local_server(port=0)
        TOKEN_PATH.write_text(creds.to_json(), encoding="utf-8")
    return build("youtube", "v3", credentials=creds)


def load_uploaded_ids() -> dict[str, dict]:
    if IDS_JSON.exists():
        return json.loads(IDS_JSON.read_text(encoding="utf-8"))
    return {}


def save_uploaded_ids(data: dict[str, dict]) -> None:
    IDS_JSON.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def upload_one(youtube, item: dict, video_path: Path, privacy: str) -> str:
    yt_title = f"{item['fullTitle']}【楽譜追い動画】| オトトキ"[:100]
    page_url = f"https://oto-toki.com/{item['pageUrl']}?utm_source=youtube&utm_medium=video&utm_campaign=ensemble"
    description = (
        f"「{item['fullTitle']}」の楽譜追い動画です。\n"
        f"編成：{item['instrumentation']}\n\n"
        f"▼ 無料PDF楽譜・パート別ミュート・テンポ調整プレイヤーはこちら\n"
        f"{page_url}\n\n"
        f"▼ オトトキ（音の仕組みを解き学ぶ、実践音楽理論ラボ）\n"
        f"https://oto-toki.com/?utm_source=youtube&utm_medium=video&utm_campaign=ensemble\n"
    )
    body = {
        "snippet": {
            "title": yt_title,
            "description": description,
            "tags": ["オトトキ", "フルート", "フルート四重奏", "アンサンブル", "楽譜", "楽譜追い動画"],
            "categoryId": "10",
        },
        "status": {"privacyStatus": privacy},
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

    parser = argparse.ArgumentParser(description="Render & upload Ototoki ensemble videos to YouTube")
    parser.add_argument("slugs", nargs="*", help="Specific ensemble IDs to process")
    parser.add_argument("--all", action="store_true", help="Process all ensembles in js/ensembles-data.js")
    parser.add_argument("--render", action="store_true", help="Re-render score MP4 before uploading")
    parser.add_argument("--skip-upload", action="store_true", help="Only render MP4s without uploading")
    parser.add_argument("--force-upload", action="store_true", help="Upload even if already recorded in ensemble_youtube_ids.json")
    parser.add_argument("--privacy", default="public", choices=["private", "unlisted", "public"])
    args = parser.parse_args()

    items = parse_ensembles_metadata()
    if not args.all:
        if not args.slugs:
            parser.error("Specify ensemble IDs or --all")
        slug_set = set(args.slugs)
        items = [it for it in items if it["id"] in slug_set]

    uploaded = load_uploaded_ids()
    youtube = None if args.skip_upload else get_youtube_service()
    quota_hit = False

    for idx, item in enumerate(items, start=1):
        slug = item["id"]
        video_path = VIDEOS_DIR / f"{slug}_score.mp4"
        print(f"\n[{idx}/{len(items)}] {slug} ({item['fullTitle']})")

        if args.render:
            cmd = [
                sys.executable,
                str(ROOT_DIR / "scripts" / "render_ensemble_video.py"),
                slug,
                "--title",
                item["shortTitle"],
                "--subtitle",
                item["videoSubtitle"],
                "--out",
                str(video_path),
            ]
            subprocess.run(cmd, check=True)

        if args.skip_upload or quota_hit:
            continue

        if slug in uploaded and not args.force_upload:
            print(f"  Already uploaded: https://youtu.be/{uploaded[slug]['youtubeId']} (skipping)")
            continue

        if not video_path.exists():
            print(f"  Missing video file: {video_path} (skipping)")
            continue

        try:
            vid = upload_one(youtube, item, video_path, args.privacy)
            uploaded[slug] = {
                "youtubeId": vid,
                "url": f"https://youtu.be/{vid}",
                "title": item["fullTitle"],
                "privacy": args.privacy,
            }
            save_uploaded_ids(uploaded)
            print(f"  Uploaded: https://youtu.be/{vid}")
        except HttpError as e:
            err_str = str(e)
            if "quotaExceeded" in err_str or "uploadLimitExceeded" in err_str:
                print(f"  [STOP UPLOAD] YouTube API quota/limit reached: {e}")
                quota_hit = True
            else:
                print(f"  [ERROR] Upload failed for {slug}: {e}")


if __name__ == "__main__":
    main()
