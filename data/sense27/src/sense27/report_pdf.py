"""Render an offline, Korean executive report using only the supplied report fields."""
from __future__ import annotations

import re
from io import BytesIO
from itertools import groupby
from pathlib import Path
from threading import Lock
from urllib.parse import parse_qsl, urlsplit
from xml.sax.saxutils import escape, quoteattr

from reportlab.lib import colors
from reportlab.lib.enums import TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.cidfonts import UnicodeCIDFont
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import KeepTogether, LongTable, Paragraph, SimpleDocTemplate, TableStyle


REGULAR, BOLD = "Sense27Nanum", "Sense27NanumBold"
JAPANESE, OTHER_CJK = "Sense27Japanese", "HeiseiMin-W3"
INK, BLUE, RED = "#192B40", "#064975", "#DA291C"
MUTED, RULE, PALE_BLUE = "#4F6072", "#CCD7DF", "#F2F6F9"
MARGIN = 44
FONT_LOCK = Lock()
XML_CONTROLS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
SECRET = re.compile(r"\b(?:sk-(?:ant-|proj-)?[A-Za-z0-9_-]{16,}|Bearer\s+[A-Za-z0-9._~-]{16,})", re.I)
CREDENTIAL_PARAMS = {"apikey", "accesskey", "servicekey", "authorization", "token", "accesstoken", "key",
                     "signature", "xamzsignature", "secret", "clientsecret", "password"}


def _fonts():
    directory = Path(__file__).resolve().parents[2] / "assets" / "fonts"
    with FONT_LOCK:
        registered = pdfmetrics.getRegisteredFontNames()
        for name, file in ((REGULAR, "NanumGothic-Regular.ttf"), (BOLD, "NanumGothic-Bold.ttf"),
                           (JAPANESE, "Sense27-Japanese-Supplement.ttf")):
            if name not in registered:
                pdfmetrics.registerFont(TTFont(name, directory / file))
        if OTHER_CJK not in registered:
            pdfmetrics.registerFont(UnicodeCIDFont(OTHER_CJK))


def _plain(value):
    if value is None:
        return ""
    return SECRET.sub("[인증 정보 숨김]", XML_CONTROLS.sub("", str(value))).strip()


def _markup(value):
    primary = pdfmetrics.getFont(REGULAR).face.charToGlyph
    japanese = pdfmetrics.getFont(JAPANESE).face.charToGlyph

    def font_for(ch):
        code = ord(ch)
        if ch.isspace() or code in primary:
            return None
        return JAPANESE if code in japanese else OTHER_CJK

    runs = []
    for face, group in groupby(_plain(value), key=font_for):
        content = escape("".join(group)).replace("\n", "<br/>")
        runs.append(f'<font name="{face}">{content}</font>' if face else content)
    return "".join(runs)


def _style(name, size, leading, font=REGULAR, color=INK, **kwargs):
    return ParagraphStyle(name, fontName=font, fontSize=size, leading=leading,
                          textColor=colors.HexColor(color), splitLongWords=True, **kwargs)


STYLES = {
    "title": _style("ReportTitle", 25, 33, BOLD, spaceAfter=5, keepWithNext=True),
    "meta": _style("ReportMeta", 8.7, 14, color=MUTED, spaceAfter=8),
    "heading": _style("ReportHeading", 12.4, 18, BOLD, BLUE, spaceBefore=11,
                      spaceAfter=4, keepWithNext=True),
    "body": _style("ReportBody", 10.2, 16.8, spaceAfter=4),
    "question": _style("ReportQuestion", 10.6, 16.6, spaceAfter=7),
    "decision_label": _style("ReportDecisionLabel", 10, 15, BOLD, BLUE),
    "decision": _style("ReportDecision", 18, 25, BOLD),
    "item": _style("ReportItem", 10, 16.5, leftIndent=12, firstLineIndent=-12, spaceAfter=4),
    "table_title": _style("ReportTableTitle", 12.4, 18, BOLD, BLUE),
    "header": _style("ReportTableHeader", 9, 12.5, BOLD, "#FFFFFF"),
    "cell": _style("ReportCell", 9, 13),
    "number": _style("ReportNumber", 9, 13, BOLD, BLUE, alignment=TA_RIGHT),
    "source": _style("ReportSource", 9.4, 14.5, BOLD, spaceBefore=5),
    "source_meta": _style("ReportSourceMeta", 8.5, 13.3, color=MUTED, spaceAfter=3),
}


