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
YT_SCOPES = [
    "https://www.googleapis.com/auth/youtube.readonly",
    "https://www.googleapis.com/auth/yt-analytics.readonly",
]

ROOT_DIR = Path(__file__).resolve().parent.parent
DEFAULT_CLIENT_SECRETS = ROOT_DIR / "scripts" / "client_secrets.json"
DEFAULT_TOKEN = ROOT_DIR / "scripts" / "analytics_token.json"
DEFAULT_YT_TOKEN = ROOT_DIR / "scripts" / "youtube_analytics_token.json"

GA4_PROPERTY_ID = "571418319"
GSC_SITE_URL = "https://oto-toki.com/"


def get_credentials(client_secrets: Path, token_path: Path, scopes: list[str] | None = None) -> Credentials:
    use_scopes = scopes or SCOPES
    creds = None
    if token_path.exists():
        creds = Credentials.from_authorized_user_file(str(token_path), use_scopes)
    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            if not client_secrets.exists():
                raise FileNotFoundError(
                    f"OAuth client secrets not found: {client_secrets}"
                )
            flow = InstalledAppFlow.from_client_secrets_file(str(client_secrets), use_scopes)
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

    events = service.properties().runReport(
        property=prop,
        body={
            "dateRanges": date_range,
            "dimensions": [{"name": "eventName"}],
            "metrics": [{"name": "eventCount"}, {"name": "totalUsers"}],
            "orderBys": [{"metric": {"metricName": "eventCount"}, "desc": True}],
            "limit": 20,
        },
    ).execute()

    clean_filter = {
        "orGroup": {
            "expressions": [
                {
                    "filter": {
                        "fieldName": "country",
                        "stringFilter": {"matchType": "EXACT", "value": "Japan"},
                    }
                },
                {
                    "filter": {
                        "fieldName": "sessionDefaultChannelGroup",
                        "stringFilter": {"matchType": "EXACT", "value": "Organic Search"},
                    }
                },
            ]
        }
    }

    clean_overview = service.properties().runReport(
        property=prop,
        body={
            "dateRanges": date_range,
            "dimensionFilter": clean_filter,
            "metrics": [
                {"name": "activeUsers"},
                {"name": "sessions"},
                {"name": "engagedSessions"},
                {"name": "engagementRate"},
                {"name": "userEngagementDuration"},
                {"name": "screenPageViews"},
            ],
        },
    ).execute()

    clean_pages = service.properties().runReport(
        property=prop,
        body={
            "dateRanges": date_range,
            "dimensionFilter": clean_filter,
            "dimensions": [{"name": "pagePath"}],
            "metrics": [
                {"name": "screenPageViews"},
                {"name": "activeUsers"},
                {"name": "userEngagementDuration"},
            ],
            "orderBys": [{"metric": {"metricName": "screenPageViews"}, "desc": True}],
            "limit": 10,
        },
    ).execute()

    return {
        "property_id": property_id,
        "overview": overview,
        "clean_overview": clean_overview,
        "clean_pages": clean_pages,
        "channels": channels,
        "countries": countries,
        "pages": pages,
        "devices": devices,
        "events": events,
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


def fetch_youtube(creds: Credentials, days: int) -> dict:
    yt = build("youtube", "v3", credentials=creds, cache_discovery=False)
    yta = build("youtubeAnalytics", "v2", credentials=creds, cache_discovery=False)

    ch_resp = yt.channels().list(part="snippet,statistics,contentDetails", mine=True).execute()
    ch_items = ch_resp.get("items", [])
    channel = ch_items[0] if ch_items else {}

    uploads_id = channel.get("contentDetails", {}).get("relatedPlaylists", {}).get("uploads")
    videos = []
    if uploads_id:
        pl = yt.playlistItems().list(part="contentDetails", playlistId=uploads_id, maxResults=25).execute()
        vids = [it["contentDetails"]["videoId"] for it in pl.get("items", [])]
        if vids:
            v_resp = yt.videos().list(part="snippet,statistics,status", id=",".join(vids)).execute()
            videos = v_resp.get("items", [])

    end_dt = date.today() - timedelta(days=1)
    start_dt = end_dt - timedelta(days=days - 1)
    start_str, end_str = start_dt.isoformat(), end_dt.isoformat()

    totals = yta.reports().query(
        ids="channel==MINE",
        startDate=start_str,
        endDate=end_str,
        metrics="views,estimatedMinutesWatched,averageViewDuration,averageViewPercentage,likes,subscribersGained",
    ).execute()

    by_traffic = yta.reports().query(
        ids="channel==MINE",
        startDate=start_str,
        endDate=end_str,
        dimensions="insightTrafficSourceType",
        metrics="views,estimatedMinutesWatched",
        sort="-views",
    ).execute()

    return {
        "start_date": start_str,
        "end_date": end_str,
        "channel": channel,
        "videos": videos,
        "totals": totals,
        "by_traffic": by_traffic,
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

    print("\n  [実質読者サマリー (Japan または Organic Search / 海外ボット除外)]")
    co_rows = _rows(ga4.get("clean_overview", {}))
    if not co_rows:
        print("    データなし")
    else:
        mv = [float(x["value"]) for x in co_rows[0]["metricValues"]]
        active, sess, eng_sess, eng_rate, eng_dur, pv = mv
        print(
            f"    アクティブユーザー: {int(active)} / セッション: {int(sess)}"
            f" / エンゲージ: {int(eng_sess)} ({eng_rate * 100:.1f}%)"
        )
        print(f"    PV: {int(pv)} / 平均エンゲージメント時間: {_fmt_sec(eng_dur, active)}")
    for r in _rows(ga4.get("clean_pages", [])):
        p = r["dimensionValues"][0]["value"]
        pv = int(float(r["metricValues"][0]["value"]))
        u = int(float(r["metricValues"][1]["value"]))
        ed = float(r["metricValues"][2]["value"])
        print(f"      {p:<32} pv={pv:<4} users={u:<4} avg={_fmt_sec(ed, u)}")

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

    custom_ev_names = {"score_download", "outbound_click", "contact_click", "solfege_play", "file_download", "click"}
    ev_rows = _rows(ga4.get("events", {}))
    picked = [r for r in ev_rows if r["dimensionValues"][0]["value"] in custom_ev_names]
    if picked:
        print("\n  [カスタム / 重要イベント]")
        for r in picked:
            name = r["dimensionValues"][0]["value"]
            cnt = int(float(r["metricValues"][0]["value"]))
            u = int(float(r["metricValues"][1]["value"]))
            print(f"    {name:<20} count={cnt:<5} users={u}")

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


def print_youtube_report(yt_data: dict) -> None:
    ch = yt_data.get("channel", {})
    title = ch.get("snippet", {}).get("title", "-")
    st = ch.get("statistics", {})
    print(f"\n## 3. YouTube ({title} / {yt_data['start_date']} ~ {yt_data['end_date']})")
    print(
        f"  登録者: {st.get('subscriberCount', '0')} / 総再生回数: {st.get('viewCount', '0')}"
        f" / 公開動画数: {st.get('videoCount', '0')}"
    )

    t_rows = yt_data.get("totals", {}).get("rows", [])
    if t_rows:
        v, mins, avg_s, avg_pct, likes, subs_g = t_rows[0]
        print(
            f"  期間集計: views={int(v)} / 視聴時間={mins:.1f}分"
            f" / 平均視聴={int(avg_s)}s ({avg_pct:.1f}%) / 高評価={int(likes)} / 登録+{int(subs_g)}"
        )

    tr_rows = yt_data.get("by_traffic", {}).get("rows", [])
    if tr_rows:
        print("\n  [トラフィックソース]")
        for src, v, mins in tr_rows[:8]:
            print(f"    {src:<26} views={int(v):<5} min={mins:.1f}")

    vids = yt_data.get("videos", [])
    if vids:
        print("\n  [動画別ステータス]")
        for v in vids:
            vt = v["snippet"]["title"][:34]
            vs = v.get("statistics", {})
            priv = v.get("status", {}).get("privacyStatus", "")
            print(
                f"    {v['id']} [{priv:<8}] views={vs.get('viewCount','0'):<4} "
                f"likes={vs.get('likeCount','0'):<3} {vt}"
            )


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    parser = argparse.ArgumentParser(description="Fetch GA4, Search Console & YouTube report")
    parser.add_argument("--days", type=int, default=28, help="Lookback window in days (default: 28)")
    parser.add_argument("--client-secrets", type=Path, default=DEFAULT_CLIENT_SECRETS)
    parser.add_argument("--token", type=Path, default=DEFAULT_TOKEN)
    parser.add_argument("--yt-token", type=Path, default=DEFAULT_YT_TOKEN)
    parser.add_argument("--auth-youtube", action="store_true", help="Authorize YouTube Analytics API now")
    parser.add_argument("--property-id", default=GA4_PROPERTY_ID)
    parser.add_argument("--site-url", default=GSC_SITE_URL)
    parser.add_argument("--json", type=Path, default=None, help="Optional JSON output path")
    args = parser.parse_args()

    creds = get_credentials(args.client_secrets, args.token)
    ga4 = fetch_ga4(creds, args.property_id, args.days)
    gsc = fetch_gsc(creds, args.site_url, args.days)

    yt_data = None
    if args.auth_youtube or args.yt_token.exists():
        yt_creds = get_credentials(args.client_secrets, args.yt_token, YT_SCOPES)
        yt_data = fetch_youtube(yt_creds, args.days)

    if args.json:
        payload = {"ga4": ga4, "gsc": gsc}
        if yt_data:
            payload["youtube"] = yt_data
        args.json.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        print(f"Saved JSON report to {args.json}")

    print_report(ga4, gsc, args.days)
    if yt_data:
        print_youtube_report(yt_data)
    else:
        print("\n## 3. YouTube (未認証: `python scripts/analytics_report.py --auth-youtube` で有効化)")


if __name__ == "__main__":
    main()
