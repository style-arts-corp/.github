# /// script
# requires-python = ">=3.11"
# dependencies = ["fonttools", "brotli", "pillow"]
# ///
"""profile/assets/*.svg を生成する。実行: uv run scripts/build_profile.py

NEWS はサイトの「最新情報」を写した固定値。サイトにお知らせが増えたら NEWS を書き換えて再生成する。
"""
import base64
import html
import io
import math
import urllib.request
from collections import defaultdict
from pathlib import Path

from fontTools import subset
from fontTools.ttLib import TTFont
from fontTools.varLib import instancer
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
CACHE = ROOT / ".cache"
OUT = ROOT / "profile" / "assets"
SITE = "https://style-arts.jp"
W = 1000
BG = "#17171c"

SOURCES = {
    "montserrat.ttf": "https://github.com/google/fonts/raw/main/ofl/montserrat/Montserrat%5Bwght%5D.ttf",
    "notojp.ttf": "https://github.com/google/fonts/raw/main/ofl/notosansjp/NotoSansJP%5Bwght%5D.ttf",
    "logo.png": f"{SITE}/wp-content/uploads/2022/04/Group-34-1-768x192.png",
    "graph.png": f"{SITE}/wp-content/uploads/2025/12/service_graph1-1298x1536.png",
    "w1.webp": f"{SITE}/wp-content/uploads/2024/08/SA-HP%E5%AE%9F%E7%B8%BE%E7%94%BB%E5%83%8F-6-1.webp",
    "w2.webp": f"{SITE}/wp-content/uploads/2024/08/SA-HP%E5%AE%9F%E7%B8%BE%E7%94%BB%E5%83%8F-5-1.webp",
    "w3.jpg": f"{SITE}/wp-content/uploads/2024/08/11.jpg",
    "w4.jpg": f"{SITE}/wp-content/uploads/2024/08/2.jpg",
    "w5.jpg": f"{SITE}/wp-content/uploads/2024/08/5-1.jpg",
    "w6.jpg": f"{SITE}/wp-content/uploads/2024/08/1-2.jpg",
}


def cached(name):
    p = CACHE / name
    if not p.exists():
        CACHE.mkdir(exist_ok=True)
        urllib.request.urlretrieve(SOURCES[name], p)
    return p


# --- fonts -----------------------------------------------------------------
# GitHub は README の SVG を <img> で表示するため外部フォントを読めない。使う文字だけ切り出して埋め込む。
FONTS = {f"M{w}": ("montserrat.ttf", w) for w in (400, 500, 600, 700)}
FONTS |= {f"N{w}": ("notojp.ttf", w) for w in (400, 500, 700)}
_fonts = {}


def font(key):
    if key not in _fonts:
        src, wght = FONTS[key]
        p = CACHE / f"{key}.ttf"
        if not p.exists():
            instancer.instantiateVariableFont(TTFont(cached(src)), {"wght": wght}).save(p)
        f = TTFont(p)
        _fonts[key] = (p, f.getBestCmap(), f["hmtx"].metrics, f["head"].unitsPerEm)
    return _fonts[key]


def width(s, key, size, ls=0):
    _, cmap, hmtx, upm = font(key)
    return sum(hmtx[cmap[ord(c)]][0] if ord(c) in cmap else upm for c in s) / upm * size + ls * len(s)


NO_START = set("。、」』）！？・ー")


def wrap(s, key, size, maxw):
    lines, cur = [], ""
    for c in s:
        if cur and width(cur + c, key, size) > maxw and c not in NO_START:
            lines.append(cur)
            cur = ""
        cur += c
    return lines + [cur]


def woff2(key, chars):
    path = font(key)[0]
    opts = subset.Options()
    opts.flavor = "woff2"
    opts.hinting = False
    f = TTFont(path, recalcTimestamp=False)
    s = subset.Subsetter(opts)
    s.populate(text="".join(sorted(chars)) + " ")
    s.subset(f)
    buf = io.BytesIO()
    f.flavor = "woff2"
    f.save(buf)
    return base64.b64encode(buf.getvalue()).decode()


