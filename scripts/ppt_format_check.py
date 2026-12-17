# -*- coding: utf-8 -*-
"""
PPT 规范自检工具（v2.3.0，基准模板 = 伊利公司模板 + 咨询式组件规范）

用法：python3 ppt_format_check.py <file.pptx> [--brief]
输出：逐条违规清单 + 统计摘要。只读，不修改源文件。

v2.1.0：新增「深底页字色对比」检查（C2/C3）——间隔页整页品牌蓝底，
        品牌蓝字对比度仅 1.05、灰字 1.05，均不可读。
v2.2.0：封面主标题 48 pt 纳入层级；新增「空占位框」检查（C4）——版式自带、
        没写字的占位框会在 PowerPoint 里留下虚线框与「点击编辑…」提示语。
v2.3.0：新增四类「看起来没问题、一交付就露馅」的几何检查——
        C5 元素重叠（表格压色块、文字压表格）、C6 文字溢出色块、
        C7 章节页标题越过分隔横杠、C8 正文页内容未垂直居中（上挤下空）。
        另加 C9：结语页重复「谢谢！」（版式已自带，页面再画一个就是两层字）。
v2.4.0：新增 C10「标题数字在正文重复」——标题写"14.75亿元、+46.6%"，KPI 卡再写一遍、
        结论条再写第三遍，同一页三处说同一件事。规范 G9：标题只写判断，数字交给 KPI 与图表。
"""
import re
import sys
from collections import Counter, defaultdict

from lxml import etree
from pptx import Presentation
from pptx.opc.constants import RELATIONSHIP_TYPE as RT
from pptx.util import Length

_NUM = re.compile(r"\d+(?:\.\d+)?")

A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
P = "{http://schemas.openxmlformats.org/presentationml/2006/main}"

# ---- 基准常量（全部取自 assets/company-template.pptx 原值）----
EA_FONT = "微软雅黑"
LATIN_FONT = "Verdana"
SIZES = {6.5, 9.0, 10.0, 14.0, 16.0, 18.0, 24.0, 28.0, 38.5, 48.0}
SPECIAL_SZ = {}  # 内容文字统一按咨询式层级
TITLE_SZ = 24.0
TITLE_POS = (66.0, 50.0)                        # px，允许 ±4
BODY_LAYOUTS = ("正文页1", "正文页2", "图片页")
LAYOUTS_OK = ("封面", "间隔页", "正文页1", "正文页2", "图片页", "1_Section Header")
LAYOUTS_KNOWN = LAYOUTS_OK + ("自定义版式",)     # 模板内存在但禁用
NO_PAGENUM = ("封面", "1_Section Header")        # 这两类不加页码
CANVAS = (12192000, 6858000)                    # 33.87 × 19.05 cm
# 允许为空的占位框类型：标题、页码、日期、页脚、页眉。
# 其余（BODY/OBJECT/PICTURE）一旦没写字就必须删掉，否则留虚线框与提示语（规范 G7）。
KEEP_PH = ("TITLE", "SLIDE_NUMBER", "DATE", "FOOTER", "HEADER")
THEME_DK1 = "0084D5"                            # 主题 dk1 = 品牌蓝
BODY_TOP, BODY_BOT = 135.0, 655.0               # 正文页可用内容区（版心上下界）
CENTER_TOL = 45.0                               # C8：上下留白差容许值（px）
SEC_BAR_T = 392.0                               # C7：章节页分隔横杠 y（-6 容差）
PXW = 1280.0

BANNED = {"FF0000", "C9C8C7", "FEFFFE", "4EA5FF", "61BA46",
          "008BCE", "0070C0", "00B0F0", "2F75B5", "B5C6EA"}
HDR_FILL = "0084D5"

# 深底版式 → 底图主色（规范 §3.5）。仅「间隔页」整页是品牌蓝底。
# 该页文字、页码、装饰线一律必须是 #FFFFFF。
DARK_LAYOUTS = {"间隔页": "048ACE"}
MIN_RATIO_BIG, MIN_RATIO_SMALL = 3.0, 4.5   # WCAG：大字 / 小字


