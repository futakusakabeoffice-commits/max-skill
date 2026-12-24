#!/usr/bin/env python3
"""ポケモンカードの在庫・抽選情報を監視して Discord に通知する(購入は手動)。

使い方: python watch.py [--once] [--dry-run]
"""
import argparse
import json
import os
import sys
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
JST = timezone(timedelta(hours=9))
RAKUTEN_URL = "https://openapi.rakuten.co.jp/ichibams/api/IchibaItem/Search/20260701"
YAHOO_URL = "https://shopping.yahooapis.jp/ShoppingWebService/V3/itemSearch"
MIN_INTERVAL_MINUTES = 5
REQUEST_GAP_SECONDS = 2
STATE_KEEP_DAYS = 90
COLORS = {"stock": 0x2ECC71, "lottery": 0xF1C40F}


def log(msg):
    print(f"{datetime.now(JST):%m/%d %H:%M:%S} {msg}", flush=True)


def load_env(path):
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip().strip("\"'"))


def http(url, params=None, headers=None, body=None):
    if params:
        url += "?" + urllib.parse.urlencode(params)
    headers = {"User-Agent": "pokeca-watch/1.0", **(headers or {})}
    data = None
    if body is not None:
        data = json.dumps(body).encode()
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers)
    with urllib.request.urlopen(req, timeout=20) as res:
        return res.read()


def norm(text):
    """全角/半角・大文字/小文字の違いを無視して比べる。"""
    return unicodedata.normalize("NFKC", text).casefold()


# ---- 在庫 ----

def parse_rakuten(data):
    items = []
    for row in data.get("Items") or data.get("items") or []:
        row = row.get("Item") or row.get("item") or row
        if int(row.get("availability", 1)) != 1:
            continue
        items.append({"id": "rakuten:" + row["itemCode"], "site": "楽天市場",
                      "name": row["itemName"], "price": int(row["itemPrice"]),
                      "url": row["itemUrl"], "shop": row.get("shopName", "")})
    return items


def parse_yahoo(data):
    items = []
    for row in data.get("hits") or []:
        if not row.get("inStock", True) or row.get("condition", "new") != "new":
            continue
        items.append({"id": "yahoo:" + (row.get("code") or row["url"]), "site": "Yahoo!ショッピング",
                      "name": row["name"], "price": int(row["price"]),
                      "url": row["url"], "shop": (row.get("seller") or {}).get("name", "")})
    return items


def search_rakuten(watch):
    headers = {"accessKey": os.environ["RAKUTEN_ACCESS_KEY"]}
    referer = os.environ.get("RAKUTEN_REFERER")
    if referer:
        parts = urllib.parse.urlsplit(referer)
        headers.update(Referer=referer, Origin=f"{parts.scheme}://{parts.netloc}")
    params = {"applicationId": os.environ["RAKUTEN_APP_ID"], "format": "json",
              "keyword": watch["keyword"], "maxPrice": watch["max_price"],
              "availability": 1, "hits": 30}
    if watch.get("min_price"):
        params["minPrice"] = watch["min_price"]
    return parse_rakuten(json.loads(http(RAKUTEN_URL, params, headers)))


def search_yahoo(watch):
    params = {"appid": os.environ["YAHOO_APP_ID"], "query": watch["keyword"],
              "price_to": watch["max_price"], "in_stock": "true",
              "condition": "new", "results": 30}
    if watch.get("min_price"):
        params["price_from"] = watch["min_price"]
    return parse_yahoo(json.loads(http(YAHOO_URL, params)))


def matches(item, watch, exclude_words):
    name = norm(item["name"])
    return (watch.get("min_price", 0) <= item["price"] <= watch["max_price"]
            and all(norm(w) in name for w in watch.get("must_include", []))
            and not any(norm(w) in name for w in exclude_words))


def item_event(item, lottery_words):
    # 商品名に「抽選」とあるものは先着ではないので、抽選として知らせる
    lottery = any(norm(w) in norm(item["name"]) for w in lottery_words)
    return {"key": item["id"], "kind": "lottery" if lottery else "stock",
            "title": ("【抽選】" if lottery else "【在庫あり】") + item["name"],
            "url": item["url"],
            "text": f"{item['price']:,}円(送料は商品ページで確認)\n{item['site']} / {item['shop']}"}


def collect_stock(cfg):
    sources = []
    if os.environ.get("RAKUTEN_APP_ID") and os.environ.get("RAKUTEN_ACCESS_KEY"):
        sources.append(("楽天市場", search_rakuten))
    if os.environ.get("YAHOO_APP_ID"):
        sources.append(("Yahoo!ショッピング", search_yahoo))
    if not sources and cfg.get("watches"):
        log("注意: 楽天・Yahoo!のキーが未設定なので、在庫監視は行いません")
    events = []
    for watch in cfg.get("watches", []):
        for label, search in sources:
            try:
                found = [i for i in search(watch) if matches(i, watch, cfg.get("exclude_words", []))]
                log(f"{label}「{watch['name']}」: 該当 {len(found)} 件")
                events += [item_event(i, cfg.get("lottery_words", ["抽選"])) for i in found]
            except Exception as e:
                log(f"{label}「{watch['name']}」の取得に失敗: {describe(e)}")
            time.sleep(REQUEST_GAP_SECONDS)
    return events


# ---- 抽選 ----

