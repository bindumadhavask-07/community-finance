/**
 * Pure TypeScript calculation engine for Community Finance.
 * Zero UI / React / DOM imports. All money values are integer paise (100 paise = ₹1).
 */

import { sha256Hex } from './hash';
import {
  Account,
  AppState,
  CashCount,
  DayLog,
  ExpectedIncome,
  ExpenseSplit,
  HelpLogEntry,
  HelpPledge,
  Obligation,
  ReserveMove,
  Settings,
  Transaction,
  WageClaim,
} from './models';

export const PAISE_PER_RUPEE = 100;

export function toDateStr(date: Date): string {
  const y = date.getFullYear();
  const m = String(date.getMonth() + 1).padStart(2, '0');
  const d = String(date.getDate()).padStart(2, '0');
  return `${y}-${m}-${d}`;
}

export function isoToDateStr(iso: string): string {
  if (/^\d{4}-\d{2}-\d{2}$/.test(iso)) return iso;
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso.slice(0, 10);
  return toDateStr(d);
}

export function parseDateUTC(dateStr: string): Date {
  const [y, m, d] = dateStr.split('-').map(Number);
  return new Date(Date.UTC(y, (m || 1) - 1, d || 1));
}

export function addDays(dateStr: string, deltaDays: number): string {
  const dt = parseDateUTC(dateStr);
  dt.setUTCDate(dt.getUTCDate() + deltaDays);
  const y = dt.getUTCFullYear();
  const m = String(dt.getUTCMonth() + 1).padStart(2, '0');
  const d = String(dt.getUTCDate()).padStart(2, '0');
  return `${y}-${m}-${d}`;
}

export function addMonths(dateStr: string, deltaMonths: number): string {
  const dt = parseDateUTC(dateStr);
  const day = dt.getUTCDate();
  dt.setUTCDate(1);
  dt.setUTCMonth(dt.getUTCMonth() + deltaMonths);
  const lastDay = new Date(Date.UTC(dt.getUTCFullYear(), dt.getUTCMonth() + 1, 0)).getUTCDate();
  dt.setUTCDate(Math.min(day, lastDay));
  const y = dt.getUTCFullYear();
  const m = String(dt.getUTCMonth() + 1).padStart(2, '0');
  const d = String(dt.getUTCDate()).padStart(2, '0');
  return `${y}-${m}-${d}`;
}

export function diffDays(fromDateStr: string, toDateStrVal: string): number {
  const a = parseDateUTC(fromDateStr).getTime();
  const b = parseDateUTC(toDateStrVal).getTime();
  return Math.round((b - a) / 86_400_000);
}

export function getWeekdayIndex(dateStr: string): number {
  return parseDateUTC(dateStr).getUTCDay(); // 0=Sun..6=Sat
}

export function getMonthNumber(dateStr: string): number {
  return parseDateUTC(dateStr).getUTCMonth() + 1; // 1..12
}

export function percentile(values: number[], p: number): number {
  if (values.length === 0) return 0;
  const sorted = [...values].sort((a, b) => a - b);
  if (sorted.length === 1) return sorted[0];
  const idx = (sorted.length - 1) * p;
  const lo = Math.floor(idx);
  const hi = Math.ceil(idx);
  if (lo === hi) return sorted[lo];
  const weight = idx - lo;
  return Math.round(sorted[lo] * (1 - weight) + sorted[hi] * weight);
}

export function median(values: number[]): number {
  return percentile(values, 0.5);
}

export interface BalanceSummary {
  byAccount: Record<string, number>;
  cash: number;
  upi: number;
  bank: number;
  totalA: number;
}

export function computeBalances(
  accounts: Account[],
  transactions: Transaction[],
  asOfDate?: string
): BalanceSummary {
  const byAccount: Record<string, number> = {};
  for (const acc of accounts) {
    byAccount[acc.id] = acc.openingBalance;
  }
  for (const tx of transactions) {
    if (asOfDate && isoToDateStr(tx.occurredAt) > asOfDate) continue;
    if (!(tx.accountId in byAccount)) byAccount[tx.accountId] = 0;
    if (tx.type === 'income') {
      byAccount[tx.accountId] += tx.amount;
    } else if (tx.type === 'expense') {
      byAccount[tx.accountId] -= tx.amount;
    } else if (tx.type === 'adjustment') {
      byAccount[tx.accountId] += tx.amount;
    }
  }

  let cash = 0;
  let upi = 0;
  let bank = 0;
  for (const acc of accounts) {
    const bal = byAccount[acc.id] ?? 0;
    if (acc.type === 'cash') cash += bal;
    else if (acc.type === 'upi') upi += bal;
    else bank += bal;
  }

  return {
    byAccount,
    cash,
    upi,
    bank,
    totalA: cash + upi + bank,
  };
}

export interface DailyEssentialResult {
  dailyEssential: number; // integer paise
  isFirstEstimate: boolean;
  daysWithData: number;
  windowValues: number[];
}

