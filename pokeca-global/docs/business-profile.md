# 事業の設定値（ここが正。変更したら日付を書く）

| キー | 値 | 意味 |
|---|---|---|
| `kobutsu_license` | none | 古物商許可の状態（none / applied / granted） |
| `ebay_feedback_count` | 0 | eBay の評価数（立ち上げ期の判定に使う） |
| `ebay_sales_count` | 0 | 販売件数（最初の30件は区分Bのみ） |
| `high_value_unlocked` | no | 区分C高額品の解除（評価50件以上かつ欠品・遅延0件が3か月で、ユーザーが判断） |
| `ebay_listing_limit` | 未入力 | 新規アカウントの出品上限（セラーハブで確認） |
| `wholesale_contracts` | なし | 区分W に使える卸売業者と契約日 |
| `own_shop` | 準備中 | 自社ショップの状態（なし / 準備中 / 公開中）。Shopify 予定 |
| `shop_payment_capture` | manual | 自社ショップの決済確定方法（区分Sは manual 必須） |
| `shop_s_max_open_orders` | 5 | 区分Sで同時に抱えてよい未発送注文の上限 |
| `shop_countries` | 米国・カナダ・英国・豪州 | 自社ショップで販売する国（最初は英語圏） |
| `work_days` | 未入力 | アルバイトの曜日（例: 月・水・土） |
| `min_margin_rate` | 20% | 合格基準の利益率 |
| `min_profit_jpy` | 1500 | 合格基準の利益額（円） |
| `fx_stress` | 5% | 円高ストレスの幅 |
| `cost_stress` | 10% | 仕入れ値上昇ストレスの幅（区分W・S） |
| `min_single_price_usd` | 15 | これ未満のシングルは出品しない |
| `high_value_limit_jpy` | 30000 | これ以上のシングル・鑑定品は区分C |
| `insure_over_usd` | 100 | これ以上は補償付きで発送 |
| `stockout_max_loss_jpy` | 0 | 欠品時の代わりの仕入れで許容する赤字の上限（円）。0＝利益が0円になるまでは高く買ってよい |
| `handling_days_B` | 2 | 在庫品のハンドリングタイム（営業日） |
| `handling_days_WS` | 5 | 卸契約・取り寄せのハンドリングタイム（営業日） |
| `working_capital_jpy` | 未入力 | 運転資金 |

最終更新: 2026-12-18（初期値）