def _safe_source(url):
    value = str(url or "").strip()
    if not value or re.search(r"[\s\\\x00-\x1f\x7f]", value) or SECRET.search(value):
        return None
    try:
        parsed = urlsplit(value)
        if (parsed.scheme.lower() not in {"https", "http"} or not parsed.hostname or
                parsed.username is not None or parsed.password is not None):
            return None
        for key, _ in parse_qsl(parsed.query, keep_blank_values=True):
            if re.sub(r"[^a-z0-9]", "", key.lower()) in CREDENTIAL_PARAMS:
                return None
        return value, parsed.hostname
    except ValueError:
        return None


def _text(value, style="body"):
    return Paragraph(_markup(value), STYLES[style])


def _decision_strip(value, width):
    strip = LongTable([[_text("판단", "decision_label"), _text(value, "decision")]],
                      colWidths=[50, width - 50], splitInRow=1, hAlign="LEFT")
    strip.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor(PALE_BLUE)),
        ("LINEBEFORE", (0, 0), (0, -1), 2.6, colors.HexColor(RED)),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LEFTPADDING", (0, 0), (-1, -1), 11), ("RIGHTPADDING", (0, 0), (-1, -1), 10),
        ("TOPPADDING", (0, 0), (-1, -1), 6), ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
    ]))
    return strip


def _table(title, columns, rows, width):
    """Reserve more space for narrative columns while keeping numeric columns compact."""
    weights = []
    for i, label in enumerate(columns):
        lengths = sorted(pdfmetrics.stringWidth(_plain(row[i]), REGULAR, 9) for row in rows)
        typical = lengths[int(.75 * (len(lengths) - 1))] if lengths else 0
        weights.append(min(165, max(48, typical + 14, pdfmetrics.stringWidth(_plain(label), BOLD, 9) + 14)))
    widths = [width * w / sum(weights) for w in weights]
    matrix = [[_text(title, "table_title"), *([""] * (len(columns) - 1))],
              [_text(label, "header") for label in columns]]
    for row in rows:
        matrix.append([_text(v, "number" if re.fullmatch(r"[+−–-]?[\d,.]+\s*[%％]?", _plain(v)) else "cell")
                       for v in row])
    # Embedding the heading in the repeated table header lets the body split
    # in the available space without keeping the entire table with its title.
    table = LongTable(matrix, colWidths=widths, repeatRows=2, splitByRow=1, splitInRow=1, hAlign="LEFT")
    table.setStyle(TableStyle([
        ("SPAN", (0, 0), (-1, 0)),
        ("BACKGROUND", (0, 1), (-1, 1), colors.HexColor(BLUE)),
        ("ROWBACKGROUNDS", (0, 2), (-1, -1), [colors.white, colors.HexColor(PALE_BLUE)]),
        ("LINEBELOW", (0, -1), (-1, -1), .6, colors.HexColor(RULE)),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 7), ("RIGHTPADDING", (0, 0), (-1, -1), 7),
        ("TOPPADDING", (0, 1), (-1, -1), 3), ("BOTTOMPADDING", (0, 1), (-1, -1), 3),
        ("LEFTPADDING", (0, 0), (-1, 0), 0), ("TOPPADDING", (0, 0), (-1, 0), 9),
        ("BOTTOMPADDING", (0, 0), (-1, 0), 4),
    ]))
    return table


