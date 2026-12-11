import React from 'react';
import {
  ArrowDownLeft,
  ArrowUpRight,
  BarChart3,
  Coins,
  PiggyBank,
  PlusCircle,
  ShieldCheck,
  Trash2,
  TrendingDown,
  TrendingUp,
} from 'lucide-react';
import { computeWeekSummary, formatRupees, isoToDateStr } from '../core/calculations';
import { AppState } from '../core/models';
import { getWeekdayLabel, t } from '../i18n/translations';

interface WeekScreenProps {
  state: AppState;
  todayStr: string;
  onDeleteTransaction: (txId: string) => void;
  onAddTodayMoney: () => void;
}

export const WeekScreen: React.FC<WeekScreenProps> = ({
  state,
  todayStr,
  onDeleteTransaction,
  onAddTodayMoney,
}) => {
  const lang = state.settings.language;
  const week = computeWeekSummary(state, todayStr);

  const maxBar = Math.max(
    10000,
    ...week.days.map((d) => Math.max(d.earned, d.spent))
  );

  const recentTxs = [...state.transactions]
    .sort((a, b) => (a.occurredAt < b.occurredAt ? 1 : -1))
    .slice(0, 20);

  const hasWeekActivity = week.totalEarned > 0 || week.totalSpent > 0;
  const hasAnyEarnings = week.days.some((d) => d.earned > 0);
  const showBestDay = Boolean(hasAnyEarnings && week.bestDay && week.bestDay.earned > 0);
  const showWorstDay = Boolean(hasAnyEarnings && week.worstDay);

  return (
    <div className="space-y-4">
      <h1 className="text-2xl font-extrabold text-slate-900">{t(lang, 'week_title')}</h1>

      {/* Friendly Empty State when no data exists yet */}
      {recentTxs.length === 0 && !hasWeekActivity ? (
        <section className="bg-white rounded-2xl border-2 border-slate-200 p-6 text-center space-y-4">
          <div className="w-14 h-14 rounded-2xl bg-teal-50 text-[#0D6E6E] flex items-center justify-center mx-auto">
            <BarChart3 className="w-7 h-7" />
          </div>
          <div className="space-y-2 max-w-md mx-auto">
            <p className="text-base font-bold text-slate-800">{t(lang, 'week_no_entries')}</p>
            <p className="text-sm font-semibold text-[#0D6E6E]">
              {t(lang, 'week_cover_vs', {
                start: week.coverStartOfWeek,
                now: week.coverNow,
              })}
            </p>
          </div>
          <button
            type="button"
            onClick={onAddTodayMoney}
            className="min-h-[56px] px-6 rounded-2xl bg-[#0D6E6E] hover:bg-[#095858] text-white font-extrabold text-base inline-flex items-center justify-center gap-2.5"
          >
            <PlusCircle className="w-6 h-6 shrink-0" />
            <span>{t(lang, 'week_add_today_btn')}</span>
          </button>
        </section>
      ) : (
        <>
          {/* 4 Key Weekly Metrics */}
          <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
            <div className="bg-white rounded-2xl border border-slate-200 p-4">
              <div className="flex items-center gap-1.5 text-sm font-bold text-slate-700">
                <ArrowDownLeft className="w-4 h-4 text-[#0D6E6E] shrink-0" />
                <span>{t(lang, 'week_earned')}</span>
              </div>
              <p className="mt-1.5 text-xl sm:text-2xl font-extrabold tabular-nums text-[#0D6E6E]">
                {formatRupees(week.totalEarned)}
              </p>
            </div>

            <div className="bg-white rounded-2xl border border-slate-200 p-4">
              <div className="flex items-center gap-1.5 text-sm font-bold text-slate-700">
                <ArrowUpRight className="w-4 h-4 text-slate-700 shrink-0" />
                <span>{t(lang, 'week_spent')}</span>
              </div>
              <p className="mt-1.5 text-xl sm:text-2xl font-extrabold tabular-nums text-slate-900">
                {formatRupees(week.totalSpent)}
              </p>
            </div>

            <div className="bg-white rounded-2xl border border-slate-200 p-4">
              <div className="flex items-center gap-1.5 text-sm font-bold text-slate-700">
                <PiggyBank className="w-4 h-4 text-[#0D6E6E] shrink-0" />
                <span>{t(lang, 'week_set_aside')}</span>
              </div>
              <p className="mt-1.5 text-xl sm:text-2xl font-extrabold tabular-nums text-slate-900">
                {formatRupees(week.amountSetAside)}
              </p>
            </div>

            <div className="bg-white rounded-2xl border border-slate-200 p-4">
              <div className="flex items-center gap-1.5 text-sm font-bold text-slate-700">
                <ShieldCheck className="w-4 h-4 text-[#0D6E6E] shrink-0" />
                <span>{t(lang, 'week_cover_change')}</span>
              </div>
              <p className="mt-1.5 text-sm sm:text-base font-extrabold tabular-nums text-slate-900 leading-snug">
                {t(lang, 'week_cover_vs', {
                  start: week.coverStartOfWeek,
                  now: week.coverNow,
                })}
              </p>
            </div>
          </div>

          {/* Paired 7-Day Bar Chart (only shown when week has activity) */}
          {hasWeekActivity && (
            <section className="bg-white rounded-2xl border border-slate-200 p-4 sm:p-5 space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h2 className="text-base font-extrabold text-slate-900 flex items-center gap-2">
                  <BarChart3 className="w-5 h-5 text-[#0D6E6E]" />
                  <span>{t(lang, 'week_chart_title')}</span>
                </h2>
                <div className="flex items-center gap-4 text-sm font-bold text-slate-700">
                  <span className="inline-flex items-center gap-1.5">
                    <span className="w-3 h-3 rounded-sm bg-[#0D6E6E]" />
                    {t(lang, 'week_earned')}
                  </span>
                  <span className="inline-flex items-center gap-1.5">
                    <span className="w-3 h-3 rounded-sm bg-amber-600" />
                    {t(lang, 'week_spent')}
                  </span>
                </div>
              </div>

              <div className="grid grid-cols-7 gap-2 items-end h-44 pt-4">
                {week.days.map((d) => {
                  const earnPct = Math.round((d.earned / maxBar) * 100);
                  const spendPct = Math.round((d.spent / maxBar) * 100);
                  return (
                    <div key={d.date} className="flex flex-col items-center h-full justify-end gap-1.5">
                      <div className="w-full flex items-end justify-center gap-1 flex-1">
                        <div
                          title={`${t(lang, 'week_earned')}: ${formatRupees(d.earned)}`}
                          className="w-3 sm:w-4 rounded-t-md bg-[#0D6E6E] transition-all"
                          style={{ height: `${Math.max(d.earned > 0 ? 6 : 2, earnPct)}%` }}
                        />
                        <div
                          title={`${t(lang, 'week_spent')}: ${formatRupees(d.spent)}`}
                          className="w-3 sm:w-4 rounded-t-md bg-amber-600 transition-all"
                          style={{ height: `${Math.max(d.spent > 0 ? 6 : 2, spendPct)}%` }}
                        />
                      </div>
                      <span className="text-xs font-bold text-slate-800">
                        {getWeekdayLabel(lang, d.weekdayIndex)}
                      </span>
                      <span className="text-xs font-semibold text-slate-600 tabular-nums">
                        {d.date.slice(8)}
                      </span>
                    </div>
                  );
                })}
              </div>

              {/* Best / Slowest (only when earnings exist) + Cash mismatch */}
              <div className="pt-3 border-t border-slate-100 grid grid-cols-1 sm:grid-cols-3 gap-3 text-sm">
                {showBestDay && week.bestDay && (
                  <div className="flex items-center justify-between sm:block">
                    <span className="text-slate-700 font-semibold flex items-center gap-1">
                      <TrendingUp className="w-4 h-4 text-[#0D6E6E]" />
                      {t(lang, 'week_best_day')}
                    </span>
                    <p className="font-extrabold tabular-nums text-slate-900 mt-0.5">
                      {getWeekdayLabel(lang, week.bestDay.weekdayIndex)} ·{' '}
                      {formatRupees(week.bestDay.earned)}
                    </p>
                  </div>
                )}
                {showWorstDay && week.worstDay && (
                  <div className="flex items-center justify-between sm:block">
                    <span className="text-slate-700 font-semibold flex items-center gap-1">
                      <TrendingDown className="w-4 h-4 text-amber-700" />
                      {t(lang, 'week_worst_day')}
                    </span>
                    <p className="font-extrabold tabular-nums text-slate-900 mt-0.5">
                      {getWeekdayLabel(lang, week.worstDay.weekdayIndex)} ·{' '}
                      {formatRupees(week.worstDay.earned)}
                    </p>
                  </div>
                )}
                <div className="flex items-center justify-between sm:block">
                  <span className="text-slate-700 font-semibold flex items-center gap-1">
                    <Coins className="w-4 h-4 text-slate-700" />
                    {t(lang, 'week_cash_count_total')}
                  </span>
                  <p className="font-extrabold tabular-nums text-slate-900 mt-0.5">
                    {formatRupees(week.cashCountWeeklyDiff)}
                  </p>
                </div>
              </div>
            </section>
          )}

          {/* Weekday Pattern */}
          <section className="bg-white rounded-2xl border border-slate-200 p-4 sm:p-5 space-y-3">
            <h2 className="text-base font-extrabold text-slate-900">
              {t(lang, 'week_pattern_title')}
            </h2>
            {!week.weekdayPatternAvailable ? (
              <p className="text-sm text-slate-700">{t(lang, 'week_pattern_locked')}</p>
            ) : (
              <div className="grid grid-cols-7 gap-2 text-center">
                {week.weekdayPattern.map((row) => (
                  <div
                    key={row.weekdayIndex}
                    className="p-2 rounded-xl bg-slate-50 border border-slate-200 space-y-1"
                  >
                    <p className="text-xs font-extrabold text-slate-800">
                      {getWeekdayLabel(lang, row.weekdayIndex)}
                    </p>
                    <p className="text-xs font-bold text-[#0D6E6E] tabular-nums">
                      +{Math.round(row.avgEarned / 100)}
                    </p>
                    <p className="text-xs font-semibold text-amber-800 tabular-nums">
                      -{Math.round(row.avgSpent / 100)}
                    </p>
                  </div>
                ))}
              </div>
            )}
          </section>

          {/* Recent Transactions */}
          <section className="bg-white rounded-2xl border border-slate-200 p-4 sm:p-5 space-y-3">
            <h2 className="text-base font-extrabold text-slate-900">{t(lang, 'week_recent_tx')}</h2>
            <ul className="divide-y divide-slate-100">
              {recentTxs.map((tx) => {
                const acc = state.accounts.find((a) => a.id === tx.accountId);
                const isInc = tx.type === 'income';
                const isAdj = tx.type === 'adjustment';
                return (
                  <li key={tx.id} className="py-3 flex flex-wrap items-center justify-between gap-3">
                    <div className="min-w-0 flex-1">
                      <p className="font-bold text-base text-slate-900 truncate">{tx.note}</p>
                      <p className="text-sm text-slate-600">
                        {isoToDateStr(tx.occurredAt)} · {acc?.name || tx.accountId} ·{' '}
                        {t(lang, `cat_${tx.categoryId}`)}
                      </p>
                    </div>
                    <div className="flex items-center gap-2.5 shrink-0">
                      <span
                        className={`font-extrabold text-base tabular-nums ${
                          isInc
                            ? 'text-[#0D6E6E]'
                            : isAdj
                            ? 'text-amber-800'
                            : 'text-slate-900'
                        }`}
                      >
                        {isInc ? '+' : isAdj ? (tx.amount >= 0 ? '+' : '') : '-'}
                        {formatRupees(tx.amount)}
                      </span>
                      <button
                        type="button"
                        onClick={() => onDeleteTransaction(tx.id)}
                        className="min-h-[48px] px-3 rounded-xl bg-red-50 border border-red-200 text-red-800 hover:bg-red-100 font-bold text-xs flex items-center gap-1.5"
                      >
                        <Trash2 className="w-4 h-4 shrink-0" />
                        <span>{t(lang, 'week_delete_tx')}</span>
                      </button>
                    </div>
                  </li>
                );
              })}
            </ul>
          </section>
        </>
      )}
    </div>
  );
};
