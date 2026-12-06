#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
从公司模板生成一份新 PPT 骨架（默认模板 = assets/company-template.pptx）。

用法：
  python3 new_deck.py 输出.pptx --title "2027年DTB项目战略规划" --subtitle "汇报版 V1"
  python3 new_deck.py 输出.pptx --title "季度复盘" --sections "一、经营回顾|二、问题诊断|三、下季动作" --body 2
  python3 new_deck.py 输出.pptx --no-toc --no-thanks

产出结构：封面 → 目录 →（章节页 + N 张正文页）× 章节数 → 结语页
所有文字默认套用规范：中文微软雅黑、英文/数字 Verdana；咨询式字号层级；伊利品牌色。

原则：**只复制模板，不新建空白演示文稿**；版式只用模板自带的 6 个。
"""
import argparse
import copy
import os
import sys

from lxml import etree
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.util import Emu, Pt

A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"

EA_FONT = "微软雅黑"
LATIN_FONT = "Verdana"
BLUE = RGBColor(0x00, 0x84, 0xD5)
BLACK = RGBColor(0x00, 0x00, 0x00)
GRAY = RGBColor(0x7F, 0x7F, 0x7F)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)

# 允许为空的占位框类型；其余空占位框必须删（规范 G7）
KEEP_PH = ("TITLE", "SLIDE_NUMBER", "DATE", "FOOTER", "HEADER")

SEC_TXT_W = 800            # 章节页标题可用宽度（38.5pt 约容 15 字，16 字以内单行）
SEC_BAR_T = 398            # 章节页分隔横杠 y（固定，不随标题行数浮动）

# 深底版式 → 该页文字必须用白色（规范 §3.5）
# 间隔页整页是品牌蓝底图（实测 #048ACE），品牌蓝字/灰字在上面都不可读
DARK_LAYOUTS = {"间隔页": WHITE}

RANK = {"ln": 1, "noFill": 2, "solidFill": 2, "gradFill": 2, "blipFill": 2, "pattFill": 2,
        "grpFill": 2, "effectLst": 3, "effectDag": 3, "highlight": 4, "uLnTx": 5, "uLn": 5,
        "uFillTx": 6, "uFill": 6, "latin": 7, "ea": 8, "cs": 9, "sym": 10,
        "hlinkClick": 11, "hlinkMouseOver": 12, "rtl": 13, "extLst": 14}


def order_rpr(rPr):
    """按 CT_TextCharacterProperties schema 顺序重排子元素（lxml 移动节点即重排）"""
    kids = list(rPr)
    kids.sort(key=lambda c: RANK.get(etree.QName(c).localname, 50))
    for c in kids:
        rPr.append(c)


def set_font(run, size=None, bold=None, color=None, ea_font=EA_FONT, latin_font=LATIN_FONT):
    f = run.font
    f.name = ea_font
    if size is not None:
        f.size = Pt(size)
    if bold is not None:
        f.bold = bold
    if color is not None:
        f.color.rgb = color
    rPr = run._r.get_or_add_rPr()
    latin = rPr.find(A + "latin")
    if latin is None:
        latin = etree.SubElement(rPr, A + "latin")
    latin.set("typeface", latin_font)
    ea = rPr.find(A + "ea")
    if ea is None:
        ea = etree.SubElement(rPr, A + "ea")
    ea.set("typeface", ea_font)
    order_rpr(rPr)


def write(tf, lines, size=14, bold=False, color=BLACK, align=PP_ALIGN.LEFT, space_after=6):
    """清空并写入若干段落"""
    tf.clear()
    tf.word_wrap = True
    if isinstance(lines, str):
        lines = [lines]
    for i, line in enumerate(lines):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.alignment = align
        p.space_after = Pt(space_after)
        run = p.add_run()
        run.text = line
        set_font(run, size, bold, color)
    return tf


def style_slide_number(sp_el, color="7F7F7F"):
    """把版式带来的页码字段统一成 中文微软雅黑 / 英文数字Verdana，6.5pt。
    color 默认注释灰；深底版式（间隔页）传 FFFFFF，否则灰字在蓝底上看不见。"""
    for fld in sp_el.iter(A + "fld"):
        rPr = fld.find(A + "rPr")
        if rPr is None:
            rPr = etree.Element(A + "rPr")
            fld.insert(0, rPr)
        rPr.set("sz", "650")
        rPr.set("b", "0")
        for c in list(rPr):
            rPr.remove(c)
        sf = etree.SubElement(rPr, A + "solidFill")
        etree.SubElement(sf, A + "srgbClr").set("val", color)
        etree.SubElement(rPr, A + "latin").set("typeface", LATIN_FONT)
        etree.SubElement(rPr, A + "ea").set("typeface", EA_FONT)
        order_rpr(rPr)


def add_page_number(slide, layout, color="7F7F7F"):
    """模板 slide 默认不带页码占位符：从版式深拷贝一个。"""
    for sh in slide.shapes:
        if sh.is_placeholder and "SLIDE_NUMBER" in str(sh.placeholder_format.type):
            # 已自带页码占位符时也要统一字体/颜色，不能直接 return
            style_slide_number(sh._element, color)
            return
    for sh in layout.shapes:
        if sh.is_placeholder and "SLIDE_NUMBER" in str(sh.placeholder_format.type):
            el = copy.deepcopy(sh._element)   # 深拷贝出来是游离节点，直接挂到 slide 上
            slide.shapes._spTree.append(el)
            style_slide_number(el, color)
            return


def drop_empty_placeholders(slide):
    """删掉没写字的占位框。

    版式自带的内容占位框（正文页1 的 OBJECT 占位框整幅覆盖版心）如果不用，
    PowerPoint 与在线预览会一直显示虚线框 + 版式继承的「点击编辑正文及添加图表
    和视频等」提示语，交付件看起来像没做完（规范 G7）。
    """
    for sh in list(slide.shapes):
        if not sh.is_placeholder:
            continue
        if any(str(sh.placeholder_format.type).startswith(k) for k in KEEP_PH):
            continue
        if sh.has_text_frame and sh.text_frame.text.strip():
            continue
        if sh.has_table:
            continue
        sh._element.getparent().remove(sh._element)


def widen(sh, left, top, width, height):
    """改占位框几何：四项必须一起给。

    只设 left / width 会新建 xfrm 并把 top 置 0，标题会跳到页面左上角。
    """
    sh.left, sh.top = Emu(int(left * 9525)), Emu(int(top * 9525))
    sh.width, sh.height = Emu(int(width * 9525)), Emu(int(height * 9525))


def placeholders(slide):
    return [sh for sh in slide.shapes if sh.is_placeholder]


def title_of(slide):
    for sh in placeholders(slide):
        if str(sh.placeholder_format.type).startswith("TITLE"):
            return sh
    return None


def body_of(slide):
    for sh in placeholders(slide):
        t = str(sh.placeholder_format.type)
        if t.startswith(("BODY", "OBJECT")):
            return sh
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("out")
    ap.add_argument("--title", default="【项目名】汇报")
    ap.add_argument("--subtitle", default="")
    ap.add_argument("--date", default="")
    ap.add_argument("--sections", default="", help='章节用 | 分隔，如 "一、经营回顾|二、问题诊断"')
    ap.add_argument("--body", type=int, default=1, help="每章正文页数（默认 1）")
    ap.add_argument("--no-toc", action="store_true")
    ap.add_argument("--no-thanks", action="store_true")
    ap.add_argument("--template", default="")
    o = ap.parse_args()

    here = os.path.dirname(os.path.abspath(__file__))
    tpl = o.template or os.path.join(os.path.dirname(here), "assets", "company-template.pptx")
    if not os.path.exists(tpl):
        sys.exit(f"✗ 找不到模板：{tpl}\n  先跑 sync_rules.py --update 拉取 assets/company-template.pptx")
    if os.path.exists(o.out):
        sys.exit(f"✗ 目标已存在，未覆盖：{o.out}")

    prs = Presentation(tpl)
    L = {l.name: l for l in prs.slide_layouts}
    for need in ("封面", "间隔页", "正文页1", "1_Section Header"):
        if need not in L:
            sys.exit(f"✗ 模板缺版式「{need}」，不是公司模板")

    # 清空模板自带的 7 张示例页
    lst = prs.slides._sldIdLst
    for sld in list(lst):
        prs.part.drop_rel(sld.get(R + "id"))
        lst.remove(sld)

    pages = []

    # 1) 封面
    s = prs.slides.add_slide(L["封面"])
    ph = [p for p in placeholders(s) if str(p.placeholder_format.type).startswith("BODY")]
    ph.sort(key=lambda p: (p.width or 0), reverse=True)   # 宽的是主标题
    if ph:                          # 主标题写进占位框，48 pt（规范 §2.1）
        widen(ph[0], 555, 466, 700, 102)
        write(ph[0].text_frame, o.title.split("\\n"), 48, True, BLUE, space_after=0)
    if len(ph) > 1 and o.subtitle:  # 副行与标题同左起点，24 pt
        widen(ph[1], 555, 575, 700, 72)
        write(ph[1].text_frame, o.subtitle, 24, True, BLACK, space_after=0)
    if len(ph) > 2 and o.date:
        write(ph[2].text_frame, o.date, 14, False, GRAY, space_after=0)
    drop_empty_placeholders(s)
    pages.append("封面")

    sections = [x.strip() for x in o.sections.split("|") if x.strip()]

    # 2) 目录
    if not o.no_toc:
        s = prs.slides.add_slide(L["正文页1"])
        write(title_of(s).text_frame, "目录", 24, True, BLUE, space_after=0)
        items = sections or ["第一部分"]
        b = body_of(s)
        if b is not None:
            tf = b.text_frame
            tf.clear()
            tf.word_wrap = True
            for i, sec in enumerate(items, 1):
                p_ = tf.paragraphs[0] if i == 1 else tf.add_paragraph()
                p_.space_after = Pt(18)
                r1 = p_.add_run(); r1.text = f"{i:02d}"
                set_font(r1, 14, True, BLUE)
                r2 = p_.add_run(); r2.text = "    " + sec
                set_font(r2, 14, False, BLACK)
        add_page_number(s, L["正文页1"])
        drop_empty_placeholders(s)
        pages.append("目录")

    # 3) 章节页 + 正文页
    for sec in sections:
        s = prs.slides.add_slide(L["间隔页"])
        t = title_of(s)
        if t is not None:
            # 标题框加宽 + 底部对齐：长标题最多 2 行，整体停在横杠上方（规范 §2.3，C7）
            widen(t, (1280 - SEC_TXT_W) / 2, 200, SEC_TXT_W, SEC_BAR_T - 12 - 200)
            t.text_frame.word_wrap = True
            t.text_frame.vertical_anchor = MSO_ANCHOR.BOTTOM
            # 间隔页是整页品牌蓝底，标题必须白色（规范 §2.3 / §3.5）
            write(t.text_frame, sec, 38.5, True, DARK_LAYOUTS["间隔页"],
                  align=PP_ALIGN.CENTER, space_after=0)
            bar = s.shapes.add_shape(MSO_SHAPE.RECTANGLE, Emu(int(610 * 9525)),
                                     Emu(int(SEC_BAR_T * 9525)), Emu(int(60 * 9525)),
                                     Emu(int(3 * 9525)))
            bar.fill.solid()
            bar.fill.fore_color.rgb = RGBColor.from_string("FFFFFF")
            bar.line.fill.background()
            bar.shadow.inherit = False
        add_page_number(s, L["间隔页"], "FFFFFF")
        drop_empty_placeholders(s)
        pages.append(f"间隔页·{sec}")
        for _ in range(max(1, o.body)):
            s = prs.slides.add_slide(L["正文页1"])
            write(title_of(s).text_frame, "【页标题】写结论，≤26字", 24, True, BLUE, space_after=0)
            add_page_number(s, L["正文页1"])
            drop_empty_placeholders(s)
            pages.append("正文页")

    if not sections:
        s = prs.slides.add_slide(L["正文页1"])
        write(title_of(s).text_frame, "【页标题】写结论，≤26字", 24, True, BLUE, space_after=0)
        add_page_number(s, L["正文页1"])
        drop_empty_placeholders(s)
        pages.append("正文页")

    # 4) 结语页
    if not o.no_thanks:
        prs.slides.add_slide(L["1_Section Header"])
        pages.append("结语页")

    os.makedirs(os.path.dirname(os.path.abspath(o.out)) or ".", exist_ok=True)
    prs.save(o.out)

    print(f"✓ 已生成 {o.out}")
    print(f"  模板 {os.path.basename(tpl)}｜{len(pages)} 页")
    print("  结构：" + " → ".join(pages))
    print("  下一步：替换「【页标题】写结论」提示文字；内容守版心 55–1206 / 135–655；"
          "完成后跑 ppt_format_check.py 自检")


if __name__ == "__main__":
    main()
