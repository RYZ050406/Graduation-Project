"""Create the editable Word report from its dated Markdown source."""
from pathlib import Path
import re

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT, WD_CELL_VERTICAL_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.opc.constants import RELATIONSHIP_TYPE as RT
from docx.shared import Inches, Pt, RGBColor

ROOT = Path(__file__).resolve().parent
SOURCE = ROOT / "2026-12-02_毕设阶段进度汇报.md"


def set_font(font, element, size, bold=False):
    font.name = "Times New Roman"
    font.size = Pt(size)
    font.bold = bold
    font.color.rgb = RGBColor(0, 0, 0)
    props = element.get_or_add_rPr()
    rfonts = props.find(qn("w:rFonts"))
    if rfonts is None:
        rfonts = OxmlElement("w:rFonts")
        props.insert(0, rfonts)
    for attr in ("asciiTheme", "hAnsiTheme", "eastAsiaTheme", "cstheme"):
        rfonts.attrib.pop(qn("w:" + attr), None)
    for attr in ("ascii", "hAnsi", "cs"):
        rfonts.set(qn("w:" + attr), "Times New Roman")
    # CJK fallback is explicit so Word does not depend on a missing Latin glyph.
    rfonts.set(qn("w:eastAsia"), "宋体")


def add_link(paragraph, label, target):
    rel = paragraph.part.relate_to(target.replace("\\", "/"), RT.HYPERLINK, is_external=True)
    link = OxmlElement("w:hyperlink")
    link.set(qn("r:id"), rel)
    run = OxmlElement("w:r")
    props = OxmlElement("w:rPr")
    color = OxmlElement("w:color")
    color.set(qn("w:val"), "000000")
    underline = OxmlElement("w:u")
    underline.set(qn("w:val"), "single")
    props.extend([color, underline])
    run.append(props)
    text = OxmlElement("w:t")
    text.text = label
    run.append(text)
    link.append(run)
    paragraph._p.append(link)


def inline(paragraph, text):
    pattern = re.compile(r"\[([^\]]+)\]\(([^)]+)\)")
    last = 0
    for match in pattern.finditer(text):
        paragraph.add_run(text[last:match.start()].replace("`", ""))
        add_link(paragraph, match[1], match[2])
        last = match.end()
    paragraph.add_run(text[last:].replace("`", ""))


def table(document, lines):
    data = [[cell.strip() for cell in line.strip().strip("|").split("|")]
            for line in lines if not re.fullmatch(r"[\s|:\-]+", line)]
    tab = document.add_table(rows=1, cols=len(data[0]))
    tab.alignment = WD_TABLE_ALIGNMENT.CENTER
    tab.autofit = False
    widths = [1.20, 2.60, 2.70]
    for column, width in zip(tab.columns, widths):
        column.width = Inches(width)
    for number, row in enumerate(data):
        cells = tab.rows[0].cells if number == 0 else tab.add_row().cells
        trpr = tab.rows[number]._tr.get_or_add_trPr()
        no_split = OxmlElement("w:cantSplit")
        trpr.append(no_split)
        if number == 0:
            repeat = OxmlElement("w:tblHeader")
            trpr.append(repeat)
        for cell, value, width in zip(cells, row, widths):
            cell.width = Inches(width)
            cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.TOP
            cell.text = ""
            p = cell.paragraphs[0]
            p.style = "Report Table"
            inline(p, value)
            p.paragraph_format.keep_with_next = number == 0
            if number == 0:
                for run in p.runs:
                    run.bold = True
            tcpr = cell._tc.get_or_add_tcPr()
            margins = OxmlElement("w:tcMar")
            for side, size in (("top", "65"), ("bottom", "65"),
                               ("left", "80"), ("right", "80")):
                item = OxmlElement("w:" + side)
                item.set(qn("w:w"), size)
                item.set(qn("w:type"), "dxa")
                margins.append(item)
            tcpr.append(margins)
            if number == 0:
                shade = OxmlElement("w:shd")
                shade.set(qn("w:fill"), "EAEAEA")
                tcpr.append(shade)
    borders = OxmlElement("w:tblBorders")
    for side in ("top", "left", "bottom", "right", "insideH", "insideV"):
        border = OxmlElement("w:" + side)
        border.set(qn("w:val"), "single")
        border.set(qn("w:sz"), "4")
        border.set(qn("w:color"), "D9D9D9")
        borders.append(border)
    tab._tbl.tblPr.append(borders)
    spacer = document.add_paragraph()
    spacer.paragraph_format.space_after = Pt(0)
    spacer.paragraph_format.space_before = Pt(0)
    spacer.paragraph_format.line_spacing = Pt(3)
    spacer.add_run().font.size = Pt(3)