def _lum(hexcolor):
    """相对亮度（WCAG 2.1）"""
    h = hexcolor.lstrip("#")
    try:
        r, g, b = (int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4))
    except ValueError:
        return None

    def f(v):
        return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4

    return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b)


def contrast(h1, h2):
    """两色对比度；任一色值非法返回 None"""
    a, b = _lum(h1), _lum(h2)
    if a is None or b is None:
        return None
    hi, lo = max(a, b), min(a, b)
    return (hi + 0.05) / (lo + 0.05)



def tw_px(text, size):
    """估算文字宽度（px）：中文 1.0 em、ASCII 0.56 em（与脚本侧同一口径）"""
    return sum(1.0 if ord(ch) > 0x2E80 else 0.56 for ch in text) * size * 1.333


def text_need(sh, width=None):
    """估算形状内文字所需高度（px）；无字返回 0。width 用于表格单元格（无 shape.width）"""
    tf = sh.text_frame
    if tf is None or not tf.text.strip():
        return 0.0
    # 左右内边距按实际值取（本项目自绘文本框统一设为 0，按 9px 扣会低估可用宽度）
    ml = tf.margin_left if tf.margin_left is not None else 91440
    mr = tf.margin_right if tf.margin_right is not None else 91440
    box_w = width if width is not None else sh.width / 9525.0
    usable = box_w - (ml + mr) / 9525.0 - 2.0
    if usable <= 10:
        return 0.0
    need = 0.0
    for p in tf.paragraphs:
        if not "".join(r.text for r in p.runs):
            continue
        # 一行里可能有多种字号（如「18.00」28pt +「亿元」14pt），宽度要逐 run 累加，
        # 行高取该行最大字号——否则「数字+单位」会被误判成 2 行。
        width_px = sum(tw_px(r.text, r.font.size.pt if r.font.size else 14.0) for r in p.runs)
        sizes = [r.font.size.pt for r in p.runs if r.font.size]
        sz = max(sizes) if sizes else 14.0
        # 行距：spcPts（固定行距）在 python-pptx 里返回 Length，Length 是 int 的子类，
        # 必须先判 Length——否则 254000 EMU 会被当成 254000 倍行距，溢出量放大成天文数字
        # （2026-12-06 实测：14 pt 单行文本被估成 9,480,296 px）。
        ls = p.line_spacing
        if isinstance(ls, Length):
            line_h = ls.pt * 1.333
        elif isinstance(ls, (int, float)):
            line_h = sz * 1.333 * float(ls)
        else:
            line_h = sz * 1.333
        lines = max(1, int(width_px / usable) + (1 if width_px % usable > 1 else 0))
        need += lines * line_h
        if p.space_after is not None:
            need += p.space_after.pt * 1.333
    return need


def table_need(gf):
    """表格按内容估算的实际渲染高度（px）。

    PowerPoint / 腾讯文档会把放不下的行自动撑高，声明行高只是下界——
    因此判断"会不会压住下方元素"必须用估算高度，不能用 tbl.rows[i].height 之和。
    """
    tbl = gf.table
    total = 0.0
    for ri, row in enumerate(tbl.rows):
        h = row.height / 9525.0
        need = 0.0
        for ci, cell in enumerate(row.cells):
            w = tbl.columns[ci].width / 9525.0
            need = max(need, text_need(cell, width=w) + 8)
        total += max(h, need)
    return total


def bbox(sh):
    """形状包围盒（px）：(l, t, r, b)"""
    return (sh.left / 9525.0, sh.top / 9525.0,
            (sh.left + sh.width) / 9525.0, (sh.top + sh.height) / 9525.0)


def overlap_h(a, b):
    """两个包围盒的纵向重叠高度"""
    return max(0.0, min(a[3], b[3]) - max(a[1], b[1]))


