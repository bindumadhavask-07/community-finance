/**
 * Sample worker welfare schemes reference list.
 * Clearly marked DEMO DATA — verify on official site.
 * Document checklists list document NAMES ONLY (never collects numbers or images).
 * Zero payout promises.
 */

export interface SchemeItem {
  id: string;
  titleKey: string;
  whoKey: string;
  whatKey: string;
  officialPortalLabel: string;
  documentNamesKeys: string[];
}

export const DEMO_WORKER_SCHEMES: SchemeItem[] = [
  {
    id: 'eshram',
    titleKey: 'scheme_eshram_title',
    whoKey: 'scheme_eshram_who',
    whatKey: 'scheme_eshram_what',
    officialPortalLabel: 'eshram.gov.in',
    documentNamesKeys: ['doc_id_card', 'doc_bank_passbook', 'doc_mobile_linked'],
  },
  {
    id: 'bocw',
    titleKey: 'scheme_bocw_title',
    whoKey: 'scheme_bocw_who',
    whatKey: 'scheme_bocw_what',
    officialPortalLabel: 'State Labour / BOCW Welfare Board',
    documentNamesKeys: ['doc_id_card', 'doc_work_90_days', 'doc_bank_passbook', 'doc_passport_photo_ref'],
  },
  {
    id: 'pmjjby_pmsby',
    titleKey: 'scheme_insurance_title',
    whoKey: 'scheme_insurance_who',
    whatKey: 'scheme_insurance_what',
    officialPortalLabel: 'jansuraksha.gov.in',
    documentNamesKeys: ['doc_bank_passbook', 'doc_id_card', 'doc_nominee_name'],
  },
  {
    id: 'pmsvanidhi',
    titleKey: 'scheme_vendor_title',
    whoKey: 'scheme_vendor_who',
    whatKey: 'scheme_vendor_what',
    officialPortalLabel: 'pmsvanidhi.mohua.gov.in',
    documentNamesKeys: ['doc_vending_cert', 'doc_id_card', 'doc_bank_passbook'],
  },
];
