"""
Viswashanthi High School — Dual A4 PDF Receipt Generator
Matches the uploaded sample receipt layout closely (Parent Copy + Duplicate Office Copy).
"""

import os
from datetime import datetime

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas

import sys
if getattr(sys, "frozen", False):
    BASE_DIR = os.path.dirname(os.path.abspath(sys.executable))
    if BASE_DIR.endswith(".app/Contents/MacOS"):
        BASE_DIR = os.path.dirname(os.path.dirname(os.path.dirname(BASE_DIR)))
    RESOURCE_DIR = getattr(sys, "_MEIPASS", BASE_DIR)
else:
    BASE_DIR = os.path.dirname(os.path.abspath(__file__))
    RESOURCE_DIR = BASE_DIR
RECEIPTS_DIR = os.path.join(BASE_DIR, "backups", "receipts")
LOGO_PATH = os.path.join(RESOURCE_DIR, "static", "assets", "school-logo.jpg")

# Colors matching sample receipt
BLUE = colors.HexColor("#1E40AF")
DARK = colors.HexColor("#111827")
MUTED = colors.HexColor("#64748B")
LABEL = colors.HexColor("#475569")
LIGHT_BG = colors.HexColor("#F1F5F9")
ROW_LINE = colors.HexColor("#E2E8F0")
GREEN = colors.HexColor("#059669")
RED = colors.HexColor("#DC2626")
AMBER = colors.HexColor("#B45309")


