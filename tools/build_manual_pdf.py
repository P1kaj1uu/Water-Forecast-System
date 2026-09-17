#!/usr/bin/env python3
"""把 Markdown 版软件说明书转换为软著登记用的 PDF。

样式与 deliverables 下的源程序 PDF 保持一致（STSong-Light 中文 CID 字体、
A4、页眉页脚、页码）。
"""
from __future__ import annotations

import re
from pathlib import Path

from reportlab.lib.colors import HexColor
from reportlab.lib.pagesizes import A4
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.cidfonts import UnicodeCIDFont
from reportlab.pdfgen import canvas
from reportlab.lib.enums import TA_CENTER

PROJECT_ROOT = Path(__file__).resolve().parents[1]
MD_PATH = PROJECT_ROOT / "deliverables" / "说明书" / "水利预测预警系统V1.0_软件说明书.md"
DEFAULT_OUTPUT = PROJECT_ROOT / "deliverables" / "说明书" / "水利预测预警系统V1.0_软件说明书.pdf"

TITLE = "水利预测预警系统"
VERSION = "V1.0"
AUTHOR_LABEL = "软件著作权申请人"

PAGE_WIDTH, PAGE_HEIGHT = A4
LEFT = 48
RIGHT = PAGE_WIDTH - 48
TOP = PAGE_HEIGHT - 46
BOTTOM = 42
CONTENT_WIDTH = RIGHT - LEFT
FONT = "STSong-Light"
BODY_SIZE = 10.5
BODY_LEADING = 17
H1_SIZE = 16
H2_SIZE = 13.5
H3_SIZE = 11.5


def parse_md(text: str) -> list[tuple[str, str]]:
    """返回 [(类型, 内容)]，类型: h1/h2/h3/p/li/code/ol."""
    blocks: list[tuple[str, str]] = []
    for raw in text.splitlines():
        line = raw.rstrip()
        if not line.strip():
            continue
        if line.startswith("# "):
            blocks.append(("h1", line[2:].strip()))
        elif line.startswith("## "):
            blocks.append(("h2", line[3:].strip()))
        elif line.startswith("### "):
            blocks.append(("h3", line[4:].strip()))
        elif line.startswith("```"):
            continue
        elif line.startswith(("- ", "* ")):
            blocks.append(("li", line[2:].strip()))
        elif re.match(r"^\d+\.\s", line):
            blocks.append(("ol", re.sub(r"^\d+\.\s*", "", line).strip()))
        else:
            blocks.append(("p", line.strip()))
    return blocks


def safe_display(line: str, max_chars: int = 76) -> str:
    line = line.translate(str.maketrans({
        "⁰": "0", "¹": "1", "²": "2", "³": "3", "⁴": "4",
        "⁵": "5", "⁶": "6", "⁷": "7", "⁸": "8", "⁹": "9",
        "₀": "0", "₁": "1", "₂": "2", "₃": "3", "₄": "4",
        "₅": "5", "₆": "6", "₇": "7", "₈": "8", "₉": "9",
    }))
    if len(line) <= max_chars:
        return line
    return line[: max_chars - 1] + "…"


def draw_header_footer(c: canvas.Canvas, page_no: int, total: int, title: str) -> None:
    c.setFont(FONT, 9)
    c.setFillColor(HexColor("#1f2933"))
    c.drawString(LEFT, PAGE_HEIGHT - 24, title)
    c.drawRightString(RIGHT, PAGE_HEIGHT - 24, "软件说明书")
    c.setStrokeColor(HexColor("#9aa5b1"))
    c.setLineWidth(0.4)
    c.line(LEFT, PAGE_HEIGHT - 31, RIGHT, PAGE_HEIGHT - 31)
    c.setStrokeColor(HexColor("#cbd2d9"))
    c.line(LEFT, BOTTOM - 8, RIGHT, BOTTOM - 8)
    c.setFont(FONT, 8)
    c.setFillColor(HexColor("#52606d"))
    c.drawCentredString(PAGE_WIDTH / 2, BOTTOM - 22,
                        f"第 {page_no} 页 / 共 {total} 页")