export function computeDailyEssentialSpend(
  transactions: Transaction[],
  dayLogs: DayLog[],
  startingDailyEssential: number,
  referenceDate: string
): DailyEssentialResult {
  const activeDates = new Set<string>();
  for (const tx of transactions) {
    const d = isoToDateStr(tx.occurredAt);
    if (d <= referenceDate) activeDates.add(d);
  }
  for (const log of dayLogs) {
    if (log.date <= referenceDate && log.status !== 'unknown') {
      activeDates.add(log.date);
    }
  }

  const daysWithData = activeDates.size;
  if (daysWithData < 7) {
    return {
      dailyEssential: Math.max(0, Math.round(startingDailyEssential)),
      isFirstEstimate: true,
      daysWithData,
      windowValues: [],
    };
  }

  const dailyTotals = new Map<string, number>();
  for (let i = 0; i < 14; i++) {
    dailyTotals.set(addDays(referenceDate, -i), 0);
  }

  for (const tx of transactions) {
    if (tx.type !== 'expense' || !tx.isEssential) continue;
    const d = isoToDateStr(tx.occurredAt);
    if (dailyTotals.has(d)) {
      dailyTotals.set(d, (dailyTotals.get(d) ?? 0) + tx.amount);
    }
  }

  const windowValues = Array.from(dailyTotals.values());
  const med = median(windowValues);

  return {
    dailyEssential: med,
    isFirstEstimate: false,
    daysWithData,
    windowValues,
  };
}

export interface IncomeStats {
  medianI: number;
  p25: number;
  p75: number;
  todayIncome: number;
}

export function computeIncomeStats(
  transactions: Transaction[],
  referenceDate: string
): IncomeStats {
  const dailyTotals = new Map<string, number>();
  for (let i = 0; i < 28; i++) {
    dailyTotals.set(addDays(referenceDate, -i), 0);
  }

  let todayIncome = 0;
  for (const tx of transactions) {
    if (tx.type !== 'income') continue;
    const d = isoToDateStr(tx.occurredAt);
    if (d === referenceDate) todayIncome += tx.amount;
    if (dailyTotals.has(d)) {
      dailyTotals.set(d, (dailyTotals.get(d) ?? 0) + tx.amount);
    }
  }

  const values = Array.from(dailyTotals.values());
  return {
    medianI: median(values),
    p25: percentile(values, 0.25),
    p75: percentile(values, 0.75),
    todayIncome,
  };
}

/**
 * D(t) = essential obligations due on or before day t (relative to referenceDate).
 */
export function computeObligationsDueByDay(
  obligations: Obligation[],
  referenceDate: string,
  tDays: number
): number {
  const horizonDate = addDays(referenceDate, tDays);
  let total = 0;

  for (const ob of obligations) {
    if (!ob.isEssential || ob.paid) continue;
    if (ob.dueDate > horizonDate) continue;

    if (ob.recurrence === 'once') {
      total += ob.amount;
    } else if (ob.recurrence === 'weekly') {
      let curr = ob.dueDate;
      let guard = 0;
      while (curr <= horizonDate && guard < 104) {
        total += ob.amount;
        curr = addDays(curr, 7);
        guard++;
      }
    } else if (ob.recurrence === 'monthly') {
      let curr = ob.dueDate;
      let guard = 0;
      while (curr <= horizonDate && guard < 24) {
        total += ob.amount;
        curr = addMonths(curr, 1);
        guard++;
      }
    }
  }

  return total;
}

/**
 * Bad-Day Cover = largest whole t >= 0 with A - t*E - D(t) >= 0 (zero income).
 */
export function computeBadDayCoverDays(
  availablePaise: number,
  dailyEssentialPaise: number,
  obligations: Obligation[],
  referenceDate: string,
  maxDays = 365
): number {
  const d0 = computeObligationsDueByDay(obligations, referenceDate, 0);
  if (availablePaise - d0 < 0) return 0;

  // If E is 0, avoid infinite cover by capping at maxDays while still respecting D(t)
  let best = 0;
  for (let t = 0; t <= maxDays; t++) {
    const dt = computeObligationsDueByDay(obligations, referenceDate, t);
    if (availablePaise - t * dailyEssentialPaise - dt >= 0) {
      best = t;
    } else {
      break;
    }
  }
  return best;
}

export type CoverStatus = 'low' | 'careful' | 'okay';

export function getEffectiveCoverTarget(settings: Settings, referenceDate: string): {
  targetDays: number;
  isLeanMonth: boolean;
} {
  const month = getMonthNumber(referenceDate);
  const isLeanMonth = settings.leanMonths.includes(month);
  const targetDays = settings.coverTargetDays + (isLeanMonth ? 3 : 0);
  return { targetDays, isLeanMonth };
}

/**
 * Cover label:
 * - under 3 days -> red "low"
 * - 3 to target-1 -> amber "careful"
 * - at or above target -> green "okay", NEVER green on "first estimate"
 */
