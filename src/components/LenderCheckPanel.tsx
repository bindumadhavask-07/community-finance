import React, { useMemo, useState } from 'react';
import { AlertTriangle, Calculator, PlusCircle, ShieldAlert, ShieldCheck } from 'lucide-react';
import { computeLenderCheck, formatRupees, LenderInputMode } from '../core/calculations';
import { AppState, Obligation } from '../core/models';
import { t } from '../i18n/translations';

interface LenderCheckPanelProps {
  state: AppState;
  todayStr: string;
  onAddObligations: (obligations: Obligation[]) => void;
}

export const LenderCheckPanel: React.FC<LenderCheckPanelProps> = ({
  state,
  todayStr,
  onAddObligations,
}) => {
  const lang = state.settings.language;

  const [mode, setMode] = useState<LenderInputMode>('lump_sum');
  const [principalRs, setPrincipalRs] = useState('1000');
  const [upfrontRs, setUpfrontRs] = useState('0');
  const [rate100, setRate100] = useState('5');
  const [months, setMonths] = useState('3');
  const [rate1000, setRate1000] = useState('50');
  const [periodUnit, setPeriodUnit] = useState<'day' | 'week'>('week');
  const [periodCount, setPeriodCount] = useState('4');
  const [repayRs, setRepayRs] = useState('1100');
  const [lumpCount, setLumpCount] = useState('30');
  const [lumpUnit, setLumpUnit] = useState<'day' | 'week' | 'month'>('day');

  const [confirmImpact, setConfirmImpact] = useState(false);
  const [addedNotice, setAddedNotice] = useState(false);

  const result = useMemo(() => {
    const p = Math.round(Number(principalRs || '0') * 100);
    const up = Math.round(Number(upfrontRs || '0') * 100);
    return computeLenderCheck(
      {
        mode,
        principalPaise: p,
        upfrontDeductionPaise: up,
        rupeesPer100PerMonth: Number(rate100 || '0'),
        durationMonths: Number(months || '1'),
        rupeesPer1000: Number(rate1000 || '0'),
        periodUnit,
        periodCount: Number(periodCount || '1'),
        repayPaise: Math.round(Number(repayRs || '0') * 100),
        lumpDurationCount: Number(lumpCount || '30'),
        lumpDurationUnit: lumpUnit,
      },
      state,
      todayStr
    );
  }, [
    mode,
    principalRs,
    upfrontRs,
    rate100,
    months,
    rate1000,
    periodUnit,
    periodCount,
    repayRs,
    lumpCount,
    lumpUnit,
    state,
    todayStr,
  ]);

  const handleConfirmAddRepayment = () => {
    if (!result.valid || result.repaymentObligations.length === 0) return;
    const stamped = result.repaymentObligations.map((o, i) => ({
      ...o,
      id: `ob_loan_${Date.now()}_${i}`,
    }));
    onAddObligations(stamped);
    setConfirmImpact(false);
    setAddedNotice(true);
    setTimeout(() => setAddedNotice(false), 3000);
  };

  return (
    <div className="space-y-4">
      <div>
        <h2 className="text-xl font-extrabold text-slate-900">{t(lang, 'lender_title')}</h2>
        <p className="text-sm text-slate-600 mt-1">{t(lang, 'lender_subtitle')}</p>
      </div>

      {/* Mode Switcher */}
      <div className="grid grid-cols-1 sm:grid-cols-3 gap-2">
        {(
          [
            { id: 'lump_sum', key: 'lender_mode_lump' },
            { id: 'per_100_month', key: 'lender_mode_100' },
            { id: 'per_1000_period', key: 'lender_mode_1000' },
          ] as const
        ).map((m) => (
          <button
            key={m.id}
            type="button"
            onClick={() => setMode(m.id)}
            className={`min-h-[48px] px-3 rounded-xl border-2 text-xs font-bold transition-colors ${
              mode === m.id
                ? 'bg-[#0D6E6E] border-[#0D6E6E] text-white'
                : 'bg-white border-slate-200 text-slate-800'
            }`}
          >
            {t(lang, m.key)}
          </button>
        ))}
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        {/* Inputs Card */}
        <section className="bg-white rounded-2xl border border-slate-200 p-4 sm:p-5 space-y-4">
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <label className="block">
              <span className="block text-xs font-bold text-slate-700 mb-1">
                {t(lang, 'lender_principal')}
              </span>
              <input
                type="number"
                inputMode="numeric"
                value={principalRs}
                onChange={(e) => setPrincipalRs(e.target.value)}
                className="w-full min-h-[48px] px-3.5 rounded-xl border border-slate-300 font-bold text-base tabular-nums"
              />
            </label>
            <label className="block">
              <span className="block text-xs font-bold text-slate-700 mb-1">
                {t(lang, 'lender_upfront')}
              </span>
              <input
                type="number"
                inputMode="numeric"
                value={upfrontRs}
                onChange={(e) => setUpfrontRs(e.target.value)}
                className="w-full min-h-[48px] px-3.5 rounded-xl border border-slate-300 font-bold text-base tabular-nums"
              />
            </label>
          </div>

          {mode === 'per_100_month' && (
            <div className="grid grid-cols-2 gap-3">
              <label className="block">
                <span className="block text-xs font-bold text-slate-700 mb-1">
                  {t(lang, 'lender_rate_100')}
                </span>
                <input
                  type="number"
                  inputMode="decimal"
                  value={rate100}
                  onChange={(e) => setRate100(e.target.value)}
                  className="w-full min-h-[48px] px-3.5 rounded-xl border border-slate-300 font-bold text-base tabular-nums"
                />
              </label>
              <label className="block">
                <span className="block text-xs font-bold text-slate-700 mb-1">
                  {t(lang, 'lender_months')}
                </span>
                <input
                  type="number"
                  inputMode="numeric"
                  min={1}
                  value={months}
                  onChange={(e) => setMonths(e.target.value)}
                  className="w-full min-h-[48px] px-3.5 rounded-xl border border-slate-300 font-bold text-base tabular-nums"
                />
              </label>
            </div>
          )}

          {mode === 'per_1000_period' && (
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
              <label className="block">
                <span className="block text-xs font-bold text-slate-700 mb-1">
                  {t(lang, 'lender_rate_1000')}
                </span>
                <input
                  type="number"
                  inputMode="decimal"
                  value={rate1000}
                  onChange={(e) => setRate1000(e.target.value)}
                  className="w-full min-h-[48px] px-3.5 rounded-xl border border-slate-300 font-bold text-base tabular-nums"
                />
              </label>
              <label className="block">
                <span className="block text-xs font-bold text-slate-700 mb-1">
                  {t(lang, 'lender_period_unit')}
                </span>
                <select
                  value={periodUnit}
                  onChange={(e) => setPeriodUnit(e.target.value as 'day' | 'week')}
                  className="w-full min-h-[48px] px-3 rounded-xl border border-slate-300 bg-white font-bold text-sm"
                >
                  <option value="day">{t(lang, 'lender_unit_day')}</option>
                  <option value="week">{t(lang, 'lender_unit_week')}</option>
                </select>
              </label>
              <label className="block">
                <span className="block text-xs font-bold text-slate-700 mb-1">
                  {t(lang, 'lender_duration')}
                </span>
                <input
                  type="number"
                  inputMode="numeric"
                  min={1}
                  value={periodCount}
                  onChange={(e) => setPeriodCount(e.target.value)}
                  className="w-full min-h-[48px] px-3.5 rounded-xl border border-slate-300 font-bold text-base tabular-nums"
                />
              </label>
            </div>
          )}

          {mode === 'lump_sum' && (
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
              <label className="block">
                <span className="block text-xs font-bold text-slate-700 mb-1">
                  {t(lang, 'lender_repay_total')}
                </span>
                <input
                  type="number"
                  inputMode="numeric"
                  value={repayRs}
                  onChange={(e) => setRepayRs(e.target.value)}
                  className="w-full min-h-[48px] px-3.5 rounded-xl border border-slate-300 font-bold text-base tabular-nums"
                />
              </label>
              <label className="block">
                <span className="block text-xs font-bold text-slate-700 mb-1">
                  {t(lang, 'lender_duration')}
                </span>
                <input
                  type="number"
                  inputMode="numeric"
                  min={1}
                  value={lumpCount}
                  onChange={(e) => setLumpCount(e.target.value)}
                  className="w-full min-h-[48px] px-3.5 rounded-xl border border-slate-300 font-bold text-base tabular-nums"
                />
              </label>
              <label className="block">
                <span className="block text-xs font-bold text-slate-700 mb-1">
                  {t(lang, 'lender_period_unit')}
                </span>
                <select
                  value={lumpUnit}
                  onChange={(e) => setLumpUnit(e.target.value as 'day' | 'week' | 'month')}
                  className="w-full min-h-[48px] px-3 rounded-xl border border-slate-300 bg-white font-bold text-sm"
                >
                  <option value="day">{t(lang, 'lender_unit_day')}</option>
                  <option value="week">{t(lang, 'lender_unit_week')}</option>
                  <option value="month">{t(lang, 'lender_unit_month')}</option>
                </select>
              </label>
            </div>
          )}
        </section>

        {/* Results Card */}
        <section className="bg-white rounded-2xl border border-slate-200 p-4 sm:p-5 space-y-4">
          {result.valid ? (
            <>
              {result.isVeryHigh ? (
                <div className="p-4 rounded-xl bg-red-50 border-2 border-red-300 space-y-1.5">
                  <div className="flex items-center gap-2 text-red-800 font-extrabold text-sm">
                    <ShieldAlert className="w-5 h-5 shrink-0" />
                    <span>{t(lang, 'lender_very_high_title')}</span>
                  </div>
                  <p className="text-sm text-red-900 font-medium">
                    {t(lang, 'lender_very_high_body')}
                  </p>
                </div>
              ) : (
                <div className="p-3.5 rounded-xl bg-teal-50 border border-teal-200 flex items-center gap-2 text-teal-900 font-bold text-sm">
                  <ShieldCheck className="w-5 h-5 shrink-0" />
                  <span>
                    {t(lang, 'lender_result_yearly')}: {Math.round(result.yearlyRatePct)}%
                  </span>
                </div>
              )}

              <dl className="grid grid-cols-2 gap-3">
                <div className="p-3 rounded-xl bg-slate-50 border border-slate-200">
                  <dt className="text-xs font-bold text-slate-600">
                    {t(lang, 'lender_result_yearly')}
                  </dt>
                  <dd
                    className={`mt-1 text-2xl font-extrabold tabular-nums ${
                      result.isVeryHigh ? 'text-red-800' : 'text-slate-900'
                    }`}
                  >
                    {result.yearlyRatePct > 9999
                      ? '>9,999%'
                      : `${Math.round(result.yearlyRatePct).toLocaleString('en-IN')}%`}
                  </dd>
                </div>
                <div className="p-3 rounded-xl bg-slate-50 border border-slate-200">
                  <dt className="text-xs font-bold text-slate-600">
                    {t(lang, 'lender_result_monthly')}
                  </dt>
                  <dd className="mt-1 text-2xl font-extrabold tabular-nums text-slate-900">
                    {result.monthlyRatePct.toFixed(1)}%
                  </dd>
                </div>
                <div className="p-3 rounded-xl bg-slate-50 border border-slate-200">
                  <dt className="text-xs font-bold text-slate-600">
                    {t(lang, 'lender_result_net')}
                  </dt>
                  <dd className="mt-1 text-lg font-extrabold tabular-nums text-slate-900">
                    {formatRupees(result.netReceivedPaise)}
                  </dd>
                </div>
                <div className="p-3 rounded-xl bg-slate-50 border border-slate-200">
                  <dt className="text-xs font-bold text-slate-600">
                    {t(lang, 'lender_result_repay')}
                  </dt>
                  <dd className="mt-1 text-lg font-extrabold tabular-nums text-slate-900">
                    {formatRupees(result.totalRepayPaise)}
                  </dd>
                </div>
              </dl>

              <div className="p-3.5 rounded-xl bg-amber-50 border border-amber-200 flex items-center justify-between gap-2">
                <span className="text-sm font-bold text-amber-950 flex items-center gap-2">
                  <Calculator className="w-4 h-4 shrink-0" />
                  {t(lang, 'lender_result_cover')}
                </span>
                <span className="text-lg font-extrabold tabular-nums text-amber-950">
                  {result.coverBefore}d → {result.coverAfter}d
                </span>
              </div>

              <button
                type="button"
                onClick={() => setConfirmImpact(true)}
                className="w-full min-h-[50px] rounded-xl bg-slate-900 text-white font-bold text-sm flex items-center justify-center gap-2"
              >
                <PlusCircle className="w-5 h-5" />
                <span>{t(lang, 'lender_add_obligation_btn')}</span>
              </button>

              {addedNotice && (
                <p className="text-sm font-bold text-[#0D6E6E]">{t(lang, 'lender_added_toast')}</p>
              )}
              <p className="text-xs text-slate-500">{t(lang, 'estimate_disclaimer')}</p>
            </>
          ) : (
            <p className="text-sm text-slate-600">{t(lang, 'lender_subtitle')}</p>
          )}
        </section>
      </div>

      {/* Cover Impact Preview before adding loan repayment */}
      {confirmImpact && (
        <div className="fixed inset-0 z-50 bg-black/50 flex items-center justify-center p-4">
          <div className="w-full max-w-md bg-white rounded-2xl p-6 space-y-4 shadow-xl">
            <div className="flex items-center gap-2 text-amber-800">
              <AlertTriangle className="w-6 h-6 shrink-0" />
              <h3 className="text-lg font-extrabold text-slate-900">{t(lang, 'impact_title')}</h3>
            </div>
            <p className="text-base font-bold text-slate-900 tabular-nums">
              {t(lang, 'impact_body', {
                before: result.coverBefore,
                after: result.coverAfter,
              })}
            </p>
            <div className="grid grid-cols-2 gap-3">
              <button
                type="button"
                onClick={() => setConfirmImpact(false)}
                className="min-h-[48px] rounded-xl border-2 border-slate-300 font-bold text-slate-800"
              >
                {t(lang, 'impact_cancel')}
              </button>
              <button
                type="button"
                onClick={handleConfirmAddRepayment}
                className="min-h-[48px] rounded-xl bg-slate-900 text-white font-bold"
              >
                {t(lang, 'impact_continue')}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