def _page(canvas, doc):
    width, height = doc.pagesize
    edge = MARGIN + 6  # Platypus frame's six-point inset.
    canvas.saveState()
    canvas.setFillColor(colors.HexColor(BLUE))
    canvas.setFont(BOLD, 11)
    canvas.drawString(edge, height - 34, "SENSE-27")
    canvas.setFillColor(colors.HexColor(MUTED))
    canvas.setFont(REGULAR, 8.8)
    canvas.drawRightString(width - edge, height - 34, "첨단소재 시장 분석")
    canvas.setStrokeColor(colors.HexColor(RULE))
    canvas.setLineWidth(.6)
    canvas.line(edge, height - 44, width - edge, height - 44)
    canvas.line(edge, 41, width - edge, 41)
    canvas.setFillColor(colors.HexColor(RED))
    canvas.rect(edge, height - 45, 31, 2, stroke=0, fill=1)
    canvas.setFillColor(colors.HexColor(MUTED))
    canvas.setFont(REGULAR, 8)
    canvas.drawString(edge, 26, "SENSE-27  /  의사결정 보고서")
    canvas.setFont(BOLD, 8)
    canvas.drawRightString(width - edge, 26, f"{doc.page}")
    canvas.restoreState()


def build_report_pdf(report: dict) -> bytes:
    """Return a self-contained A4 PDF without loading any external resource."""
    _fonts()
    buf = BytesIO()
    title = _plain(report.get("title")) or "의사결정 보고서"
    doc = SimpleDocTemplate(buf, pagesize=A4, rightMargin=MARGIN, leftMargin=MARGIN,
                            topMargin=59, bottomMargin=55, title=title, author="SENSE-27",
                            creator="SENSE-27", allowSplitting=1)
    story = [_text(title, "title")]
    meta = [f"{label}  {_plain(report.get(key))}" for label, key in (("자료 기준", "as_of"), ("응답 방식", "provider"))
            if _plain(report.get(key))]
    if meta:
        story.append(_text("   ·   ".join(meta), "meta"))
    if report.get("question"):
        story.extend([_text("검토 질문", "heading"), _text(report["question"], "question")])
    sections = list(report.get("sections", []))
    if report.get("decision"):
        story.append(_decision_strip(report["decision"], doc.width - 12))
        conditions = [s for s in sections if s.get("title") == "적용한 발주 조건"]
        sections = [s for s in sections if s.get("title") != "적용한 발주 조건"]
        for section in conditions:
            items = [x for x in section.get("items", []) if _plain(x)]
            if items:
                story.append(_text(section["title"], "heading"))
                story.extend(_text(x) for x in items)
    if report.get("summary"):
        story.extend([_text("핵심 요약", "heading"), _text(report["summary"])])
    actions = [a for a in report.get("actions", []) if _plain(a)]
    if actions:
        story.append(_text("실행 사항", "heading"))
        story.extend(_text(f"{i}. {_plain(item)}", "item") for i, item in enumerate(actions, 1))
    for info in report.get("tables", []):
        cols = info.get("columns") or []
        if not cols:
            continue
        raw = [list(row) + [""] * (len(cols) - len(row)) for row in info.get("rows", [])]
        # Dense ad hoc tables are split into readable bands with the row label repeated.
        bands = [list(range(len(cols)))] if len(cols) <= 5 else [
            [0, *range(i, min(len(cols), i + 4))] for i in range(1, len(cols), 4)]
        for n, band in enumerate(bands):
            name = _plain(info.get("title")) or "상세 자료"
            story.append(_table(name + (" (계속)" if n else ""), [cols[j] for j in band],
                                [[row[j] for j in band] for row in raw], doc.width - 12))
    for section in sections:
        contents = [item for item in section.get("items", []) if _plain(item)]
        if contents:
            story.append(_text(section.get("title") or "상세 내용", "heading"))
            story.extend(_text(item) for item in contents)
    sources = report.get("sources", [])
    source_heading = [_text("자료 출처", "heading")] if sources else []
    for source in sources:
        citation = " · ".join(_plain(source.get(k)) for k in ("id", "title") if _plain(source.get(k)))
        details = [_markup(source.get(k)) for k in ("publisher", "period") if _plain(source.get(k))]
        safe = _safe_source(source.get("url"))
        if safe:
            url, hostname = safe
            details.append(f'<a href={quoteattr(url)} color="{BLUE}"><u>원문 · {escape(hostname)}</u></a>')
        entry = [_text(citation, "source")] if citation else []
        if details:
            entry.append(Paragraph("  ·  ".join(details), STYLES["source_meta"]))
        if entry:
            story.append(KeepTogether(source_heading + entry))
            source_heading.clear()
    story.extend(source_heading)
    doc.build(story, onFirstPage=_page, onLaterPages=_page)
    return buf.getvalue()