export function getCoverStatus(
  coverDays: number,
  targetDays: number,
  isFirstEstimate: boolean
): CoverStatus {
  if (coverDays < 3) return 'low';
  if (coverDays >= targetDays && !isFirstEstimate) return 'okay';
  return 'careful';
}

export interface SafeToSpendResult {
  surplus: number; // integer paise
  safeToday: number; // integer paise
  essentialsOnly: boolean;
  d7: number;
  reserveBuffer: number;
}

export function computeSafeToSpendToday(
  availablePaise: number,
  dailyEssentialPaise: number,
  obligations: Obligation[],
  referenceDate: string,
  reserveTargetDays = 3
): SafeToSpendResult {
  const d7 = computeObligationsDueByDay(obligations, referenceDate, 7);
  const reserveBuffer = (7 + reserveTargetDays) * dailyEssentialPaise;
  const surplus = availablePaise - d7 - reserveBuffer;
  if (surplus < 0) {
    return {
      surplus,
      safeToday: dailyEssentialPaise,
      essentialsOnly: true,
      d7,
      reserveBuffer,
    };
  }
  return {
    surplus,
    safeToday: dailyEssentialPaise + Math.floor(surplus / 7),
    essentialsOnly: false,
    d7,
    reserveBuffer,
  };
}

export interface GoodDaySetAsideSuggestion {
  suggestedAmount: number; // integer paise, rounded to ₹10 (1000 paise)
  todayIncome: number;
  medianI: number;
}

export function computeGoodDaySetAside(
  todayIncome: number,
  medianI: number,
  coverDays: number,
  targetDays: number,
  alreadySetAsideToday = 0
): GoodDaySetAsideSuggestion | null {
  if (medianI <= 0) return null;
  if (todayIncome <= 1.25 * medianI) return null;
  if (coverDays >= targetDays) return null;

  const raw = 0.5 * (todayIncome - medianI);
  const roundedTo10Rs = Math.round(raw / 1000) * 1000;
  const remaining = roundedTo10Rs - alreadySetAsideToday;
  if (remaining < 1000) return null;

  return {
    suggestedAmount: remaining,
    todayIncome,
    medianI,
  };
}

export interface CashCountDiffResult {
  difference: number; // expected - counted
  adjustmentAmount: number; // counted - expected
  direction: 'unaccounted' | 'extra' | 'match';
}

export function computeCashCountDifference(
  expectedCashPaise: number,
  countedCashPaise: number
): CashCountDiffResult {
  const difference = expectedCashPaise - countedCashPaise;
  const adjustmentAmount = countedCashPaise - expectedCashPaise;
  let direction: 'unaccounted' | 'extra' | 'match' = 'match';
  if (difference > 0) direction = 'unaccounted';
  else if (difference < 0) direction = 'extra';
  return { difference, adjustmentAmount, direction };
}

export function normalizeNote(note: string): string {
  return note.trim().toLowerCase().replace(/\s+/g, ' ');
}

export function buildDedupeKey(
  type: Transaction['type'],
  accountId: string,
  amount: number,
  note: string
): string {
  return `${type}|${accountId}|${amount}|${normalizeNote(note)}`;
}

/**
 * Duplicate guard:
 * - same type + account + amount + note within 2 minutes, OR
 * - same amount + note within 10 minutes.
 */
export function findDuplicateTransaction(
  existing: Transaction[],
  candidate: Pick<Transaction, 'type' | 'accountId' | 'amount' | 'note' | 'occurredAt'>
): Transaction | null {
  const candTime = new Date(candidate.occurredAt).getTime();
  const candNote = normalizeNote(candidate.note);

  for (let i = existing.length - 1; i >= 0; i--) {
    const tx = existing[i];
    const txTime = new Date(tx.occurredAt).getTime();
    const diffMs = Math.abs(candTime - txTime);
    const txNote = normalizeNote(tx.note);

    const sameAmountAndNote = tx.amount === candidate.amount && txNote === candNote;
    if (!sameAmountAndNote) continue;

    if (
      diffMs <= 2 * 60 * 1000 &&
      tx.type === candidate.type &&
      tx.accountId === candidate.accountId
    ) {
      return tx;
    }

    if (diffMs <= 10 * 60 * 1000) {
      return tx;
    }
  }
  return null;
}

export interface WageClaimTotals {
  grossEarned: number;
  totalAdvances: number;
  totalPayments: number;
  owed: number; // never below 0
}

export function computeWageClaimOwed(claim: WageClaim): WageClaimTotals {
  const grossEarned = claim.daysWorked.length * claim.ratePerDay;
  const totalAdvances = claim.advances.reduce((s, a) => s + a.amount, 0);
  const totalPayments = claim.payments.reduce((s, p) => s + p.amount, 0);
  const owed = Math.max(0, grossEarned - totalAdvances - totalPayments);
  return { grossEarned, totalAdvances, totalPayments, owed };
}