def img_data(name, size=None, fmt="JPEG", quality=78):
    im = Image.open(cached(name))
    if size:
        im = im.resize(size, Image.LANCZOS)
    buf = io.BytesIO()
    if fmt == "JPEG":
        im.convert("RGB").save(buf, "JPEG", quality=quality, optimize=True, progressive=True)
        mime = "image/jpeg"
    else:
        im.save(buf, "PNG", optimize=True)
        mime = "image/png"
    return f"data:{mime};base64,{base64.b64encode(buf.getvalue()).decode()}"


# --- svg builder -----------------------------------------------------------
class Svg:
    def __init__(self, w, h, bg=BG, label="", box=None):
        self.w, self.h, self.bg, self.label = w, h, bg, label
        self.box = box or (0, w)
        self.defs, self.css, self.parts = [], [], []
        self.used = defaultdict(set)

    def add(self, s):
        self.parts.append(s)

    def text(self, x, y, s, key, size, fill="#fff", anchor="start", ls=0, extra=""):
        self.used[key].update(s)
        a = f' text-anchor="{anchor}"' if anchor != "start" else ""
        l = f' letter-spacing="{ls}"' if ls else ""
        self.add(f'<text x="{x:.1f}" y="{y:.1f}" font-family="{key}" font-size="{size}" fill="{fill}"{a}{l}{extra}>{html.escape(s)}</text>')

    def para(self, x, y, s, key, size, maxw, lh, fill="#ededed"):
        for line in s.split("\n"):
            for part in wrap(line, key, size, maxw):
                self.text(x, y, part, key, size, fill)
                y += lh
        return y

    def save(self, name):
        faces = "".join(
            f"@font-face{{font-family:{k};src:url(data:font/woff2;base64,{woff2(k, v)}) format('woff2')}}"
            for k, v in sorted(self.used.items())
        )
        css = faces + "".join(self.css) + "@media (prefers-reduced-motion:reduce){*{animation:none!important}}"
        r = 14
        svg = (
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {self.w} {self.h}" width="{self.w}" height="{self.h}" role="img" aria-label="{html.escape(self.label)}">'
            f"<style>{css}</style><defs>{''.join(self.defs)}"
            f'<clipPath id="card"><rect x="{self.box[0]}" width="{self.box[1] - self.box[0]}" height="{self.h}" rx="{r}"/></clipPath></defs>'
            f'<g clip-path="url(#card)"><rect width="{self.w}" height="{self.h}" fill="{self.bg}"/>{"".join(self.parts)}</g></svg>'
        )
        OUT.mkdir(parents=True, exist_ok=True)
        (OUT / name).write_text(svg, encoding="utf-8")
        print(f"{name}: {len(svg) / 1024:.0f} KB")


