# ポケカ在庫・抽選ウォッチ

ポケモンカードの在庫と抽選情報を確認し、Discord に通知します。

- **先着販売**: 楽天市場・Yahoo!ショッピングで、上限価格以下の在庫が出たら商品ページのリンクを通知。**購入手続きはご自身で行います**(自動購入はしません)。
- **抽選販売**: 「抽選」を含むニュース記事と商品を通知。登録した抽選は、受付開始と締切24時間前にもお知らせ。

## 準備
Python 3.9 以上だけで動きます(追加インストール不要)。

1. Discord: 通知したいチャンネルの「編集 → 連携サービス → ウェブフック」で URL を作る
2. 楽天: [楽天ウェブサービス](https://webservice.rakuten.co.jp/) でアプリを登録し、アプリID・アクセスキーを取得
3. Yahoo!: [Yahoo!デベロッパーネットワーク](https://developer.yahoo.co.jp/) でアプリを登録し、Client ID を取得
4. `.env.example` を `.env` に、`config.example.json` を `config.json` にコピーして編集

楽天・Yahoo! は片方だけでも動きます。`.env` のキーは他人に見せないでください。

## 実行
```
python watch.py --dry-run   # 通知せず画面で確認
python watch.py --once      # 1回だけ確認して通知
python watch.py             # 動かし続ける(Ctrl+C で終了)
```

## 設定 (config.json)
| 項目 | 内容 |
|---|---|
| `interval_minutes` | 確認の間隔(最短5分) |
| `renotify_hours` | この時間以上、在庫が見えなくなった後に復活したら再通知 |
| `exclude_words` | 商品名に含まれていたら除外する言葉 |
| `watches` | 監視する商品。`max_price` は**定価に合わせて**設定(例の6000円は仮の値) |
| `lottery_feeds` | 抽選情報を探す RSS |
| `lotteries` | 応募したい抽選。日時は日本時間で `2026-01-10 10:00` の形式 |

動かしている間に編集しても、次の確認から反映されます。

## テスト
`python -m unittest`
