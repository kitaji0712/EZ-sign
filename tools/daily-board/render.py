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
    def __init__(self, font_override):
        self.img = Image.new("RGB", (W * SCALE, H * SCALE), WHITE)
        self.draw = ImageDraw.Draw(self.img)
        self.paths = {k: find_font(k, font_override) for k in ("bold", "regular")}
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

    def text(self, text, x, top, h, size, bold=False, color=BLACK, max_width=None):
        """高さ h の枠（上端 top）の上下中央に描く。max_width を超えたら末尾を「…」にして切る。

        フォントごとに上下の余白が違う（Noto はヒラギノより大きい）ので、ascender ではなく
        「国あAg」の実際の字の高さで中央をそろえる。
        """
        if max_width is not None and self.width(text, size, bold) > max_width:
            while text and self.width(text + "…", size, bold) > max_width:
                text = text[:-1]
            text += "…"
        font = self.font(size, bold)
        _, t, _, b = font.getbbox("国あAg", anchor="ls")
        baseline = (top + h / 2) * SCALE - (t + b) / 2
        self.draw.text((x * SCALE, baseline), text, font=font, fill=color, anchor="ls")


def render(board, out, font_override=None):
    c = Canvas(font_override)

    # 見出し（黒地に白文字）
    header_h = 30
    c.fill(0, 0, W, header_h, BLACK)
    c.text(board["header"], 8, 0, header_h, 20, bold=True, color=WHITE, max_width=270)
    if board.get("note"):
        note = board["note"]
        c.text(note, W - 8 - c.width(note, 13, True), 0, header_h, 13, bold=True, color=WHITE)

    row_h, title_h, time_w = 17, 20, 80
    y = header_h + 4
    bottom = H - 2
    done = False
    for section in board["sections"]:
        if done or y + title_h + row_h > bottom:
            break
        c.text(section["title"], 6, y, title_h - 2, 14, bold=True)
        c.fill(6, y + title_h - 2, W - 12, 2, BLACK)
        y += title_h + 2
        items = section.get("items", [])
        if not items:
            c.text("なし", 12, y, row_h - 1, 14)
            y += row_h
        for i, item in enumerate(items):
            left = len(items) - i
            if left > 1 and y + row_h * 2 > bottom:
                c.text(f"ほか {left} 件", 10 + time_w, y, row_h - 1, 14, bold=True)
                done = True
                break
            if y + row_h > bottom:
                done = True
                break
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
        y += 4

    # 減色はしない（文字のふちが荒れる）。フルカラーの PNG のまま出す
    c.img.save(out, optimize=True)
    print(f"書き出しました: {out}")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("input")
    p.add_argument("output")
    p.add_argument("--font", help="日本語フォントのパス（太字・普通とも同じものを使う）")
    a = p.parse_args()
    with open(a.input, encoding="utf-8") as f:
        render(json.load(f), a.output, a.font)
