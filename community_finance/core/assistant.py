"""Offline rule-based Support Assistant & FAQ helper (Stage 4).

Uses existing localized FAQ strings, live Stage 1 financial calculations, and
deterministic topic matching in English, Kannada, and Hindi (plus Hinglish/Kanglish).
Never invents external financial or government eligibility claims when unknown.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Dict, List, Tuple

from community_finance.i18n.translations import t

from .calculations import (
    compute_cover_snapshot,
    compute_help_pledges_effective_value,
    compute_wage_claim_owed,
    format_rupees,
)
from .models import AppState, Language


@dataclass(frozen=True)
class AssistantReply:
    answer: str
    matched_topic: str
    is_known: bool


def get_faq_items(lang: Language) -> List[Tuple[str, str]]:
    """Return the 7 localized offline FAQ (question, answer) pairs."""
    return [(t(lang, f"faq_q{i}"), t(lang, f"faq_a{i}")) for i in range(1, 8)]


def build_live_account_summary(state: AppState, today_str: str) -> Dict[str, Any]:
    """Compute read-only live summary strictly from Stage 1 calculation helpers."""
    snapshot = compute_cover_snapshot(state, today_str)
    open_wages_paise = sum(
        compute_wage_claim_owed(c).owed
        for c in state.wage_claims
        if c.status == "open"
    )
    open_wages_count = sum(1 for c in state.wage_claims if c.status == "open")
    active_pledges = [p for p in state.help_group.pledges if p.status != "received"]
    pledges_eff = compute_help_pledges_effective_value(active_pledges)
    return {
        "mode": state.settings.mode,
        "cash_paise": snapshot.balances.cash,
        "upi_paise": snapshot.balances.upi,
        "bank_paise": snapshot.balances.bank,
        "total_paise": snapshot.balances.total_a,
        "cover_days": snapshot.cover_days,
        "cover_status": snapshot.status,
        "daily_essential_paise": snapshot.daily_essential,
        "safe_today_paise": snapshot.safe_to_spend.safe_today,
        "essentials_only": snapshot.safe_to_spend.essentials_only,
        "obligations_7d_paise": snapshot.obligations_due_7_days,
        "open_wages_paise": open_wages_paise,
        "open_wages_count": open_wages_count,
        "pledges_weighted_paise": pledges_eff["total_weighted_paise"],
    }


def _unknown_reply(lang: Language) -> str:
    if lang == "kn":
        return (
            "ಈ ಪ್ರಶ್ನೆಗೆ ಆಫ್‌ಲೈನ್ ಸಹಾಯಕದಲ್ಲಿ ನಿಖರ ಉತ್ತರ ಲಭ್ಯವಿಲ್ಲ. "
            "ತಪ್ಪಾದ ಹಣಕಾಸು ಅಥವಾ ಸರ್ಕಾರಿ ಯೋಜನೆ ಮಾಹಿತಿ ನೀಡಲಾಗುವುದಿಲ್ಲ. "
            "ದಯವಿಟ್ಟು ಕೆಳಗಿನ ಸಾಮಾನ್ಯ ಪ್ರಶ್ನೆಗಳನ್ನು ನೋಡಿ, ಅಧಿಕೃತ ಪೋರ್ಟಲ್ ಪರಿಶೀಲಿಸಿ, "
            "ಅಥವಾ ವಿಶ್ವಾಸಾರ್ಹ ವ್ಯಕ್ತಿಯೊಂದಿಗೆ ಮಾತನಾಡಿ."
        )
    if lang == "hi":
        return (
            "इस सवाल का पक्का जवाब अभी ऑफ़लाइन मददगार में उपलब्ध नहीं है। "
            "मैं गलत आर्थिक या सरकारी नियम अनुमान से नहीं बता सकता। "
            "कृपया नीचे दिए आम सवाल देखें, आधिकारिक पोर्टल जांचें, या किसी भरोसेमंद व्यक्ति से बात करें।"
        )
    return (
        "That information is not available in the offline helper, and I will not guess "
        "or invent financial or government scheme rules. Please check the common FAQs below, "
        "verify details on the official portal, or speak with a trusted community helper."
    )


def answer_support_question(
    question: str, state: AppState, today_str: str
) -> AssistantReply:
    """Answer user questions using localized FAQs and live Stage 1 calculations."""
    lang = state.settings.language
    raw = (question or "").strip()
    if not raw:
        return AssistantReply(
            answer=t(lang, "chat_welcome"),
            matched_topic="welcome",
            is_known=True,
        )

    lower = raw.lower()
    summary = build_live_account_summary(state, today_str)

    # 1. Bad-Day Cover / days / cover
    if re.search(
        r"(bad.?day|cover|how many days|ಕಷ್ಟದ ದಿನ|ದಿನಗಳು|कठिन दिन|कितने दिन|कवर)",
        lower,
    ) or re.search(r"(ಕಷ್ಟದ|ದಿನ|कठिन|दिन)", raw):
        base = t(lang, "faq_a2")
        if lang == "kn":
            live = (
                f" ನಿಮ್ಮ ಪ್ರಸ್ತುತ ಕಷ್ಟದ ದಿನಗಳ ರಕ್ಷಣೆ: {summary['cover_days']} ದಿನಗಳು "
                f"(ನಗದು {format_rupees(summary['cash_paise'])}, UPI {format_rupees(summary['upi_paise'])}, "
                f"ದಿನನಿತ್ಯದ ಅಗತ್ಯ ಖರ್ಚು {format_rupees(summary['daily_essential_paise'])}/ದಿನ)."
            )
        elif lang == "hi":
            live = (
                f" आपकी मौजूदा कठिन-दिन सुरक्षा: {summary['cover_days']} दिन "
                f"(नकद {format_rupees(summary['cash_paise'])}, UPI {format_rupees(summary['upi_paise'])}, "
                f"दैनिक ज़रूरी खर्च {format_rupees(summary['daily_essential_paise'])}/दिन)।"
            )
        else:
            live = (
                f" Right now your Bad-Day Cover is {summary['cover_days']} days "
                f"(Cash {format_rupees(summary['cash_paise'])}, UPI {format_rupees(summary['upi_paise'])}, "
                f"daily essential {format_rupees(summary['daily_essential_paise'])}/day)."
            )
        return AssistantReply(answer=base + live, matched_topic="bad_day_cover", is_known=True)

    # 2. Safe to spend today
    if re.search(
        r"(safe to spend|safe today|spend today|ಸುರಕ್ಷಿತ|ಖರ್ಚು ಮಾಡಬಹುದು|सुरक्षित|आज खर्च)",
        lower,
    ) or re.search(r"(ಸುರಕ್ಷಿತ|सुरक्षित)", raw):
        base = t(lang, "faq_a3")
        if lang == "kn":
            live = f" ಇಂದು ಸುರಕ್ಷಿತ ಖರ್ಚು: {format_rupees(summary['safe_today_paise'])}."
        elif lang == "hi":
            live = f" आज सुरक्षित खर्च: {format_rupees(summary['safe_today_paise'])}।"
        else:
            live = f" Today's Safe to Spend estimate is {format_rupees(summary['safe_today_paise'])}."
        return AssistantReply(answer=base + live, matched_topic="safe_to_spend", is_known=True)

    # 3. Wages Owed / contractor / unpaid wage
    if re.search(
        r"(wage|wages|owed|employer|contractor|salary due|ಕೂಲಿ|ಬಾಕಿ|मज़दूरी|मजदूरी|बकाया)",
        lower,
    ) or re.search(r"(ಕೂಲಿ|ಬಾಕಿ|मज़दूरी|मजदूरी|बकाया)", raw):
        base = t(lang, "faq_a5")
        if lang == "kn":
            live = (
                f" ಪ್ರಸ್ತುತ {summary['open_wages_count']} ತೆರೆದ ಬಾಕಿ ಕೂಲಿ ದಾಖಲೆಗಳಲ್ಲಿ "
                f"ಒಟ್ಟು {format_rupees(summary['open_wages_paise'])} ಬಾಕಿ ಇದೆ."
            )
        elif lang == "hi":
            live = (
                f" अभी {summary['open_wages_count']} खुले रिकॉर्ड में कुल "
                f"{format_rupees(summary['open_wages_paise'])} बकाया है।"
            )
        else:
            live = (
                f" You currently have {summary['open_wages_count']} open wage record(s) "
                f"totaling {format_rupees(summary['open_wages_paise'])} still owed."
            )
        return AssistantReply(answer=base + live, matched_topic="wages_owed", is_known=True)

    # 4. Add money / entry / voice
    if re.search(
        r"(add money|add entry|how do i add|record|voice|earned|spent|ಸೇರಿಸ|ಕಮಾಯಿ|ಖರ್ಚು|जोड़ूँ|कमाई|बोलकर)",
        lower,
    ) or re.search(r"(ಸೇರಿಸ|ಜೋಡ|जोड़|कमाई|खर्च)", raw):
        return AssistantReply(answer=t(lang, "faq_a1"), matched_topic="add_entry", is_known=True)

    # 5. Cash & UPI pots / balance
    if re.search(
        r"(cash|upi|pot|balance|bank|money|ನಗದು|ಬ್ಯಾಲೆನ್ಸ್|ಹಣ|नकद|बैलेंस|पैसा)",
        lower,
    ) or re.search(r"(ನಗದು|ಹಣ|नकद|पैसा)", raw):
        base = t(lang, "faq_a4")
        if lang == "kn":
            live = f" ನಿಮ್ಮ ಬ್ಯಾಲೆನ್ಸ್ — ನಗದು: {format_rupees(summary['cash_paise'])}, UPI: {format_rupees(summary['upi_paise'])}, ಒಟ್ಟು: {format_rupees(summary['total_paise'])}."
        elif lang == "hi":
            live = f" आपका बैलेंस — नकद: {format_rupees(summary['cash_paise'])}, UPI: {format_rupees(summary['upi_paise'])}, कुल: {format_rupees(summary['total_paise'])}।"
        else:
            live = (
                f" Your live balances — Cash: {format_rupees(summary['cash_paise'])}, "
                f"UPI: {format_rupees(summary['upi_paise'])}, Total: {format_rupees(summary['total_paise'])}."
            )
        return AssistantReply(answer=base + live, matched_topic="cash_upi", is_known=True)

    # 6. Lender Check / loan / interest
    if re.search(
        r"(lender|loan|interest|borrow|irr|36%|ಸಾಲ|ಬಡ್ಡಿ|क़र्ज़|कर्ज|ब्याज|उधार)",
        lower,
    ) or re.search(r"(ಸಾಲ|ಬಡ್ಡಿ|क़र्ज़|कर्ज|ब्याज)", raw):
        base = t(lang, "faq_a6")
        if lang == "en":
            extra = " It warns you whenever the true annual interest rate is above 36%."
        elif lang == "kn":
            extra = " ವಾರ್ಷಿಕ ಬಡ್ಡಿ ದರ 36% ಕ್ಕಿಂತ ಹೆಚ್ಚಿದ್ದರೆ ಎಚ್ಚರಿಕೆ ನೀಡುತ್ತದೆ."
        else:
            extra = " सालाना ब्याज दर 36% से अधिक होने पर यह चेतावनी देता है।"
        return AssistantReply(answer=base + extra, matched_topic="lender_check", is_known=True)

    # 7. Help Group / pledges / QR
    if re.search(
        r"(help group|pledge|group|qr|hash|ಶೇರ್|ಸಹಾಯ ಗುಂಪು|मदद समूह|वादा)",
        lower,
    ) or re.search(r"(ಸಹಾಯ|ಗುಂಪು|समूह|मदद)", raw):
        if lang == "kn":
            ans = (
                f"{t(lang, 'hg_rules_note')} ದೃಢೀಕರಿಸಿದ ವಾಗ್ದಾನಗಳು 100% ಮತ್ತು "
                f"ದೃಢೀಕರಿಸದವು 50% ಎಂದು ಲೆಕ್ಕವಾಗುತ್ತವೆ. ಪ್ರಸ್ತುತ ಪರಿಣಾಮಕಾರಿ ಬೆಂಬಲ: "
                f"{format_rupees(summary['pledges_weighted_paise'])}. QR ಕೋಡ್ ಪಾವತಿ ಪ್ರಾರಂಭಿಸುತ್ತದೆ ಮಾತ್ರ."
            )
        elif lang == "hi":
            ans = (
                f"{t(lang, 'hg_rules_note')} पक्के वादे 100% और कच्चे वादे 50% गिने जाते हैं। "
                f"मौजूदा प्रभावी मदद: {format_rupees(summary['pledges_weighted_paise'])}। "
                "QR कोड केवल भुगतान शुरू करता है, भुगतान पूरा होने की पुष्टि नहीं करता।"
            )
        else:
            ans = (
                f"{t(lang, 'hg_rules_note')} Confirmed pledges count 100% and unconfirmed pledges count 50%. "
                f"Current weighted active pledges: {format_rupees(summary['pledges_weighted_paise'])}. "
                "Note: a UPI QR code only opens/initiates payment—it never verifies payment completion."
            )
        return AssistantReply(answer=ans, matched_topic="help_group", is_known=True)

    # 8. Welfare Schemes
    if re.search(
        r"(scheme|eshram|e-shram|bocw|pmjjby|pmsby|svanidhi|welfare|ಯೋಜನೆ|योजना|ई-श्रम)",
        lower,
    ) or re.search(r"(ಯೋಜನೆ|योजना)", raw):
        if lang == "kn":
            ans = (
                "ಸಾಧನ → ಕಲ್ಯಾಣ ಯೋಜನೆಗಳಲ್ಲಿ e-Shram, BOCW, PMJJBY/PMSBY ಮತ್ತು PM SVANidhi ಮಾದರಿ ಮಾರ್ಗದರ್ಶಿ ಇದೆ. "
                "ದಯವಿಟ್ಟು ಅರ್ಜಿ ಸಲ್ಲಿಸುವ ಮೊದಲು ಅಧಿಕೃತ ಪೋರ್ಟಲ್‌ನಲ್ಲಿ ಪ್ರಸ್ತುತ ಅರ್ಹತೆಯನ್ನು ಪರಿಶೀಲಿಸಿ."
            )
        elif lang == "hi":
            ans = (
                "औज़ार → कल्याण योजनाओं में e-Shram, BOCW, PMJJBY/PMSBY और PM SVANidhi की नमूना जानकारी है। "
                "आवेदन करने से पहले आधिकारिक पोर्टल पर ताज़ा पात्रता ज़रूर जांचें।"
            )
        else:
            ans = (
                "Open Help & Tools -> Schemes to view sample guidance and document checklists for "
                "e-Shram, BOCW, PMJJBY, PMSBY, and PM SVANidhi. These are sample checklists only—"
                "always verify current eligibility and rules on the official government portals."
            )
        return AssistantReply(answer=ans, matched_topic="schemes", is_known=True)

    # 9. Backup / privacy / PDF
    if re.search(
        r"(backup|export|restore|pdf|report|privacy|safe|ಬ್ಯಾಕಪ್|ಸುರಕ್ಷಿತ|बैकअप|सुरक्षित|पीडीएफ)",
        lower,
    ) or re.search(r"(ಬ್ಯಾಕಪ್|ಬ್ಯಾಕ್|बैकअप)", raw):
        return AssistantReply(answer=t(lang, "faq_a7"), matched_topic="backup_privacy", is_known=True)

    return AssistantReply(answer=_unknown_reply(lang), matched_topic="unknown", is_known=False)
