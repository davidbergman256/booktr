"""Generate the 58-cjk-source corpus PDFs (synthetic, reproducible).

A whole book written in Japanese or Simplified Chinese, set horizontally
(yokogaki) the way Word "Save as PDF" emits it: A5 pages, one CIDFontType2
(Identity-H, subset, ToUnicode) CJK font, a full-width-space paragraph indent,
no word spaces anywhere, full-width punctuation hanging at the line end,
centred page folios, a title page and chapter headings (第一章 ...).

  ja.pdf  Japanese novella in three long chapters (~5k chars each), IPAGothic.
          Narration paragraphs start with U+3000,
          dialogue paragraphs (「...」) start flush left as in most Japanese
          prose. Mixed Latin/digits inline (Wi-Fi, GPS, 2019年). Furigana (ruby)
          above some words, 5pt, as Word's "phonetic guide" produces.
  zh.pdf  Simplified Chinese novella in three long chapters (~5-6k hanzi each),
          WenQuanYi Zen Hei, two-U+3000 indent, folios "第 N 页", curly quotes
          “...” for dialogue, Latin words inline (App, 5G).

usage: toolsvenv/bin/python gen.py [ja|zh ...]   -> writes <v>.pdf and <v>.json here
"""
from __future__ import annotations

import json
import random
import sys
from pathlib import Path

from fontTools.ttLib import TTCollection
from fpdf import FPDF

HERE = Path(__file__).resolve().parent
JA_FONT = "/usr/share/fonts/opentype/ipafont-gothic/ipag.ttf"
ZH_TTC = "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc"

HANG = set("、。，．,.」』）)！？!?：；")  # kinsoku: never start a line with these

JA_TITLE = "灯台守の娘"
JA_AUTHOR = "高橋　美咲"
# Few long chapters, as in most novels: each chapter is 10+ pages of prose.
JA_CHAPTERS = ["第一章　海辺の町", "第二章　祖母の手紙", "第三章　帰郷"]
JA_NARR = [
    "春の終わりになると、町の坂道には潮の匂いと花の香りが混じり合って流れてきた。",
    "美咲は駅の改札を抜けると、重い鞄を肩にかけ直して海の方角を見つめた。",
    "十年ぶりに戻った故郷は、記憶の中よりもずっと小さく、そして静かに見えた。",
    "商店街の半分はシャッターを下ろしていて、昔通った駄菓子屋の看板も色あせていた。",
    "それでも港に並ぶ漁船の白い船体だけは、あの頃と同じように朝日を受けて輝いていた。",
    "祖母の家は岬の手前にあり、庭の椿が今年も赤い花を落としていた。",
    "玄関の引き戸を開けると、畳と線香の匂いがかすかに残っていた。",
    "居間の卓袱台の上には、祖母が最後に読んでいたらしい文庫本が伏せたまま置かれていた。",
    "スマートフォンの地図アプリを開いても、GPSの電波は岬の近くで何度も途切れた。",
    "この家にはWi-Fiどころか、固定電話の回線さえもう解約されていた。",
    "灯台は二〇一九年に無人化され、それ以来誰も中に入っていないと町の人は言った。",
    "白く塗られた塔の壁には細かなひびが走り、潮風に削られた鉄の扉は赤く錆びていた。",
    "螺旋階段を一段ずつ上るたびに、足元の板がきしんで乾いた音を立てた。",
    "最上階の窓からは、水平線まで続く灰色の海と、遠くの島影がはっきりと見えた。",
    "机の引き出しの奥から、輪ゴムで束ねられた古い封筒が十数通見つかった。",
    "差出人の名前はすべて同じで、美咲の知らない男性の名前が丁寧な字で書かれていた。",
    "消印は昭和四十年代のもので、紙は黄ばみ、角は柔らかく丸くなっていた。",
    "一通目の手紙には、灯台の明かりが毎晩自分を家へ導いてくれると書かれていた。",
    "読み進めるうちに、美咲はそれが祖母に宛てた恋文であることに気づいた。",
    "夕方から風が強まり、雨戸が激しく揺れて家全体が低くうなり声を上げた。",
    "停電した部屋の中で、美咲は懐中電灯の光を頼りに最後の手紙を開いた。",
    "窓の外では、もう灯るはずのない灯台が一瞬だけ光ったように見えた。",
    "翌朝、嵐は嘘のように過ぎ去り、浜辺には流木と海藻が一面に打ち上げられていた。",
    "港の食堂の主人は、手紙の差出人が戦後この町で灯台守をしていた人だと教えてくれた。",
    "その人は祖母と結婚の約束をしたまま、ある冬の夜に海で行方不明になったという。",
    "美咲は東京に戻る列車の中で、膝の上の封筒の束をいつまでも撫でていた。",
    "車窓から最後に見えた岬の灯台は、春の霞の中で小さな白い点になって消えていった。",
    "彼女はノートを開き、祖母と灯台守の物語を書き残そうと心に決めた。",
]
JA_DIALOGUE = [
    "「おかえり。ずいぶん大人になったねえ」",
    "「灯台にはもう誰も上らせてもらえないよ。鍵は役場が持っているからね」",
    "「この手紙、おばあちゃんはずっと大事にしていたんですね」",
    "「嵐の夜にはね、昔からあの灯台が勝手に光るって言われているんだよ」",
    "「また来年も、椿が咲くころに帰ってきます」",
    "「あんたのおばあさんは、毎晩岬に立って海を見ていたもんだ」",
]
JA_RUBY = {"灯台": "とうだい", "椿": "つばき", "卓袱台": "ちゃぶだい", "螺旋": "らせん", "消印": "けしいん", "岬": "みさき"}