def number_to_indian_words(amount: float) -> str:
    n = int(round(max(0, amount)))
    if n == 0:
        return "Zero Rupees Only"

    ones = [
        "", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine",
        "Ten", "Eleven", "Twelve", "Thirteen", "Fourteen", "Fifteen", "Sixteen",
        "Seventeen", "Eighteen", "Nineteen"
    ]
    tens = ["", "", "Twenty", "Thirty", "Forty", "Fifty", "Sixty", "Seventy", "Eighty", "Ninety"]

    def two_digits(num):
        if num < 20:
            return ones[num]
        return tens[num // 10] + (" " + ones[num % 10] if num % 10 else "")

    def three_digits(num):
        res = []
        if num >= 100:
            res.append(ones[num // 100] + " Hundred")
            num %= 100
        if num > 0:
            res.append(two_digits(num))
        return " ".join(res)

    parts = []
    if n >= 10000000:
        parts.append(three_digits(n // 10000000) + " Crore")
        n %= 10000000
    if n >= 100000:
        parts.append(two_digits(n // 100000) + " Lakh")
        n %= 100000
    if n >= 1000:
        parts.append(two_digits(n // 1000) + " Thousand")
        n %= 1000
    if n > 0:
        parts.append(three_digits(n))

    return " ".join(parts) + " Rupees Only"


def fmt_rs(val: float) -> str:
    """Format number in Indian grouping style, e.g. 18,600."""
    n = round(float(val or 0), 2)
    is_neg = n < 0
    n = abs(n)
    whole = int(n)
    frac = round(n - whole, 2)
    s = str(whole)
    if len(s) > 3:
        last3 = s[-3:]
        rest = s[:-3]
        chunks = []
        while len(rest) > 2:
            chunks.insert(0, rest[-2:])
            rest = rest[:-2]
        if rest:
            chunks.insert(0, rest)
        s = ",".join(chunks) + "," + last3
    if frac > 0.001:
        s = f"{s}.{int(round(frac * 100)):02d}"
    return f"-Rs. {s}" if is_neg else f"Rs. {s}"


def _format_display_date(date_str: str) -> str:
    try:
        dt = datetime.strptime(date_str, "%Y-%m-%d")
        return dt.strftime("%d %b %Y")
    except Exception:
        return date_str or ""


def _draw_single_receipt(
    c: canvas.Canvas,
    origin_y: float,
    box_h: float,
    copy_label: str,
    payment: dict,
    ledger: dict,
    settings: dict,
):
    page_w, _ = A4
    margin_x = 14 * mm
    content_w = page_w - 2 * margin_x
    top_y = origin_y + box_h - 6 * mm
    right_x = page_w - margin_x

    # Outer subtle border card
    c.saveState()
    c.setStrokeColor(colors.HexColor("#CBD5E1"))
    c.setLineWidth(0.6)
    c.roundRect(margin_x - 3 * mm, origin_y + 2 * mm, content_w + 6 * mm, box_h - 4 * mm, 2.5 * mm, stroke=1, fill=0)
    c.restoreState()

    # Logo on top-left next to school name
    logo_size = 15 * mm
    text_x = margin_x
    if os.path.exists(LOGO_PATH):
        try:
            c.drawImage(
                LOGO_PATH,
                margin_x,
                top_y - logo_size + 2 * mm,
                width=logo_size,
                height=logo_size,
                preserveAspectRatio=True,
                mask="auto",
            )
            text_x = margin_x + logo_size + 3.5 * mm
        except Exception:
            text_x = margin_x

    school_name = (settings.get("school_name") or "Viswashanthi High School").upper()
    school_address = settings.get("school_address") or ""
    school_phone = settings.get("school_phone") or ""

    c.setFillColor(DARK)
    c.setFont("Helvetica-Bold", 12.5)
    c.drawString(text_x, top_y - 2.5 * mm, school_name)

    c.setFillColor(MUTED)
    c.setFont("Helvetica", 7.8)
    c.drawString(text_x, top_y - 7 * mm, school_address)
    c.drawString(text_x, top_y - 10.8 * mm, f"Ph: {school_phone}" if school_phone else "")

    # Right header: FEE RECEIPT + copy label
    c.setFillColor(BLUE)
    c.setFont("Helvetica-Bold", 14.5)
    c.drawRightString(right_x, top_y - 3 * mm, "FEE RECEIPT")

    c.setFillColor(DARK if "PARENT" in copy_label else AMBER)
    c.setFont("Helvetica-Bold", 7.5)
    c.drawRightString(right_x, top_y - 7.8 * mm, copy_label)

    if payment.get("status") == "Recovered":
        c.setFillColor(AMBER)
        c.setFont("Helvetica-Bold", 6.8)
        c.drawRightString(right_x, top_y - 11.4 * mm, "CORRECTED / RECOVERED COPY")

    # Blue divider line (matching sample receipt!)
    line_y = top_y - 15.5 * mm
    c.setStrokeColor(BLUE)
    c.setLineWidth(1.6)
    c.line(margin_x, line_y, right_x, line_y)

    # Two-column metadata block
    meta_top = line_y - 4.8 * mm
    col2_x = margin_x + content_w * 0.51

    c.setFillColor(MUTED)
    c.setFont("Helvetica-Bold", 6.8)
    c.drawString(margin_x, meta_top, "RECEIVED FROM")
    c.drawString(col2_x, meta_top, "RECEIPT DETAILS")

    left_rows = [
        ("Student", payment.get("student_name", ""), True),
        ("Parent / guardian", payment.get("parent_name", ""), False),
        ("Class", payment.get("class_name", ""), False),
        ("Student ID", payment.get("student_code", ""), True),
    ]
    mode_text = payment.get("payment_mode", "Cash")
    if payment.get("payment_reference"):
        mode_text = f"{mode_text} ({payment['payment_reference']})"

    right_rows = [
        ("Receipt no.", payment.get("receipt_no", ""), True),
        ("Date & Time", f"{_format_display_date(payment.get('payment_date', ''))}, {payment.get('payment_time', '')[:5]}", False),
        ("Period / Year", payment.get("period_label") or f"Academic Year {payment.get('academic_year', '')}", False),
        ("Paid by", mode_text, False),
        ("Collected by", payment.get("collected_by_name", ""), False),
    ]

    row_y = meta_top - 4.8 * mm
    step = 4.5 * mm
    for lbl, val, is_bold in left_rows:
        c.setFillColor(MUTED)
        c.setFont("Helvetica", 7.8)
        c.drawString(margin_x, row_y, lbl)
        c.setFillColor(DARK)
        c.setFont("Helvetica-Bold" if is_bold else "Helvetica", 8.1)
        c.drawString(margin_x + 28 * mm, row_y, str(val)[:36])
        row_y -= step

    row_y = meta_top - 4.8 * mm
    for lbl, val, is_bold in right_rows:
        c.setFillColor(MUTED)
        c.setFont("Helvetica", 7.8)
        c.drawString(col2_x, row_y, lbl)
        c.setFillColor(DARK)
        c.setFont("Helvetica-Bold" if is_bold else "Helvetica", 8.0)
        c.drawString(col2_x + 24 * mm, row_y, str(val)[:36])
        row_y -= step

    # Description / Amount table
    table_top = meta_top - 29 * mm
    bar_h = 6.2 * mm
    c.setFillColor(LIGHT_BG)
    c.rect(margin_x, table_top - bar_h, content_w, bar_h, stroke=0, fill=1)

    c.setFillColor(LABEL)
    c.setFont("Helvetica-Bold", 7.2)
    c.drawString(margin_x + 2.5 * mm, table_top - 4.2 * mm, "DESCRIPTION")
    c.drawRightString(right_x - 2.5 * mm, table_top - 4.2 * mm, "AMOUNT")

    t_paid = float(payment.get("tuition_paid") or 0)
    tr_paid = float(payment.get("transport_paid") or 0)
    amt_paid = float(payment.get("amount_paid") or 0)
    disc = float(payment.get("discount_amount") or 0)
    d_reason = (payment.get("discount_reason") or "").strip()

    items = []
    if t_paid > 0:
        items.append(("Tuition fee", fmt_rs(t_paid), DARK))
    if tr_paid > 0:
        rname = payment.get("bus_route_name") or ""
        desc = f"Transport fee ({rname})" if rname and rname != "None" else "Transport fee"
        items.append((desc, fmt_rs(tr_paid), DARK))
    if not items:
        items.append((payment.get("fee_type") or "Fee payment", fmt_rs(amt_paid), DARK))
    if disc > 0:
        desc = f"Discount applied ({d_reason})" if d_reason else "Discount applied"
        items.append((desc, fmt_rs(-disc), AMBER))

    y = table_top - bar_h - 5.2 * mm
    row_step = 5.4 * mm
    for desc, amt_str, col in items:
        c.setFillColor(col)
        c.setFont("Helvetica", 8.4)
        c.drawString(margin_x + 2.5 * mm, y, desc[:65])
        c.drawRightString(right_x - 2.5 * mm, y, amt_str)
        c.setStrokeColor(ROW_LINE)
        c.setLineWidth(0.5)
        c.line(margin_x, y - 1.8 * mm, right_x, y - 1.8 * mm)
        y -= row_step

    # Summary block (right-aligned under dark rule, matching sample receipt)
    sum_left_x = margin_x + content_w * 0.44
    rule_y = y + 1.5 * mm
    c.setStrokeColor(DARK)
    c.setLineWidth(0.9)
    c.line(sum_left_x, rule_y, right_x, rule_y)

    sy = rule_y - 4.6 * mm
    # Annual / Total summary on left compactly + paid now on right
    c.setFillColor(MUTED)
    c.setFont("Helvetica", 7.4)
    c.drawString(margin_x + 2.5 * mm, sy, f"Annual Tuition: {fmt_rs(ledger.get('tuition_fee_annual', 0))}")
    c.drawString(margin_x + 2.5 * mm, sy - 4.1 * mm, f"Annual Transport: {fmt_rs(ledger.get('transport_fee_annual', 0))}")
    c.drawString(margin_x + 2.5 * mm, sy - 8.2 * mm, f"Total Paid to Date: {fmt_rs(ledger.get('total_paid', 0))}")

    rem_bal = float(ledger.get("remaining_balance", 0))
    c.setFillColor(RED if rem_bal > 0.009 else GREEN)
    c.setFont("Helvetica-Bold", 7.6)
    c.drawString(margin_x + 2.5 * mm, sy - 12.3 * mm, f"Remaining Balance: {fmt_rs(rem_bal)}")

    # Right summary matching sample layout
    c.setFillColor(DARK)
    c.setFont("Helvetica-Bold", 8.6)
    c.drawString(sum_left_x + 2 * mm, sy, "Total")
    c.drawRightString(right_x - 2.5 * mm, sy, fmt_rs(amt_paid + disc))

    c.setFillColor(GREEN)
    c.setFont("Helvetica-Bold", 9.2)
    c.drawString(sum_left_x + 2 * mm, sy - 5.2 * mm, "Amount received")
    c.drawRightString(right_x - 2.5 * mm, sy - 5.2 * mm, fmt_rs(amt_paid))

    if disc > 0:
        c.setFillColor(AMBER)
        c.setFont("Helvetica", 7.6)
        c.drawString(sum_left_x + 2 * mm, sy - 9.8 * mm, "Discount")
        c.drawRightString(right_x - 2.5 * mm, sy - 9.8 * mm, fmt_rs(disc))

    # Amount in words gray bar (exact sample receipt style!)
    words_y = origin_y + 13.5 * mm
    c.setFillColor(LIGHT_BG)
    c.roundRect(margin_x, words_y, content_w, 6.8 * mm, 1.2 * mm, stroke=0, fill=1)
    c.setFillColor(DARK)
    c.setFont("Helvetica-Bold", 7.6)
    c.drawString(margin_x + 3 * mm, words_y + 2.2 * mm, f"Amount in words: {number_to_indian_words(amt_paid)}")

    # Signature / footer row
    foot_y = origin_y + 6.5 * mm
    c.setFillColor(MUTED)
    c.setFont("Helvetica", 6.8)
    c.drawString(margin_x + 1 * mm, foot_y, "This is a computer-generated fee receipt. Please retain for future reference.")
    c.setFillColor(DARK)
    c.setFont("Helvetica-Bold", 7.4)
    c.drawRightString(right_x - 1 * mm, foot_y, "Authorized Signatory / Accountant")

    # Voided watermark if cancelled
    if payment.get("status") == "Voided":
        c.saveState()
        c.translate(page_w / 2, origin_y + box_h / 2)
        c.rotate(22)
        c.setFillColor(colors.Color(0.86, 0.15, 0.15, alpha=0.22))
        c.setFont("Helvetica-Bold", 48)
        c.drawCentredString(0, 0, "VOIDED")
        c.restoreState()


def get_receipts_dir(settings: dict | None = None) -> str:
    custom = ((settings or {}).get("receipts_save_dir") or "").strip()
    if custom:
        return os.path.expanduser(custom)
    return RECEIPTS_DIR


def generate_dual_receipt_pdf(payment: dict, ledger: dict, settings: dict) -> str:
    """Generates a dual A4 PDF (Parent Copy + Duplicate Office Copy) directly in configured receipts folder."""
    target_dir = get_receipts_dir(settings)
    os.makedirs(target_dir, exist_ok=True)
    safe_no = "".join(ch for ch in payment["receipt_no"] if ch.isalnum() or ch in ("-", "_"))
    out_path = os.path.join(target_dir, f"{safe_no}.pdf")
    tmp_path = out_path + ".tmp"

    page_w, page_h = A4
    half_h = (page_h - 14 * mm) / 2.0

    c = canvas.Canvas(tmp_path, pagesize=A4)
    c.setTitle(f"Fee Receipt {payment['receipt_no']} - {payment.get('student_name', '')}")

    # Top half: Parent Copy (Original)
    _draw_single_receipt(
        c, origin_y=half_h + 10 * mm, box_h=half_h,
        copy_label="PARENT COPY", payment=payment, ledger=ledger, settings=settings
    )

    # Dashed cut line in the middle
    mid_y = half_h + 7 * mm
    c.saveState()
    c.setStrokeColor(colors.HexColor("#94A3B8"))
    c.setDash(4, 3)
    c.setLineWidth(0.7)
    c.line(12 * mm, mid_y, page_w - 12 * mm, mid_y)
    c.setFillColor(MUTED)
    c.setFont("Helvetica", 7)
    c.drawCentredString(page_w / 2, mid_y + 1.2 * mm, "—  Cut Here  —")
    c.restoreState()

    # Bottom half: Duplicate - Office Copy
    _draw_single_receipt(
        c, origin_y=4 * mm, box_h=half_h,
        copy_label="DUPLICATE - OFFICE COPY", payment=payment, ledger=ledger, settings=settings
    )

    c.showPage()
    c.save()
    os.replace(tmp_path, out_path)
    return out_path
