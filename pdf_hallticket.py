"""
Viswashanthi High School — 4-per-A4 Hall Ticket PDF Generator
Directly saves Hall Tickets grouped by Class & Exam Name into the configured
local hard disk folder (e.g. "10th Class - Summative Assessment 1 (SA-1).pdf").
No photo box; clean compact 4 Hall Tickets per A4 portrait page with cut lines.
"""

import os
import re
import sys
from datetime import datetime

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas

if getattr(sys, "frozen", False):
    BASE_DIR = os.path.dirname(os.path.abspath(sys.executable))
    if BASE_DIR.endswith(".app/Contents/MacOS"):
        BASE_DIR = os.path.dirname(os.path.dirname(os.path.dirname(BASE_DIR)))
    RESOURCE_DIR = getattr(sys, "_MEIPASS", BASE_DIR)
else:
    BASE_DIR = os.path.dirname(os.path.abspath(__file__))
    RESOURCE_DIR = BASE_DIR

DEFAULT_HALLTICKETS_DIR = os.path.join(BASE_DIR, "backups", "halltickets")
LOGO_PATH = os.path.join(RESOURCE_DIR, "static", "assets", "school-logo.jpg")

NAVY = colors.HexColor("#1E3A8A")
BLUE = colors.HexColor("#1E40AF")
DARK = colors.HexColor("#0F172A")
MUTED = colors.HexColor("#475569")
LIGHT_BG = colors.HexColor("#F1F5F9")
GRID_LINE = colors.HexColor("#CBD5E1")
HEADER_BG = colors.HexColor("#E2E8F0")


def sanitize_filename(name: str) -> str:
    """Make filename safe on Windows, macOS, and Linux while staying readable."""
    cleaned = re.sub(r'[<>:"/\\|?*\x00-\x1f]+', " ", str(name or "").strip())
    cleaned = re.sub(r"\s+", " ", cleaned).strip(" .")
    return cleaned or "file"


def get_halltickets_dir(settings: dict | None = None) -> str:
    custom = ((settings or {}).get("halltickets_save_dir") or "").strip()
    if custom:
        return os.path.expanduser(custom)
    return DEFAULT_HALLTICKETS_DIR


def _fmt_date(date_str: str) -> str:
    try:
        return datetime.strptime(date_str, "%Y-%m-%d").strftime("%d %b %Y")
    except Exception:
        return date_str or "—"