def setup():
    doc = Document()
    sec = doc.sections[0]
    sec.page_width, sec.page_height = Inches(8.5), Inches(11)
    sec.top_margin = sec.bottom_margin = Inches(1)
    sec.left_margin = sec.right_margin = Inches(1)
    sec.header_distance = sec.footer_distance = Inches(.48)
    styles = doc.styles
    for name in ("Normal", "Title", "Heading 1", "Heading 2", "List Number", "Header", "Footer"):
        style = styles[name]
        set_font(style.font, style.element, 12)
        style.paragraph_format.line_spacing = 1.1
        style.paragraph_format.space_before = Pt(0)
        style.paragraph_format.space_after = Pt(6)
        style.paragraph_format.widow_control = True
    for name, size in (("Title", 18), ("Heading 1", 15), ("Heading 2", 12)):
        style = styles[name]
        set_font(style.font, style.element, size, True)
        style.paragraph_format.space_before = Pt(10 if name == "Heading 2" else 0)
        style.paragraph_format.space_after = Pt(6)
        style.paragraph_format.keep_with_next = True
        for border in style.element.xpath("./w:pPr/w:pBdr/w:bottom"):
            border.set(qn("w:val"), "nil")
    for name, size in (("Report Table", 10.5), ("Report Note", 10.5), ("Report Code", 10.5)):
        style = styles.add_style(name, 1)
        style.base_style = styles["Normal"]
        set_font(style.font, style.element, size)
        style.paragraph_format.line_spacing = 1.05
        style.paragraph_format.space_after = Pt(2 if name == "Report Table" else 5)
    header = sec.header.paragraphs[0]
    header.text = "毕业设计阶段进度汇报"
    set_font(styles["Header"].font, styles["Header"].element, 9)
    footer = sec.footer.paragraphs[0]
    footer.alignment = WD_ALIGN_PARAGRAPH.CENTER
    footer.add_run("第 ")
    field = OxmlElement("w:fldSimple")
    field.set(qn("w:instr"), "PAGE")
    footer._p.append(field)
    footer.add_run(" 页")
    set_font(styles["Footer"].font, styles["Footer"].element, 9)
    doc.core_properties.title = "毕业设计阶段进度汇报"
    doc.core_properties.subject = "基础准备与示例验证，拟汇报日期 2026-12-02"
    doc.core_properties.author = "任彦卓"
    doc.core_properties.keywords = "Agent, RTL, Chisel, 进程, 内存, 进度汇报"
    return doc


def main():
    doc = setup()
    lines = SOURCE.read_text(encoding="utf-8").splitlines()
    index = 0
    first_title = True
    while index < len(lines):
        line = lines[index].strip()
        if not line:
            index += 1
            continue
        if line == "<!-- PAGE -->":
            doc.add_page_break()
        elif line.startswith("# "):
            doc.add_paragraph(line[2:], "Title" if first_title else "Heading 1")
            first_title = False
        elif line.startswith("## "):
            doc.add_paragraph(line[3:], "Heading 2")
        elif line.startswith("|"):
            block = []
            while index < len(lines) and lines[index].strip().startswith("|"):
                block.append(lines[index])
                index += 1
            table(doc, block)
            continue
        elif line.startswith("```"):
            index += 1
            while index < len(lines) and not lines[index].startswith("```"):
                p = doc.add_paragraph(lines[index], "Report Code")
                p.paragraph_format.keep_with_next = True
                index += 1
            p.paragraph_format.keep_with_next = False
        elif re.match(r"^\d+\. ", line):
            p = doc.add_paragraph(style="List Number")
            inline(p, re.sub(r"^\d+\. ", "", line))
        else:
            metadata = line.startswith(("研究方向：", "汇报人：", "拟汇报日期：", "工作统计区间："))
            p = doc.add_paragraph(style="Report Note" if metadata else "Normal")
            inline(p, line)
        index += 1
    target = SOURCE.with_suffix(".docx")
    doc.save(target)
    print(target)


if __name__ == "__main__":
    main()
