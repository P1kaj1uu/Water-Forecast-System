#!/usr/bin/env python3
"""生成软著申请用的 60 页源程序 PDF。

默认从项目有效源文件中按固定顺序汇总代码。代码总行数超过 3000 行时，
取开头 1500 行和结尾 1500 行，每页 50 行，共 60 页。生成过程不会改动
业务源码或数据库。
"""
from __future__ import annotations

import argparse
from pathlib import Path

from reportlab.lib.colors import HexColor
from reportlab.lib.pagesizes import A4
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.cidfonts import UnicodeCIDFont
from reportlab.pdfgen import canvas


PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUTPUT = PROJECT_ROOT / "deliverables" / "水利预测预警系统V1.0_源程序.pdf"
LINES_PER_PAGE = 50
TARGET_PAGES = 60
TARGET_LINES = LINES_PER_PAGE * TARGET_PAGES

SOURCE_ORDER = [
    "config.py",
    "models/database.py",
    "models/__init__.py",
    "services/data_quality.py",
    "services/training.py",
    "app.py",
    "templates/base.html",
    "templates/index.html",
    "templates/data.html",
    "templates/data_add.html",
    "templates/quality.html",
    "templates/forecast.html",
    "templates/training.html",
    "templates/analysis.html",
    "templates/compare.html",
    "templates/alerts.html",
    "templates/alert_add.html",
    "templates/alert_records.html",
    "templates/records.html",
    "templates/record_detail.html",
    "templates/stations.html",
    "templates/station_edit.html",
    "templates/about.html",
    "static/style.css",
]


def load_source_lines() -> list[str]:
    result: list[str] = []
    for relative_name in SOURCE_ORDER:
        path = PROJECT_ROOT / relative_name
        if not path.exists():
            continue
        suffix = path.suffix.lower()
        marker = (
            f"# ===== 文件：{relative_name} ====="
            if suffix == ".py"
            else f"/* ===== 文件：{relative_name} ===== */"
        )
        result.append(marker)
        text = path.read_text(encoding="utf-8")
        result.extend(line.expandtabs(4).rstrip() for line in text.splitlines())
    return result


def select_submission_lines(lines: list[str]) -> tuple[list[str], str]:
    if len(lines) < TARGET_LINES:
        raise RuntimeError(
            f"有效源代码共 {len(lines)} 行，不足生成 {TARGET_PAGES} 页所需的 "
            f"{TARGET_LINES} 行"
        )
    if len(lines) == TARGET_LINES:
        return lines, "完整源程序"
    half = TARGET_LINES // 2
    return lines[:half] + lines[-half:], "源程序前连续30页、后连续30页"


def safe_display(line: str, max_chars: int = 112) -> str:
    """限制极长行，避免内容越出 A4 页面。"""
    # ReportLab 内置中文 CID 字体不包含 Unicode 上下标字符。
    line = line.translate(str.maketrans({
        "⁰": "0", "¹": "1", "²": "2", "³": "3", "⁴": "4",
        "⁵": "5", "⁶": "6", "⁷": "7", "⁸": "8", "⁹": "9",
        "₀": "0", "₁": "1", "₂": "2", "₃": "3", "₄": "4",
        "₅": "5", "₆": "6", "₇": "7", "₈": "8", "₉": "9",
    }))
    if len(line) <= max_chars:
        return line
    return line[: max_chars - 1] + "…"


def create_pdf(lines: list[str], output: Path, title: str, version: str) -> None:
    output.parent.mkdir(parents=True, exist_ok=True)
    pdfmetrics.registerFont(UnicodeCIDFont("STSong-Light"))
    document = canvas.Canvas(str(output), pagesize=A4)
    page_width, page_height = A4
    document.setTitle(f"{title}{version} 源程序")
    document.setAuthor("软件著作权申请人")
    document.setSubject("计算机软件著作权登记源程序鉴别材料")

    left = 34
    top = page_height - 43
    line_height = 14.6

    for page_index in range(TARGET_PAGES):
        start = page_index * LINES_PER_PAGE
        page_lines = lines[start:start + LINES_PER_PAGE]

        document.setFont("STSong-Light", 9)
        document.setFillColor(HexColor("#1f2933"))
        document.drawString(left, page_height - 24, f"{title} {version}")
        document.drawRightString(page_width - left, page_height - 24, "源程序鉴别材料")
        document.setStrokeColor(HexColor("#9aa5b1"))
        document.setLineWidth(0.4)
        document.line(left, page_height - 31, page_width - left, page_height - 31)

        document.setFont("STSong-Light", 7)
        document.setFillColor(HexColor("#111827"))
        y = top
        for offset, source_line in enumerate(page_lines):
            display_number = start + offset + 1
            document.setFillColor(HexColor("#7b8794"))
            document.drawRightString(left + 26, y, f"{display_number:04d}")
            document.setFillColor(HexColor("#111827"))
            document.drawString(left + 34, y, safe_display(source_line))
            y -= line_height

        document.setStrokeColor(HexColor("#cbd2d9"))
        document.line(left, 39, page_width - left, 39)
        document.setFont("STSong-Light", 8)
        document.setFillColor(HexColor("#52606d"))
        document.drawCentredString(page_width / 2, 25, f"第 {page_index + 1} 页 / 共 {TARGET_PAGES} 页")
        document.showPage()

    document.save()


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="生成 60 页软著源程序 PDF")
    parser.add_argument("--title", default="水利预测预警系统", help="软件全称")
    parser.add_argument("--version", default="V1.0", help="版本号")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT, help="输出 PDF")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    all_lines = load_source_lines()
    selected, selection_rule = select_submission_lines(all_lines)
    create_pdf(selected, args.output.resolve(), args.title, args.version)
    print(f"源代码总行数：{len(all_lines)}")
    print(f"选取规则：{selection_rule}")
    print(f"文档页数：{TARGET_PAGES}（每页 {LINES_PER_PAGE} 行）")
    print(f"输出文件：{args.output.resolve()}")


if __name__ == "__main__":
    main()
