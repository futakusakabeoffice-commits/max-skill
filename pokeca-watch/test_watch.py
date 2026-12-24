import json
import os
import tempfile
import threading
import unittest
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from unittest import mock

import watch

NOW = datetime(2026, 1, 10, 12, 0, tzinfo=watch.JST)
W = {"name": "t", "keyword": "k", "must_include": ["BOX"], "min_price": 3000, "max_price": 6000}


def item(name="ポケモンカード BOX", price=5400, id="a"):
    return {"id": id, "site": "s", "name": name, "price": price, "url": "https://x/", "shop": "p"}


class Tests(unittest.TestCase):
    def test_rakuten_formats(self):
        row = {"itemCode": "s:1", "itemName": "n", "itemPrice": 5400, "itemUrl": "u", "availability": 1}
        for data in ({"Items": [{"Item": row}]}, {"Items": [row]}, {"items": [row]}):
            self.assertEqual(watch.parse_rakuten(data)[0]["price"], 5400)
        self.assertEqual(watch.parse_rakuten({"Items": [{**row, "availability": 0}]}), [])

    def test_yahoo(self):
        row = {"code": "c", "name": "n", "price": 5400, "url": "u", "inStock": True, "seller": {"name": "店"}}
        got = watch.parse_yahoo({"hits": [row, {**row, "inStock": False}, {**row, "condition": "used"}]})
        self.assertEqual([i["shop"] for i in got], ["店"])

    def test_filter(self):
        self.assertTrue(watch.matches(item("ポケモンカード BOX"), W, ["オリパ"]))
        self.assertFalse(watch.matches(item(price=12000), W, []))
        self.assertFalse(watch.matches(item("BOX オリパ"), W, ["オリパ"]))
        self.assertFalse(watch.matches(item("パック"), W, []))

    def test_lottery_item(self):
        self.assertEqual(watch.item_event(item("【抽選販売】BOX"), ["抽選"])["kind"], "lottery")
        self.assertEqual(watch.item_event(item(), ["抽選"])["kind"], "stock")

    def test_feed(self):
        def x(t, d): return f"<item><title>{t}</title><link>https://x/{t}</link><pubDate>{d}</pubDate></item>"
        xml = "<rss><channel>" + x("抽選A", "Fri, 09 Jan 2026 12:00:00 GMT") + \
            x("抽選B", "Thu, 01 Jan 2026 12:00:00 GMT") + x("大会", "Fri, 09 Jan 2026 12:00:00 GMT") + "</channel></rss>"
        self.assertEqual([e["title"] for e in watch.parse_feed(xml.encode(), ["抽選"], NOW, 3)], ["【抽選情報】抽選A"])

    def test_reminders(self):
        lot = [{"name": "L", "url": "u", "start": "2026-01-10 10:00", "end": "2026-01-15 23:59"}]
        phase = lambda t: [e["key"].rsplit(":", 1)[1] for e in watch.lottery_reminders(lot, t)]
        self.assertEqual(phase(NOW - timedelta(days=1)), [])
        self.assertEqual(phase(NOW), ["start"])
        self.assertEqual(phase(NOW + timedelta(days=5)), ["end"])
        self.assertEqual(phase(NOW + timedelta(days=6)), [])

    def test_renotify(self):
        ev = [{"key": "a"}, {"key": "a"}, {"key": "f", "once": True}]
        t = NOW.timestamp()
        self.assertEqual(len(watch.pick_new(ev, {}, NOW, 12)), 2)
        self.assertEqual(watch.pick_new(ev, {"a": t - 60, "f": t - 60}, NOW, 12), [])
        self.assertEqual([e["key"] for e in watch.pick_new(ev, {"a": t - 13 * 3600, "f": t - 13 * 3600}, NOW, 12)], ["a"])

    def test_end_to_end(self):
        """ローカルの偽サーバーで、検索→Discord送信→重複防止→失敗時の再送を確認。"""
        posts, status = [], [500]

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a): pass

            def reply(self, code, body=b""):
                self.send_response(code)
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):
                rows = [{"code": str(i), "name": "ポケモンカード BOX", "price": 5400, "url": "https://x/", "inStock": True}
                        for i in range(12)]
                self.reply(200, json.dumps({"hits": rows}).encode())

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                if status[0] == 204:
                    posts.append(len(body["embeds"]))
                self.reply(status[0])

        srv = HTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        base = f"http://127.0.0.1:{srv.server_port}/"
        env = {"YAHOO_APP_ID": "x", "DISCORD_WEBHOOK_URL": base, "NO_PROXY": "127.0.0.1", "no_proxy": "127.0.0.1"}
        with tempfile.TemporaryDirectory() as d, mock.patch.dict(os.environ, env, clear=True), \
                mock.patch.object(watch, "YAHOO_URL", base), mock.patch.object(watch.time, "sleep"), \
                mock.patch.object(watch, "log"):
            path = Path(d) / "state.json"
            watch.run_once({"watches": [W]}, path, False)
            self.assertEqual(posts, [])
            status[0] = 204
            watch.run_once({"watches": [W]}, path, False)
            self.assertEqual(posts, [10, 2])
            watch.run_once({"watches": [W]}, path, False)
            self.assertEqual(posts, [10, 2])
        srv.shutdown()
        srv.server_close()


if __name__ == "__main__":
    unittest.main()
