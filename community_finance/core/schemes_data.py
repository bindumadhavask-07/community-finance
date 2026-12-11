"""Sample worker welfare schemes reference list (DEMO DATA).

Document checklists list document NAMES ONLY (never collects ID numbers or photos).
Zero payout promises.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import List


@dataclass(frozen=True)
class SchemeItem:
    id: str
    title_key: str
    who_key: str
    what_key: str
    official_portal_label: str
    document_names_keys: List[str]


DEMO_WORKER_SCHEMES: List[SchemeItem] = [
    SchemeItem(
        id="eshram",
        title_key="scheme_eshram_title",
        who_key="scheme_eshram_who",
        what_key="scheme_eshram_what",
        official_portal_label="eshram.gov.in",
        document_names_keys=["doc_id_card", "doc_bank_passbook", "doc_mobile_linked"],
    ),
    SchemeItem(
        id="bocw",
        title_key="scheme_bocw_title",
        who_key="scheme_bocw_who",
        what_key="scheme_bocw_what",
        official_portal_label="State Labour / BOCW Welfare Board",
        document_names_keys=[
            "doc_id_card",
            "doc_work_90_days",
            "doc_bank_passbook",
            "doc_passport_photo_ref",
        ],
    ),
    SchemeItem(
        id="pmjjby_pmsby",
        title_key="scheme_insurance_title",
        who_key="scheme_insurance_who",
        what_key="scheme_insurance_what",
        official_portal_label="jansuraksha.gov.in",
        document_names_keys=["doc_bank_passbook", "doc_id_card", "doc_nominee_name"],
    ),
    SchemeItem(
        id="pmsvanidhi",
        title_key="scheme_vendor_title",
        who_key="scheme_vendor_who",
        what_key="scheme_vendor_what",
        official_portal_label="pmsvanidhi.mohua.gov.in",
        document_names_keys=["doc_vending_cert", "doc_id_card", "doc_bank_passbook"],
    ),
]