def overlap_w(a, b):
    return max(0.0, min(a[2], b[2]) - max(a[0], b[0]))


def px(v, scale):
    return None if v is None else round(v * scale, 1)


def _rpr(r):
    return r._r.find(A + "rPr")


def run_font(r):
    rPr = _rpr(r)
    if rPr is None:
        return None, None
    lat = rPr.find(A + "latin")
    ea = rPr.find(A + "ea")
    return (lat.get("typeface") if lat is not None else None,
            ea.get("typeface") if ea is not None else None)


def run_color(r):
    rPr = _rpr(r)
    if rPr is None:
        return None
    sf = rPr.find(A + "solidFill")
    if sf is None:
        return None
    c = sf.find(A + "srgbClr")
    return c.get("val") if c is not None else None


def theme_dk1(prs):
    try:
        part = prs.slide_masters[0].part.part_related_by(RT.THEME)
        root = etree.fromstring(part.blob)
        el = root.find(f".//{A}clrScheme/{A}dk1")
        ch = list(el)[0]
        # sysClr 的 val 是 systemColor 名（如 windowText），真实色值在 lastClr
        if etree.QName(ch).localname == "sysClr":
            return (ch.get("lastClr") or "").upper()
        return (ch.get("val") or "").upper()
    except Exception:
        return None