def _draw_hall_ticket(
    c: canvas.Canvas,
    x: float,
    y_bottom: float,
    card_w: float,
    card_h: float,
    ticket: dict,
    exam: dict,
    settings: dict,
):
    pad_x = 3.5 * mm
    left = x + pad_x
    right = x + card_w - pad_x
    top = y_bottom + card_h - 3 * mm

    # Outer border
    c.saveState()
    c.setStrokeColor(NAVY)
    c.setLineWidth(1.1)
    c.roundRect(x, y_bottom, card_w, card_h, 2 * mm, stroke=1, fill=0)
    c.restoreState()

    # Logo + School Name
    logo_size = 9 * mm
    text_x = left
    if os.path.exists(LOGO_PATH):
        try:
            c.drawImage(
                LOGO_PATH, left, top - logo_size + 1 * mm,
                width=logo_size, height=logo_size, preserveAspectRatio=True, mask="auto"
            )
            text_x = left + logo_size + 2.2 * mm
        except Exception:
            text_x = left

    school_name = (settings.get("school_name") or "Viswashanthi High School").upper()
    school_addr = settings.get("school_address") or ""
    year = exam.get("academic_year") or settings.get("academic_year") or ""

    c.setFillColor(NAVY)
    c.setFont("Helvetica-Bold", 9.6)
    c.drawString(text_x, top - 2.3 * mm, school_name[:42])

    c.setFillColor(MUTED)
    c.setFont("Helvetica", 6.2)
    subtitle_line = f"{school_addr}  |  Year: {year}" if school_addr else f"Academic Year: {year}"
    c.drawString(text_x, top - 5.2 * mm, subtitle_line[:70])

    # Right header: EXAM HALL TICKET + Exam name
    c.setFillColor(BLUE)
    c.setFont("Helvetica-Bold", 9.2)
    c.drawRightString(right, top - 2.3 * mm, "EXAM HALL TICKET")
    c.setFillColor(DARK)
    c.setFont("Helvetica-Bold", 7.0)
    c.drawRightString(right, top - 5.2 * mm, f"{exam.get('name', '')} (Term {exam.get('term', '')})"[:44])

    if ticket.get("approved_exception"):
        c.setFillColor(BLUE)
        c.setFont("Helvetica-Bold", 5.8)
        c.drawRightString(right, top - 7.6 * mm, "PRINCIPAL SPECIAL PERMISSION")

    # Blue divider line
    div_y = top - 8.8 * mm
    c.setStrokeColor(BLUE)
    c.setLineWidth(1.0)
    c.line(left, div_y, right, div_y)

    # 3-Column Student Info Grid (NO photo box!)
    inner_w = right - left
    c1 = left
    c2 = left + inner_w * 0.38
    c3 = left + inner_w * 0.70

    r1_y = div_y - 3.6 * mm
    r2_y = div_y - 7.0 * mm

    def kv(px, py, label, val):
        c.setFillColor(MUTED)
        c.setFont("Helvetica-Bold", 6.5)
        lw = c.stringWidth(label + " ", "Helvetica-Bold", 6.5)
        c.drawString(px, py, label)
        c.setFillColor(DARK)
        c.setFont("Helvetica", 6.8)
        c.drawString(px + lw, py, str(val or "—")[:24])

    kv(c1, r1_y, "Student:", ticket.get("student_name", ""))
    kv(c2, r1_y, "Unique Code:", ticket.get("unique_code", ""))
    kv(c3, r1_y, "Class:", ticket.get("class_name", ""))

    kv(c1, r2_y, "Parent:", ticket.get("parent_name", ""))
    kv(c2, r2_y, "Adm. No.:", ticket.get("admission_number") or "—")
    kv(c3, r2_y, "Phone:", ticket.get("phone", ""))

    # Compact Subject Timetable Table
    tbl_top = r2_y - 2.6 * mm
    subjects = ticket.get("subjects") or []
    max_rows = min(len(subjects), 8)
    hdr_h = 4.2 * mm
    row_h = min(3.9 * mm, max(3.1 * mm, 27.5 * mm / max(max_rows, 1)))

    # Columns: #, Subject, Date, Time, Invig Sig
    col_x = [
        left,
        left + 7 * mm,
        left + inner_w * 0.44,
        left + inner_w * 0.62,
        left + inner_w * 0.85,
        right,
    ]

    # Table Header
    c.setFillColor(HEADER_BG)
    c.rect(left, tbl_top - hdr_h, inner_w, hdr_h, stroke=0, fill=1)
    c.setStrokeColor(GRID_LINE)
    c.setLineWidth(0.4)
    c.rect(left, tbl_top - hdr_h, inner_w, hdr_h, stroke=1, fill=0)

    c.setFillColor(DARK)
    c.setFont("Helvetica-Bold", 6.2)
    c.drawCentredString((col_x[0] + col_x[1]) / 2, tbl_top - 3.0 * mm, "#")
    c.drawString(col_x[1] + 1.5 * mm, tbl_top - 3.0 * mm, "Subject")
    c.drawString(col_x[2] + 1.5 * mm, tbl_top - 3.0 * mm, "Date")
    c.drawString(col_x[3] + 1.5 * mm, tbl_top - 3.0 * mm, "Time")
    c.drawString(col_x[4] + 1.5 * mm, tbl_top - 3.0 * mm, "Invig. Sig.")

    cur_y = tbl_top - hdr_h
    if not subjects:
        c.rect(left, cur_y - row_h, inner_w, row_h, stroke=1, fill=0)
        c.setFillColor(MUTED)
        c.setFont("Helvetica", 6.2)
        c.drawCentredString((left + right) / 2, cur_y - 2.6 * mm, "No subjects configured for this class.")
    else:
        for i, sub in enumerate(subjects[:max_rows]):
            ry = cur_y - row_h
            c.setStrokeColor(GRID_LINE)
            c.setLineWidth(0.35)
            c.rect(left, ry, inner_w, row_h, stroke=1, fill=0)
            for cx in col_x[1:-1]:
                c.line(cx, ry, cx, cur_y)
            ty = ry + (row_h - 2.0 * mm) / 2 + 0.5 * mm
            c.setFillColor(DARK)
            c.setFont("Helvetica", 6.0)
            c.drawCentredString((col_x[0] + col_x[1]) / 2, ty, str(i + 1))
            c.setFont("Helvetica-Bold", 6.1)
            c.drawString(col_x[1] + 1.5 * mm, ty, str(sub.get("subject_name", ""))[:32])
            c.setFont("Helvetica", 5.9)
            c.drawString(col_x[2] + 1.5 * mm, ty, _fmt_date(sub.get("exam_date", "")))
            c.drawString(col_x[3] + 1.5 * mm, ty, str(sub.get("exam_time") or "09:30 AM - 12:30 PM")[:22])
            cur_y = ry

    # Instructions line
    inst_y = y_bottom + 9.2 * mm
    c.setFillColor(MUTED)
    c.setFont("Helvetica", 5.6)
    c.drawString(left, inst_y, "Instructions: Bring this Hall Ticket to every exam. Report 15 min early. No electronic gadgets allowed.")

    # Signatures
    sig_y = y_bottom + 2.5 * mm
    sig_line_y = sig_y + 2.8 * mm
    sig_w = 34 * mm
    c.setStrokeColor(MUTED)
    c.setLineWidth(0.45)
    c.line(left, sig_line_y, left + sig_w, sig_line_y)
    mid_x = (left + right) / 2
    c.line(mid_x - sig_w / 2, sig_line_y, mid_x + sig_w / 2, sig_line_y)
    c.line(right - sig_w, sig_line_y, right, sig_line_y)

    c.setFillColor(DARK)
    c.setFont("Helvetica-Bold", 6.3)
    c.drawCentredString(left + sig_w / 2, sig_y, "Student Signature")
    c.drawCentredString(mid_x, sig_y, "Class Teacher")
    c.drawCentredString(right - sig_w / 2, sig_y, "Principal Signature")


