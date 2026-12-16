# AGENTS.md — 起業司令室

このリポジトリは Claude と Codex の両方で編集します。どちらのエージェントもこのファイルの決まりに従ってください（Claude は `CLAUDE.md` 経由でこのファイルを読みます）。

## 構成
- `app/index.html` — アプリ本体。HTML・CSS・JavaScript を1ファイルにまとめた単一ページ。ビルド手順・依存パッケージなし。
- `app/morning-brief-prompt.md` — 毎朝の朝刊を作る定期タスク（Claude が実行）の指示文。
- `README.md` — 機能とタスク計算ルールの説明。

## 動かし方・確認
- ブラウザで `app/index.html` を直接開けば動く（`python3 -m http.server -d app` でも可）。
- claude.ai の外で開くと `window.claude` が無いため、データは `localStorage`（キー `kc:<collection>`）に保存され、AI機能（`sample`）は使えない。これは想定どおりの動作。
- 変更後は少なくとも、ページがエラーなく表示され、各タブ（今日・朝刊・予定・記録・収入・成長）が開けることを確認する。

## 守ること
- **1ファイル構成を保つ**。外部ライブラリ・CDN・ビルドツールを追加しない。
- **データの形を壊さない**。collections は `config`, `days`, `events`, `briefs`, `ideas`, `diary`, `posts`, `reviews`, `income`。既存フィールドの名前や意味を変えると保存済みデータが読めなくなる。変える場合は古い形も読めるようにする。
- 朝刊（`briefs`）の形式を変えたら、`app/morning-brief-prompt.md` の「形式」も同じに直す。
- データ保存は `Store`（`watch` / `put` / `del`）経由で行う。`db` を直接触らない。
- AI呼び出しは `sample.json(...)` を使い、`sample` が無いときは機能を隠すかメッセージを出す。
- 画面の文言は日本語。スマホで読む前提（狭い画面で崩れないこと）。
- ユーザーの入力や外部の文字列を HTML に入れるときはエスケープする。リンクは `safeUrl()` を通す。
- API キーや秘密情報をコードに書かない。

## 公開について
- 公開ページ: https://claude.ai/artifact/XfJowpDGAcCsYKYse1SfvS
- この公開ページへの反映は Claude（claude.ai のアーティファクト機能）でしか行えない。Codex が変更したら、コミットしてプッシュまで行い、反映は Claude に「〇〇ブランチの app/index.html を公開ページに反映して」と頼む。

## Git
- 作業は専用ブランチで行い、既定のブランチ（現在は `claude/magical-ptolemy-parxy7`）に直接プッシュしない。
- コミットメッセージは変更内容が分かる英語または日本語の一文で。