ZH_TITLE = "海边的灯塔"
ZH_AUTHOR = "林　晓雯"
# Few long chapters, as in most novels: each chapter is 10+ pages of prose.
ZH_CHAPTERS = ["第一章　回到小镇", "第二章　外婆的信", "第三章　归途"]
ZH_NARR = [
    "春天快要结束的时候，小镇的街道上总是飘着海水的咸味和槐花的香气。",
    "晓雯走出车站，把沉重的背包重新挎上肩膀，朝着大海的方向望去。",
    "离开十年之后，故乡看起来比记忆中小了许多，也安静了许多。",
    "老街上一半的店铺都拉下了卷帘门，小时候常去的杂货铺招牌也已经褪了色。",
    "只有港口里停泊的渔船依旧洁白，在清晨的阳光下闪闪发亮。",
    "外婆的老房子就在海角前面，院子里的山茶花今年又落了一地。",
    "推开木门，屋子里还残留着淡淡的檀香和旧书的味道。",
    "客厅的方桌上放着一本翻开的旧小说，好像外婆刚刚还在读它。",
    "她打开手机上的地图App，可是一靠近海角，信号就断断续续。",
    "这座房子早就没有网络了，就连座机的电话线也在几年前被拆掉了。",
    "镇上的人说，灯塔在二〇一九年改成了无人值守，从那以后再也没人进去过。",
    "白色的塔身上布满了细小的裂缝，被海风侵蚀的铁门早已锈成了暗红色。",
    "她沿着螺旋楼梯一级一级往上走，脚下的木板发出干涩的吱呀声。",
    "从顶层的窗户望出去，灰色的海面一直延伸到天边，远处的小岛清晰可见。",
    "她在抽屉的最深处找到一叠用橡皮筋捆着的旧信封，一共有十几封。",
    "寄信人的名字都是同一个，字迹工整，是一个晓雯从未听说过的男人。",
    "邮戳上的日期是七十年代，纸张已经发黄，信封的四角也磨得圆润了。",
    "第一封信里写着，每天晚上灯塔的光都会指引他回家的路。",
    "读着读着，晓雯才明白这些原来都是写给外婆的情书。",
    "傍晚时分风越来越大，窗户被吹得哐哐作响，整座房子都在低声呻吟。",
    "停电以后，她借着手电筒微弱的光，打开了最后一封信。",
    "窗外那座早已熄灭的灯塔，仿佛在一瞬间又亮了起来。",
    "第二天早上，风暴像梦一样过去了，沙滩上堆满了浮木和海藻。",
    "港口小饭馆的老板告诉她，写信的人是战后在镇上看守灯塔的人。",
    "他和外婆约定了婚期，却在一个冬天的夜里出海后再也没有回来。",
    "在回城的5G高铁上，晓雯一直轻轻抚摸着膝盖上那一叠信。",
    "车窗外最后一眼看到的灯塔，在春天的薄雾中渐渐变成一个小小的白点。",
    "她打开笔记本，决定把外婆和守塔人的故事写下来。",
]
ZH_DIALOGUE = [
    "“你回来啦，都长成大姑娘了。”",
    "“灯塔现在不让人上去了，钥匙在镇政府那里。”",
    "“外婆一直把这些信当成宝贝一样收着。”",
    "“老人们都说，每到风暴的夜里，那座灯塔就会自己亮起来。”",
    "“明年山茶花开的时候，我还会再回来的。”",
    "“你外婆啊，以前每天晚上都站在海角上看海。”",
]


