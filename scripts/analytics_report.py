"""
オトトキ — GA4 & Search Console API レポート取得スクリプト

既存の scripts/client_secrets.json（OAuth2）を流用し、
Google Analytics Data API (v1beta) と Google Search Console API (v1) から
最新の閲覧・検索動向をターミナルに一覧出力します。

使い方:
  python scripts/analytics_report.py
  python scripts/analytics_report.py --days 7
  python scripts/analytics_report.py --json out.json
"""

from __future__ import annotations

import argparse
import json
import socket
import sys
from datetime import date, timedelta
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

SCOPES = [
    "https://www.googleapis.com/auth/analytics.readonly",
    "https://www.googleapis.com/auth/webmasters.readonly",
]

ROOT_DIR = Path(__file__).resolve().parent.parent
DEFAULT_CLIENT_SECRETS = ROOT_DIR / "scripts" / "client_secrets.json"
DEFAULT_TOKEN = ROOT_DIR / "scripts" / "analytics_token.json"

GA4_PROPERTY_ID = "571418319"
GSC_SITE_URL = "https://oto-toki.com/"


def get_credentials(client_secrets: Path, token_path: Path) -> Credentials:
    creds = None
    if token_path.exists():
        creds = Credentials.from_authorized_user_file(str(token_path), SCOPES)
    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            if not client_secrets.exists():
                raise FileNotFoundError(
                    f"OAuth client secrets not found: {client_secrets}"
                )
            flow = InstalledAppFlow.from_client_secrets_file(str(client_secrets), SCOPES)
            creds = flow.run_local_server(port=0)
        token_path.write_text(creds.to_json(), encoding="utf-8")
    return creds


def fetch_ga4(creds: Credentials, property_id: str, days: int) -> dict:
    service = build("analyticsdata", "v1beta", credentials=creds, cache_discovery=False)
    prop = f"properties/{property_id}"
    date_range = [{"startDate": f"{days}daysAgo", "endDate": "yesterday"}]

    overview = service.properties().runReport(
        property=prop,
        body={
            "dateRanges": date_range,
            "metrics": [
                {"name": "activeUsers"},
                {"name": "newUsers"},
                {"name": "sessions"},
                {"name": "engagedSessions"},
                {"name": "engagementRate"},
                {"name": "averageSessionDuration"},
                {"name": "userEngagementDuration"},
                {"name": "screenPageViews"},
                {"name": "eventCount"},
                {"name": "keyEvents"},
            ],
        },
    ).execute()

    channels = service.properties().runReport(
        property=prop,
        body={
            "dateRanges": date_range,
            "dimensions": [{"name": "sessionDefaultChannelGroup"}],
            "metrics": [
                {"name": "sessions"},
                {"name": "activeUsers"},
                {"name": "engagementRate"},
                {"name": "userEngagementDuration"},
                {"name": "screenPageViews"},
            ],
            "orderBys": [{"metric": {"metricName": "sessions"}, "desc": True}],
        },
    ).execute()

    countries = service.properties().runReport(
        property=prop,
        body={
            "dateRanges": date_range,
            "dimensions": [{"name": "country"}],
            "metrics": [
                {"name": "activeUsers"},
                {"name": "engagedSessions"},
                {"name": "engagementRate"},
                {"name": "userEngagementDuration"},
            ],
            "orderBys": [{"metric": {"metricName": "activeUsers"}, "desc": True}],
            "limit": 10,
        },
    ).execute()

    pages = service.properties().runReport(
        property=prop,
        body={
            "dateRanges": date_range,
            "dimensions": [{"name": "pagePath"}],
            "metrics": [
                {"name": "screenPageViews"},
                {"name": "activeUsers"},
                {"name": "userEngagementDuration"},
                {"name": "eventCount"},
            ],
            "orderBys": [{"metric": {"metricName": "screenPageViews"}, "desc": True}],
            "limit": 15,
        },
    ).execute()

    devices = service.properties().runReport(
        property=prop,
        body={
            "dateRanges": date_range,
            "dimensions": [{"name": "deviceCategory"}],
            "metrics": [{"name": "activeUsers"}, {"name": "sessions"}],
            "orderBys": [{"metric": {"metricName": "activeUsers"}, "desc": True}],
        },
    ).execute()

    return {
        "property_id": property_id,
        "overview": overview,
        "channels": channels,
        "countries": countries,
        "pages": pages,
        "devices": devices,
    }