def generate_hall_tickets_pdf(
    tickets: list[dict],
    exam: dict,
    settings: dict,
    filename_label: str,
    save_dir: str | None = None,
) -> str:
    """
    Saves a 4-per-A4-page Hall Ticket PDF directly into `save_dir`
    (defaults to configured `halltickets_save_dir`).
    """
    target_dir = os.path.expanduser(save_dir) if save_dir else get_halltickets_dir(settings)
    os.makedirs(target_dir, exist_ok=True)
    safe_name = sanitize_filename(filename_label)
    out_path = os.path.join(target_dir, f"{safe_name}.pdf")
    tmp_path = out_path + ".tmp"

    page_w, page_h = A4
    margin_x = 8 * mm
    margin_y = 5 * mm
    gap_y = 5.2 * mm
    usable_h = page_h - 2 * margin_y - 3 * gap_y
    card_h = usable_h / 4.0
    card_w = page_w - 2 * margin_x

    c = canvas.Canvas(tmp_path, pagesize=A4)
    c.setTitle(f"{filename_label} - Hall Tickets")

    for page_start in range(0, len(tickets), 4):
        chunk = tickets[page_start:page_start + 4]
        for idx, t in enumerate(chunk):
            slot_top = page_h - margin_y - idx * (card_h + gap_y)
            slot_bottom = slot_top - card_h
            _draw_hall_ticket(c, margin_x, slot_bottom, card_w, card_h, t, exam, settings)

            # Cut line cleanly centered in gap between cards
            if idx < len(chunk) - 1:
                cut_y = slot_bottom - gap_y / 2.0
                c.saveState()
                c.setStrokeColor(colors.HexColor("#94A3B8"))
                c.setDash(3, 2.5)
                c.setLineWidth(0.55)
                c.line(margin_x, cut_y, page_w - margin_x, cut_y)
                c.setFillColor(colors.white)
                c.rect(page_w / 2 - 9 * mm, cut_y - 1.4 * mm, 18 * mm, 2.8 * mm, stroke=0, fill=1)
                c.setFillColor(MUTED)
                c.setFont("Helvetica", 5.5)
                c.drawCentredString(page_w / 2, cut_y - 0.65 * mm, "Cut Here")
                c.restoreState()
        c.showPage()

    c.save()
    os.replace(tmp_path, out_path)
    return out_path
