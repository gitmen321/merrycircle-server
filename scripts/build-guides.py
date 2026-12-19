"""Build and render the plain-language guides. Tool dependencies are not app dependencies.

From the workspace: python -m pip install --target tmp/pdf-tools reportlab PyMuPDF==1.26.7
Then: python server/scripts/build-guides.py
"""

import re
import sys
from html import escape
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tmp/pdf-tools"))

import pymupdf  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402
from reportlab.lib import colors  # noqa: E402
from reportlab.lib.enums import TA_LEFT  # noqa: E402
from reportlab.lib.styles import ParagraphStyle  # noqa: E402
from reportlab.pdfbase import pdfmetrics  # noqa: E402
from reportlab.pdfbase.ttfonts import TTFont  # noqa: E402
from reportlab.platypus import (  # noqa: E402
    KeepTogether, PageBreak, Paragraph, Preformatted, SimpleDocTemplate, Spacer, Table, TableStyle,
)

OUT = ROOT / "server/output/pdf"
RENDER = ROOT / "tmp/pdfs"
OUT.mkdir(parents=True, exist_ok=True)
RENDER.mkdir(parents=True, exist_ok=True)
FONTS = ROOT / "frontend/packages/ui/assets/fonts"
pdfmetrics.registerFont(TTFont("DM", str(FONTS / "dmsans_400regular.ttf")))
pdfmetrics.registerFont(TTFont("DMBold", str(FONTS / "dmsans_700bold.ttf")))
pdfmetrics.registerFontFamily("DM", normal="DM", bold="DMBold", italic="DM", boldItalic="DMBold")
GREEN = colors.HexColor("#103E33")
RED = colors.HexColor("#A72740")
styles = {
    "body": ParagraphStyle("body", fontName="DM", fontSize=10.5, leading=15, spaceAfter=9, textColor=GREEN),
    "title": ParagraphStyle("title", fontName="DMBold", fontSize=25, leading=29, spaceAfter=12, textColor=GREEN),
    "heading": ParagraphStyle("heading", fontName="DMBold", fontSize=18, leading=23, spaceBefore=9, spaceAfter=11, textColor=GREEN, keepWithNext=True),
    "minor": ParagraphStyle("minor", fontName="DMBold", fontSize=11, leading=15, spaceBefore=10, spaceAfter=6, textColor=GREEN, keepWithNext=True),
    "flow": ParagraphStyle("flow", fontName="DMBold", fontSize=9, leading=12, textColor=GREEN, alignment=TA_LEFT),
    "code": ParagraphStyle("code", fontName="Courier", fontSize=9.4, leading=12.5, spaceAfter=10, textColor=GREEN),
}


def footer(canvas, doc):
    canvas.saveState()
    canvas.setFillColor(GREEN)
    canvas.setFont("DMBold", 9)
    canvas.drawString(42, 809, "MerryCircle  /  Come solo. Find your circle.")
    canvas.setStrokeColor(colors.HexColor("#D6DDD2"))
    canvas.line(42, 799, 553, 799)
    canvas.setFont("DM", 8)
    canvas.drawString(42, 25, "Prototype guide  |  19 December 2026  |  Payments and reviews are simulations")
    canvas.drawRightString(553, 25, str(doc.page))
    canvas.restoreState()


def flow(text):
    labels = [x.strip() for x in text.split("|")]
    cells = [Paragraph(f"{i + 1}. {escape(label)}", styles["flow"]) for i, label in enumerate(labels)]
    table = Table([cells], colWidths=[511 / len(cells)] * len(cells), hAlign="LEFT")
    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#E5F0E7")),
        ("BOX", (0, 0), (-1, -1), 0.5, colors.HexColor("#C4D9C9")),
        ("INNERGRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#C4D9C9")),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 10),
        ("RIGHTPADDING", (0, 0), (-1, -1), 10),
        ("TOPPADDING", (0, 0), (-1, -1), 12),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 12),
    ]))
    return [table, Spacer(1, 14)]


def build(source, name):
    story = []
    paragraph = []
    code = None

    def flush():
        if paragraph:
            text = " ".join(paragraph)
            paragraph.clear()
            text = escape(text)
            text = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", text)
            text = re.sub(r"`([^`]+)`", r"<font name='Courier'>\1</font>", text)
            story.append(Paragraph(text, styles["body"]))

    for line in source.read_text(encoding="utf-8").splitlines():
        if line.startswith("```"):
            flush()
            if code is None:
                code = []
            else:
                story.append(KeepTogether([Preformatted("\n".join(code), styles["code"], maxLineLength=85)]))
                code = None
            continue
        if code is not None:
            code.append(line)
            continue
        if not line.strip():
            flush()
        elif line == "---":
            flush()
            story.append(PageBreak())
        elif line.startswith("# "):
            flush()
            story.append(Paragraph(escape(line[2:]), styles["title"]))
        elif line.startswith("## "):
            flush()
            story.append(Paragraph(escape(line[3:]), styles["heading"]))
        elif line.startswith("FLOW: "):
            flush()
            story.extend(flow(line[6:]))
        elif line.startswith("HAPPY PATH:") or line.startswith("IF SOMETHING GOES WRONG:"):
            flush()
            label, _, body = line.partition(":")
            color = GREEN if label == "HAPPY PATH" else RED
            story.append(Paragraph(f'<font color="{color.hexval()}">{label}</font>', styles["minor"]))
            if body.strip():
                paragraph.append(body.strip())
        elif line.startswith("- ") or re.match(r"^\d+\. ", line):
            flush()
            story.append(Paragraph(escape(line), styles["body"]))
        else:
            paragraph.append(line)
    flush()
    path = OUT / name
    doc = SimpleDocTemplate(str(path), pagesize=(595.28, 841.89), rightMargin=42, leftMargin=42,
                            topMargin=56, bottomMargin=48, title=source.stem.replace("_", " "), author="MerryCircle")
    doc.build(story, onFirstPage=footer, onLaterPages=footer)
    pdf = pymupdf.open(path)
    images = []
    for i, page in enumerate(pdf):
        text = page.get_text()
        assert len(text.strip()) > 100, f"Unexpected empty page: {name} {i+1}"
        assert "\ufffd" not in text, f"Missing glyph: {name} {i+1}"
        pix = page.get_pixmap(matrix=pymupdf.Matrix(1.25, 1.25), alpha=False)
        target = RENDER / f"{path.stem}-{i+1:02d}.png"
        pix.save(target)
        images.append(target)
    for start in range(0, len(images), 4):
        sheet = Image.new("RGB", (1530, 2180), "#DCE2DA")
        draw = ImageDraw.Draw(sheet)
        for j, target in enumerate(images[start:start+4]):
            im = Image.open(target)
            im.thumbnail((744, 1053))
            x, y = 15 + (j % 2) * 765, 30 + (j // 2) * 1090
            sheet.paste(im, (x, y))
            draw.text((x, y-18), f"{path.stem} / page {start+j+1}", fill="black")
        sheet.save(RENDER / f"{path.stem}-review-{start//4+1}.png")
    print(f"{path.name}: {len(pdf)} pages; every page rendered")


build(ROOT / "server/docs/workflows/USERS_AND_ORGANIZERS.md", "MerryCircle-Users-and-Organizers.pdf")
build(ROOT / "server/docs/workflows/ADMINISTRATORS.md", "MerryCircle-Admin-Workflow.pdf")
build(ROOT / "server/docs/HOSTING_RENDER_VERCEL.md", "MerryCircle-Hosting-Guide.pdf")
