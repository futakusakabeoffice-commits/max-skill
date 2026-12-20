#!/usr/bin/env python3
"""美少女AIブログの YouTube 動画を、meta.json の内容でアップロードする。

使い方:
  python youtube/upload.py youtube/videos/2026-12-20-example --dry-run   # 検査だけ（通信しない）
  python youtube/upload.py youtube/videos/2026-12-20-example --dry-run --meta-only  # 動画ファイルが無くても meta.json だけ検査
  python youtube/upload.py youtube/videos/2026-12-20-example             # 非公開でアップロード

フォルダには meta.json と、meta.json の "video" に書いた動画ファイルが必要。
"thumbnail" があればサムネイルも設定する。
認証には youtube/client_secret.json（Google Cloud の OAuth クライアント「デスクトップアプリ」）を使い、
初回はブラウザで許可、以後は youtube/token.json を使う。どちらも git に入れない。
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
CLIENT_SECRET = HERE / "client_secret.json"
TOKEN = HERE / "token.json"
SCOPES = ["https://www.googleapis.com/auth/youtube.upload"]

PRIVACY = {"private", "unlisted", "public"}
VIDEO_EXT = {".mp4", ".mov", ".webm", ".mkv", ".avi"}
THUMB_EXT = {".jpg", ".jpeg", ".png"}
THUMB_MAX_BYTES = 2 * 1024 * 1024
# テンプレートの書きかけが残っていたら止める
PLACEHOLDERS = ["https://（", "（100文字まで", "（ブログ記事", "（元のブログ", "YYYY-MM-DD"]
CHAPTER_RE = re.compile(r"^\s*(\d{1,2}:)?\d{1,2}:\d{2}\s", re.M)


def validate(folder: Path, meta_only: bool = False) -> tuple[dict, list[str]]:
    """meta.json を読み、YouTube の制限とチャンネルの決まりに合うか調べる。"""
    errors: list[str] = []
    meta_path = folder / "meta.json"
    if not meta_path.is_file():
        return {}, [f"{meta_path} がありません"]
    try:
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        return {}, [f"meta.json が JSON として読めません: {e}"]
    if not isinstance(meta, dict):
        return {}, ["meta.json の中身はオブジェクト（{...}）にしてください"]

    title = meta.get("title", "")
    desc = meta.get("description", "")
    tags = meta.get("tags", [])

    if not isinstance(title, str) or not title.strip():
        errors.append("title が空です")
    elif len(title) > 100:
        errors.append(f"title が {len(title)} 文字です（100文字まで）")
    if not isinstance(desc, str):
        errors.append("description は文字列にしてください")
    elif len(desc.encode("utf-8")) > 5000:
        errors.append(f"description が {len(desc.encode('utf-8'))} バイトです（5000バイトまで）")
    for name, value in (("title", title), ("description", desc)):
        if isinstance(value, str) and ("<" in value or ">" in value):
            errors.append(f"{name} に < や > は使えません")
    if isinstance(desc, str) and not re.search(r"AI(で|を使って|が)?(生成|作成|制作)|AI生成", desc):
        errors.append("description に AI で作ったことの説明（例「…はAIで生成しています」）がありません")
    for name, value in (("title", title), ("description", desc)):
        if isinstance(value, str):
            left = [ph for ph in PLACEHOLDERS if ph in value]
            if left:
                errors.append(f"{name} にテンプレートの書きかけが残っています: {left}")
    if isinstance(desc, str):
        chapters = CHAPTER_RE.findall(desc)
        stamps = [m.group(0).strip() for m in CHAPTER_RE.finditer(desc)]
        if chapters and (stamps[0] not in ("0:00", "00:00") or len(stamps) < 3):
            errors.append("目次（チャプター）は 0:00 から始めて3個以上にしてください（各10秒以上）")

    if not isinstance(tags, list) or not all(isinstance(t, str) for t in tags):
        errors.append("tags は文字列のリストにしてください")
    else:
        # YouTube はタグ全体を約500文字で数える（空白を含むタグは引用符の2文字が加わる）
        total = sum(len(t) + (2 if " " in t else 0) for t in tags) + max(len(tags) - 1, 0)
        if total > 500:
            errors.append(f"tags の合計が {total} 文字です（500文字まで）")
        bad = [t for t in tags if any(c in t for c in "<>,")]
        if bad:
            errors.append(f"tags に < > , は使えません: {bad}")

    privacy = meta.get("privacyStatus", "private")
    if privacy not in PRIVACY:
        errors.append(f"privacyStatus は {sorted(PRIVACY)} のどれかにしてください")
    elif privacy == "public":
        errors.append("即時公開はしない決まりです。private で上げて、publishAt か YouTube Studio で公開してください")
    if not re.fullmatch(r"\d{1,2}", str(meta.get("categoryId", "28"))):
        errors.append("categoryId は数字にしてください（28 = 科学と技術）")
    if meta.get("containsSyntheticMedia") is not True:
        errors.append("containsSyntheticMedia は true にしてください（AI生成キャラの開示）")
    if meta.get("madeForKids", False) is not False:
        errors.append("madeForKids は false にしてください（このチャンネルは子ども向けではない）")

    def inside(name: str) -> Path | None:
        path = (folder / name).resolve()
        return path if path.parent == folder.resolve() else None

    video = meta.get("video")
    if not isinstance(video, str) or not video:
        errors.append("video（動画ファイル名）がありません")
    elif inside(video) is None:
        errors.append("video は動画フォルダの中のファイル名だけを書いてください")
    else:
        vpath = inside(video)
        if vpath.suffix.lower() not in VIDEO_EXT:
            errors.append(f"video の拡張子 {vpath.suffix} は対象外です")
        elif not meta_only and not vpath.is_file():
            errors.append(f"動画 {vpath} がありません")
        elif not meta_only and vpath.stat().st_size == 0:
            errors.append(f"動画 {vpath} が空（0バイト）です")

    thumb = meta.get("thumbnail")
    if thumb:
        tpath = inside(thumb) if isinstance(thumb, str) else None
        if tpath is None:
            errors.append("thumbnail は動画フォルダの中のファイル名（文字列）にしてください")
        elif tpath.suffix.lower() not in THUMB_EXT:
            errors.append("thumbnail は jpg か png にしてください")
        elif meta_only:
            pass
        elif not tpath.is_file():
            errors.append(f"サムネイル {tpath} がありません")
        elif tpath.stat().st_size > THUMB_MAX_BYTES:
            errors.append("サムネイルは 2MB までです")

    publish_at = meta.get("publishAt")
    if publish_at:
        if privacy != "private":
            errors.append("publishAt（予約公開）を使うときは privacyStatus を private にしてください")
        try:
            when = datetime.fromisoformat(str(publish_at))
            if when.tzinfo is None:
                errors.append("publishAt にはタイムゾーンを付けてください（例 2026-12-24T19:00:00+09:00）")
            elif when <= datetime.now(timezone.utc):
                errors.append("publishAt が過去の日時です")
        except ValueError:
            errors.append("publishAt は ISO 8601 の日時にしてください（例 2026-12-24T19:00:00+09:00）")

    return meta, errors


def build_body(meta: dict) -> dict:
    status = {
        "privacyStatus": meta.get("privacyStatus", "private"),
        "selfDeclaredMadeForKids": False,
        "containsSyntheticMedia": True,
        "embeddable": True,
    }
    if meta.get("publishAt"):
        status["publishAt"] = meta["publishAt"]
    return {
        "snippet": {
            "title": meta["title"],
            "description": meta.get("description", ""),
            "tags": meta.get("tags", []),
            "categoryId": str(meta.get("categoryId", "28")),  # 28 = 科学と技術
            "defaultLanguage": "ja",
            "defaultAudioLanguage": "ja",
        },
        "status": status,
    }


def get_service():
    from google.auth.exceptions import RefreshError
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials
    from google_auth_oauthlib.flow import InstalledAppFlow
    from googleapiclient.discovery import build

    creds = None
    if TOKEN.exists():
        creds = Credentials.from_authorized_user_file(str(TOKEN), SCOPES)
    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            try:
                creds.refresh(Request())
            except RefreshError:
                # 同意画面が「テスト」のままだとトークンは7日で切れる。ブラウザで許可し直す
                print("認証の期限が切れていたので、ブラウザで許可し直します")
                creds = None
        if not creds or not creds.valid:
            if not CLIENT_SECRET.exists():
                sys.exit(f"{CLIENT_SECRET} がありません。CLAUDE.md の「初回設定」を見てください。")
            flow = InstalledAppFlow.from_client_secrets_file(str(CLIENT_SECRET), SCOPES)
            creds = flow.run_local_server(port=0)
        TOKEN.write_text(creds.to_json(), encoding="utf-8")
        os.chmod(TOKEN, 0o600)
    return build("youtube", "v3", credentials=creds)


def upload(folder: Path, meta: dict) -> str:
    from googleapiclient.errors import HttpError
    from googleapiclient.http import MediaFileUpload

    yt = get_service()
    media = MediaFileUpload(str(folder / meta["video"]), chunksize=8 * 1024 * 1024, resumable=True)
    req = yt.videos().insert(part="snippet,status", body=build_body(meta), media_body=media)
    resp, retries = None, 0
    while resp is None:
        try:
            status, resp = req.next_chunk()
        except (HttpError, OSError) as e:
            code = getattr(getattr(e, "resp", None), "status", None)
            if (code is not None and code < 500) or retries >= 5:
                raise
            retries += 1
            wait = 2 ** retries
            print(f"  一時的なエラー（{code or e}）。{wait}秒後に続きから再開します")
            time.sleep(wait)
            continue
        if status:
            print(f"  アップロード中 {int(status.progress() * 100)}%")
    video_id = resp["id"]
    print(f"アップロード完了: https://youtu.be/{video_id}")

    # 二重投稿を防ぐため、サムネイルより先に記録する
    result = {"videoId": video_id, "url": f"https://youtu.be/{video_id}", "thumbnailSet": False}
    out = folder / "uploaded.json"
    out.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")

    if meta.get("thumbnail"):
        try:
            yt.thumbnails().set(videoId=video_id, media_body=str(folder / meta["thumbnail"])).execute()
            result["thumbnailSet"] = True
            out.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
            print("サムネイルを設定しました")
        except HttpError as e:
            print(f"警告: サムネイルを設定できませんでした（{e}）。電話番号で確認済みのチャンネルか確かめ、YouTube Studio で設定してください")
    return video_id


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("folder", type=Path, help="meta.json のある動画フォルダ")
    ap.add_argument("--dry-run", action="store_true", help="検査して送信内容を表示するだけ")
    ap.add_argument("--meta-only", action="store_true", help="動画・サムネイルの有無は調べない（--dry-run と一緒に使う）")
    args = ap.parse_args()

    folder = args.folder.resolve()
    if args.meta_only and not args.dry_run:
        sys.exit("--meta-only は --dry-run と一緒に使ってください")
    meta, errors = validate(folder, meta_only=args.meta_only)
    if errors:
        print("meta.json に直すところがあります:")
        for e in errors:
            print(f"  - {e}")
        sys.exit(1)
    if (folder / "uploaded.json").exists():
        sys.exit("この動画は既にアップロード済みです（uploaded.json があります）。二重投稿を防ぐため止めました。")

    print(json.dumps(build_body(meta), ensure_ascii=False, indent=2))
    if args.dry_run:
        print("検査OK（--dry-run のため送信していません）")
        return
    upload(folder, meta)


if __name__ == "__main__":
    main()
