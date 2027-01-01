"""
オトトキ — 既存の YouTube 動画説明欄に含まれる oto-toki.com URL に UTM パラメータを一括付与

使い方:
  python scripts/add_youtube_utm.py          # ドライラン（変更内容の確認のみ）
  python scripts/add_youtube_utm.py --apply  # 実際に YouTube Data API で更新
"""

from __future__ import annotations

import argparse
import re
import socket
import sys
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

# Windows + httplib2 で IPv6 接続がタイムアウトするのを防ぐため IPv4 を使用
_orig_getaddrinfo = socket.getaddrinfo


def _ipv4_getaddrinfo(host, port, family=0, type=0, proto=0, flags=0):
    return _orig_getaddrinfo(host, port, socket.AF_INET, type, proto, flags)


socket.getaddrinfo = _ipv4_getaddrinfo

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build

SCOPES = ["https://www.googleapis.com/auth/youtube"]
ROOT_DIR = Path(__file__).resolve().parent.parent
DEFAULT_TOKEN = ROOT_DIR / "scripts" / "youtube_token_channel.json"
URL_RE = re.compile(r"https://oto-toki\.com[^\s\)\]\」\n]*")


def build_utm_params(title: str, desc: str) -> dict[str, str]:
    is_shorts = "#Shorts" in title or "#Shorts" in desc or "#shorts" in title
    is_ensemble = any(k in title for k in ("フルート", "四重奏", "アンサンブル", "楽譜追い動画", "ピアノ"))
    medium = "shorts" if is_shorts else "video"
    campaign = "ensemble" if is_ensemble else "theory"
    return {
        "utm_source": "youtube",
        "utm_medium": medium,
        "utm_campaign": campaign,
    }


def add_utm_to_url(url: str, utm: dict[str, str]) -> tuple[str, bool]:
    parts = urlsplit(url)
    query = dict(parse_qsl(parts.query, keep_blank_values=True))
    if "utm_source" in query:
        return url, False
    query.update(utm)
    new_url = urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(query), parts.fragment))
    return new_url, True


def update_description(desc: str, utm: dict[str, str]) -> tuple[str, int]:
    changed = 0

    def repl(match: re.Match[str]) -> str:
        nonlocal changed
        old_url = match.group(0)
        new_url, did_change = add_utm_to_url(old_url, utm)
        if did_change:
            changed += 1
        return new_url

    new_desc = URL_RE.sub(repl, desc)
    return new_desc, changed


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    parser = argparse.ArgumentParser(description="Add UTM parameters to oto-toki.com links in YouTube video descriptions")
    parser.add_argument("--apply", action="store_true", help="Actually update videos on YouTube")
    parser.add_argument("--token", type=Path, default=DEFAULT_TOKEN)
    args = parser.parse_args()

    creds = Credentials.from_authorized_user_file(str(args.token), SCOPES)
    if not creds.valid and creds.expired and creds.refresh_token:
        creds.refresh(Request())
        args.token.write_text(creds.to_json(), encoding="utf-8")

    yt = build("youtube", "v3", credentials=creds, cache_discovery=False)
    ch = yt.channels().list(part="contentDetails", mine=True).execute()["items"][0]
    uploads_id = ch["contentDetails"]["relatedPlaylists"]["uploads"]

    video_ids: list[str] = []
    token = None
    while True:
        pl = yt.playlistItems().list(
            part="contentDetails",
            playlistId=uploads_id,
            maxResults=50,
            pageToken=token,
        ).execute()
        video_ids.extend(it["contentDetails"]["videoId"] for it in pl.get("items", []))
        token = pl.get("nextPageToken")
        if not token:
            break

    print(f"Total uploaded videos: {len(video_ids)}")
    updated_count = 0
    skipped_count = 0

    for i in range(0, len(video_ids), 50):
        resp = yt.videos().list(part="snippet,status", id=",".join(video_ids[i:i + 50])).execute()
        for v in resp.get("items", []):
            vid = v["id"]
            sn = v["snippet"]
            title = sn["title"]
            desc = sn.get("description", "")
            utm = build_utm_params(title, desc)
            new_desc, n_changed = update_description(desc, utm)

            if n_changed == 0:
                print(f"  [SKIP] {vid} | {title[:36]} (no target URLs or already has UTM)")
                skipped_count += 1
                continue

            mode = "APPLY" if args.apply else "DRY-RUN"
            print(f"  [{mode}] {vid} | {title[:36]} ({n_changed} URLs -> {utm['utm_medium']}/{utm['utm_campaign']})")

            if args.apply:
                update_snippet = {
                    "title": sn["title"],
                    "description": new_desc,
                    "categoryId": sn.get("categoryId", "10"),
                }
                if "tags" in sn:
                    update_snippet["tags"] = sn["tags"]
                if "defaultLanguage" in sn:
                    update_snippet["defaultLanguage"] = sn["defaultLanguage"]
                yt.videos().update(
                    part="snippet",
                    body={"id": vid, "snippet": update_snippet},
                ).execute()
            updated_count += 1

    print(f"\nSummary: target={updated_count}, skipped={skipped_count}, mode={'APPLY' if args.apply else 'DRY-RUN'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
