"""台本（youtube/scripts/dayXX-*.md）から「話す」部分だけを取り出し、
AIの読み上げ用テキストを youtube/read/dayXX-*.txt に書き出す。

使い方: python3 youtube/tools/make_read_scripts.py
"""
import pathlib, re, sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
SRC = ROOT / "scripts"
OUT = ROOT / "read"

# 読み上げない書き込み（実演・画面の指示）
STAGE = re.compile(r"（(?:実演|画面で実演|登録の画面を順番に見せる|読み上げながら入力|"
                   r"それぞれの答えを見せながら[^）]*|献立を読みながら[^）]*|"
                   r"調理と完成の映像を見せながら|表を見せながら|"
                   r"3つのアプリの画面を順番に見せながら|自分の感想を入れる|録画[①-⑳][^）]*)）")
# 読み上げ用に置き換える書き込み
REPLACE = {
    "（いちばん良かったものを、声に出して読んでみる）": "【AIが作ったメッセージを読み上げる】",
}
# 自分で埋める部分（感想・料理名など）→【】で目立たせる
FILL = re.compile(r"（([^）]*)）")


def spoken(md: str) -> list[str]:
    body = md.split("## 概要欄")[0]
    blocks, cur, on = [], [], False
    for line in body.split("\n"):
        if line.startswith("**話す：**"):
            on = True
            rest = line[len("**話す："):].lstrip("*").strip()
            if rest:
                cur.append(rest)
            continue
        if line.startswith(("**", "#", "▶", "- ", "---", ">")):
            if on and cur:
                blocks.append(cur)
                cur = []
            on = False
            continue
        if on:
            if line.strip():
                cur.append(line.strip())
            elif cur and cur[-1] != "":
                cur.append("")
    if cur:
        blocks.append(cur)
    out = []
    for b in blocks:
        text = "\n".join(b).strip()
        text = text.replace("【撮影前に確認】", "")
        # 「（感想の例）」と、その後に続く例文の行は読まない
        text = re.sub(r"（感想の例）\n(?:「[^\n]*\n?)+", "", text)
        for a, b in REPLACE.items():
            text = text.replace(a, b)
        text = STAGE.sub("", text)
        # 例は読み上げ用には不要：「（感想：例…）」→「【感想】」
        text = re.sub(r"（([^）：]*)：例[^）]*）", r"（\1）", text)
        text = re.sub(r"（([^）。]*)。例：[^）]*）", r"（\1）", text)
        text = FILL.sub(lambda m: f"【{m.group(1)}】", text)
        text = re.sub(r"\n{3,}", "\n\n", text)
        lines = []
        for l in text.split("\n"):
            l = l.rstrip()
            if l.startswith("……"):
                l = l[2:]
            if l.strip() == "" and lines and lines[-1] == "":
                continue
            lines.append(l)
        text = "\n".join(lines)
        if text.strip():
            out.append(text.strip())
    return out


def main():
    OUT.mkdir(exist_ok=True)
    for p in sorted(SRC.glob("day*.md")):
        blocks = spoken(p.read_text(encoding="utf-8"))
        txt = "\n\n".join(blocks) + "\n"
        dst = OUT / (p.stem + ".txt")
        dst.write_text(txt, encoding="utf-8")
        fills = sorted(set(re.findall(r"【[^】]*】", txt)))
        print(f"{dst.relative_to(ROOT.parent)}: {len(txt)}字 / 埋める所 {len(fills)}種")
        for f in fills:
            print("   ", f)

if __name__ == "__main__":
    sys.exit(main())
