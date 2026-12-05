# -*- coding: utf-8 -*-
"""docx 通用排版助手（用于说明书 / 计算书）"""
from docx import Document
from docx.shared import Pt, Cm, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.oxml.ns import qn
from docx.oxml import OxmlElement

DARK = RGBColor(0x1F, 0x38, 0x64)
GREY = RGBColor(0x59, 0x59, 0x59)


def set_font(run, name="宋体", size=10.5, bold=False, color=None):
    run.font.name = name
    run.font.size = Pt(size)
    run.font.bold = bold
    if color is not None:
        run.font.color.rgb = color
    rpr = run._element.get_or_add_rPr()
    rf = rpr.find(qn("w:rFonts"))
    if rf is None:
        rf = OxmlElement("w:rFonts")
        rpr.append(rf)
    rf.set(qn("w:eastAsia"), name)
    rf.set(qn("w:ascii"), "Times New Roman" if name == "宋体" else name)
    rf.set(qn("w:hAnsi"), "Times New Roman" if name == "宋体" else name)


def shade(cell, color):
    tcPr = cell._tc.get_or_add_tcPr()
    sh = OxmlElement("w:shd")
    sh.set(qn("w:val"), "clear")
    sh.set(qn("w:color"), "auto")
    sh.set(qn("w:fill"), color)
    tcPr.append(sh)


def set_borders(table):
    tblPr = table._tbl.tblPr
    borders = OxmlElement("w:tblBorders")
    for edge in ("top", "left", "bottom", "right", "insideH", "insideV"):
        e = OxmlElement("w:%s" % edge)
        e.set(qn("w:val"), "single")
        e.set(qn("w:sz"), "4")
        e.set(qn("w:space"), "0")
        e.set(qn("w:color"), "A6A6A6")
        borders.append(e)
    tblPr.append(borders)


def build(doc):
    """给已建好的 doc 注入样式，返回排版函数组"""

    def H(text, level=1):
        p = doc.add_heading(level=level)
        r = p.add_run(text)
        set_font(r, "黑体", {1: 16, 2: 13, 3: 11}[level], True, DARK)
        return p

    def P(text, indent=True, size=10.5, bold=False, space_after=2, align=None):
        p = doc.add_paragraph()
        p.paragraph_format.first_line_indent = Cm(0.74) if indent else Cm(0)
        p.paragraph_format.space_after = Pt(space_after)
        if align is not None:
            p.alignment = align
        r = p.add_run(text)
        set_font(r, "宋体", size, bold)
        return p

    def NOTE(text, size=9):
        p = doc.add_paragraph()
        p.paragraph_format.first_line_indent = Cm(0)
        p.paragraph_format.space_before = Pt(2)
        r = p.add_run(text)
        set_font(r, "宋体", size, False, GREY)
        return p

    def EQ(text):
        p = doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.paragraph_format.space_before = Pt(4)
        p.paragraph_format.space_after = Pt(4)
        r = p.add_run(text)
        set_font(r, "宋体", 10.5)
        return p

    def TABLE(data, widths=None, caption=None, size=9, first_col_left=True):
        if caption:
            p = doc.add_paragraph()
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            p.paragraph_format.space_before = Pt(6)
            p.paragraph_format.space_after = Pt(3)
            r = p.add_run(caption)
            set_font(r, "黑体", 9.5, True, DARK)
        if widths:
            total = sum(widths)
            if total > 15.6:
                widths = [w * 15.6 / total for w in widths]
        t = doc.add_table(rows=len(data), cols=len(data[0]))
        t.alignment = WD_TABLE_ALIGNMENT.CENTER
        t.autofit = False
        set_borders(t)
        for i, row in enumerate(data):
            for j, val in enumerate(row):
                c = t.cell(i, j)
                c.text = ""
                p = c.paragraphs[0]
                p.paragraph_format.space_before = Pt(1.5)
                p.paragraph_format.space_after = Pt(1.5)
                p.paragraph_format.line_spacing = 1.12
                p.alignment = (WD_ALIGN_PARAGRAPH.LEFT if (first_col_left and j == 0)
                               else WD_ALIGN_PARAGRAPH.CENTER)
                r = p.add_run(str(val))
                is_head = i == 0
                set_font(r, "黑体" if is_head else "宋体", size, is_head,
                         RGBColor(0xFF, 0xFF, 0xFF) if is_head else None)
                if is_head:
                    shade(c, "1F4E79")
                elif i % 2 == 0:
                    shade(c, "F2F5FA")
                if widths:
                    c.width = Cm(widths[j])
        for i, row in enumerate(t.rows):
            trPr = row._tr.get_or_add_trPr()
            trPr.append(OxmlElement("w:cantSplit"))
            if i == 0:
                trPr.append(OxmlElement("w:tblHeader"))
        if widths:
            for j, w in enumerate(widths):
                t.columns[j].width = Cm(w)
                for cell in t.columns[j].cells:
                    cell.width = Cm(w)
        doc.add_paragraph().paragraph_format.space_after = Pt(0)
        return t

    def BULLET(text, size=10.5):
        p = doc.add_paragraph()
        p.paragraph_format.left_indent = Cm(0.9)
        p.paragraph_format.first_line_indent = Cm(-0.4)
        p.paragraph_format.space_after = Pt(2)
        r = p.add_run("· " + text)
        set_font(r, "宋体", size)
        return p

    def footer_pages():
        f = doc.sections[0].footer
        p = f.paragraphs[0]
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        r = p.add_run("第 ")
        set_font(r, "宋体", 9, False, GREY)
        fld = OxmlElement("w:fldSimple")
        fld.set(qn("w:instr"), "PAGE")
        p._p.append(fld)
        r2 = p.add_run(" 页  共 ")
        set_font(r2, "宋体", 9, False, GREY)
        fld2 = OxmlElement("w:fldSimple")
        fld2.set(qn("w:instr"), "NUMPAGES")
        p._p.append(fld2)
        r3 = p.add_run(" 页")
        set_font(r3, "宋体", 9, False, GREY)

    return H, P, NOTE, EQ, TABLE, BULLET, footer_pages


def new_doc():
    doc = Document()
    sec = doc.sections[0]
    sec.page_width = Cm(21.0)
    sec.page_height = Cm(29.7)
    sec.left_margin = Cm(2.8)
    sec.right_margin = Cm(2.4)
    sec.top_margin = Cm(2.5)
    sec.bottom_margin = Cm(2.3)
    st = doc.styles["Normal"]
    st.font.name = "宋体"
    st.font.size = Pt(10.5)
    st.element.rPr.rFonts.set(qn("w:eastAsia"), "宋体")
    st.paragraph_format.line_spacing = 1.55
    st.paragraph_format.space_after = Pt(2)
    for i, (size, before, after) in enumerate([(16, 12, 8), (13, 10, 6), (11, 8, 4)], start=1):
        h = doc.styles["Heading %d" % i]
        h.font.name = "黑体"
        h.font.size = Pt(size)
        h.font.bold = True
        h.font.color.rgb = DARK
        h.element.rPr.rFonts.set(qn("w:eastAsia"), "黑体")
        h.paragraph_format.space_before = Pt(before)
        h.paragraph_format.space_after = Pt(after)
        h.paragraph_format.line_spacing = 1.3
    return doc
