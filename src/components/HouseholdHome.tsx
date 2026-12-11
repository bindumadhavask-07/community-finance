import React, { useState } from 'react';
import {
  AlertTriangle,
  ArrowDownLeft,
  ArrowUpRight,
  CalendarClock,
  Check,
  ExternalLink,
  Plus,
  ShieldAlert,
  ShieldCheck,
  Users,
  Wallet,
} from 'lucide-react';
import {
  buildUpiPayLink,
  computeHouseholdSummary,
  computeStudentProjection,
  CoverSnapshot,
  formatRupees,
} from '../core/calculations';
import {
  AppState,
  Contribution,
  ExpectedIncome,
  HOUSEHOLD_EXPENSE_CATEGORIES,
  STUDENT_EXPENSE_CATEGORIES,
} from '../core/models';
import { t } from '../i18n/translations';

interface HouseholdHomeProps {
  state: AppState;
  snapshot: CoverSnapshot;
  todayStr: string;
  onQuickAdd: (type: 'income' | 'expense') => void;
  onSettleSplitPair: (fromMemberId: string, toMemberId: string) => void;
  onAddContribution: (contrib: Contribution) => void;
  onAddExpectedIncome: (inc: ExpectedIncome) => void;
  onMarkExpectedIncomeReceived: (id: string) => void;
}