def arrow_button(svg, x, y, w, h, label):
    cx, cy = x + w - 34, y + h / 2
    svg.add(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="4" fill="#262629"/>')
    svg.text(x + 24, cy + 5, label, "N700", 14, ls=1)
    svg.add(
        f'<circle cx="{cx}" cy="{cy}" r="26" fill="#333336"/><circle cx="{cx}" cy="{cy}" r="17" fill="#555558"/>'
        f'<circle cx="{cx}" cy="{cy}" r="9" fill="#c9c9c9"/>'
        f'<path d="M{cx - 1.5} {cy - 3.5}l3.5 3.5-3.5 3.5" fill="none" stroke="#555" stroke-width="1.4" stroke-linecap="round"/>'
    )


def divider(svg, y, x1=40, x2=W - 40):
    svg.add(f'<line x1="{x1}" y1="{y}" x2="{x2}" y2="{y}" stroke="#2c2c33" stroke-width="1.5"/>')


def logo(svg, x, y, h):
    svg.add(f'<image href="{img_data("logo.png", fmt="PNG")}" x="{x}" y="{y}" width="{h * 4}" height="{h}"/>')


# --- sections --------------------------------------------------------------
def hero():
    s = Svg(W, 640, label="STYLE ARTS — Don’t Just Talk About AI. Move It.")
    s.defs.append(
        '<radialGradient id="pk"><stop offset="0" stop-color="#e8a49b" stop-opacity=".85"/><stop offset="1" stop-color="#e8a49b" stop-opacity="0"/></radialGradient>'
        '<radialGradient id="bl"><stop offset="0" stop-color="#5b8ff2" stop-opacity=".95"/><stop offset=".55" stop-color="#4a7de0" stop-opacity=".45"/><stop offset="1" stop-color="#3a64c0" stop-opacity="0"/></radialGradient>'
        '<radialGradient id="lv"><stop offset="0" stop-color="#e6e4ff" stop-opacity=".8"/><stop offset="1" stop-color="#b9b6ef" stop-opacity="0"/></radialGradient>'
        '<filter id="grain"><feTurbulence type="fractalNoise" baseFrequency=".9" numOctaves="2" stitchTiles="stitch"/><feColorMatrix type="saturate" values="0"/></filter>'
        '<path id="ring" d="M558 210a62 62 0 1 1 124 0a62 62 0 1 1-124 0"/>'
    )
    s.css.append(
        "@keyframes d1{to{transform:translate(70px,-40px) scale(1.12)}}"
        "@keyframes d2{to{transform:translate(-90px,50px) scale(.9)}}"
        "@keyframes d3{to{transform:translate(50px,60px)}}"
        "@keyframes spin{to{transform:rotate(360deg)}}"
        ".b1,.b2{transform-box:fill-box;transform-origin:center}"
        ".b1{animation:d1 11s ease-in-out infinite alternate}"
        ".b2{animation:d2 14s ease-in-out infinite alternate}"
        ".b3{animation:d3 9s ease-in-out infinite alternate}"
        ".ring{transform-box:fill-box;transform-origin:center;animation:spin 24s linear infinite}"
    )
    s.add('<rect x="30" y="130" width="580" height="465" fill="#fff" opacity=".035"/>')
    s.add('<g class="b1"><ellipse cx="300" cy="440" rx="230" ry="260" fill="url(#pk)"/></g>')
    s.add('<g class="b2"><ellipse cx="600" cy="390" rx="300" ry="280" fill="url(#bl)"/></g>')
    s.add('<g class="b3"><ellipse cx="420" cy="250" rx="200" ry="190" fill="url(#lv)"/></g>')
    s.add(f'<rect width="{W}" height="640" filter="url(#grain)" opacity=".07"/>')
    # header
    logo(s, 40, 22, 50)
    x = W - 40
    for i, item in enumerate(reversed(["HOME", "ABOUT", "SERVICE", "WORKS", "MEMBER", "RECRUIT", "CONTACT"])):
        s.text(x, 54, item, "M400", 13.5, anchor="end")
        if item == "HOME":
            w = width(item, "M400", 13.5)
            s.add(f'<line x1="{x - w - 12}" y1="78" x2="{x + 12}" y2="78" stroke="#fff" stroke-width="2"/>')
        x -= width(item, "M400", 13.5) + 26
    # copy
    for i, line in enumerate(["Don’t Just", "Talk About", "AI. Move It."]):
        s.text(55, 262 + i * 80, line, "M700", 80)
    for i, line in enumerate(["AIを行動の中心に置く。", "AI導入を、経営戦略に。", "AIで挑戦する企業の翼になる。"]):
        s.text(57, 478 + i * 29, line, "N700", 18, fill="#ededed")
    s.used["M500"].update("Creative & Developer Agency | STYLE-ARTS | ")
    s.add(
        f'<g class="ring"><text xml:space="preserve" font-family="M500" font-size="11" fill="#fff"><textPath href="#ring" textLength="{2 * math.pi * 62 - 4:.0f}" lengthAdjust="spacing">'
        "Creative &amp; Developer Agency | STYLE-ARTS | </textPath></text></g>"
    )
    s.add('<line x1="900" y1="565" x2="960" y2="565" stroke="#fff" stroke-width="1"/>')
    divider(s, 615)
    s.save("hero.svg")


def about():
    s = Svg(W, 930, label="We are a creative company — クリエイティブで挑戦を生む")
    s.text(50, 105, "We are a creative company", "M600", 54)
    s.para(50, 170, "「クリエイティブで挑戦を生む」というミッションを掲げ、テクノロジーを駆使して、お客様のビジネスをデザインするクリエイティブカンパニーです。", "N700", 20, 900, 36, "#fff")
    arrow_button(s, 333, 260, 334, 70, "私たちについて詳しく知る")
    divider(s, 380)
    s.text(50, 520, "クリエイティブで挑戦を生む", "N400", 32)
    y = 585
    for p in [
        "私たちは、創造力を活かし、社会や企業が直面する課題を革新的なアイデアとソリューションで解決します。",
        "スタイルアーツは、どんな時でも頼りにされる存在として、唯一無二のパートナーを目指しています。新しい挑戦に不安を感じる時、私たちが提供するワクワクするようなクリエイティブが、次の一歩を踏み出す力となるでしょう。",
        "スタイルアーツは、挑戦を楽しむ姿勢と確かな成果で、あなたのビジネスに新たな可能性を広げていきます。",
    ]:
        y = s.para(50, y, p, "N400", 14.5, 450, 31) + 16
    s.add(f'<image href="{img_data("graph.png", (700, 828), fmt="PNG")}" x="545" y="410" width="400" height="473"/>')
    s.save("about.svg")


def service_head():
    s = Svg(W, 230, label="事業紹介 Service")
    s.text(50, 75, "事業紹介", "N500", 15, fill="#909090")
    s.text(50, 145, "Service", "M500", 56)
    s.text(50, 195, "社会や企業が直面する課題を革新的なアイデアとソリューションで解決します", "N400", 17, fill="#ededed")
    s.save("service.svg")


SERVICES = [
    ("ai-strategy", "AI Strategy Consulting", "AI戦略コンサルティング", "#e156e6",
     "〜AI戦略を経営戦略の一部へ〜戦略と実装をつなぐ、AI導入の“現場伴走型”アプローチ",
     "AI導入の目的は「使うこと」ではなく「成果を出すこと」。\nスタイルアーツは、経営戦略の解像度を上げ、事業成果に直結するAI導入を実現します。",
     ["#f7a6d8", "#ff7ce6", "#ffffff", "#f45d8c"], "/service/ai-business-design/"),
    ("ai-agent", "AI Agent Dev", "AI実装・エージェント開発", "#1b63ff",
     "〜AI戦略を“動かす”AIエージェント開発〜",
     "スタイルアーツは、AI戦略に基づき、最で実装し、事業価値に変える専門チームを持っています。ChatGPT・Gemini・Claudeなどの最新LLMを自在に組み合わせ、企業の課題・業界特性に合わせた”動くAIエージェント”を開発します。",
     ["#c3d8f0", "#5a6ff0", "#f4f8ff", "#8b5cf6"], "/service/dx-design/"),
    ("ai-training", "Corporate AI Training", "組織向け・人材向けAI研修", "#3ed5af",
     "", "「学ぶ」だけで終わらせない。未経験からのリテラシー習得と、現場課題を解決するワークショップを一気通貫で提供。",
     ["#9be15d", "#00c9a7", "#e8ff9a", "#2bb673"], "/service/creative/"),
    ("hackathon", "Hackathon Management", "ハッカソン運営", "#e95e3a",
     "", "未経験者でもアイデアを即座に形にする実践型リスキリング・プログラム",
     ["#ffb347", "#ff7a18", "#ffe08a", "#ff9a3c"], "/service/education/"),
    ("new-business", "New Business Development", "新規事業支援", "#9a51e5",
     "", "Coming Soon",
     ["#6a5cff", "#c86bfa", "#4f8bff", "#9a51e5"], "/service/bookstore/"),
]


def service(slug, en, ja, color, lead, body, pal, _url):
    s = Svg(W, 0, label=f"{en} {ja}")
    base, accent, light, deep = pal
    s.text(50, 90, en, "M600", 30, fill="#ededed")
    s.text(50, 122, ja, "N500", 18, fill=color)
    y = 175
    if lead:
        y = s.para(50, y, lead, "N700", 13.5, 545, 26) + 18
    y = s.para(50, y, body, "N400", 13.5, 540, 27)
    if body != "Coming Soon":
        arrow_button(s, 50, y + 14, 260, 64, "事業内容を詳しく知る")
        y += 78
    s.h = max(420, y + 50)
    # サイトでは動画の部分。動画は README に置けないため、グラデーションの帯を CSS で揺らして近づける
    x0, y0, cw, ch = 620, 40, 340, 340
    s.defs.append(
        f'<clipPath id="c"><rect x="{x0}" y="{y0}" width="{cw}" height="{ch}" rx="10"/></clipPath>'
        f'<linearGradient id="bg" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="{base}"/><stop offset="1" stop-color="{deep}"/></linearGradient>'
        f'<radialGradient id="g1"><stop offset="0" stop-color="{light}" stop-opacity=".9"/><stop offset="1" stop-color="{light}" stop-opacity="0"/></radialGradient>'
        f'<radialGradient id="g2"><stop offset="0" stop-color="{accent}" stop-opacity=".95"/><stop offset="1" stop-color="{accent}" stop-opacity="0"/></radialGradient>'
        f'<radialGradient id="g3"><stop offset="0" stop-color="{deep}" stop-opacity=".9"/><stop offset="1" stop-color="{deep}" stop-opacity="0"/></radialGradient>'
    )
    s.css.append(
        "@keyframes f1{to{transform:translate(-60px,50px)}}@keyframes f2{to{transform:translate(70px,-40px)}}@keyframes f3{to{transform:translate(-30px,-60px)}}"
        ".f1{animation:f1 7s ease-in-out infinite alternate}.f2{animation:f2 9s ease-in-out infinite alternate}.f3{animation:f3 11s ease-in-out infinite alternate}"
    )
    cx, cy = x0 + cw / 2, y0 + ch / 2
    s.add(
        f'<g clip-path="url(#c)"><rect x="{x0}" y="{y0}" width="{cw}" height="{ch}" fill="url(#bg)"/>'
        f'<g class="f2"><ellipse cx="{cx + 20}" cy="{cy + 20}" rx="260" ry="80" fill="url(#g2)" transform="rotate(-28 {cx} {cy})"/></g>'
        f'<g class="f3"><ellipse cx="{cx + 60}" cy="{cy + 120}" rx="240" ry="70" fill="url(#g3)" transform="rotate(-22 {cx} {cy})"/></g>'
        f'<g class="f1"><ellipse cx="{cx - 30}" cy="{cy - 70}" rx="250" ry="55" fill="url(#g1)" transform="rotate(-30 {cx} {cy})"/></g>'
    )
    if slug == "new-business":
        s.defs.append('<pattern id="dash" width="34" height="34" patternUnits="userSpaceOnUse" patternTransform="rotate(-35)"><rect x="8" y="10" width="4" height="18" rx="2" fill="#2a1a6e" opacity=".55"/></pattern>')
        s.add(f'<rect x="{x0}" y="{y0}" width="{cw}" height="{ch}" fill="url(#dash)"/>')
    s.add("</g>")
    s.save(f"service-{slug}.svg")


WORKS = [
    ("w1.webp", "LINE受発注システムの開発", "DX"),
    ("w2.webp", "NAGAOKA WORKER ホームページ制作", "Creative"),
    ("w3.jpg", "AI活用による水田雑草判別システム開発", "AI"),
    ("w4.jpg", "社内生成AIの開発と実証実験", "AI"),
    ("w5.jpg", "三協商事株式会社様 HP制作", "Creative"),
    ("w6.jpg", "note AIメディア", "AI"),
]


def works():
    s = Svg(W, 1000, label="実績紹介 Works")
    s.text(50, 75, "実績紹介", "N500", 15, fill="#909090")
    s.text(50, 140, "Works", "M500", 50)
    cw, gap = 292, 12
    for i, (img, title, cat) in enumerate(WORKS):
        x = 50 + (i % 3) * (cw + gap)
        y = 180 + (i // 3) * 360
        s.add(f'<image href="{img_data(img, (480, 360), quality=72)}" x="{x}" y="{y}" width="{cw}" height="{cw * .75:.0f}"/>')
        ty = s.para(x, y + cw * .75 + 36, title, "N700", 19, cw, 27, "#fff")
        s.text(x, ty + 10, cat, "M400", 13.5, fill="#bdbdbd")
    arrow_button(s, 340, 900, 320, 66, "制作実績をもっと見る")
    s.save("works.svg")


NEWS = [
    ("2026年4月14日", "「Tech Team Journal」に取材いただきました！"),
    ("2026年3月25日", "GMO AI NIGHTに登壇しました！"),
    ("2026年3月25日", "Z ERA FES 2026に登壇しました！"),
    ("2026年3月25日", "さくらAIカンファレンスに出展しました！"),
    ("2023年10月1日", "ミライエ長岡にオフィスを開設しました！"),
]


def news():
    s = Svg(W, 520, label="最新情報 NEWS")
    s.defs.append(
        '<linearGradient id="nb" x1="0" x2="1"><stop offset="0" stop-color="#000"/><stop offset="1" stop-color="#4a4a4a"/></linearGradient>'
        '<filter id="glow" x="-30%" y="-60%" width="160%" height="220%"><feDropShadow dx="0" dy="0" stdDeviation="9" flood-color="#fff" flood-opacity=".22"/></filter>'
    )
    s.text(60, 110, "最新情報", "N400", 15, fill="#909090")
    s.text(60, 180, "NEWS", "M500", 50)
    s.add('<rect x="60" y="225" width="165" height="56" rx="4" fill="url(#nb)" filter="url(#glow)"/>')
    s.text(142.5, 259, "ニュース一覧", "N700", 15, anchor="middle")
    y = 110
    for date, title in NEWS:
        s.add(f'<circle cx="430" cy="{y - 4}" r="5" fill="#aaa"/><path d="M430 {y - 7}v3h2" stroke="{BG}" stroke-width="1.2" fill="none"/>')
        s.text(440, y, date, "N400", 12, fill="#aaa")
        s.text(424, y + 38, title, "N400", 16)
        y += 79
    s.save("news.svg")


def cta(name, title, body, button, box):
    s = Svg(490, 340, label=f"{title} {button}", box=box)
    s.add('<line x1="30" y1="20" x2="460" y2="20" stroke="#2c2c33" stroke-width="1.5"/>')
    s.used["M500"].update(title)
    s.add(f'<text x="30" y="125" font-family="M500" font-size="76" fill="none" stroke="#fff" stroke-width="1.3">{title}</text>')
    y = s.para(30, 175, body, "N400", 15.5, 430, 30)
    s.add(f'<rect x="30" y="{y - 2}" width="200" height="58" fill="#fff"/>')
    s.text(130, y + 35, button, "N700", 18, fill="#000", anchor="middle")
    s.add('<line x1="30" y1="325" x2="460" y2="325" stroke="#2c2c33" stroke-width="1.5"/>')
    s.save(name)


def footer():
    s = Svg(W, 560, bg="#000", label="STYLE ARTS クリエイティブで挑戦を生む。")
    s.text(60, 85, "クリエイティブで挑戦を生む。", "N700", 14)
    logo(s, 52, 100, 64)
    s.add('<rect x="820" y="108" width="140" height="44" rx="22" fill="none" stroke="#fff" stroke-width="1.2"/>')
    s.text(890, 135, "お問い合わせ", "N500", 13, anchor="middle")
    cols = [
        (60, "企業情報", ["私たちについて", "代表メッセージ", "会社情報"]),
        (280, "事業内容", ["事業一覧", "AI戦略コンサルティング", "AI実装・エージェント開発", "組織向け・人材向けAI研修", "ハッカソン運営", "新規事業支援"]),
        (500, None, ["制作実績", "メンバー", "ニュース"]),
        (700, "採用", ["CTO幹部候補生エンジニア募集", "AI人材募集"]),
    ]
    for x, head, links in cols:
        y = 230
        if head:
            s.text(x, y, head, "N700", 14, fill="#909090")
        y += 45
        for link in links:
            s.text(x, y, link, "N500", 14)
            y += 38
    s.add('<rect x="701" y="335" width="17" height="17" rx="5" fill="none" stroke="#fff" stroke-width="1.6"/><circle cx="709.5" cy="343.5" r="4" fill="none" stroke="#fff" stroke-width="1.6"/><circle cx="714.3" cy="338.8" r="1" fill="#fff"/>')
    s.add('<line x1="60" y1="510" x2="940" y2="510" stroke="#222" stroke-width="1"/>')
    s.text(60, 540, "© 2024 StyleArts Inc. All Rights Reserved.", "N400", 12, fill="#ededed")
    s.text(940, 540, "プライバシーポリシー", "N400", 12, fill="#ededed", anchor="end")
    s.save("footer.svg")


if __name__ == "__main__":
    hero()
    about()
    service_head()
    for sv in SERVICES:
        service(*sv)
    works()
    news()
    cta("contact.svg", "Contact", "お困りごとやお悩みがございましたら、まずお気軽にお問い合わせください。", "お問い合わせ", (0, 486))
    cta("recruit.svg", "Recruit", "あなたの経験・スキルを活かしながら、新しい領域にチャレンジしたい方、積極採用中！", "採用情報", (4, 490))
    footer()