def fetch_gsc(creds: Credentials, site_url: str, days: int) -> dict:
    service = build("searchconsole", "v1", credentials=creds, cache_discovery=False)
    end_dt = date.today() - timedelta(days=1)
    start_dt = end_dt - timedelta(days=days - 1)
    start_str, end_str = start_dt.isoformat(), end_dt.isoformat()

    def query(dimensions: list[str] | None = None, row_limit: int = 25) -> dict:
        body: dict = {
            "startDate": start_str,
            "endDate": end_str,
            "rowLimit": row_limit,
        }
        if dimensions:
            body["dimensions"] = dimensions
        return service.searchanalytics().query(siteUrl=site_url, body=body).execute()

    totals = query(None, 1)
    by_date = query(["date"], 100)
    by_query = query(["query"], 25)
    by_page = query(["page"], 30)
    by_device = query(["device"], 10)
    by_country = query(["country"], 10)
    sitemaps = service.sitemaps().list(siteUrl=site_url).execute()

    return {
        "site_url": site_url,
        "start_date": start_str,
        "end_date": end_str,
        "totals": totals,
        "by_date": by_date,
        "by_query": by_query,
        "by_page": by_page,
        "by_device": by_device,
        "by_country": by_country,
        "sitemaps": sitemaps,
    }


def _rows(resp: dict) -> list[dict]:
    return resp.get("rows", [])


def _fmt_sec(total_sec: float, denom: float) -> str:
    if denom <= 0:
        return "0s"
    sec = total_sec / denom
    if sec >= 60:
        return f"{int(sec // 60)}m{int(sec % 60):02d}s"
    return f"{sec:.0f}s"