def build_text(lang: str, seed: int):
    rnd = random.Random(seed)
    narr, dia = (JA_NARR, JA_DIALOGUE) if lang == "ja" else (ZH_NARR, ZH_DIALOGUE)
    chapters = JA_CHAPTERS if lang == "ja" else ZH_CHAPTERS
    book = []
    seen = set()
    for ch in chapters:
        paras = []
        n = 0
        while n < (38 if lang == "ja" else 40):
            if n and rnd.random() < 0.25:
                text = rnd.choice(dia)
                kind = "dialogue"
            else:
                text = "".join(rnd.sample(narr, rnd.randint(3, 6)))
                kind = "narration"
            if text in seen:
                continue
            seen.add(text)
            paras.append((kind, text))
            n += 1
        book.append((ch, paras))
    return book


def make(lang: str):
    pdf = FPDF(orientation="P", unit="pt", format="A5")
    pdf.set_auto_page_break(False)
    if lang == "ja":
        font = JA_FONT
        title, author = JA_TITLE, JA_AUTHOR
    else:
        coll = TTCollection(ZH_TTC)
        tmp = HERE / "runs" / "wqy-zenhei.ttf"
        tmp.parent.mkdir(exist_ok=True)
        coll.fonts[0].save(str(tmp))
        font = str(tmp)
        title, author = ZH_TITLE, ZH_AUTHOR
    pdf.add_font("cjk", "", font)
    pdf.set_creator("Microsoft® Word for Microsoft 365")
    pdf.set_producer("Microsoft® Word for Microsoft 365")
    pdf.set_title(title)
    pdf.set_author(author.replace("　", " "))
    W, H = pdf.w, pdf.h
    ML, MR, MT, MB = 50.0, 50.0, 56.0, 60.0
    width = W - ML - MR
    size, lead = 10.5, 18.0
    book = build_text(lang, 58 if lang == "ja" else 59)
    truth = {"title": title, "author": author, "ruby": list(JA_RUBY.values()) if lang == "ja" else [],
             "chapters": []}
    folio_n = [0]

    def folio():
        folio_n[0] += 1
        pdf.set_font("cjk", size=9)
        s = f"- {folio_n[0]} -" if lang == "ja" else f"第 {folio_n[0]} 页"
        pdf.text((W - pdf.get_string_width(s)) / 2, H - 34, s)

    # title page
    pdf.add_page()
    pdf.set_font("cjk", size=26)
    pdf.text((W - pdf.get_string_width(title)) / 2, H * 0.38, title)
    pdf.set_font("cjk", size=13)
    pdf.text((W - pdf.get_string_width(author)) / 2, H * 0.38 + 48, author)

    def wrap(text: str) -> list[str]:
        pdf.set_font("cjk", size=size)
        lines, cur = [], ""
        for ch in text:
            if cur and pdf.get_string_width(cur + ch) > width + 0.01 and ch not in HANG:
                lines.append(cur)
                cur = ""
            cur += ch
        if cur:
            lines.append(cur)
        return lines

    y = None
    for heading, paras in book:
        pdf.add_page()
        folio()
        pdf.set_font("cjk", size=16)
        pdf.text(ML, MT + 40, heading)
        y = MT + 40 + 2 * lead
        entry = {"heading": heading, "paragraphs": [t for _, t in paras], "merge_ok": []}
        truth["chapters"].append(entry)
        last_full = False
        for kind, text in paras:
            indent = ("　" if lang == "ja" else "　　") if kind == "narration" else ""
            lines = wrap(indent + text)
            # An unindented (dialogue) paragraph after a paragraph whose last
            # line fills the measure is indistinguishable from a wrapped line.
            entry["merge_ok"].append(not indent and last_full)
            pdf.set_font("cjk", size=size)
            last_full = pdf.get_string_width(lines[-1]) >= width - size * .5
            for line in lines:
                if y > H - MB:
                    pdf.add_page()
                    folio()
                    y = MT + size
                pdf.set_font("cjk", size=size)
                pdf.text(ML, y, line)
                if lang == "ja":
                    # Word phonetic guide: small kana centred above the base word.
                    for base, reading in JA_RUBY.items():
                        start = line.find(base)
                        if start < 0:
                            continue
                        pdf.set_font("cjk", size=size)
                        x0 = ML + pdf.get_string_width(line[:start])
                        bw = pdf.get_string_width(base)
                        pdf.set_font("cjk", size=5)
                        rw = pdf.get_string_width(reading)
                        pdf.text(x0 + (bw - rw) / 2, y - size - 0.8, reading)
                y += lead
    out = HERE / f"{lang}.pdf"
    pdf.output(str(out))
    (HERE / f"{lang}.json").write_text(json.dumps(truth, ensure_ascii=False, indent=1), "utf-8")
    print(out, out.stat().st_size, "pages", pdf.page_no())


if __name__ == "__main__":
    for v in sys.argv[1:] or ["ja", "zh"]:
        make(v)
