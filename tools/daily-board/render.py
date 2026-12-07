#!/usr/bin/env python3
"""予定と課題の JSON から、EZ Sign（4.2 インチ、4:3、黒・白・黄・赤）に書き込む画像を作る。

書き込みは公式アプリが行い、縮小と減色もアプリに任せる。ここでは 4:3 で文字をなめらかに描いた
普通の PNG を出す。レイアウトは 400×300 の座標で組み、SCALE 倍で描く。

使い方: python3 tools/daily-board/render.py 入力.json 出力.png [--font フォントのパス]
必要なもの: Pillow（pip install pillow）と日本語フォント（Noto Sans CJK など。なければ
apt-get install fonts-noto-cjk）。代わりのフォントでは描かない（荒くなるので止まる）。入力の形は tools/daily-board/README.md を参照。
"""

import argparse
import glob
import json
import re
import sys

from PIL import Image, ImageDraw, ImageFont

W, H = 400, 300
SCALE = 5  # 出力は 2000×1500。メールで送っても公式アプリで縮めても荒れないよう大きめにする

BLACK = (0, 0, 0)
WHITE = (255, 255, 255)
YELLOW = (255, 255, 0)
RED = (255, 0, 0)

# 太字・普通それぞれ、上から順に探す。(glob のパス, ttc の中の番号)。
# どれもなければ止める。ビットマップ風の代わりのフォントで描くと、メールで見て荒く見えるため。
FONT_CANDIDATES = {
    "bold": [
        ("/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc", 0),  # 0 番が日本語
        ("/usr/share/fonts/noto-cjk/NotoSansCJK-Bold.ttc", 0),
        ("/usr/share/fonts/**/NotoSansJP-Bold.*", 0),
        ("/usr/share/fonts/**/NotoSansJP*.ttf", 0),
        ("/usr/share/fonts/**/ipaexg.ttf", 0),
        ("/System/Library/Fonts/ヒラギノ角ゴシック W6.ttc", 0),
    ],
    "regular": [
        ("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc", 0),
        ("/usr/share/fonts/noto-cjk/NotoSansCJK-Regular.ttc", 0),
        ("/usr/share/fonts/**/NotoSansJP-Regular.*", 0),
        ("/usr/share/fonts/**/NotoSansJP*.ttf", 0),
        ("/usr/share/fonts/**/ipaexg.ttf", 0),
        ("/System/Library/Fonts/ヒラギノ角ゴシック W4.ttc", 0),
    ],
}


def find_font(kind, override):
    if override:
        return override, 0
    for pattern, index in FONT_CANDIDATES[kind]:
        hits = sorted(glob.glob(pattern, recursive=True))
        if hits:
            return hits[0], index
    sys.exit("きれいな日本語フォント（Noto Sans CJK / Noto Sans JP / IPAex ゴシック）が見つかりません。"
             "apt-get install -y fonts-noto-cjk を実行するか、--font で指定してください")


class Canvas:
    def __init__(self, font_override, bold_override=None):
        self.img = Image.new("RGB", (W * SCALE, H * SCALE), WHITE)
        self.draw = ImageDraw.Draw(self.img)
        self.paths = {"regular": find_font("regular", font_override),
                      "bold": find_font("bold", bold_override or font_override)}
        self.cache = {}

    def font(self, size, bold):
        key = (size, bold)
        if key not in self.cache:
            path, index = self.paths["bold" if bold else "regular"]
            self.cache[key] = ImageFont.truetype(path, size * SCALE, index=index)
        return self.cache[key]

    def width(self, text, size, bold=False):
        return self.draw.textlength(text, font=self.font(size, bold)) / SCALE

    def fill(self, x, y, w, h, color):
        self.draw.rectangle([x * SCALE, y * SCALE, (x + w) * SCALE - 1, (y + h) * SCALE - 1], fill=color)

    def fit(self, text, size, bold, max_width):
        """max_width に収まるよう切る。末尾の（19:00）や (19:00) のような短い括弧は締め切りの時刻なので残し、
        その前を「…」で詰める。"""
        if self.width(text, size, bold) <= max_width:
            return text
        m = re.search(r"\s*[（(][^（）()]{1,8}[）)]$", text)
        head, tail = (text[: m.start()], m.group()) if m else (text, "")
        while head and self.width(head + "…" + tail, size, bold) > max_width:
            head = head[:-1]
        if not head:  # 括弧だけでもはみ出すときは、ふつうに末尾を切る
            head, tail = text, ""
            while head and self.width(head + "…", size, bold) > max_width:
                head = head[:-1]
        return head.rstrip() + "…" + tail

    def text(self, text, x, top, h, size, bold=False, color=BLACK, max_width=None):
        """高さ h の枠（上端 top）の上下中央に描く。max_width を超えたら末尾を「…」にして切る。

        フォントごとに上下の余白が違う（Noto はヒラギノより大きい）ので、ascender ではなく
        「国あAg」の実際の字の高さで中央をそろえる。
        """
        if max_width is not None:
            text = self.fit(text, size, bold, max_width)
        font = self.font(size, bold)
        _, t, _, b = font.getbbox("国あAg", anchor="ls")
        baseline = (top + h / 2) * SCALE - (t + b) / 2
        self.draw.text((x * SCALE, baseline), text, font=font, fill=color, anchor="ls")