def print_report(ga4: dict, gsc: dict, days: int) -> None:
    print(f"=== オトトキ Analytics & Search Console ({days}日間) ===\n")

    print(f"## 1. GA4 (Property ID: {ga4['property_id']})")
    ov_rows = _rows(ga4["overview"])
    if not ov_rows:
        print("  データなし")
    else:
        mv = [float(x["value"]) for x in ov_rows[0]["metricValues"]]
        active, new_u, sess, eng_sess, eng_rate, avg_dur, eng_dur, pv, events, key_ev = mv
        print(f"  アクティブユーザー: {int(active)} (新規 {int(new_u)})")
        print(f"  セッション: {int(sess)} / エンゲージ: {int(eng_sess)} ({eng_rate * 100:.2f}%)")
        print(f"  PV: {int(pv)} / 平均エンゲージメント時間: {_fmt_sec(eng_dur, active)}")
        print(f"  イベント: {int(events)} / キーイベント: {key_ev:.0f}")

    print("\n  [流入チャネル]")
    for r in _rows(ga4["channels"]):
        ch = r["dimensionValues"][0]["value"]
        s = int(float(r["metricValues"][0]["value"]))
        u = int(float(r["metricValues"][1]["value"]))
        er = float(r["metricValues"][2]["value"]) * 100
        ed = float(r["metricValues"][3]["value"])
        pv = int(float(r["metricValues"][4]["value"]))
        print(f"    {ch:<16} sess={s:<4} users={u:<4} pv={pv:<4} eng={er:5.1f}% avg={_fmt_sec(ed, u)}")

    print("\n  [国別 Top 10]")
    for r in _rows(ga4["countries"]):
        c = r["dimensionValues"][0]["value"]
        u = int(float(r["metricValues"][0]["value"]))
        es = int(float(r["metricValues"][1]["value"]))
        er = float(r["metricValues"][2]["value"]) * 100
        ed = float(r["metricValues"][3]["value"])
        print(f"    {c:<18} users={u:<4} eng_sess={es:<3} eng={er:5.1f}% avg={_fmt_sec(ed, u)}")

    print("\n  [上位ページ Top 15]")
    for r in _rows(ga4["pages"]):
        p = r["dimensionValues"][0]["value"]
        pv = int(float(r["metricValues"][0]["value"]))
        u = int(float(r["metricValues"][1]["value"]))
        ed = float(r["metricValues"][2]["value"])
        print(f"    {p:<28} pv={pv:<4} users={u:<4} avg={_fmt_sec(ed, u)}")

    print("\n  [デバイス]")
    for r in _rows(ga4["devices"]):
        d = r["dimensionValues"][0]["value"]
        u = int(float(r["metricValues"][0]["value"]))
        s = int(float(r["metricValues"][1]["value"]))
        print(f"    {d:<10} users={u:<4} sess={s}")

    print(f"\n## 2. Search Console ({gsc['site_url']} / {gsc['start_date']} ~ {gsc['end_date']})")
    t_rows = _rows(gsc["totals"])
    if t_rows:
        t = t_rows[0]
        print(
            f"  クリック: {int(t['clicks'])} / 表示回数: {int(t['impressions'])}"
            f" / CTR: {t['ctr'] * 100:.2f}% / 平均順位: {t['position']:.1f}"
        )
    else:
        print("  データなし")

    print("\n  [日次推移 (直近14日)]")
    for r in _rows(gsc["by_date"])[-14:]:
        d = r["keys"][0]
        print(
            f"    {d}  clicks={int(r['clicks']):<3} imp={int(r['impressions']):<4}"
            f" ctr={r['ctr'] * 100:5.1f}% pos={r['position']:.1f}"
        )

    print("\n  [検索クエリ]")
    for r in _rows(gsc["by_query"]):
        q = r["keys"][0]
        print(
            f"    {q:<24} clicks={int(r['clicks']):<3} imp={int(r['impressions']):<4}"
            f" pos={r['position']:.1f}"
        )

    print("\n  [上位ページ Top 20]")
    for r in _rows(gsc["by_page"])[:20]:
        p = r["keys"][0].replace(gsc["site_url"], "/")
        print(
            f"    {p:<28} clicks={int(r['clicks']):<3} imp={int(r['impressions']):<4}"
            f" ctr={r['ctr'] * 100:5.1f}% pos={r['position']:.1f}"
        )

    print("\n  [デバイス]")
    for r in _rows(gsc["by_device"]):
        d = r["keys"][0]
        print(
            f"    {d:<10} clicks={int(r['clicks']):<3} imp={int(r['impressions']):<4}"
            f" ctr={r['ctr'] * 100:5.1f}% pos={r['position']:.1f}"
        )

    print("\n  [サイトマップ]")
    for sm in gsc["sitemaps"].get("sitemap", []):
        path = sm.get("path", "")
        last_dl = sm.get("lastDownloaded", "-")
        errors = sm.get("errors", 0)
        warnings = sm.get("warnings", 0)
        contents = sm.get("contents", [])
        submitted = sum(int(c.get("submitted", 0)) for c in contents)
        print(f"    {path}  submitted={submitted} last={last_dl} errors={errors} warnings={warnings}")


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    parser = argparse.ArgumentParser(description="Fetch GA4 & Search Console report")
    parser.add_argument("--days", type=int, default=28, help="Lookback window in days (default: 28)")
    parser.add_argument("--client-secrets", type=Path, default=DEFAULT_CLIENT_SECRETS)
    parser.add_argument("--token", type=Path, default=DEFAULT_TOKEN)
    parser.add_argument("--property-id", default=GA4_PROPERTY_ID)
    parser.add_argument("--site-url", default=GSC_SITE_URL)
    parser.add_argument("--json", type=Path, default=None, help="Optional JSON output path")
    args = parser.parse_args()

    creds = get_credentials(args.client_secrets, args.token)
    ga4 = fetch_ga4(creds, args.property_id, args.days)
    gsc = fetch_gsc(creds, args.site_url, args.days)

    if args.json:
        args.json.write_text(
            json.dumps({"ga4": ga4, "gsc": gsc}, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        print(f"Saved JSON report to {args.json}")

    print_report(ga4, gsc, args.days)


if __name__ == "__main__":
    main()