def paginate(blocks: list[tuple[str, str]], title: str) -> list[list[tuple[str, str]]]:
    """简单分页：每页正文行数估算，先按块累加高度再切页。返回每页的块列表。"""
    pages: list[list[tuple[str, str]]] = []
    page: list[tuple[str, str]] = []
    used = 0.0
    usable = TOP - BOTTOM  # 可排版高度

    def block_height(btype: str, content: str, c: canvas.Canvas) -> float:
        if btype == "pb":
            return 0.0
        if btype in ("h1",):
            return 30.0
        if btype == "h2":
            return 26.0
        if btype == "h3":
            return 22.0
        # 段落/列表：按换行估算
        chars_per_line = CONTENT_WIDTH / 6.8  # 中文宽度约等于字号
        c.setFont(FONT, BODY_SIZE)
        lines = int(len(content) / chars_per_line) + 1
        return lines * BODY_LEADING + 6

    c = canvas.Canvas(str(Path("/tmp/_measure.pdf")))
    for btype, content in blocks:
        if btype == "pb":
            if page:
                pages.append(page)
                page = []
                used = 0.0
            continue
        h = block_height(btype, content, c)
        if used + h > usable and page:
            pages.append(page)
            page = []
            used = 0.0
        page.append((btype, content))
        used += h
    if page:
        pages.append(page)
    c.showPage()
    return pages


def build(items: list[tuple[str, str]], out: Path, title: str) -> None:
    out.parent.mkdir(parents=True, exist_ok=True)
    pages = paginate(items, title)
    total = len(pages)

    c = canvas.Canvas(str(out), pagesize=A4)
    c.setTitle(f"{title}{VERSION} 软件说明书")
    c.setAuthor(AUTHOR_LABEL)
    c.setSubject("计算机软件著作权申请说明书")

    for page_no, page in enumerate(pages, 1):
        y = TOP
        for btype, content in page:
            if btype == "pb":
                break
            if btype == "h1":
                c.setFont(FONT, H1_SIZE)
                c.setFillColor(HexColor("#111827"))
                c.drawString(LEFT, y, content)
                y -= H1_SIZE + 10
                c.setStrokeColor(HexColor("#9aa5b1"))
                c.setLineWidth(0.6)
                c.line(LEFT, y, RIGHT, y)
                y -= 8
            elif btype == "h2":
                c.setFont(FONT, H2_SIZE)
                c.setFillColor(HexColor("#243b53"))
                c.drawString(LEFT, y, content)
                y -= 14
            elif btype == "h3":
                c.setFont(FONT, H3_SIZE)
                c.setFillColor(HexColor("#334e68"))
                c.drawString(LEFT, y, content)
                y -= 12
            else:
                c.setFont(FONT, BODY_SIZE)
                c.setFillColor(HexColor("#111827"))
                indent = LEFT + (12 if btype in ("li", "ol") else 0)
                text = content
                # 手动换行绘制
                c.setFont(FONT, BODY_SIZE)
                chars_per_line = int(CONTENT_WIDTH / 6.8)
                if len(text) <= chars_per_line:
                    c.drawString(indent, y, safe_display(text))
                    y -= BODY_LEADING
                else:
                    wrapped = [text[i:i + chars_per_line]
                               for i in range(0, len(text), chars_per_line)]
                    for seg in wrapped:
                        c.drawString(indent, y, safe_display(seg))
                        y -= BODY_LEADING
                y -= 4
            if y < BOTTOM:
                break
        draw_header_footer(c, page_no, total, f"{title} {VERSION}")
        c.showPage()

    c.save()


def main() -> None:
    import datetime
    pdfmetrics.registerFont(UnicodeCIDFont("STSong-Light"))
    text = MD_PATH.read_text(encoding="utf-8")
    blocks = parse_md(text)
    # 插入封面
    cover = [
        ("h1", "水利预测预警系统 V1.0 软件说明书"),
        ("p", ""),
        ("p", "软件全称：水利预测预警系统"),
        ("p", "软件简称：水情预测预警信息平台"),
        ("p", "版本号：V1.0"),
        ("p", "开发单位：流域水文水资源中心"),
        ("p", "适用环境：Python 3.9 + Flask + SQLite"),
        ("p", ""),
        ("p", "文档日期：" + datetime.date.today().strftime("%Y 年 %m 月")),
        ("pb", ""),
    ]
    build(cover + blocks, DEFAULT_OUTPUT, TITLE)
    print(f"输出文件：{DEFAULT_OUTPUT}")
    print(f"共 {len(paginate(blocks, TITLE))} 页正文")


if __name__ == "__main__":
    main()