export function computePromisedWagesAdjustment(
  wageClaims: WageClaim[],
  referenceDate: string,
  includePromisedWagesInCover: boolean
): number {
  if (!includePromisedWagesInCover) return 0;
  let extra = 0;
  for (const claim of wageClaims) {
    if (claim.status !== 'open') continue;
    if (!claim.promisedDate || claim.promisedDate > referenceDate) continue;
    const { owed } = computeWageClaimOwed(claim);
    extra += Math.floor(owed * 0.5);
  }
  return extra;
}

export interface CoverSnapshot {
  balances: BalanceSummary;
  effectiveAvailable: number;
  promisedWagesCredit: number;
  dailyEssential: number;
  isFirstEstimate: boolean;
  daysWithData: number;
  incomeStats: IncomeStats;
  coverDays: number;
  targetDays: number;
  isLeanMonth: boolean;
  status: CoverStatus;
  safeToSpend: SafeToSpendResult;
  goodDaySetAside: GoodDaySetAsideSuggestion | null;
  totalReservedLabel: number;
  obligationsDue7Days: number;
}

export function computeCoverSnapshot(state: AppState, referenceDate: string): CoverSnapshot {
  const balances = computeBalances(state.accounts, state.transactions, referenceDate);
  const promisedWagesCredit = computePromisedWagesAdjustment(
    state.wageClaims,
    referenceDate,
    state.settings.includePromisedWagesInCover
  );
  const effectiveAvailable = balances.totalA + promisedWagesCredit;

  const essentialInfo = computeDailyEssentialSpend(
    state.transactions,
    state.dayLogs,
    state.settings.startingDailyEssential,
    referenceDate
  );

  // If E=0 after 7+ days, keep E=0 for display, but if startingDailyEssential > 0 and no essential tx at all, guard carefully.
  const effectiveE = essentialInfo.dailyEssential;
  const incomeStats = computeIncomeStats(state.transactions, referenceDate);
  const { targetDays, isLeanMonth } = getEffectiveCoverTarget(state.settings, referenceDate);

  const coverDays = computeBadDayCoverDays(
    effectiveAvailable,
    effectiveE,
    state.obligations,
    referenceDate
  );
  const status = getCoverStatus(coverDays, targetDays, essentialInfo.isFirstEstimate);
  const safeToSpend = computeSafeToSpendToday(
    effectiveAvailable,
    effectiveE,
    state.obligations,
    referenceDate,
    state.settings.reserveTargetDays
  );

  const alreadySetAsideToday = state.reserveMoves
    .filter((r) => r.date === referenceDate)
    .reduce((sum, r) => sum + r.amount, 0);

  const goodDaySetAside = computeGoodDaySetAside(
    incomeStats.todayIncome,
    incomeStats.medianI,
    coverDays,
    targetDays,
    alreadySetAsideToday
  );

  const totalReservedLabel = state.reserveMoves.reduce((sum, r) => sum + r.amount, 0);

  return {
    balances,
    effectiveAvailable,
    promisedWagesCredit,
    dailyEssential: effectiveE,
    isFirstEstimate: essentialInfo.isFirstEstimate,
    daysWithData: essentialInfo.daysWithData,
    incomeStats,
    coverDays,
    targetDays,
    isLeanMonth,
    status,
    safeToSpend,
    goodDaySetAside,
    totalReservedLabel,
    obligationsDue7Days: safeToSpend.d7,
  };
}

export function computeCoverDeltaForExtraCash(
  state: AppState,
  referenceDate: string,
  extraAmountPaise: number
): { beforeDays: number; afterDays: number; deltaDays: number } {
  const snap = computeCoverSnapshot(state, referenceDate);
  const afterDays = computeBadDayCoverDays(
    snap.effectiveAvailable + extraAmountPaise,
    snap.dailyEssential,
    state.obligations,
    referenceDate
  );
  return {
    beforeDays: snap.coverDays,
    afterDays,
    deltaDays: afterDays - snap.coverDays,
  };
}

export function computeCoverImpactForExpense(
  state: AppState,
  referenceDate: string,
  expenseAmountPaise: number
): { beforeDays: number; afterDays: number } {
  const snap = computeCoverSnapshot(state, referenceDate);
  const afterDays = computeBadDayCoverDays(
    snap.effectiveAvailable - expenseAmountPaise,
    snap.dailyEssential,
    state.obligations,
    referenceDate
  );
  return { beforeDays: snap.coverDays, afterDays };
}

export function computeCoverImpactForObligations(
  state: AppState,
  referenceDate: string,
  additionalObligations: Obligation[]
): { beforeDays: number; afterDays: number } {
  const snap = computeCoverSnapshot(state, referenceDate);
  const afterDays = computeBadDayCoverDays(
    snap.effectiveAvailable,
    snap.dailyEssential,
    [...state.obligations, ...additionalObligations],
    referenceDate
  );
  return { beforeDays: snap.coverDays, afterDays };
}

export type LenderInputMode = 'per_100_month' | 'per_1000_period' | 'lump_sum';