def plan(sections, avail, row_h, title_h):
    """どの項目を出すかを決める。区切りは必ず全部出し、入りきらなければ後ろの項目を「ほか N 件」に
    まとめる。赤の項目（今日締め切り・トマト色）は、ほかの区切りの黒・黄より後まで残す。
    返り値: [(区切り, 出す項目, まとめた件数)]"""
    items = [list(s.get("items", [])) for s in sections]
    keep = [list(range(len(it))) for it in items]  # 出す項目の番号

    def hidden(k):
        return len(items[k]) - len(keep[k])

    def total():
        rows = [max(1, len(keep[k]) + (1 if hidden(k) else 0)) for k in range(len(sections))]
        return sum(title_h + 2 + r * row_h + 4 for r in rows)

    def victim(k):  # その区切りで次にまとめる項目。後ろの赤でないものから
        for i in reversed(keep[k]):
            if items[k][i].get("color") != "red":
                return i
        return keep[k][-1]

    # 最後の区切りの下の余白（4）は要らないので、その分だけ使える高さを増やす
    while total() > avail + 4:
        cands = [k for k in range(len(sections)) if len(keep[k]) > 1]
        if not cands:
            break  # これ以上は減らせない
        # 赤でない項目を先に、そのうえで項目の多い区切りから減らす
        k = max(cands, key=lambda i: (items[i][victim(i)].get("color") != "red", len(keep[i])))
        keep[k].remove(victim(k))

    # 1 件だけまとめても「ほか 1 件」の行と同じ高さなので、その項目を出す
    for k in range(len(sections)):
        if hidden(k) == 1:
            keep[k] = list(range(len(items[k])))
    return [(s, [items[k][i] for i in keep[k]], hidden(k)) for k, s in enumerate(sections)]


def render(board, out, font_override=None, bold_override=None):
    c = Canvas(font_override, bold_override)

    # 見出し（黒地に白文字）
    header_h = 30
    c.fill(0, 0, W, header_h, BLACK)
    note_w = 0
    if board.get("note"):
        note = c.fit(board["note"], 13, True, 150)
        note_w = c.width(note, 13, True)
        c.text(note, W - 8 - note_w, 0, header_h, 13, bold=True, color=WHITE)
    c.text(board["header"], 8, 0, header_h, 20, bold=True, color=WHITE, max_width=W - 16 - note_w - 10)

    row_h, title_h, time_w = 17, 20, 80
    y = header_h + 4
    for section, shown, hidden in plan(board["sections"], H - 2 - y, row_h, title_h):
        if y + title_h + row_h > H:
            break  # 区切りが多すぎて入らない（ふつうは 3 つなので起きない）
        c.text(section["title"], 6, y, title_h - 2, 14, bold=True, max_width=W - 12)
        c.fill(6, y + title_h - 2, W - 12, 2, BLACK)
        y += title_h + 2
        if not shown and not hidden:
            c.text("なし", 12, y, row_h - 1, 14)
            y += row_h
        for item in shown:
            color_name = item.get("color", "black")
            ink = BLACK
            if color_name == "yellow":
                # 黄色の字は白地で読めないので、行を黄色で塗って黒で書く
                c.fill(4, y, W - 8, row_h - 1, YELLOW)
            elif color_name == "red":
                ink = RED
            x = 10
            if item.get("time"):
                c.text(item["time"], 10, y, row_h - 1, 14, bold=True, color=ink, max_width=time_w - 6)
                x += time_w
            c.text(item["text"], x, y, row_h - 1, 14, bold=color_name == "red", color=ink, max_width=W - 6 - x)
            y += row_h
        if hidden:
            c.text(f"ほか {hidden} 件", 10 + time_w, y, row_h - 1, 14, bold=True)
            y += row_h
        y += 4

    # 減色はしない（文字のふちが荒れる）。フルカラーの PNG のまま出す
    c.img.save(out, optimize=True)
    print(f"書き出しました: {out}")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("input")
    p.add_argument("output")
    p.add_argument("--font", help="日本語フォントのパス（--font-bold がなければ太字にも使う）")
    p.add_argument("--font-bold", help="太字の日本語フォントのパス")
    a = p.parse_args()
    with open(a.input, encoding="utf-8") as f:
        render(json.load(f), a.output, a.font, a.font_bold)