export const HouseholdHome: React.FC<HouseholdHomeProps> = ({
  state,
  snapshot,
  todayStr,
  onQuickAdd,
  onSettleSplitPair,
  onAddContribution,
  onAddExpectedIncome,
  onMarkExpectedIncomeReceived,
}) => {
  const lang = state.settings.language;
  const isStudent = state.settings.mode === 'student';
  const hh = computeHouseholdSummary(state, todayStr);

  const studentProj = isStudent
    ? computeStudentProjection(
        snapshot.balances.totalA,
        snapshot.dailyEssential,
        state.obligations,
        state.expectedIncomes,
        todayStr,
        30
      )
    : null;

  const [showAddContrib, setShowAddContrib] = useState(false);
  const [contribMemberId, setContribMemberId] = useState(
    state.household.members[0]?.id || 'mem_me'
  );
  const [contribAmountRs, setContribAmountRs] = useState('2000');
  const [contribPurpose, setContribPurpose] = useState('');

  const [showAddExpInc, setShowAddExpInc] = useState(false);
  const [expTitle, setExpTitle] = useState('');
  const [expAmountRs, setExpAmountRs] = useState('3000');
  const [expDate, setExpDate] = useState(todayStr);

  const categories = isStudent ? STUDENT_EXPENSE_CATEGORIES : HOUSEHOLD_EXPENSE_CATEGORIES;

  const statusStyles =
    snapshot.status === 'low'
      ? { bg: 'bg-red-50 border-red-300', badge: 'bg-red-700 text-white', Icon: ShieldAlert, word: t(lang, 'cover_status_low') }
      : snapshot.status === 'okay'
      ? { bg: 'bg-teal-50 border-teal-300', badge: 'bg-[#0D6E6E] text-white', Icon: ShieldCheck, word: t(lang, 'cover_status_okay') }
      : { bg: 'bg-amber-50 border-amber-300', badge: 'bg-amber-700 text-white', Icon: AlertTriangle, word: t(lang, 'cover_status_careful') };

  const StatusIcon = statusStyles.Icon;

  const getMemberName = (id: string) =>
    state.household.members.find((m) => m.id === id)?.name || id;
  const getMemberUpi = (id: string) =>
    state.household.members.find((m) => m.id === id)?.upiId;

  const handleSaveContrib = () => {
    const amt = Math.round(Number(contribAmountRs || '0') * 100);
    if (amt <= 0 || !contribPurpose.trim()) return;
    onAddContribution({
      id: `ct_${Date.now()}`,
      memberId: contribMemberId,
      date: todayStr,
      amount: amt,
      purpose: contribPurpose.trim(),
    });
    setContribPurpose('');
    setShowAddContrib(false);
  };

  const handleSaveExpInc = () => {
    const amt = Math.round(Number(expAmountRs || '0') * 100);
    if (amt <= 0 || !expTitle.trim()) return;
    onAddExpectedIncome({
      id: `ei_${Date.now()}`,
      title: expTitle.trim(),
      amount: amt,
      expectedDate: expDate,
      received: false,
    });
    setExpTitle('');
    setShowAddExpInc(false);
  };

  const envelopePct =
    hh.weeklyEnvelopeLimit > 0
      ? Math.min(100, Math.round((hh.weeklyEssentialSpent / hh.weeklyEnvelopeLimit) * 100))
      : 0;

  return (
    <div className="space-y-4">
      {/* Top Hero Row: Left This Month + Family Cover */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <section className="bg-white rounded-2xl border border-slate-200 p-5 flex flex-col justify-between">
          <div>
            <div className="flex items-center gap-2 text-sm font-bold text-slate-600">
              <Wallet className="w-4 h-4 text-[#0D6E6E]" />
              <span>{t(lang, 'hh_left_this_month')}</span>
            </div>
            <p className="mt-2 text-4xl font-extrabold tabular-nums text-slate-900">
              {formatRupees(hh.leftThisMonth)}
            </p>
            <p className="mt-2 text-sm text-slate-600 tabular-nums">
              {t(lang, 'hh_bills_7d')}:{' '}
              <strong className="text-slate-900">{formatRupees(hh.billsDue7DaysTotal)}</strong>
              {' · '}
              {t(lang, 'pot_total')}:{' '}
              <strong className="text-slate-900">{formatRupees(snapshot.balances.totalA)}</strong>
            </p>
          </div>
          <p className="mt-3 text-xs text-slate-500">{t(lang, 'estimate_disclaimer')}</p>
        </section>

        <section className={`rounded-2xl border-2 p-5 ${statusStyles.bg}`}>
          <div className="flex items-center justify-between gap-2">
            <span className="text-sm font-extrabold text-slate-800">
              {isStudent ? t(lang, 'mode_student') : t(lang, 'hh_family_cover')}
            </span>
            <span
              className={`inline-flex items-center gap-1.5 px-3 py-1 rounded-lg text-xs font-bold ${statusStyles.badge}`}
            >
              <StatusIcon className="w-4 h-4" />
              <span>{statusStyles.word}</span>
            </span>
          </div>
          <div className="mt-2 flex items-baseline gap-2">
            <span className="text-4xl font-extrabold tabular-nums text-slate-900">
              {t(lang, 'home_cover_unit_days', { days: snapshot.coverDays })}
            </span>
            <span className="text-sm font-bold text-slate-700">
              ({t(lang, 'hh_if_no_one_earns')})
            </span>
          </div>
          <p className="mt-2 text-xs text-slate-600">
            {snapshot.isFirstEstimate ? `${t(lang, 'first_estimate_label')} · ` : ''}
            {t(lang, 'estimate_disclaimer')}
          </p>
        </section>
      </div>

      {/* Quick Action Row */}
      <div className="grid grid-cols-2 gap-3">
        <button
          type="button"
          onClick={() => onQuickAdd('income')}
          className="min-h-[56px] rounded-2xl bg-[#0D6E6E] text-white font-extrabold flex items-center justify-center gap-2"
        >
          <ArrowDownLeft className="w-5 h-5" />
          <span>{t(lang, 'btn_i_earned')}</span>
        </button>
        <button
          type="button"
          onClick={() => onQuickAdd('expense')}
          className="min-h-[56px] rounded-2xl bg-slate-900 text-white font-extrabold flex items-center justify-center gap-2"
        >
          <ArrowUpRight className="w-5 h-5" />
          <span>{t(lang, 'btn_i_spent')}</span>
        </button>
      </div>

      {/* Weekly Essentials Envelope */}
      <section className="bg-white rounded-2xl border border-slate-200 p-4 sm:p-5 space-y-2.5">
        <div className="flex items-center justify-between gap-2">
          <h2 className="font-extrabold text-base text-slate-900">
            {t(lang, 'hh_weekly_envelope')}
          </h2>
          <span className="text-sm font-bold tabular-nums text-slate-700">
            {t(lang, 'hh_spent_of', {
              spent: formatRupees(hh.weeklyEssentialSpent),
              limit: formatRupees(hh.weeklyEnvelopeLimit),
            })}
          </span>
        </div>
        <div className="w-full h-3 rounded-full bg-slate-100 overflow-hidden">
          <div
            className={`h-full rounded-full ${
              envelopePct > 95 ? 'bg-red-600' : envelopePct > 75 ? 'bg-amber-600' : 'bg-[#0D6E6E]'
            }`}
            style={{ width: `${envelopePct}%` }}
          />
        </div>
      </section>

      {/* Student Preset: 30-day Projection & Expected Income */}
      {isStudent && studentProj && (
        <section className="bg-white rounded-2xl border border-slate-200 p-4 sm:p-5 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="font-extrabold text-base text-slate-900 flex items-center gap-2">
              <CalendarClock className="w-5 h-5 text-[#0D6E6E]" />
              <span>{t(lang, 'student_projection_title')}</span>
            </h2>
            <button
              type="button"
              onClick={() => setShowAddExpInc((v) => !v)}
              className="min-h-[44px] px-3 rounded-xl bg-teal-50 text-[#0D6E6E] font-bold text-xs flex items-center gap-1"
            >
              <Plus className="w-4 h-4" />
              <span>{t(lang, 'student_add_expected')}</span>
            </button>
          </div>

          <div className="p-3.5 rounded-xl bg-slate-50 border border-slate-200 flex items-center justify-between">
            <span className="text-sm font-bold text-slate-700">
              {t(lang, 'student_min_balance')} ({studentProj.minBalanceDate})
            </span>
            <span
              className={`text-lg font-extrabold tabular-nums ${
                studentProj.minBalance < 0 ? 'text-red-700' : 'text-[#0D6E6E]'
              }`}
            >
              {formatRupees(studentProj.minBalance)}
            </span>
          </div>

          {showAddExpInc && (
            <div className="grid grid-cols-1 sm:grid-cols-4 gap-2 pt-2">
              <input
                type="text"
                placeholder={t(lang, 'student_expected_income')}
                value={expTitle}
                onChange={(e) => setExpTitle(e.target.value)}
                className="min-h-[48px] px-3 rounded-xl border border-slate-300 text-sm"
              />
              <input
                type="number"
                inputMode="numeric"
                value={expAmountRs}
                onChange={(e) => setExpAmountRs(e.target.value)}
                className="min-h-[48px] px-3 rounded-xl border border-slate-300 text-sm font-bold tabular-nums"
              />
              <input
                type="date"
                value={expDate}
                onChange={(e) => setExpDate(e.target.value)}
                className="min-h-[48px] px-3 rounded-xl border border-slate-300 text-sm"
              />
              <button
                type="button"
                onClick={handleSaveExpInc}
                className="min-h-[48px] rounded-xl bg-[#0D6E6E] text-white font-bold text-sm"
              >
                {t(lang, 'wages_save')}
              </button>
            </div>
          )}

          {state.expectedIncomes.length > 0 && (
            <ul className="divide-y divide-slate-100">
              {state.expectedIncomes.map((inc) => (
                <li key={inc.id} className="py-2.5 flex items-center justify-between gap-2 text-sm">
                  <div>
                    <p className="font-bold text-slate-900">{inc.title}</p>
                    <p className="text-xs text-slate-500">{inc.expectedDate}</p>
                  </div>
                  <div className="flex items-center gap-2">
                    <span className="font-extrabold tabular-nums text-[#0D6E6E]">
                      +{formatRupees(inc.amount)}
                    </span>
                    {!inc.received && (
                      <button
                        type="button"
                        onClick={() => onMarkExpectedIncomeReceived(inc.id)}
                        className="min-h-[44px] px-3 rounded-lg bg-teal-50 text-[#0D6E6E] font-bold text-xs flex items-center gap-1"
                      >
                        <Check className="w-3.5 h-3.5" />
                        <span>{t(lang, 'student_mark_received')}</span>
                      </button>
                    )}
                  </div>
                </li>
              ))}
            </ul>
          )}
        </section>
      )}

      {/* Household Shared Balances & Contributions */}
      {!isStudent && (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
          {/* Who owes whom + UPI settle */}
          <section className="bg-white rounded-2xl border border-slate-200 p-4 sm:p-5 space-y-3">
            <h2 className="font-extrabold text-base text-slate-900 flex items-center gap-2">
              <Users className="w-5 h-5 text-[#0D6E6E]" />
              <span>{t(lang, 'hh_shared_balances')}</span>
            </h2>
            {hh.settlements.length === 0 ? (
              <p className="text-sm text-slate-600">{t(lang, 'hh_no_shared')}</p>
            ) : (
              <div className="space-y-2.5">
                {hh.settlements.map((pair) => {
                  const fromName = getMemberName(pair.fromMemberId);
                  const toName = getMemberName(pair.toMemberId);
                  const upiLink = buildUpiPayLink({
                    upiId: getMemberUpi(pair.toMemberId),
                    name: toName,
                    amountPaise: pair.amount,
                    note: `Household split ${fromName} to ${toName}`,
                  });
                  return (
                    <div
                      key={`${pair.fromMemberId}_${pair.toMemberId}`}
                      className="p-3 rounded-xl bg-slate-50 border border-slate-200 space-y-2"
                    >
                      <div className="flex items-center justify-between text-sm">
                        <span className="font-bold text-slate-900">
                          {t(lang, 'hh_owes', { from: fromName, to: toName })}
                        </span>
                        <span className="font-extrabold tabular-nums text-amber-900">
                          {formatRupees(pair.amount)}
                        </span>
                      </div>
                      <div className="flex gap-2">
                        <a
                          href={upiLink}
                          className="flex-1 min-h-[44px] px-3 rounded-lg bg-[#0D6E6E] text-white font-bold text-xs flex items-center justify-center gap-1.5"
                        >
                          <ExternalLink className="w-3.5 h-3.5" />
                          <span>{t(lang, 'hh_settle_upi')}</span>
                        </a>
                        <button
                          type="button"
                          onClick={() => onSettleSplitPair(pair.fromMemberId, pair.toMemberId)}
                          className="min-h-[44px] px-3 rounded-lg border border-slate-300 bg-white text-slate-800 font-bold text-xs"
                        >
                          {t(lang, 'hh_mark_settled')}
                        </button>
                      </div>
                    </div>
                  );
                })}
              </div>
            )}
          </section>

          {/* Contributions */}
          <section className="bg-white rounded-2xl border border-slate-200 p-4 sm:p-5 space-y-3">
            <div className="flex items-center justify-between gap-2">
              <h2 className="font-extrabold text-base text-slate-900">
                {t(lang, 'hh_contributions')}
              </h2>
              <button
                type="button"
                onClick={() => setShowAddContrib((v) => !v)}
                className="min-h-[44px] px-3 rounded-xl bg-teal-50 text-[#0D6E6E] font-bold text-xs flex items-center gap-1"
              >
                <Plus className="w-4 h-4" />
                <span>{t(lang, 'hh_add_contribution')}</span>
              </button>
            </div>

            {showAddContrib && (
              <div className="space-y-2 pt-1">
                <div className="grid grid-cols-2 gap-2">
                  <select
                    value={contribMemberId}
                    onChange={(e) => setContribMemberId(e.target.value)}
                    className="min-h-[48px] px-3 rounded-xl border border-slate-300 bg-white text-sm font-bold"
                  >
                    {state.household.members.map((m) => (
                      <option key={m.id} value={m.id}>
                        {m.name}
                      </option>
                    ))}
                  </select>
                  <input
                    type="number"
                    inputMode="numeric"
                    value={contribAmountRs}
                    onChange={(e) => setContribAmountRs(e.target.value)}
                    className="min-h-[48px] px-3 rounded-xl border border-slate-300 text-sm font-bold tabular-nums"
                  />
                </div>
                <input
                  type="text"
                  placeholder={t(lang, 'hh_contrib_purpose')}
                  value={contribPurpose}
                  onChange={(e) => setContribPurpose(e.target.value)}
                  className="w-full min-h-[48px] px-3 rounded-xl border border-slate-300 text-sm"
                />
                <button
                  type="button"
                  onClick={handleSaveContrib}
                  className="w-full min-h-[48px] rounded-xl bg-[#0D6E6E] text-white font-bold text-sm"
                >
                  {t(lang, 'wages_save')}
                </button>
              </div>
            )}

            <ul className="divide-y divide-slate-100">
              {state.contributions.map((c) => (
                <li key={c.id} className="py-2.5 flex items-center justify-between text-sm">
                  <div>
                    <p className="font-bold text-slate-900">
                      {getMemberName(c.memberId)} · {c.purpose}
                    </p>
                    <p className="text-xs text-slate-500">{c.date}</p>
                  </div>
                  <span className="font-extrabold tabular-nums text-[#0D6E6E]">
                    {formatRupees(c.amount)}
                  </span>
                </li>
              ))}
            </ul>
          </section>
        </div>
      )}

      {/* Month Budget by Category */}
      <section className="bg-white rounded-2xl border border-slate-200 p-4 sm:p-5 space-y-3">
        <h2 className="font-extrabold text-base text-slate-900">{t(lang, 'hh_month_budget')}</h2>
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
          {categories.map((cat) => {
            const spent = hh.categorySpentThisMonth[cat.id] ?? 0;
            const budget = state.household.categoryBudgets[cat.id] ?? 200000;
            const pct = budget > 0 ? Math.min(100, Math.round((spent / budget) * 100)) : 0;
            return (
              <div key={cat.id} className="space-y-1.5">
                <div className="flex justify-between text-sm">
                  <span className="font-bold text-slate-800">{t(lang, `cat_${cat.id}`)}</span>
                  <span className="tabular-nums text-slate-600 font-semibold">
                    {formatRupees(spent)} / {formatRupees(budget)}
                  </span>
                </div>
                <div className="w-full h-2.5 rounded-full bg-slate-100 overflow-hidden">
                  <div
                    className={`h-full rounded-full ${
                      pct >= 100 ? 'bg-red-600' : pct >= 80 ? 'bg-amber-600' : 'bg-[#0D6E6E]'
                    }`}
                    style={{ width: `${pct}%` }}
                  />
                </div>
              </div>
            );
          })}
        </div>
      </section>
    </div>
  );
};