export interface LenderCheckInput {
  mode: LenderInputMode;
  principalPaise: number;
  upfrontDeductionPaise: number;
  // per_100_month
  rupeesPer100PerMonth?: number;
  durationMonths?: number;
  // per_1000_period
  rupeesPer1000?: number;
  periodUnit?: 'day' | 'week';
  periodCount?: number;
  // lump_sum
  repayPaise?: number;
  lumpDurationCount?: number;
  lumpDurationUnit?: 'day' | 'week' | 'month';
}

export interface LenderCheckResult {
  valid: boolean;
  netReceivedPaise: number;
  totalRepayPaise: number;
  totalInterestPaise: number;
  durationDays: number;
  monthlyRatePct: number; // compounded 30-day rate as percentage
  yearlyRatePct: number; // compounded 360-day (12x30) annual IRR as percentage
  isVeryHigh: boolean; // > 36% a year
  coverBefore: number;
  coverAfter: number;
  repaymentObligations: Obligation[];
}

/**
 * Lender Check:
 * Computes compounded IRR using 30-day months and 360-day compounding year
 * so "repay ₹1,100 on ₹1,000 after 30 days" yields 10.0%/month and 213.8% (~214%)/year.
 */
export function computeLenderCheck(
  input: LenderCheckInput,
  state: AppState,
  referenceDate: string
): LenderCheckResult {
  const snap = computeCoverSnapshot(state, referenceDate);
  const principal = Math.max(0, Math.round(input.principalPaise));
  const upfront = Math.max(0, Math.round(input.upfrontDeductionPaise || 0));
  const netReceived = principal - upfront;

  let totalRepay = 0;
  let durationDays = 30;
  const repayments: { dayOffset: number; amount: number }[] = [];

  if (input.mode === 'per_100_month') {
    const ratePer100 = Math.max(0, input.rupeesPer100PerMonth ?? 0);
    const months = Math.max(1, Math.round(input.durationMonths ?? 1));
    durationDays = months * 30;
    const monthlyInterest = Math.round((principal * ratePer100) / 100);
    totalRepay = principal + monthlyInterest * months;
    // Monthly interest payments + principal at end (standard informal monthly interest)
    for (let m = 1; m <= months; m++) {
      const amt = m === months ? monthlyInterest + principal : monthlyInterest;
      if (amt > 0) repayments.push({ dayOffset: m * 30, amount: amt });
    }
  } else if (input.mode === 'per_1000_period') {
    const ratePer1000 = Math.max(0, input.rupeesPer1000 ?? 0);
    const count = Math.max(1, Math.round(input.periodCount ?? 1));
    const unitDays = input.periodUnit === 'day' ? 1 : 7;
    durationDays = count * unitDays;
    const periodInterest = Math.round((principal * ratePer1000) / 1000);
    totalRepay = principal + periodInterest * count;
    repayments.push({ dayOffset: durationDays, amount: totalRepay });
  } else {
    const unit = input.lumpDurationUnit ?? 'day';
    const count = Math.max(1, Math.round(input.lumpDurationCount ?? 30));
    const mult = unit === 'day' ? 1 : unit === 'week' ? 7 : 30;
    durationDays = count * mult;
    totalRepay = Math.max(0, Math.round(input.repayPaise ?? principal));
    repayments.push({ dayOffset: durationDays, amount: totalRepay });
  }

  if (netReceived <= 0 || totalRepay <= 0 || durationDays <= 0) {
    return {
      valid: false,
      netReceivedPaise: netReceived,
      totalRepayPaise: totalRepay,
      totalInterestPaise: Math.max(0, totalRepay - netReceived),
      durationDays,
      monthlyRatePct: 0,
      yearlyRatePct: 0,
      isVeryHigh: false,
      coverBefore: snap.coverDays,
      coverAfter: snap.coverDays,
      repaymentObligations: [],
    };
  }

  // Solve daily IRR r_d such that sum(amount / (1 + r_d)^dayOffset) = netReceived
  let dailyRate = 0;
  if (repayments.length === 1) {
    const ratio = repayments[0].amount / netReceived;
    dailyRate = Math.pow(ratio, 1 / repayments[0].dayOffset) - 1;
  } else {
    // Bisection solver on daily rate r in [-0.5, 5.0]
    const npv = (r: number) =>
      repayments.reduce((acc, cf) => acc + cf.amount / Math.pow(1 + r, cf.dayOffset), 0) -
      netReceived;
    let lo = -0.5;
    let hi = 2.0;
    while (npv(hi) > 0 && hi < 100) hi *= 2;
    for (let iter = 0; iter < 80; iter++) {
      const mid = (lo + hi) / 2;
      if (npv(mid) > 0) lo = mid;
      else hi = mid;
    }
    dailyRate = (lo + hi) / 2;
  }

  const monthlyRate = Math.pow(1 + dailyRate, 30) - 1;
  // 30/360 compounding (12 months of 30 days)
  const yearlyRate = Math.pow(1 + dailyRate, 360) - 1;

  const repaymentObligations: Obligation[] = repayments.map((r, idx) => ({
    id: `lender_preview_${idx}`,
    title: 'Loan repayment',
    amount: r.amount,
    dueDate: addDays(referenceDate, r.dayOffset),
    recurrence: 'once',
    isEssential: true,
    paid: false,
  }));

  const coverImpact = computeCoverImpactForObligations(state, referenceDate, repaymentObligations);

  return {
    valid: true,
    netReceivedPaise: netReceived,
    totalRepayPaise: totalRepay,
    totalInterestPaise: Math.max(0, totalRepay - netReceived),
    durationDays,
    monthlyRatePct: monthlyRate * 100,
    yearlyRatePct: yearlyRate * 100,
    isVeryHigh: yearlyRate > 0.36,
    coverBefore: coverImpact.beforeDays,
    coverAfter: coverImpact.afterDays,
    repaymentObligations,
  };
}

