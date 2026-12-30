"""
オトトキ — YouTube Data API v3 チャンネルバナー更新スクリプト

images/youtube_banner_ototoki.png を channelBanners.insert でアップロードし、
channels.update で自身の YouTube チャンネルのバナー画像を更新します。

使い方:
  python scripts/update_youtube_banner.py
  python scripts/update_youtube_banner.py --image images/youtube_banner_ototoki.png
"""

from __future__ import annotations

import argparse
import socket
from pathlib import Path

# Windows + httplib2 で IPv6 接続がタイムアウトするのを防ぐため IPv4 を使用
_orig_getaddrinfo = socket.getaddrinfo


def _ipv4_getaddrinfo(host, port, family=0, type=0, proto=0, flags=0):
    return _orig_getaddrinfo(host, port, socket.AF_INET, type, proto, flags)


socket.getaddrinfo = _ipv4_getaddrinfo

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload

SCOPES = ["https://www.googleapis.com/auth/youtube"]

ROOT_DIR = Path(__file__).resolve().parent.parent
DEFAULT_CLIENT_SECRETS = ROOT_DIR / "scripts" / "client_secrets.json"
DEFAULT_TOKEN = ROOT_DIR / "scripts" / "youtube_token_channel.json"
DEFAULT_BANNER = ROOT_DIR / "images" / "youtube_banner_ototoki.png"


def get_youtube_service(client_secrets: Path, token_path: Path):
    """OAuth2 認証を行い、YouTube Data API v3 サービスを返す。"""
    creds = None
    if token_path.exists():
        creds = Credentials.from_authorized_user_file(str(token_path), SCOPES)
    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            if not client_secrets.exists():
                raise FileNotFoundError(f"OAuth client secrets not found: {client_secrets}")
            flow = InstalledAppFlow.from_client_secrets_file(str(client_secrets), SCOPES)
            creds = flow.run_local_server(port=0)
        token_path.write_text(creds.to_json(), encoding="utf-8")
    return build("youtube", "v3", credentials=creds, cache_discovery=False)


def update_banner(youtube, banner_path: Path) -> str:
    """バナー画像をアップロードしてチャンネルの brandingSettings を更新する。"""
    if not banner_path.exists():
        raise FileNotFoundError(f"Banner image not found: {banner_path}")

    media = MediaFileUpload(str(banner_path), mimetype="image/png", resumable=False)
    banner_resp = youtube.channelBanners().insert(media_body=media).execute()
    banner_url = banner_resp["url"]

    ch_resp = youtube.channels().list(part="id,snippet,brandingSettings", mine=True).execute()
    items = ch_resp.get("items", [])
    if not items:
        raise RuntimeError("認証アカウントに紐づく YouTube チャンネルが見つかりませんでした。")

    ch = items[0]
    channel_id = ch["id"]
    title = ch.get("snippet", {}).get("title", channel_id)
    branding = ch.get("brandingSettings", {})
    image_cfg = dict(branding.get("image", {}))
    image_cfg["bannerExternalUrl"] = banner_url
    branding["image"] = image_cfg

    youtube.channels().update(
        part="brandingSettings",
        body={
            "id": channel_id,
            "brandingSettings": branding,
        },
    ).execute()
    return f"{title} ({channel_id}) -> {banner_url}"


def main() -> int:
    parser = argparse.ArgumentParser(description="YouTube チャンネルバナーを API で更新")
    parser.add_argument("--image", type=Path, default=DEFAULT_BANNER, help="バナー画像パス")
    parser.add_argument("--client-secrets", type=Path, default=DEFAULT_CLIENT_SECRETS)
    parser.add_argument("--token", type=Path, default=DEFAULT_TOKEN)
    args = parser.parse_args()

    youtube = get_youtube_service(args.client_secrets, args.token)
    result = update_banner(youtube, args.image)
    print(f"Updated YouTube banner: {result}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
