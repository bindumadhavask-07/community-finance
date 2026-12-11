/**
 * Shared self-test suite used BOTH by Vitest (CLI) and Settings -> "Run self-tests" (browser).
 */

import {
  appendHelpLogEntry,
  buildDedupeKey,
  computeBadDayCoverDays,
  computeBalances,
  computeCashCountDifference,
  computeCoverSnapshot,
  computeGoodDaySetAside,
  computeLenderCheck,
  computeSafeToSpendToday,
  computeWageClaimOwed,
  findDuplicateTransaction,
  getCoverStatus,
  verifyHelpLogChain,
} from './calculations';
import { createEmptyState, Obligation, Transaction, WageClaim } from './models';
import { buildDemoWorkerState } from './demoData';
import {
  detectVoiceYesNo,
  extractAmountFromSpeech,
  parseEntryLocally,
  parseWageLocally,
} from './voiceParser';

export interface SelfTestResult {
  id: string;
  name: string;
  passed: boolean;
  detail: string;
}

export function runAllSelfTests(): SelfTestResult[] {
  const results: SelfTestResult[] = [];
  const refDate = '2026-06-15';

  // 1. Cover with zero income
  {
    const available = 130000; // ₹1,300
    const dailyEssential = 26000; // ₹260/day
    const cover = computeBadDayCoverDays(available, dailyEssential, [], refDate);
    const passed = cover === 5;
    results.push({
      id: 'cover_zero_income',
      name: 'Cover with zero income (₹1,300 / ₹260 = 5 days)',
      passed,
      detail: `Expected 5 days, got ${cover} days`,
    });
  }

  // 2. Cover with a dated bill
  {
    const available = 174000; // ₹1,740 (₹640 cash + ₹1,100 UPI)
    const dailyEssential = 26000; // ₹260/day
    const obligations: Obligation[] = [
      {
        id: 'ob_elec',
        title: 'Electricity',
        amount: 30000, // ₹300
        dueDate: '2026-06-20', // due in 5 days
        recurrence: 'once',
        isEssential: true,
        paid: false,
      },
    ];
    // Day 5: 1740 - 1300 - 300 = 140 >= 0; Day 6: 1740 - 1560 - 300 = -120 < 0
    const cover = computeBadDayCoverDays(available, dailyEssential, obligations, refDate);
    const passed = cover === 5;
    results.push({
      id: 'cover_dated_bill',
      name: 'Cover with dated bill (₹1,740, ₹260/day, ₹300 due in 5d = 5 days)',
      passed,
      detail: `Expected 5 days, got ${cover} days`,
    });
  }

  // 3. Safe-to-spend with negative surplus
  {
    const available = 174000; // ₹1,740
    const dailyEssential = 26000; // ₹260/day
    // (7 + 3) * 260 = ₹2,600 > ₹1,740 => surplus < 0 => essentials only
    const res = computeSafeToSpendToday(available, dailyEssential, [], refDate, 3);
    const passed = res.essentialsOnly === true && res.surplus < 0;
    results.push({
      id: 'safe_spend_negative_surplus',
      name: 'Safe-to-spend flags essentials only when surplus < 0',
      passed,
      detail: `essentialsOnly=${res.essentialsOnly}, surplus=₹${Math.round(res.surplus / 100)}`,
    });
  }

  // 4. Never green on first estimate
  {
    const status = getCoverStatus(15, 7, true);
    const statusAfter7Days = getCoverStatus(15, 7, false);
    const passed = status !== 'okay' && status === 'careful' && statusAfter7Days === 'okay';
    results.push({
      id: 'never_green_first_estimate',
      name: 'Never green on first estimate (capped to amber Careful)',
      passed,
      detail: `firstEstimate=${status}, established=${statusAfter7Days}`,
    });
  }

  // 5. Good-Day Set-Aside rule
  {
    // today ₹900, median ₹500 -> 900 > 1.25*500 (625), cover 4 < 7
    // 50% of (900 - 500) = ₹200 (20000 paise)
    const sug = computeGoodDaySetAside(90000, 50000, 4, 7, 0);
    // When cover >= target, no suggestion
    const noSug = computeGoodDaySetAside(90000, 50000, 8, 7, 0);
    const passed = sug !== null && sug.suggestedAmount === 20000 && noSug === null;
    results.push({
      id: 'set_aside_rule',
      name: 'Good-Day Set-Aside (₹900 vs ₹500 median -> ₹200 suggestion)',
      passed,
      detail: `suggested=₹${sug ? sug.suggestedAmount / 100 : 0}, atTarget=${noSug === null ? 'none' : 'unexpected'}`,
    });
  }

  // 6. Evening Cash Count difference and adjustment
  {
    const state = createEmptyState();
    state.accounts[0].openingBalance = 100000; // ₹1,000 expected cash
    const counted = 82000; // ₹820 counted
    const diff = computeCashCountDifference(100000, counted);
    const adjTx: Transaction = {
      id: 'tx_adj',
      occurredAt: `${refDate}T19:00:00.000Z`,
      type: 'adjustment',
      amount: diff.adjustmentAmount,
      accountId: 'acc_cash',
      categoryId: 'other',
      isEssential: false,
      note: 'Cash count',
      entryMethod: 'cashcount',
      dedupeKey: 'adj',
    };
    const afterBal = computeBalances(state.accounts, [adjTx], refDate);
    const passed =
      diff.difference === 18000 &&
      diff.direction === 'unaccounted' &&
      afterBal.cash === counted;
    results.push({
      id: 'cash_count_adjustment',
      name: 'Cash count difference (+₹180) and adjustment brings cash to ₹820',
      passed,
      detail: `diff=₹${diff.difference / 100}, postCash=₹${afterBal.cash / 100}`,
    });
  }

  // 7. Duplicate guard
  {
    const baseTx: Transaction = {
      id: 'tx_1',
      occurredAt: '2026-06-15T10:00:00.000Z',
      type: 'expense',
      amount: 12000,
      accountId: 'acc_cash',
      categoryId: 'food',
      isEssential: true,
      note: 'Tea and lunch',
      entryMethod: 'tap',
      dedupeKey: buildDedupeKey('expense', 'acc_cash', 12000, 'Tea and lunch'),
    };
    const dupWithin2Min = findDuplicateTransaction([baseTx], {
      type: 'expense',
      accountId: 'acc_cash',
      amount: 12000,
      note: 'tea and lunch',
      occurredAt: '2026-06-15T10:01:30.000Z',
    });
    const dupWithin10MinDiffAcc = findDuplicateTransaction([baseTx], {
      type: 'expense',
      accountId: 'acc_upi',
      amount: 12000,
      note: 'Tea and lunch',
      occurredAt: '2026-06-15T10:08:00.000Z',
    });
    const notDupAfter15Min = findDuplicateTransaction([baseTx], {
      type: 'expense',
      accountId: 'acc_cash',
      amount: 12000,
      note: 'Tea and lunch',
      occurredAt: '2026-06-15T10:15:00.000Z',
    });
    const passed = dupWithin2Min !== null && dupWithin10MinDiffAcc !== null && notDupAfter15Min === null;
    results.push({
      id: 'duplicate_guard',
      name: 'Duplicate guard (2 min exact, 10 min amount+note, clear after 15 min)',
      passed,
      detail: `2m=${!!dupWithin2Min}, 10m=${!!dupWithin10MinDiffAcc}, 15m=${!!notDupAfter15Min}`,
    });
  }

  // 8. Wages owed arithmetic
  {
    const claim: WageClaim = {
      id: 'wc_1',
      employerName: 'Contractor',
      ratePerDay: 60000, // ₹600
      daysWorked: ['2026-06-01', '2026-06-02', '2026-06-03', '2026-06-04', '2026-06-05', '2026-06-06'],
      advances: [{ date: '2026-06-03', amount: 100000 }], // ₹1,000
      payments: [],
      status: 'open',
    };
    const res = computeWageClaimOwed(claim);
    // 6 * 600 - 1000 = ₹2,600 (260000 paise)
    const overpaidClaim: WageClaim = {
      ...claim,
      payments: [{ date: '2026-06-07', amount: 500000 }],
    };
    const overpaidRes = computeWageClaimOwed(overpaidClaim);
    const passed = res.owed === 260000 && overpaidRes.owed === 0;
    results.push({
      id: 'wages_owed_arithmetic',
      name: 'Wages owed (6d × ₹600 − ₹1,000 = ₹2,600; never below 0)',
      passed,
      detail: `owed=₹${res.owed / 100}, floor=₹${overpaidRes.owed / 100}`,
    });
  }

  // 9. Lender IRR (repay ₹1,100 on ₹1,000 after 30 days ≈ 10%/mo, ≈ 214%/yr compounded)
  {
    const state = createEmptyState();
    state.accounts[0].openingBalance = 200000;
    const res = computeLenderCheck(
      {
        mode: 'lump_sum',
        principalPaise: 100000, // ₹1,000
        upfrontDeductionPaise: 0,
        repayPaise: 110000, // ₹1,100
        lumpDurationCount: 30,
        lumpDurationUnit: 'day',
      },
      state,
      refDate
    );
    const monthlyOk = Math.abs(res.monthlyRatePct - 10) < 0.2;
    const yearlyOk = res.yearlyRatePct >= 210 && res.yearlyRatePct <= 220;
    const passed = res.valid && monthlyOk && yearlyOk && res.isVeryHigh;
    results.push({
      id: 'lender_irr_compounded',
      name: 'Lender IRR (₹1,100 on ₹1,000 in 30d ≈ 10%/mo, ~214%/yr)',
      passed,
      detail: `monthly=${res.monthlyRatePct.toFixed(1)}%, yearly=${res.yearlyRatePct.toFixed(1)}%, veryHigh=${res.isVeryHigh}`,
    });
  }

  // 10. Help Group SHA-256 hash chain verification
  {
    let log = appendHelpLogEntry([], 'CREATE_REQUEST', { amount: 50000 }, '2026-06-15T09:00:00.000Z');
    log = appendHelpLogEntry(log, 'ADD_PLEDGE', { amount: 25000 }, '2026-06-15T10:00:00.000Z');
    const cleanCheck = verifyHelpLogChain(log);
    const tampered = log.map((e, i) => (i === 0 ? { ...e, payload: '{"amount":99999}' } : e));
    const tamperCheck = verifyHelpLogChain(tampered);
    const passed = cleanCheck.valid && !tamperCheck.valid && tamperCheck.brokenAtSeq === 1;
    results.push({
      id: 'help_group_hash_chain',
      name: 'Help Group SHA-256 append-only log verification catches tampering',
      passed,
      detail: `clean=${cleanCheck.valid}, tamperedCaught=${!tamperCheck.valid}`,
    });
  }

  // 11. First estimate snapshot check (fewer than 7 days uses startingDailyEssential)
  {
    const state = createEmptyState({ startingDailyEssential: 25000 });
    state.accounts[0].openingBalance = 250000; // ₹2,500 -> 10 days
    const snap = computeCoverSnapshot(state, refDate);
    const passed =
      snap.isFirstEstimate === true &&
      snap.coverDays === 10 &&
      snap.status === 'careful'; // never green on first estimate
    results.push({
      id: 'snapshot_first_estimate',
      name: 'Snapshot uses startingDailyEssential & blocks green under 7 days',
      passed,
      detail: `cover=${snap.coverDays}d, status=${snap.status}, firstEstimate=${snap.isFirstEstimate}`,
    });
  }

  // 12. Demo worker calibration (₹640 cash, ₹1,100 UPI, 5-day amber cover, ₹2,600 wages owed)
  {
    const demo = buildDemoWorkerState('en', 'normal', refDate);
    const snap = computeCoverSnapshot(demo, refDate);
    const claimOwed = computeWageClaimOwed(demo.wageClaims[0]).owed;
    const passed =
      snap.balances.cash === 64000 &&
      snap.balances.upi === 110000 &&
      snap.dailyEssential === 26000 &&
      snap.coverDays === 5 &&
      snap.status === 'careful' &&
      claimOwed === 260000;
    results.push({
      id: 'demo_worker_calibration',
      name: 'Demo worker ends at ₹640 cash, ₹1,100 UPI, 5d amber cover, ₹2,600 owed',
      passed,
      detail: `cash=₹${snap.balances.cash / 100}, upi=₹${snap.balances.upi / 100}, E=₹${snap.dailyEssential / 100}, cover=${snap.coverDays}d (${snap.status}), owed=₹${claimOwed / 100}`,
    });
  }

  // 13. Voice parser: multilingual spoken numbers & yes/no confirmation
  {
    const n1 = extractAmountFromSpeech('spent five hundred on food');
    const n2 = extractAmountFromSpeech('ಊಟಕ್ಕೆ ಐನೂರು ರೂಪಾಯಿ ಖರ್ಚು');
    const n3 = extractAmountFromSpeech('पाँच सौ रुपये खाने पर');
    const n4 = extractAmountFromSpeech('paanch sau khana cash');
    const n5 = extractAmountFromSpeech('earned do hazaar upi');
    const n6 = extractAmountFromSpeech('dedh sau auto');
    const parsed = parseEntryLocally('paanch sau khana cash');
    const yesNoOk =
      detectVoiceYesNo('haudu') === 'yes' &&
      detectVoiceYesNo('illa') === 'no' &&
      detectVoiceYesNo('haan') === 'yes' &&
      detectVoiceYesNo('nahin') === 'no';
    const passed =
      n1 === 500 &&
      n2 === 500 &&
      n3 === 500 &&
      n4 === 500 &&
      n5 === 2000 &&
      n6 === 150 &&
      parsed.amount === 500 &&
      parsed.category === 'food' &&
      parsed.pot === 'cash' &&
      yesNoOk;
    results.push({
      id: 'voice_parser_multilingual',
      name: 'Voice parser handles EN/KN/HI/Hinglish numbers (500, 2000, 150) & yes/no',
      passed,
      detail: `en=${n1}, kn=${n2}, hi=${n3}, hinglish=${n4}/${n5}/${n6}, yesNo=${yesNoOk}`,
    });
  }

  // 14. Voice wage record extraction
  {
    const wage = parseWageLocally('Ramesh 5 days 600 per day 500 advance');
    const passed =
      wage.employerName === 'Ramesh' &&
      wage.daysWorked === 5 &&
      wage.ratePerDay === 600 &&
      wage.advanceTaken === 500;
    results.push({
      id: 'voice_wage_extraction',
      name: 'Voice wage fill extracts employer, days, rate, and advance',
      passed,
      detail: `employer=${wage.employerName}, days=${wage.daysWorked}, rate=${wage.ratePerDay}, adv=${wage.advanceTaken}`,
    });
  }

  return results;
}