export interface WeekDayBar {
  date: string;
  weekdayIndex: number; // 0=Sun..6=Sat
  earned: number;
  spent: number;
  isNoWork: boolean;
}

export interface WeekdayPatternRow {
  weekdayIndex: number;
  avgEarned: number;
  avgSpent: number;
  sampleCount: number;
}

export interface WeekSummary {
  days: WeekDayBar[];
  totalEarned: number;
  totalSpent: number;
  bestDay: WeekDayBar | null;
  worstDay: WeekDayBar | null;
  amountSetAside: number;
  cashCountWeeklyDiff: number;
  coverStartOfWeek: number;
  coverNow: number;
  weekdayPatternAvailable: boolean;
  weekdayPattern: WeekdayPatternRow[];
}

export function computeWeekSummary(state: AppState, referenceDate: string): WeekSummary {
  const days: WeekDayBar[] = [];
  const noWorkSet = new Set(
    state.dayLogs.filter((l) => l.status === 'no_work').map((l) => l.date)
  );

  for (let offset = -6; offset <= 0; offset++) {
    const date = addDays(referenceDate, offset);
    let earned = 0;
    let spent = 0;
    for (const tx of state.transactions) {
      if (isoToDateStr(tx.occurredAt) !== date) continue;
      if (tx.type === 'income') earned += tx.amount;
      else if (tx.type === 'expense') spent += tx.amount;
    }
    days.push({
      date,
      weekdayIndex: getWeekdayIndex(date),
      earned,
      spent,
      isNoWork: noWorkSet.has(date),
    });
  }

  const totalEarned = days.reduce((s, d) => s + d.earned, 0);
  const totalSpent = days.reduce((s, d) => s + d.spent, 0);

  let bestDay: WeekDayBar | null = null;
  let worstDay: WeekDayBar | null = null;
  for (const d of days) {
    if (!bestDay || d.earned > bestDay.earned) bestDay = d;
    if (!worstDay || d.earned < worstDay.earned) worstDay = d;
  }

  const weekStartDate = addDays(referenceDate, -6);
  const amountSetAside = state.reserveMoves
    .filter((r) => r.date >= weekStartDate && r.date <= referenceDate)
    .reduce((s, r) => s + r.amount, 0);

  const cashCountWeeklyDiff = state.cashCounts
    .filter((c) => c.date >= weekStartDate && c.date <= referenceDate)
    .reduce((s, c) => s + c.difference, 0);

  const snapNow = computeCoverSnapshot(state, referenceDate);
  const snapStart = computeCoverSnapshot(state, addDays(referenceDate, -7));

  // Weekday pattern: ONLY when every weekday (0..6) has at least 3 distinct dated entries
  const byDate = new Map<string, { earned: number; spent: number }>();
  for (const tx of state.transactions) {
    const d = isoToDateStr(tx.occurredAt);
    if (d > referenceDate) continue;
    const cur = byDate.get(d) ?? { earned: 0, spent: 0 };
    if (tx.type === 'income') cur.earned += tx.amount;
    else if (tx.type === 'expense') cur.spent += tx.amount;
    byDate.set(d, cur);
  }
  for (const log of state.dayLogs) {
    if (log.date <= referenceDate && log.status !== 'unknown' && !byDate.has(log.date)) {
      byDate.set(log.date, { earned: 0, spent: 0 });
    }
  }

  const buckets: { earnedSum: number; spentSum: number; count: number }[] = Array.from(
    { length: 7 },
    () => ({ earnedSum: 0, spentSum: 0, count: 0 })
  );
  for (const [dateStr, vals] of byDate.entries()) {
    const wd = getWeekdayIndex(dateStr);
    buckets[wd].earnedSum += vals.earned;
    buckets[wd].spentSum += vals.spent;
    buckets[wd].count += 1;
  }

  const weekdayPatternAvailable = buckets.every((b) => b.count >= 3);
  const weekdayPattern: WeekdayPatternRow[] = buckets.map((b, idx) => ({
    weekdayIndex: idx,
    avgEarned: b.count > 0 ? Math.round(b.earnedSum / b.count) : 0,
    avgSpent: b.count > 0 ? Math.round(b.spentSum / b.count) : 0,
    sampleCount: b.count,
  }));

  return {
    days,
    totalEarned,
    totalSpent,
    bestDay,
    worstDay,
    amountSetAside,
    cashCountWeeklyDiff,
    coverStartOfWeek: snapStart.coverDays,
    coverNow: snapNow.coverDays,
    weekdayPatternAvailable,
    weekdayPattern,
  };
}

