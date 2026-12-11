"""Local PDF report generation and UPI QR code utilities (Stage 4).

Uses free local libraries (`fpdf2`, `qrcode`, `Pillow`) and reuses Stage 1
financial calculations without any paid APIs or network calls.
"""

from __future__ import annotations

import io
import re
from typing import Optional, Tuple

import qrcode
from fpdf import FPDF
from fpdf.enums import XPos, YPos

from .calculations import (
    build_upi_pay_link,
    compute_cover_delta_for_extra_cash,
    compute_cover_snapshot,
    compute_help_pledges_effective_value,
    compute_wage_claim_owed,
    compute_week_summary,
    format_rupees,
    iso_to_date_str,
)
from .hash_chain import verify_help_log_chain
from .models import AppState, WageClaim

_UPI_ID_RE = re.compile(r"^[a-zA-Z0-9.\-_]{2,256}@[a-zA-Z0-9]{2,64}$")


def validate_upi_id(upi_id: str) -> Tuple[bool, str]:
    """Validate a UPI Virtual Payment Address (e.g., name@bank)."""
    cleaned = (upi_id or "").strip()
    if not cleaned:
        return False, "UPI ID is required (for example: name@upi)."
    if len(cleaned) > 320 or " " in cleaned:
        return False, "UPI ID cannot contain spaces or exceed 320 characters."
    if not _UPI_ID_RE.match(cleaned):
        return False, "Enter a valid UPI ID in the format handle@bank (no spaces)."
    return True, cleaned


def build_validated_upi_qr_png(
    name: str,
    amount_paise: int,
    note: str,
    upi_id: str,
) -> Tuple[str, bytes]:
    """Validate UPI parameters and generate a standard UPI deep link and QR PNG bytes."""
    ok, result = validate_upi_id(upi_id)
    if not ok:
        raise ValueError(result)
    if isinstance(amount_paise, bool) or amount_paise <= 0:
        raise ValueError("Payment QR amount must be greater than zero.")

    upi_url = build_upi_pay_link(
        name=(name or "Member").strip() or "Member",
        amount_paise=int(amount_paise),
        note=(note or "Community Finance").strip() or "Community Finance",
        upi_id=result,
    )

    qr = qrcode.QRCode(
        version=None,
        error_correction=qrcode.constants.ERROR_CORRECT_M,
        box_size=8,
        border=2,
    )
    qr.add_data(upi_url)
    qr.make(fit=True)
    img = qr.make_image(fill_color="#0F2422", back_color="#FFFFFF")

    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return upi_url, buf.getvalue()


def _pdf_safe(text: str) -> str:
    """Normalize text for built-in Latin-1 PDF fonts without raising encoding errors."""
    normalized = (
        (text or "")
        .replace("₹", "Rs.")
        .replace("—", "-")
        .replace("–", "-")
        .replace("·", "|")
        .replace("→", "->")
        .replace("’", "'")
        .replace("‘", "'")
        .replace("“", '"')
        .replace("”", '"')
    )
    return normalized.encode("latin-1", errors="replace").decode("latin-1")


def format_pdf_rupees(paise: int) -> str:
    """Format integer paise for PDF output using Rs. prefix."""
    return _pdf_safe(format_rupees(paise))