def parse_feed(xml, words, now, max_age_days):
    events = []
    for item in ET.fromstring(xml).iter("item"):
        title, link = item.findtext("title") or "", item.findtext("link") or ""
        if not link or not any(norm(w) in norm(title) for w in words):
            continue
        published = item.findtext("pubDate")
        when = ""
        if published:
            date = parsedate_to_datetime(published)
            if date.tzinfo is None:
                date = date.replace(tzinfo=timezone.utc)
            if now - date > timedelta(days=max_age_days):
                continue
            when = f"{date.astimezone(JST):%m/%d %H:%M} の記事"
        events.append({"key": "feed:" + (item.findtext("guid") or link), "kind": "lottery", "once": True,
                       "title": "【抽選情報】" + title, "url": link, "text": when})
    return events


def lottery_reminders(lotteries, now):
    """受付開始時と、締切の24時間前以降に1回ずつ知らせる。"""
    events = []
    for lot in lotteries:
        start, end = (datetime.strptime(lot[k], "%Y-%m-%d %H:%M").replace(tzinfo=JST) if lot.get(k) else None
                      for k in ("start", "end"))
        if (end and now > end) or (start and now < start):
            continue
        if end and end - now <= timedelta(hours=24):
            phase, label = "end", "【締切まで24時間以内】"
        elif start:
            phase, label = "start", "【抽選 受付中】"
        else:
            continue
        events.append({"key": f"lottery:{lot['name']}:{lot.get(phase)}:{phase}", "kind": "lottery", "once": True,
                       "title": label + lot["name"], "url": lot["url"],
                       "text": f"締切: {end:%m/%d %H:%M}" if end else ""})
    return events


def collect_lottery(cfg, now):
    events = []
    try:
        events += lottery_reminders(cfg.get("lotteries", []), now)
    except (KeyError, ValueError) as e:
        log(f"config.json の lotteries に誤りがあります: {describe(e)}")
    for url in cfg.get("lottery_feeds", []):
        try:
            found = parse_feed(http(url), cfg.get("lottery_words", ["抽選"]), now, cfg.get("lottery_max_age_days", 3))
            log(f"抽選情報: 該当 {len(found)} 件")
            events += found
        except Exception as e:
            log(f"抽選情報の取得に失敗: {describe(e)}")
    return events


# ---- 通知と記録 ----

def describe(e):
    if isinstance(e, urllib.error.HTTPError):
        return f"HTTP {e.code} {e.read(300).decode('utf-8', 'replace')}"
    return f"{type(e).__name__}: {e}"


def pick_new(events, state, now, renotify_hours):
    """未通知のものを返す。在庫は、一定時間見えなくなった後に復活したら再通知する。"""
    new, keys = [], set()
    for ev in events:
        if ev["key"] in keys:
            continue
        keys.add(ev["key"])
        last = state.get(ev["key"])
        if last is None or (not ev.get("once") and now.timestamp() - last > renotify_hours * 3600):
            new.append(ev)
        else:
            state[ev["key"]] = now.timestamp()
    return new


def send_discord(webhook, events):
    embeds = [{"title": e["title"][:250], "url": e["url"], "description": e["text"][:500],
               "color": COLORS[e["kind"]]} for e in events]
    body = {"embeds": embeds, "allowed_mentions": {"parse": []}}
    for attempt in range(3):
        try:
            http(webhook, body=body)
            return
        except urllib.error.HTTPError as e:
            if e.code != 429 or attempt == 2:
                raise
            time.sleep(min(float(e.headers.get("Retry-After", 5)), 60))


def save_state(path, state, now):
    cutoff = now.timestamp() - STATE_KEEP_DAYS * 86400
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps({k: v for k, v in state.items() if v > cutoff}), encoding="utf-8")
    tmp.replace(path)


def run_once(cfg, state_path, dry_run):
    now = datetime.now(JST)
    state = json.loads(state_path.read_text(encoding="utf-8")) if state_path.exists() else {}
    events = collect_stock(cfg) + collect_lottery(cfg, now)
    new = pick_new(events, state, now, cfg.get("renotify_hours", 12))
    log(f"新着 {len(new)} 件")
    if dry_run:
        for e in new:
            print(f"  {e['title']}\n    {e['text']}\n    {e['url']}")
        return
    try:
        for i in range(0, len(new), 10):  # Discord は1通に10件まで
            batch = new[i:i + 10]
            send_discord(os.environ["DISCORD_WEBHOOK_URL"], batch)
            state.update({e["key"]: now.timestamp() for e in batch})  # 送れたものだけ記録
            time.sleep(1)
    except Exception as e:
        log(f"Discord への通知に失敗(次回再送します): {describe(e)}")
    finally:
        save_state(state_path, state, now)


def main():
    ap = argparse.ArgumentParser(description="ポケモンカードの在庫・抽選情報を Discord に通知")
    ap.add_argument("--once", action="store_true", help="1回だけ確認して終了")
    ap.add_argument("--dry-run", action="store_true", help="通知せず画面に表示(1回だけ)")
    args = ap.parse_args()

    load_env(HERE / ".env")
    config = HERE / "config.json"
    if not config.exists():
        sys.exit("config.json がありません。config.example.json をコピーして作成してください。")
    if not args.dry_run and not os.environ.get("DISCORD_WEBHOOK_URL"):
        sys.exit(".env に DISCORD_WEBHOOK_URL を設定してください。")
    while True:
        try:
            cfg = json.loads(config.read_text(encoding="utf-8-sig"))  # 毎回読むので編集が反映される
        except ValueError as e:
            if args.once or args.dry_run:
                sys.exit(f"config.json の書き方に誤りがあります: {e}")
            log(f"config.json の書き方に誤りがあります: {e}")
            time.sleep(60)
            continue
        run_once(cfg, HERE / "state.json", args.dry_run)
        if args.once or args.dry_run:
            return
        time.sleep(max(cfg.get("interval_minutes", 10), MIN_INTERVAL_MINUTES) * 60)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