export interface SettlementPair {
  fromMemberId: string;
  toMemberId: string;
  amount: number; // integer paise
}

export function computeSharedExpenseBalances(splits: ExpenseSplit[]): SettlementPair[] {
  const net = new Map<string, number>(); // positive = owed money, negative = owes money
  for (const s of splits) {
    if (s.settled) continue;
    if (s.memberId === s.paidByMemberId) continue;
    net.set(s.paidByMemberId, (net.get(s.paidByMemberId) ?? 0) + s.share);
    net.set(s.memberId, (net.get(s.memberId) ?? 0) - s.share);
  }

  const debtors: { id: string; amt: number }[] = [];
  const creditors: { id: string; amt: number }[] = [];

  for (const [id, val] of net.entries()) {
    if (val < -1) debtors.push({ id, amt: -val });
    else if (val > 1) creditors.push({ id, amt: val });
  }

  debtors.sort((a, b) => b.amt - a.amt);
  creditors.sort((a, b) => b.amt - a.amt);

  const pairs: SettlementPair[] = [];
  let i = 0;
  let j = 0;
  while (i < debtors.length && j < creditors.length) {
    const pay = Math.min(debtors[i].amt, creditors[j].amt);
    if (pay > 0) {
      pairs.push({
        fromMemberId: debtors[i].id,
        toMemberId: creditors[j].id,
        amount: pay,
      });
    }
    debtors[i].amt -= pay;
    creditors[j].amt -= pay;
    if (debtors[i].amt <= 0) i++;
    if (creditors[j].amt <= 0) j++;
  }
  return pairs;
}

export interface HouseholdSummary {
  leftThisMonth: number;
  monthIncome: number;
  monthExpense: number;
  billsDue7Days: Obligation[];
  billsDue7DaysTotal: number;
  weeklyEnvelopeLimit: number;
  weeklyEssentialSpent: number;
  categorySpentThisMonth: Record<string, number>;
  settlements: SettlementPair[];
}

export function computeHouseholdSummary(state: AppState, referenceDate: string): HouseholdSummary {
  const monthPrefix = referenceDate.slice(0, 7); // YYYY-MM
  const weekStart = addDays(referenceDate, -6);
  const horizon7 = addDays(referenceDate, 7);

  let monthIncome = 0;
  let monthExpense = 0;
  let weeklyEssentialSpent = 0;
  const categorySpentThisMonth: Record<string, number> = {};

  for (const tx of state.transactions) {
    const d = isoToDateStr(tx.occurredAt);
    if (d > referenceDate) continue;
    if (d.startsWith(monthPrefix)) {
      if (tx.type === 'income') monthIncome += tx.amount;
      else if (tx.type === 'expense') {
        monthExpense += tx.amount;
        categorySpentThisMonth[tx.categoryId] =
          (categorySpentThisMonth[tx.categoryId] ?? 0) + tx.amount;
      }
    }
    if (tx.type === 'expense' && tx.isEssential && d >= weekStart && d <= referenceDate) {
      weeklyEssentialSpent += tx.amount;
    }
  }

  const billsDue7Days = state.obligations.filter(
    (o) => !o.paid && o.dueDate <= horizon7
  );
  const billsDue7DaysTotal = billsDue7Days.reduce((s, o) => s + o.amount, 0);

  const snap = computeCoverSnapshot(state, referenceDate);
  const unpaidMonthBills = state.obligations
    .filter((o) => !o.paid && o.dueDate.startsWith(monthPrefix))
    .reduce((s, o) => s + o.amount, 0);

  const leftThisMonth = snap.balances.totalA - unpaidMonthBills;
  const weeklyEnvelopeLimit = snap.dailyEssential * 7;

  return {
    leftThisMonth,
    monthIncome,
    monthExpense,
    billsDue7Days,
    billsDue7DaysTotal,
    weeklyEnvelopeLimit,
    weeklyEssentialSpent,
    categorySpentThisMonth,
    settlements: computeSharedExpenseBalances(state.expenseSplits),
  };
}

export interface StudentProjectionPoint {
  date: string;
  label: string;
  projectedBalance: number;
}

