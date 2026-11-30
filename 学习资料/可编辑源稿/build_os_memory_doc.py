"""Build the standalone process and memory practice booklet."""
from pathlib import Path

from pypdf import PdfReader

from build_pdfs import StudyDoc, parse, MARGIN, PAGE_H, PAGE_W, TEAL, GRAY


class PracticeDoc(StudyDoc):
    def __init__(self, target):
        super().__init__(target, "进程与内存：图解与实操")
        self.author = "毕设学习资料 | 2026-11-30"
        self.subject = "进程状态、退出回收、虚拟内存、按需分页、COW 与共享内存"

    def decorate(self, c, doc):
        c.saveState()
        c.setStrokeColor(TEAL)
        c.setLineWidth(1.2)
        c.line(MARGIN, PAGE_H - 39, PAGE_W - MARGIN, PAGE_H - 39)
        c.setFont("CNBold", 8.5)
        c.setFillColor(GRAY)
        c.drawString(MARGIN, PAGE_H - 29, "毕设补充学习资料 / 进程与内存")
        c.setFont("CN", 8.3)
        c.drawString(MARGIN, 27, "先预测，再运行，再解释 | 本机实验：2026-11-30")
        c.drawRightString(PAGE_W - MARGIN, 27, f"第 {doc.page} 页")
        c.restoreState()


def main():
    root = Path(__file__).resolve().parent.parent
    source = root / "进程与内存_图解实操.md"
    target = source.with_suffix(".pdf")
    markdown = source.read_text(encoding="utf-8")
    PracticeDoc(target).build(parse(markdown))
    expected = markdown.count("<!-- PAGE -->") + 1
    reader = PdfReader(target)
    print(f"OS practice: {len(reader.pages)} pages; planned {expected}")
    if len(reader.pages) != expected:
        for index, page in enumerate(reader.pages, 1):
            print(index, (page.extract_text() or "").splitlines()[:3])
        raise RuntimeError("Page count differs from planned layout")


if __name__ == "__main__":
    main()
