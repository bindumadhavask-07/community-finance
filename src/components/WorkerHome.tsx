import React, { useState } from 'react';
import {
  AlertTriangle,
  ArrowDownLeft,
  ArrowUpRight,
  Banknote,
  ChevronDown,
  ChevronUp,
  CloudOff,
  Coins,
  PiggyBank,
  ShieldAlert,
  ShieldCheck,
  Smartphone,
  Volume2,
  VolumeX,
  Wallet,
} from 'lucide-react';
import { CoverSnapshot, formatRupees } from '../core/calculations';
import { AppState, Language } from '../core/models';
import { getSpeechLocale, t } from '../i18n/translations';

interface WorkerHomeProps {
  state: AppState;
  snapshot: CoverSnapshot;
  todayStr: string;
  isAfter6Pm: boolean;
  onQuickAdd: (type: 'income' | 'expense') => void;
  onToggleNoWorkToday: () => void;
  onOpenCashCount: () => void;
  onAcceptSetAside: (amountPaise: number) => void;
}

export const WorkerHome: React.FC<WorkerHomeProps> = ({
  state,
  snapshot,
  todayStr,
  isAfter6Pm,
  onQuickAdd,
  onToggleNoWorkToday,
  onOpenCashCount,
  onAcceptSetAside,
}) => {
  const lang: Language = state.settings.language;
  const [showWhy, setShowWhy] = useState(false);
  const [isSpeaking, setIsSpeaking] = useState(false);
  const [speechNotice, setSpeechNotice] = useState<string | null>(null);
  const [setAsideDismissed, setSetAsideDismissed] = useState(false);

  const todayLog = state.dayLogs.find((l) => l.date === todayStr);
  const isNoWorkToday = todayLog?.status === 'no_work';

  const statusStyles =
    snapshot.status === 'low'
      ? {
          cardBg: 'bg-red-50 border-red-300',
          badgeBg: 'bg-red-700 text-white',
          numberText: 'text-red-900',
          Icon: ShieldAlert,
          word: t(lang, 'cover_status_low'),
        }
      : snapshot.status === 'okay'
      ? {
          cardBg: 'bg-teal-50 border-teal-300',
          badgeBg: 'bg-[#0D6E6E] text-white',
          numberText: 'text-teal-950',
          Icon: ShieldCheck,
          word: t(lang, 'cover_status_okay'),
        }
      : {
          cardBg: 'bg-amber-50 border-amber-300',
          badgeBg: 'bg-amber-700 text-white',
          numberText: 'text-amber-950',
          Icon: AlertTriangle,
          word: t(lang, 'cover_status_careful'),
        };

  const StatusIcon = statusStyles.Icon;

  const handleReadAloud = () => {
    if (typeof window === 'undefined' || !('speechSynthesis' in window)) {
      setSpeechNotice(t(lang, 'home_speech_unavailable'));
      return;
    }
    if (isSpeaking) {
      window.speechSynthesis.cancel();
      setIsSpeaking(false);
      return;
    }
    setSpeechNotice(null);
    const safePart = snapshot.safeToSpend.essentialsOnly
      ? t(lang, 'safe_essentials_only')
      : `${t(lang, 'safe_to_spend_label')} ${formatRupees(snapshot.safeToSpend.safeToday)}`;
    const text = `${t(lang, 'home_cover_sentence', { days: snapshot.coverDays })}. ${statusStyles.word}. ${safePart}.`;

    const utter = new SpeechSynthesisUtterance(text);
    const targetLocale = getSpeechLocale(lang);
    utter.lang = targetLocale;
    const voices = window.speechSynthesis.getVoices();
    const matched = voices.find((v) => v.lang.toLowerCase().startsWith(lang));
    if (matched) utter.voice = matched;
    utter.onend = () => setIsSpeaking(false);
    utter.onerror = () => setIsSpeaking(false);
    window.speechSynthesis.cancel();
    setIsSpeaking(true);
    window.speechSynthesis.speak(utter);
  };

  return (
    <div className="space-y-4">
      {/* 1. Status Card FIRST: Bad-Day Cover + Listen button */}
      <section className={`rounded-2xl border-2 p-5 ${statusStyles.cardBg}`}>
        <div className="flex items-start justify-between gap-3">
          <div className="flex items-center gap-2 font-bold text-base">
            <span
              className={`inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-lg text-sm font-extrabold ${statusStyles.badgeBg}`}
            >
              <StatusIcon className="w-4 h-4 shrink-0" />
              <span>{statusStyles.word}</span>
            </span>
          </div>
          <button
            type="button"
            onClick={handleReadAloud}
            className="min-h-[48px] px-4 rounded-xl bg-white border-2 border-slate-300 text-slate-900 font-bold text-sm flex items-center gap-2 shrink-0 hover:bg-slate-50"
          >
            {isSpeaking ? (
              <>
                <VolumeX className="w-5 h-5 text-red-700" />
                <span>{t(lang, 'home_stop_aloud')}</span>
              </>
            ) : (
              <>
                <Volume2 className="w-5 h-5 text-[#0D6E6E]" />
                <span>{t(lang, 'home_read_aloud')}</span>
              </>
            )}
          </button>
        </div>

        <div className="mt-4">
          <div className={`text-5xl sm:text-6xl font-extrabold tabular-nums tracking-tight ${statusStyles.numberText}`}>
            {snapshot.coverDays}
          </div>
          <h1 className="text-xl sm:text-2xl font-extrabold text-slate-900 mt-1 text-balance">
            {t(lang, 'home_cover_sentence', { days: snapshot.coverDays })}
          </h1>
          <div className="mt-2 flex flex-wrap items-center gap-x-2 gap-y-1 text-sm text-slate-700 font-semibold">
            <span>{t(lang, 'cover_target_note', { target: snapshot.targetDays })}</span>
            {snapshot.isLeanMonth && (
              <>
                <span aria-hidden="true">·</span>
                <span className="font-bold text-amber-800">{t(lang, 'cover_lean_note')}</span>
              </>
            )}
            {snapshot.isFirstEstimate && (
              <>
                <span aria-hidden="true">·</span>
                <span className="font-bold text-amber-900">
                  {t(lang, 'first_estimate_label')}
                </span>
              </>
            )}
          </div>
          {speechNotice && <p className="mt-2 text-sm font-semibold text-amber-900">{speechNotice}</p>}
          <p className="mt-3 text-sm text-slate-700">{t(lang, 'estimate_disclaimer')}</p>
        </div>
      </section>

      {/* 2. Three Big Action Buttons immediately below status */}
      <section className="grid grid-cols-1 sm:grid-cols-3 gap-3">
        <button
          type="button"
          onClick={() => onQuickAdd('income')}
          className="min-h-[68px] px-5 py-3.5 rounded-2xl bg-[#0D6E6E] hover:bg-[#095858] active:scale-[0.99] text-white font-extrabold text-lg flex items-center justify-center gap-3 transition-transform"
        >
          <ArrowDownLeft className="w-6 h-6 shrink-0" />
          <span>{t(lang, 'btn_i_earned')}</span>
        </button>

        <button
          type="button"
          onClick={() => onQuickAdd('expense')}
          className="min-h-[68px] px-5 py-3.5 rounded-2xl bg-slate-900 hover:bg-slate-800 active:scale-[0.99] text-white font-extrabold text-lg flex items-center justify-center gap-3 transition-transform"
        >
          <ArrowUpRight className="w-6 h-6 shrink-0" />
          <span>{t(lang, 'btn_i_spent')}</span>
        </button>

        <button
          type="button"
          onClick={onToggleNoWorkToday}
          className={`min-h-[68px] px-5 py-3.5 rounded-2xl border-2 font-extrabold text-lg flex items-center justify-center gap-3 transition-colors ${
            isNoWorkToday
              ? 'bg-amber-100 border-amber-500 text-amber-950'
              : 'bg-white border-slate-300 text-slate-900 hover:border-slate-500'
          }`}
        >
          <CloudOff className="w-6 h-6 shrink-0" />
          <span>
            {isNoWorkToday ? t(lang, 'no_work_already') : t(lang, 'btn_no_work')}
          </span>
        </button>
      </section>

      {/* Good-Day Set-Aside suggestion card (only when earned above normal) */}
      {snapshot.goodDaySetAside && !setAsideDismissed && (
        <section className="bg-teal-50 rounded-2xl border-2 border-teal-300 p-4 sm:p-5 space-y-3">
          <div className="flex items-start gap-3">
            <div className="w-10 h-10 rounded-xl bg-[#0D6E6E] text-white flex items-center justify-center shrink-0">
              <PiggyBank className="w-5 h-5" />
            </div>
            <div>
              <h2 className="font-extrabold text-base text-slate-900">
                {t(lang, 'sa_card_title', {
                  amount: formatRupees(snapshot.goodDaySetAside.suggestedAmount),
                })}
              </h2>
              <p className="text-sm text-slate-700 mt-1">
                {t(lang, 'sa_card_body', {
                  amount: formatRupees(snapshot.goodDaySetAside.suggestedAmount),
                })}
              </p>
            </div>
          </div>
          <div className="flex flex-wrap gap-2.5">
            <button
              type="button"
              onClick={() => onAcceptSetAside(snapshot.goodDaySetAside!.suggestedAmount)}
              className="flex-1 min-h-[48px] px-4 rounded-xl bg-[#0D6E6E] text-white font-bold text-sm flex items-center justify-center gap-2"
            >
              <PiggyBank className="w-4 h-4 shrink-0" />
              <span>
                {t(lang, 'sa_accept_btn', {
                  amount: formatRupees(snapshot.goodDaySetAside.suggestedAmount),
                })}
              </span>
            </button>
            <button
              type="button"
              onClick={() => setSetAsideDismissed(true)}
              className="min-h-[48px] px-4 rounded-xl border-2 border-slate-300 bg-white text-slate-800 font-bold text-sm"
            >
              {t(lang, 'sa_dismiss_btn')}
            </button>
          </div>
        </section>
      )}

      {/* 3. Smaller compact Evening Cash Count card below actions */}
      <section
        className={`rounded-2xl border px-4 py-3 flex items-center justify-between gap-3 ${
          isAfter6Pm ? 'bg-amber-50 border-amber-300' : 'bg-white border-slate-200'
        }`}
      >
        <div className="flex items-center gap-2.5 min-w-0">
          <div
            className={`w-9 h-9 rounded-xl flex items-center justify-center shrink-0 ${
              isAfter6Pm ? 'bg-amber-700 text-white' : 'bg-slate-100 text-slate-800'
            }`}
          >
            <Coins className="w-5 h-5" />
          </div>
          <div className="min-w-0">
            <h2 className="font-extrabold text-sm text-slate-900 leading-tight">
              {t(lang, 'cc_card_title')}
            </h2>
            <p className="text-xs text-slate-600 truncate">{t(lang, 'cc_card_subtitle')}</p>
          </div>
        </div>
        <button
          type="button"
          onClick={onOpenCashCount}
          className="min-h-[48px] px-3.5 rounded-xl bg-slate-900 hover:bg-slate-800 text-white font-bold text-sm flex items-center justify-center gap-1.5 shrink-0"
        >
          <Banknote className="w-4 h-4 shrink-0" />
          <span>{t(lang, 'cc_open_btn')}</span>
        </button>
      </section>

      {/* 4. Safe-to-spend & Cash / UPI / Total moved lower */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <section className="bg-white rounded-2xl border border-slate-200 p-4 sm:p-5 flex flex-col justify-between">
          <div>
            <p className="text-sm font-bold text-slate-700">{t(lang, 'safe_to_spend_label')}</p>
            {snapshot.safeToSpend.essentialsOnly ? (
              <div className="mt-2 flex items-start gap-2.5 text-amber-900">
                <AlertTriangle className="w-6 h-6 text-amber-700 shrink-0 mt-0.5" />
                <div>
                  <p className="text-lg font-extrabold leading-snug">
                    {t(lang, 'safe_essentials_only')}
                  </p>
                  <p className="text-sm text-slate-700 mt-1 tabular-nums">
                    {t(lang, 'why_daily_essential')}: {formatRupees(snapshot.dailyEssential)}
                  </p>
                </div>
              </div>
            ) : (
              <p className="mt-1 text-3xl font-extrabold text-[#0D6E6E] tabular-nums">
                {formatRupees(snapshot.safeToSpend.safeToday)}
              </p>
            )}
          </div>
          <p className="mt-3 text-sm text-slate-600">{t(lang, 'estimate_disclaimer')}</p>
        </section>

        {/* Cash | UPI | Total */}
        <section className="bg-white rounded-2xl border border-slate-200 p-4 sm:p-5">
          <div className="grid grid-cols-3 divide-x divide-slate-200">
            <div className="pr-2">
              <div className="flex items-center gap-1 text-sm font-bold text-slate-700">
                <Banknote className="w-4 h-4 text-[#0D6E6E] shrink-0" />
                <span>{t(lang, 'pot_cash')}</span>
              </div>
              <p className="mt-1 text-lg sm:text-xl font-extrabold tabular-nums text-slate-900">
                {formatRupees(snapshot.balances.cash)}
              </p>
            </div>
            <div className="px-2.5">
              <div className="flex items-center gap-1 text-sm font-bold text-slate-700">
                <Smartphone className="w-4 h-4 text-[#0D6E6E] shrink-0" />
                <span>{t(lang, 'pot_upi')}</span>
              </div>
              <p className="mt-1 text-lg sm:text-xl font-extrabold tabular-nums text-slate-900">
                {formatRupees(snapshot.balances.upi)}
              </p>
            </div>
            <div className="pl-2.5">
              <div className="flex items-center gap-1 text-sm font-bold text-slate-700">
                <Wallet className="w-4 h-4 text-[#0D6E6E] shrink-0" />
                <span>{t(lang, 'pot_total')}</span>
              </div>
              <p className="mt-1 text-lg sm:text-xl font-extrabold tabular-nums text-[#0D6E6E]">
                {formatRupees(snapshot.balances.totalA)}
              </p>
            </div>
          </div>

          {/* Expandable "Why this number?" */}
          <div className="mt-4 pt-3 border-t border-slate-100">
            <button
              type="button"
              onClick={() => setShowWhy((v) => !v)}
              className="w-full min-h-[48px] flex items-center justify-between text-sm font-bold text-[#0D6E6E]"
            >
              <span>{showWhy ? t(lang, 'why_hide') : t(lang, 'why_this_number')}</span>
              {showWhy ? <ChevronUp className="w-5 h-5" /> : <ChevronDown className="w-5 h-5" />}
            </button>

            {showWhy && (
              <dl className="mt-2 space-y-2 text-sm">
                <div className="flex justify-between gap-2">
                  <dt className="text-slate-700">{t(lang, 'why_total_money')}</dt>
                  <dd className="font-bold tabular-nums">{formatRupees(snapshot.balances.totalA)}</dd>
                </div>
                <div className="flex justify-between gap-2">
                  <dt className="text-slate-700">{t(lang, 'why_daily_essential')}</dt>
                  <dd className="font-bold tabular-nums">{formatRupees(snapshot.dailyEssential)}</dd>
                </div>
                <div className="flex justify-between gap-2">
                  <dt className="text-slate-700">{t(lang, 'why_bills_7d')}</dt>
                  <dd className="font-bold tabular-nums">
                    {formatRupees(snapshot.obligationsDue7Days)}
                  </dd>
                </div>
                {snapshot.promisedWagesCredit > 0 && (
                  <div className="flex justify-between gap-2">
                    <dt className="text-slate-700">{t(lang, 'why_promised_wages')}</dt>
                    <dd className="font-bold tabular-nums text-teal-800">
                      +{formatRupees(snapshot.promisedWagesCredit)}
                    </dd>
                  </div>
                )}
                {snapshot.totalReservedLabel > 0 && (
                  <div className="flex justify-between gap-2">
                    <dt className="text-slate-700">{t(lang, 'why_reserve_label')}</dt>
                    <dd className="font-bold tabular-nums">
                      {formatRupees(snapshot.totalReservedLabel)}
                    </dd>
                  </div>
                )}
                <div className="flex justify-between gap-2">
                  <dt className="text-slate-700">{t(lang, 'why_income_range')}</dt>
                  <dd className="font-bold tabular-nums">
                    {formatRupees(snapshot.incomeStats.medianI)}
                  </dd>
                </div>
                <div className="flex justify-between gap-2">
                  <dt className="text-slate-700">{t(lang, 'why_bad_good_day')}</dt>
                  <dd className="font-bold tabular-nums">
                    {formatRupees(snapshot.incomeStats.p25)} / {formatRupees(snapshot.incomeStats.p75)}
                  </dd>
                </div>
              </dl>
            )}
          </div>
        </section>
      </div>
    </div>
  );
};