export function computeStudentProjection(
  availablePaise: number,
  dailyEssentialPaise: number,
  obligations: Obligation[],
  expectedIncomes: ExpectedIncome[],
  referenceDate: string,
  daysAhead = 30
): { endBalance: number; minBalance: number; minBalanceDate: string; events: StudentProjectionPoint[] } {
  let bal = availablePaise;
  let minBalance = bal;
  let minBalanceDate = referenceDate;
  const events: StudentProjectionPoint[] = [];

  for (let t = 1; t <= daysAhead; t++) {
    const date = addDays(referenceDate, t);
    bal -= dailyEssentialPaise;

    for (const inc of expectedIncomes) {
      if (!inc.received && inc.expectedDate === date) {
        bal += inc.amount;
        events.push({ date, label: `+ ${inc.title}`, projectedBalance: bal });
      }
    }
    for (const ob of obligations) {
      if (!ob.paid && ob.dueDate === date) {
        bal -= ob.amount;
        events.push({ date, label: `- ${ob.title}`, projectedBalance: bal });
      }
    }
    if (bal < minBalance) {
      minBalance = bal;
      minBalanceDate = date;
    }
  }

  return { endBalance: bal, minBalance, minBalanceDate, events };
}

/**
 * Help Group append-only hash-chained event log helpers.
 */
export function appendHelpLogEntry(
  log: HelpLogEntry[],
  action: string,
  payloadObj: Record<string, unknown>,
  timestamp = new Date().toISOString()
): HelpLogEntry[] {
  const prevHash = log.length === 0 ? 'GENESIS' : log[log.length - 1].hash;
  const seq = log.length + 1;
  const payload = JSON.stringify(payloadObj);
  const hash = sha256Hex(`${seq}|${timestamp}|${action}|${payload}|${prevHash}`);
  return [...log, { seq, timestamp, action, payload, prevHash, hash }];
}

export function verifyHelpLogChain(log: HelpLogEntry[]): {
  valid: boolean;
  checkedCount: number;
  brokenAtSeq: number | null;
} {
  let expectedPrev = 'GENESIS';
  for (let i = 0; i < log.length; i++) {
    const entry = log[i];
    if (entry.seq !== i + 1 || entry.prevHash !== expectedPrev) {
      return { valid: false, checkedCount: i, brokenAtSeq: entry.seq };
    }
    const recomputed = sha256Hex(
      `${entry.seq}|${entry.timestamp}|${entry.action}|${entry.payload}|${entry.prevHash}`
    );
    if (recomputed !== entry.hash) {
      return { valid: false, checkedCount: i, brokenAtSeq: entry.seq };
    }
    expectedPrev = entry.hash;
  }
  return { valid: true, checkedCount: log.length, brokenAtSeq: null };
}

/**
 * Help Group pledges:
 * 100% once confirmed (or received), 50% while unconfirmed.
 */
export function computeHelpPledgesEffectiveValue(pledges: HelpPledge[]): {
  confirmedPaise: number;
  unconfirmedWeightedPaise: number;
  totalWeightedPaise: number;
} {
  let confirmedPaise = 0;
  let unconfirmedWeightedPaise = 0;
  for (const p of pledges) {
    if (p.status === 'confirmed') {
      confirmedPaise += p.amount;
    } else if (p.status === 'unconfirmed') {
      unconfirmedWeightedPaise += Math.floor(p.amount * 0.5);
    }
    // 'received' is already in user's cash/UPI or confirmed done; do not double-count if settled
  }
  return {
    confirmedPaise,
    unconfirmedWeightedPaise,
    totalWeightedPaise: confirmedPaise + unconfirmedWeightedPaise,
  };
}

export function buildUpiPayLink(params: {
  upiId?: string;
  name: string;
  amountPaise: number;
  note: string;
}): string {
  const pa = encodeURIComponent(params.upiId?.trim() || 'recipient@upi');
  const pn = encodeURIComponent(params.name.trim() || 'Member');
  const am = (params.amountPaise / 100).toFixed(2);
  const tn = encodeURIComponent(params.note.slice(0, 50));
  return `upi://pay?pa=${pa}&pn=${pn}&am=${am}&cu=INR&tn=${tn}`;
}

export function formatRupees(paise: number, showDecimalsIfNonZero = false): string {
  const negative = paise < 0;
  const absPaise = Math.abs(paise);
  const hasDecimals = showDecimalsIfNonZero && absPaise % 100 !== 0;
  const rupees = hasDecimals ? absPaise / 100 : Math.round(absPaise / 100);
  const formatted = new Intl.NumberFormat('en-IN', {
    minimumFractionDigits: hasDecimals ? 2 : 0,
    maximumFractionDigits: hasDecimals ? 2 : 0,
  }).format(rupees);
  return `${negative ? '-' : ''}₹${formatted}`;
}

export function shouldShowBackupReminder(state: AppState, referenceDate: string): boolean {
  if (state.transactions.length === 0 && state.wageClaims.length === 0) return false;
  if (!state.settings.lastBackupAt) return true;
  const lastDate = isoToDateStr(state.settings.lastBackupAt);
  return diffDays(lastDate, referenceDate) >= 7;
}