class _CommunityPDF(FPDF):
    def __init__(self, title: str, subtitle: str) -> None:
        super().__init__(orientation="P", unit="mm", format="A4")
        self._doc_title = _pdf_safe(title)
        self._doc_subtitle = _pdf_safe(subtitle)
        self.set_auto_page_break(auto=True, margin=14)
        self.set_margins(14, 14, 14)

    def header(self) -> None:
        self.set_fill_color(13, 110, 110)  # #0D6E6E
        self.rect(0, 0, 210, 22, style="F")
        self.set_xy(14, 5)
        self.set_text_color(255, 255, 255)
        self.set_font("Helvetica", "B", 13)
        self.cell(0, 6, self._doc_title, new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        self.set_x(14)
        self.set_font("Helvetica", "", 8.5)
        self.cell(0, 5, self._doc_subtitle, new_x=XPos.LMARGIN, new_y=YPos.NEXT)
        self.ln(5)
        self.set_text_color(15, 36, 34)

    def footer(self) -> None:
        self.set_y(-12)
        self.set_font("Helvetica", "I", 7.5)
        self.set_text_color(71, 94, 91)
        self.cell(
            0,
            5,
            _pdf_safe(
                f"Community Finance (Offline Personal Record) | Page {self.page_no()}"
            ),
            align="C",
        )


def _section_heading(pdf: FPDF, title: str) -> None:
    pdf.ln(2)
    pdf.set_x(pdf.l_margin)
    pdf.set_font("Helvetica", "B", 10.5)
    pdf.set_text_color(13, 110, 110)
    pdf.cell(0, 6, _pdf_safe(title), new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    pdf.set_draw_color(203, 213, 225)
    pdf.line(14, pdf.get_y(), 196, pdf.get_y())
    pdf.ln(2)
    pdf.set_text_color(15, 36, 34)


def _kv_row(pdf: FPDF, label: str, value: str, bold_value: bool = False) -> None:
    pdf.set_x(pdf.l_margin)
    label_w = 58.0
    val_w = max(40.0, pdf.epw - label_w)
    pdf.set_font("Helvetica", "B", 9.5)
    pdf.cell(label_w, 5.5, _pdf_safe(label), border=0)
    pdf.set_font("Helvetica", "B" if bold_value else "", 9.5)
    pdf.multi_cell(
        val_w,
        5.5,
        _pdf_safe(value),
        new_x=XPos.LMARGIN,
        new_y=YPos.NEXT,
    )


def generate_wage_summary_pdf(
    claim: WageClaim, state: AppState, today_str: str
) -> bytes:
    """Generate a 1-page printable wage summary PDF for an unpaid or settled wage record."""
    totals = compute_wage_claim_owed(claim)
    delta = compute_cover_delta_for_extra_cash(state, today_str, totals.owed)

    pdf = _CommunityPDF(
        title="Community Finance - Wage Record Summary",
        subtitle=f"Personal work & payment log | Generated on {today_str}",
    )
    pdf.add_page()

    _section_heading(pdf, "Employer & Work Overview")
    _kv_row(pdf, "Employer / Contractor:", claim.employer_name, bold_value=True)
    _kv_row(pdf, "Record Status:", claim.status.upper())
    _kv_row(pdf, "Daily Wage Rate:", format_pdf_rupees(claim.rate_per_day))
    _kv_row(pdf, "Total Days Worked:", f"{len(claim.days_worked)} days")
    if claim.promised_date:
        _kv_row(pdf, "Promised Pay Date:", claim.promised_date)

    days_list = ", ".join(sorted(claim.days_worked)) if claim.days_worked else "None"
    _kv_row(pdf, "Dates Worked:", days_list)

    _section_heading(pdf, "Wage Calculation (Integer-Paise Exact)")
    _kv_row(pdf, "Gross Wages Earned:", format_pdf_rupees(totals.gross_earned))
    _kv_row(pdf, "Total Advances Taken:", format_pdf_rupees(totals.total_advances))
    _kv_row(pdf, "Total Payments Received:", format_pdf_rupees(totals.total_payments))
    _kv_row(pdf, "Net Balance Still Owed:", format_pdf_rupees(totals.owed), bold_value=True)
    _kv_row(
        pdf,
        "Bad-Day Cover Impact:",
        f"+{delta['delta_days']} days if paid today ({delta['before_days']} -> {delta['after_days']} days)",
    )

    _section_heading(pdf, "Advances & Payment History")
    if not claim.advances and not claim.payments:
        pdf.set_font("Helvetica", "", 9)
        pdf.cell(0, 5.5, "No advances or payments recorded yet.", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    else:
        for adv in claim.advances:
            _kv_row(pdf, f"Advance ({adv.date}):", format_pdf_rupees(adv.amount))
        for pay in claim.payments:
            _kv_row(pdf, f"Payment ({pay.date}):", format_pdf_rupees(pay.amount))

    pdf.ln(4)
    pdf.set_x(pdf.l_margin)
    pdf.set_fill_color(255, 251, 235)
    pdf.set_draw_color(245, 158, 11)
    pdf.set_font("Helvetica", "I", 8.5)
    pdf.multi_cell(
        pdf.epw,
        5,
        _pdf_safe(
            "Notice: This summary is a personal record generated from user-entered logs. "
            "It is not legal advice and is not an official government or court document."
        ),
        border=1,
        fill=True,
        new_x=XPos.LMARGIN,
        new_y=YPos.NEXT,
    )

    return bytes(pdf.output())


def generate_financial_activity_pdf(state: AppState, today_str: str) -> bytes:
    """Generate a printable financial activity & Bad-Day Cover report."""
    snapshot = compute_cover_snapshot(state, today_str)
    week = compute_week_summary(state, today_str)

    pdf = _CommunityPDF(
        title="Community Finance - Financial Activity Report",
        subtitle=f"Mode: {state.settings.mode.title()} | Report Date: {today_str}",
    )
    pdf.add_page()

    _section_heading(pdf, "Balances & Bad-Day Cover Summary")
    _kv_row(pdf, "Cash Balance:", format_pdf_rupees(snapshot.balances.cash))
    _kv_row(pdf, "UPI Balance:", format_pdf_rupees(snapshot.balances.upi))
    if snapshot.balances.bank > 0:
        _kv_row(pdf, "Bank / Other:", format_pdf_rupees(snapshot.balances.bank))
    _kv_row(pdf, "Total Available:", format_pdf_rupees(snapshot.balances.total_a), bold_value=True)
    _kv_row(
        pdf,
        "Bad-Day Cover:",
        f"{snapshot.cover_days} days ({snapshot.status.upper()}) | Target: {snapshot.target_days} days",
        bold_value=True,
    )
    _kv_row(
        pdf,
        "Daily Essential Spend:",
        f"{format_pdf_rupees(snapshot.daily_essential)} ({'First estimate' if snapshot.is_first_estimate else 'Observed median'})",
    )
    _kv_row(
        pdf,
        "Safe to Spend Today:",
        format_pdf_rupees(snapshot.safe_to_spend.safe_today),
    )

    _section_heading(pdf, "Last 7 Days Summary")
    _kv_row(pdf, "7-Day Total Earned:", format_pdf_rupees(week.total_earned))
    _kv_row(pdf, "7-Day Total Spent:", format_pdf_rupees(week.total_spent))
    _kv_row(pdf, "7-Day Set Aside:", format_pdf_rupees(week.amount_set_aside))
    _kv_row(
        pdf,
        "Cover Change (7 Days):",
        f"{week.cover_start_of_week} days -> {week.cover_now} days",
    )

    unpaid_obs = [ob for ob in state.obligations if not ob.paid]
    if unpaid_obs:
        _section_heading(pdf, f"Unpaid Bills / Obligations ({len(unpaid_obs)})")
        for ob in unpaid_obs[:10]:
            _kv_row(
                pdf,
                f"{ob.due_date} ({ob.recurrence}):",
                f"{ob.title} - {format_pdf_rupees(ob.amount)}",
            )

    _section_heading(pdf, "Recent Transactions (Up to 25)")
    recent = sorted(state.transactions, key=lambda tx: tx.occurred_at, reverse=True)[:25]
    if not recent:
        pdf.set_font("Helvetica", "", 9)
        pdf.cell(0, 5.5, "No transactions recorded yet.", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    else:
        acc_names = {a.id: a.name for a in state.accounts}
        pdf.set_font("Helvetica", "B", 8.5)
        pdf.cell(24, 5.5, "Date", border=1)
        pdf.cell(20, 5.5, "Type", border=1)
        pdf.cell(32, 5.5, "Category", border=1)
        pdf.cell(26, 5.5, "Pot", border=1)
        pdf.cell(28, 5.5, "Amount", border=1)
        pdf.cell(52, 5.5, "Note", border=1, new_x=XPos.LMARGIN, new_y=YPos.NEXT)

        pdf.set_font("Helvetica", "", 8)
        for tx in recent:
            dt = iso_to_date_str(tx.occurred_at)
            pot = acc_names.get(tx.account_id, tx.account_id)[:12]
            cat = tx.category_id.replace("_", " ").title()[:15]
            note = (tx.note or "-")[:26]
            amt = format_pdf_rupees(tx.amount)
            pdf.cell(24, 5, _pdf_safe(dt), border=1)
            pdf.cell(20, 5, _pdf_safe(tx.type.title()), border=1)
            pdf.cell(32, 5, _pdf_safe(cat), border=1)
            pdf.cell(26, 5, _pdf_safe(pot), border=1)
            pdf.cell(28, 5, _pdf_safe(amt), border=1)
            pdf.cell(52, 5, _pdf_safe(note), border=1, new_x=XPos.LMARGIN, new_y=YPos.NEXT)

    pdf.ln(3)
    pdf.set_x(pdf.l_margin)
    pdf.set_font("Helvetica", "I", 8)
    pdf.multi_cell(
        pdf.epw,
        4.5,
        _pdf_safe(
            "Records only: Community Finance tracks notes locally and never holds, moves, or guarantees money."
        ),
        new_x=XPos.LMARGIN,
        new_y=YPos.NEXT,
    )
    return bytes(pdf.output())


def generate_help_group_pdf(state: AppState, today_str: str) -> bytes:
    """Generate a printable Help Group summary with pledges and SHA-256 chain status."""
    hg = state.help_group
    active_pledges = [p for p in hg.pledges if p.status != "received"]
    eff = compute_help_pledges_effective_value(active_pledges)
    delta = compute_cover_delta_for_extra_cash(
        state, today_str, eff["total_weighted_paise"]
    )
    chain_ok = verify_help_log_chain(hg.log) if hg.log else True

    pdf = _CommunityPDF(
        title="Community Finance - Help Group Summary",
        subtitle=f"Group: {hg.name or 'Help Group'} | Generated on {today_str}",
    )
    pdf.add_page()

    _section_heading(pdf, f"Trusted Members ({len(hg.members)} / 8)")
    if not hg.members:
        pdf.set_font("Helvetica", "", 9)
        pdf.cell(0, 5.5, "No group members added yet.", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    else:
        for idx, member in enumerate(hg.members, start=1):
            upi_txt = f"UPI: {member.upi_id}" if member.upi_id else "No UPI ID saved"
            _kv_row(pdf, f"Member {idx}:", f"{member.name} ({upi_txt})")

    _section_heading(pdf, "Effective Support Cover & Audit Chain")
    _kv_row(pdf, "Confirmed Pledges (100%):", format_pdf_rupees(eff["confirmed_paise"]))
    _kv_row(
        pdf,
        "Unconfirmed Pledges (50%):",
        format_pdf_rupees(eff["unconfirmed_weighted_paise"]),
    )
    _kv_row(
        pdf,
        "Weighted Active Pledges:",
        format_pdf_rupees(eff["total_weighted_paise"]),
        bold_value=True,
    )
    _kv_row(
        pdf,
        "Potential Cover Impact:",
        f"+{delta['delta_days']} days if honoured ({delta['before_days']} -> {delta['after_days']} days)",
    )
    _kv_row(
        pdf,
        "SHA-256 Event Log:",
        f"{len(hg.log)} entries | Verification: {'VERIFIED' if chain_ok else 'MISMATCH'}",
    )

    _section_heading(pdf, f"Emergency Requests ({len(hg.requests)})")
    if not hg.requests:
        pdf.set_font("Helvetica", "", 9)
        pdf.cell(0, 5.5, "No emergency support requests recorded.", new_x=XPos.LMARGIN, new_y=YPos.NEXT)
    else:
        for req in hg.requests:
            req_pledges = [p for p in hg.pledges if p.request_id == req.id]
            _kv_row(
                pdf,
                f"{req.requester_name} ({req.status.upper()}):",
                f"{req.purpose} | Needed: {format_pdf_rupees(req.amount)} | Pledges: {len(req_pledges)}",
                bold_value=True,
            )
            for p in req_pledges:
                kind_lbl = "Gift" if p.kind == "gift" else "0% Loan"
                repay_txt = f" | Repay by {p.repay_date}" if p.repay_date else ""
                _kv_row(
                    pdf,
                    f"  - {p.pledger_name}:",
                    f"{format_pdf_rupees(p.amount)} ({kind_lbl}, {p.status}{repay_txt})",
                )

    pdf.ln(4)
    pdf.set_x(pdf.l_margin)
    pdf.set_fill_color(255, 251, 235)
    pdf.set_draw_color(245, 158, 11)
    pdf.set_font("Helvetica", "I", 8.5)
    pdf.multi_cell(
        pdf.epw,
        5,
        _pdf_safe(
            "Important: This Help Group summary records member pledges only. "
            "A pledge or UPI QR code does not transfer funds or verify that a payment has been completed."
        ),
        border=1,
        fill=True,
        new_x=XPos.LMARGIN,
        new_y=YPos.NEXT,
    )
    return bytes(pdf.output())