def main(path, brief=False):
    prs = Presentation(path)
    scale = PXW / prs.slide_width
    issues = defaultdict(list)
    stat = Counter()

    # ---- 0. 模板指纹总检 ----
    if (prs.slide_width, prs.slide_height) != CANVAS:
        issues["T0 模板不符"].append(
            f"画布 {prs.slide_width}×{prs.slide_height}，应为 12192000×6858000（33.87×19.05cm）")
    dk = theme_dk1(prs)
    if dk and dk != THEME_DK1:
        issues["T0 模板不符"].append(f"主题 dk1={dk}，应为 #{THEME_DK1}（非公司模板）")

    titles, pagenums = [], Counter()
    unknown = {}

    for idx, s in enumerate(prs.slides, start=1):
        has_num = False
        title_txt, body_txt = "", []
        layout_name = s.slide_layout.name
        allow = SIZES | SPECIAL_SZ.get(layout_name, set())

        if layout_name not in LAYOUTS_KNOWN:
            unknown[layout_name] = unknown.get(layout_name, 0) + 1

        for sh in s.shapes:
            # ---- C4 空占位框（规范 G7：占位框只有两种归宿——写字，或删掉）----
            if sh.is_placeholder:
                ptype = str(sh.placeholder_format.type)
                if not any(ptype.startswith(k) for k in KEEP_PH):
                    blank = not (sh.has_text_frame and sh.text_frame.text.strip())
                    if sh.has_table:
                        blank = False
                    if blank:
                        issues["C4 空占位框"].append(
                            f"p{idx} 「{sh.name}」{ptype.split(' ')[0]} 未写字，应删除"
                            f"（否则留虚线框 + 提示语）")

            if sh.is_placeholder and str(sh.placeholder_format.type).startswith("TITLE"):
                t = sh.text_frame.text.strip()
                title_txt = t
                x, y = px(sh.left, scale), px(sh.top, scale)
                titles.append((idx, x, y, t))
                is_body = layout_name in BODY_LAYOUTS
                if is_body and (abs((y or 0) - TITLE_POS[1]) > 4 or abs((x or 0) - TITLE_POS[0]) > 4):
                    issues["T1 标题位置"].append(f"p{idx} L{x} T{y} :: {t[:24]}")
                if is_body and not t:
                    issues["T2 空标题"].append(f"p{idx}")
                for p in sh.text_frame.paragraphs:
                    for r in p.runs:
                        if not r.text.strip():
                            continue
                        if r.font.bold is not True:
                            issues["T3 标题未加粗"].append(f"p{idx} :: {t[:24]}")
                        if is_body and r.font.size and abs(r.font.size.pt - TITLE_SZ) > 0.01:
                            issues["T4 标题字号"].append(f"p{idx} {r.font.size.pt}pt :: {t[:24]}")

            if not (sh.is_placeholder and str(sh.placeholder_format.type).startswith("TITLE")):
                if sh.has_text_frame and sh.text_frame.text.strip():
                    body_txt.append(sh.text_frame.text)
                if sh.has_table:
                    for row in sh.table.rows:
                        for cell in row.cells:
                            if cell.text.strip():
                                body_txt.append(cell.text)

            # 字号 / 字体 / 颜色 / 禁用色（正文、表格单元格）
            containers = []
            if sh.has_text_frame:
                containers.append(list(sh.text_frame.paragraphs))
            if sh.has_table:
                for row in sh.table.rows:
                    for cell in row.cells:
                        containers.append(list(cell.text_frame.paragraphs))
            for paras in containers:
                for p in paras:
                    for r in p.runs:
                        if not r.text.strip():
                            continue
                        if r.font.size:
                            stat["字号 " + str(r.font.size.pt)] += 1
                            if r.font.size.pt not in allow:
                                issues["F1 字号不在咨询式层级"].append(
                                    f"p{idx} {r.font.size.pt}pt :: {r.text[:20]}")
                        lat, ea = run_font(r)
                        if lat and lat != LATIN_FONT:
                            issues["F2 字体不一致"].append(f"p{idx} latin={lat} :: {r.text[:16]}")
                        if ea and ea != EA_FONT:
                            issues["F2 字体不一致"].append(f"p{idx} eastAsia={ea} :: {r.text[:16]}")
                        c = run_color(r)
                        if c and c.upper() in BANNED:
                            issues["C1 禁用色"].append(f"p{idx} #{c} :: {r.text[:16]}")

            if sh.is_placeholder and "SLIDE_NUMBER" in str(sh.placeholder_format.type):
                has_num = True
                pagenums[idx] += 1

            if sh.has_table and len(sh.table.columns) > 1:
                try:
                    cell = sh.table.rows[0].cells[0]
                    if cell.text.strip():
                        fc = cell.fill.fore_color.rgb
                        if str(fc).upper() != HDR_FILL:
                            issues["B1 表头底色"].append(f"p{idx} #{fc}")
                        for p in cell.text_frame.paragraphs:
                            for r in p.runs:
                                if r.text.strip() and (
                                        (r.font.size and r.font.size.pt != 14.0)
                                        or r.font.bold is not True):
                                    issues["B2 表头字重/字号"].append(
                                        f"p{idx} {r.font.size.pt if r.font.size else None}pt bold={r.font.bold}")
                except Exception:
                    pass

        # ---- 深底页：文字/页码必须白且对比度达标；装饰不得同品牌蓝（规范 §3.5）----
        if layout_name in DARK_LAYOUTS:
            base = DARK_LAYOUTS[layout_name]
            for rPr in s.shapes._spTree.iter(A + "rPr"):
                sf = rPr.find(A + "solidFill")
                c = sf.find(A + "srgbClr") if sf is not None else None
                if c is None:
                    continue
                val = (c.get("val") or "").upper()
                if val == "FFFFFF":
                    continue          # 白色是该底色下的最优解（#048ACE 上限 3.80），不再计算
                ratio = contrast(val, base)
                if ratio is None:
                    continue
                sz = rPr.get("sz")
                sz = int(sz) / 100.0 if sz else None
                bold = rPr.get("b") == "1"
                # 字号继承时按大字宽松判（间隔页主文字为 38.5 pt 标题）
                need = (MIN_RATIO_BIG if sz is None or (bold and sz >= 18) or sz >= 24
                        else MIN_RATIO_SMALL)
                if ratio < need:
                    t = rPr.getparent().find(A + "t")
                    label = (t.text or "")[:16] if t is not None else ""
                    issues["C2 深底字色"].append(
                        f"p{idx} #{val} 对比度{ratio:.2f}<{need:g}（底 #{base}）:: {label}")

            for sp in s.shapes._spTree.iter(P + "sp"):
                spPr = sp.find(P + "spPr")
                if spPr is None:
                    continue
                fills = list(spPr.findall(A + "solidFill"))
                ln = spPr.find(A + "ln")
                if ln is not None:
                    fills += list(ln.findall(A + "solidFill"))
                for sf in fills:
                    c = sf.find(A + "srgbClr")
                    if c is not None and (c.get("val") or "").upper() == HDR_FILL:
                        nm = sp.find(P + "nvSpPr/" + P + "cNvPr")
                        name = nm.get("name") if nm is not None else "?"
                        issues["C3 深底装饰同色"].append(
                            f"p{idx} 形状「{name}」填充/描边为品牌蓝 #{HDR_FILL}，深底上不可见")

        # ================= 几何检查（C5–C9，v2.3.0）=================
        geo = []
        for sh in s.shapes:
            if sh.is_placeholder and str(sh.placeholder_format.type).startswith(
                    ("TITLE", "SLIDE_NUMBER")):
                continue
            if sh.width is None or sh.height is None:
                continue
            if sh.width / 9525 > 1200 and sh.height / 9525 > 680:   # 整页底图
                continue
            geo.append(sh)

        tables = [sh for sh in geo if getattr(sh, "has_table", False) and sh.has_table]
        for tb in tables:
            decl = tb.height / 9525.0
            est = table_need(tb)
            if est > decl + 4:
                issues["C5 元素重叠"].append(
                    f"p{idx} 表格按内容估算高 {est:.0f}px > 声明 {decl:.0f}px，"
                    f"撑高后会压住下方元素（列宽偏窄或行高下限偏小）")

        for sh in geo:
            if not sh.has_text_frame or not sh.text_frame.text.strip():
                continue
            b = bbox(sh)
            txt = sh.text_frame.text.strip().replace("\n", " ")[:14]

            # ---- C6 文字超出自身文本框/色块 ----
            need = text_need(sh)
            avail = sh.height / 9525.0
            if need > avail + 6:
                issues["C6 文字溢出"].append(
                    f"p{idx} 「{txt}」估算需 {need:.0f}px / 可用 {avail:.0f}px")

            # ---- C5 文字压住表格（表体被行高撑高后最常见的重叠）----
            if not sh.has_table:
                for tb in tables:
                    t = bbox(tb)
                    if overlap_h(b, t) > 8 and overlap_w(b, t) > 30:
                        issues["C5 元素重叠"].append(
                            f"p{idx} 「{txt}」与表格纵向重叠 {overlap_h(b, t):.0f}px")
                        break

        # ---- C9 结语页重复「谢谢！」----
        if layout_name == "1_Section Header":
            for sh in s.shapes:
                if sh.has_text_frame and "谢谢" in sh.text_frame.text:
                    issues["C9 结语页重复"].append(
                        f"p{idx} 版式已自带「谢谢！」，页面不得再画一个")

        # ---- C7 章节页标题越过分隔横杠 ----
        if layout_name == "间隔页":
            ph_t = [sh for sh in s.shapes if sh.is_placeholder and
                    str(sh.placeholder_format.type).startswith("TITLE")]
            bars = [sh for sh in geo if sh.width / 9525 < 140 and sh.height / 9525 <= 6]
            if ph_t and bars:
                tit, bar = ph_t[0], min(bars, key=lambda x: abs(x.top / 9525 - SEC_BAR_T))
                bodyPr = tit.text_frame._txBody.find(A + "bodyPr")
                anchor_v = bodyPr.get("anchor") if bodyPr is not None else None
                top_ = tit.top / 9525.0
                if anchor_v == "b":
                    text_bottom = top_ + tit.height / 9525.0
                else:
                    text_bottom = top_ + text_need(tit)
                bar_top = bar.top / 9525.0
                if text_bottom > bar_top - 2:
                    issues["C7 章节页标题越杠"].append(
                        f"p{idx} 标题文字底 {text_bottom:.0f} > 横杠 {bar_top:.0f}"
                        f"（须整体落在横杠上方）")

        # ---- C8 正文页内容未垂直居中 ----
        if layout_name in BODY_LAYOUTS:
            # 只算正文内容：页码在 T668（页脚区），把它算进来会让每页都显示「下留白 -51」
            # （2026-12-06 实测：50 页全部误报，与版面实际无关）。
            body = [sh for sh in geo if sh.height / 9525 >= 10
                    and sh.top / 9525 >= BODY_TOP - 2
                    and not (sh.is_placeholder and any(
                        str(sh.placeholder_format.type).startswith(k)
                        for k in ("SLIDE_NUMBER", "DATE", "FOOTER", "HEADER")))]
            if body:
                t_top = min(bbox(sh)[1] for sh in body)
                t_bot = max(bbox(sh)[3] for sh in body)
                up, down = t_top - BODY_TOP, BODY_BOT - t_bot
                if abs(up - down) > CENTER_TOL:
                    issues["C8 未垂直居中"].append(
                        f"p{idx} 上留白 {up:.0f} / 下留白 {down:.0f}，差 {abs(up-down):.0f}px"
                        f"（内容整体{'偏上' if up < down else '偏下'}）")

        # ---- C10 标题数字在正文重复（v2.4.0，规范 G9）----
        if layout_name in BODY_LAYOUTS and title_txt and body_txt:
            nums = [n for n in _NUM.findall(title_txt)
                    if (("." in n and len(n) >= 4)
                        or (n.isdigit() and len(n) >= 3 and not 1900 <= int(n) <= 2099))]
            blob = "".join(body_txt)
            dup = [n for n in nums if n in blob]
            if dup:
                issues["C10 标题数字重复"].append(
                    f"p{idx} 标题数字 {'/'.join(dup)} 在正文重复出现"
                    f"（标题只写判断，数字交给 KPI 与图表）")

        if not has_num and layout_name not in NO_PAGENUM:
            issues["P1 缺页码"].append(f"p{idx}")
        elif pagenums[idx] > 1:
            issues["P2 页码重复"].append(f"p{idx} ×{pagenums[idx]}")

        if len(s.shapes) == 0 and layout_name not in ("1_Section Header",):
            issues["S1 空白页"].append(f"p{idx}")
        if layout_name == "自定义版式":
            issues["W1 版式越界"].append(f"p{idx} 使用了禁用的「自定义版式」（模板效果示意图）")
        elif layout_name not in LAYOUTS_OK:
            issues["W1 版式越界"].append(
                f"p{idx} 使用版式「{layout_name}」，允许：{' / '.join(LAYOUTS_OK)}")

    if unknown:
        desc = "、".join(f"{k}×{v}页" for k, v in sorted(unknown.items(), key=lambda x: -x[1]))
        issues["T0 模板不符"].append(f"版式名不在公司模板内：{desc}")

    print(f"文件：{path.split('/')[-1]}")
    print(f"页数 {len(prs.slides)}｜标题 {len(titles)}｜页码 {sum(pagenums.values())}｜"
          f"主题dk1 #{dk or '?'}")
    dist = dict(sorted(((k.split()[1], v) for k, v in stat.items()), key=lambda x: -float(x[0])))
    print(f"字号分布：{dist}")
    print("-" * 60)
    if not issues:
        print("✅ 全部通过")
    for code in sorted(issues):
        v = issues[code]
        print(f"✗ {code}：{len(v)} 处")
        if not brief:
            for d in v[:8]:
                print("    ", d)
            if len(v) > 8:
                print(f"     … 另 {len(v) - 8} 处")
    print("-" * 60)
    print(f"合计 {sum(len(v) for v in issues.values())} 处待修")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(1)
    main(sys.argv[1], "--brief" in sys.argv)
