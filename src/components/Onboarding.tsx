import React, { useState } from 'react';
import {
  ArrowLeft,
  ArrowRight,
  CalendarClock,
  Check,
  Coins,
  Database,
  Languages,
  Layers,
  ShieldCheck,
  Type,
  User,
  Users,
  Wallet,
} from 'lucide-react';
import { AppMode, Language, TextSize } from '../core/models';
import { t } from '../i18n/translations';

interface OnboardingProps {
  language: Language;
  textSize: TextSize;
  onChangeLanguage: (lang: Language) => void;
  onChangeTextSize: (size: TextSize) => void;
  onCompleteCustom: (params: {
    mode: AppMode;
    cashPaise: number;
    upiPaise: number;
    startingDailyEssentialPaise: number;
  }) => void;
  onStartEmpty: (mode: AppMode) => void;
  onLoadDemo: (mode: AppMode) => void;
}

type IncomeRhythm = 'irregular' | 'fixed' | 'both';
type ExpenseScope = 'mine' | 'family';

export const Onboarding: React.FC<OnboardingProps> = ({
  language,
  textSize,
  onChangeLanguage,
  onChangeTextSize,
  onCompleteCustom,
  onStartEmpty,
  onLoadDemo,
}) => {
  const [step, setStep] = useState<1 | 2 | 3>(1);
  const [rhythm, setRhythm] = useState<IncomeRhythm>('irregular');
  const [scope, setScope] = useState<ExpenseScope>('mine');
  const [cashInput, setCashInput] = useState('500');
  const [upiInput, setUpiInput] = useState('1000');
  const [essentialInput, setEssentialInput] = useState('250');

  const resolvedMode: AppMode =
    rhythm === 'irregular' || rhythm === 'both'
      ? 'worker'
      : scope === 'family'
      ? 'household'
      : 'student';

  const modeLabelKey =
    resolvedMode === 'worker'
      ? 'mode_worker'
      : resolvedMode === 'household'
      ? 'mode_household'
      : 'mode_student';

  const parsePaise = (raw: string) => {
    const n = Number(raw.replace(/[^0-9.]/g, ''));
    return Number.isFinite(n) && n > 0 ? Math.round(n * 100) : 0;
  };

  return (
    <div className="min-h-screen bg-[#F6F8F7] text-[#0F2422] flex flex-col justify-between p-4 sm:p-6">
      <div className="w-full max-w-xl mx-auto">
        {/* Top wordmark & step progress */}
        <div className="flex items-center justify-between py-2 mb-4">
          <div className="flex items-center gap-2.5">
            <div className="w-10 h-10 rounded-xl bg-[#0D6E6E] text-white flex items-center justify-center shrink-0">
              <Wallet className="w-5 h-5" />
            </div>
            <span className="font-bold text-lg tracking-tight">{t(language, 'app_name')}</span>
          </div>
          <span className="text-sm font-semibold text-slate-600 tabular-nums">{step} / 3</span>
        </div>

        {/* Step bar */}
        <div className="grid grid-cols-3 gap-2 mb-6" aria-hidden="true">
          {[1, 2, 3].map((s) => (
            <div
              key={s}
              className={`h-1.5 rounded-full transition-colors ${
                s <= step ? 'bg-[#0D6E6E]' : 'bg-slate-200'
              }`}
            />
          ))}
        </div>

        {/* Step 1: Language & Text Size */}
        {step === 1 && (
          <div className="bg-white rounded-2xl border border-slate-200 p-5 sm:p-6 space-y-6">
            <div>
              <h1 className="text-2xl font-extrabold tracking-tight text-slate-900">
                {t(language, 'ob_welcome')}
              </h1>
              <p className="mt-2 text-slate-700 leading-relaxed">{t(language, 'ob_subtitle')}</p>
            </div>

            <div className="space-y-3">
              <div className="flex items-center gap-2 text-sm font-semibold text-slate-700">
                <Languages className="w-4 h-4 text-[#0D6E6E]" />
                <span>{t(language, 'ob_language')}</span>
              </div>
              <div className="grid grid-cols-1 sm:grid-cols-3 gap-2.5">
                {(
                  [
                    { code: 'en', label: 'English' },
                    { code: 'kn', label: 'ಕನ್ನಡ' },
                    { code: 'hi', label: 'हिन्दी' },
                  ] as const
                ).map((item) => {
                  const active = language === item.code;
                  return (
                    <button
                      key={item.code}
                      type="button"
                      onClick={() => onChangeLanguage(item.code)}
                      className={`min-h-[56px] px-4 rounded-xl border-2 font-bold text-base flex items-center justify-center gap-2 transition-colors ${
                        active
                          ? 'bg-[#0D6E6E] border-[#0D6E6E] text-white'
                          : 'bg-white border-slate-300 text-slate-900 hover:border-[#0D6E6E]'
                      }`}
                    >
                      {active && <Check className="w-5 h-5 shrink-0" />}
                      <span>{item.label}</span>
                    </button>
                  );
                })}
              </div>
            </div>

            <div className="space-y-3">
              <div className="flex items-center gap-2 text-sm font-semibold text-slate-700">
                <Type className="w-4 h-4 text-[#0D6E6E]" />
                <span>{t(language, 'ob_text_size')}</span>
              </div>
              <div className="grid grid-cols-2 gap-3">
                {(
                  [
                    { val: 'normal', label: t(language, 'ob_text_normal') },
                    { val: 'large', label: t(language, 'ob_text_large') },
                  ] as const
                ).map((opt) => {
                  const active = textSize === opt.val;
                  return (
                    <button
                      key={opt.val}
                      type="button"
                      onClick={() => onChangeTextSize(opt.val)}
                      className={`min-h-[52px] px-4 rounded-xl border-2 font-bold flex items-center justify-center gap-2 transition-colors ${
                        active
                          ? 'bg-teal-50 border-[#0D6E6E] text-[#0D6E6E]'
                          : 'bg-white border-slate-300 text-slate-800 hover:border-slate-400'
                      }`}
                    >
                      {active && <Check className="w-4 h-4 shrink-0" />}
                      <span className={opt.val === 'large' ? 'text-lg' : 'text-base'}>
                        {opt.label}
                      </span>
                    </button>
                  );
                })}
              </div>
            </div>

            <div className="pt-2 border-t border-slate-100 text-sm text-slate-600 flex items-start gap-2.5">
              <ShieldCheck className="w-5 h-5 text-[#0D6E6E] shrink-0 mt-0.5" />
              <span>{t(language, 'records_only_banner')}</span>
            </div>

            <button
              type="button"
              onClick={() => setStep(2)}
              className="w-full min-h-[56px] rounded-xl bg-[#0D6E6E] hover:bg-[#095858] text-white font-bold text-base flex items-center justify-center gap-2 transition-colors"
            >
              <span>{t(language, 'ob_next')}</span>
              <ArrowRight className="w-5 h-5" />
            </button>
          </div>
        )}

        {/* Step 2: Two big-icon questions */}
        {step === 2 && (
          <div className="bg-white rounded-2xl border border-slate-200 p-5 sm:p-6 space-y-6">
            <div className="space-y-3">
              <h2 className="text-xl font-extrabold text-slate-900">
                {t(language, 'ob_q1_title')}
              </h2>
              <div className="grid grid-cols-1 gap-2.5">
                {(
                  [
                    {
                      id: 'irregular',
                      label: t(language, 'ob_q1_irregular'),
                      Icon: Coins,
                    },
                    {
                      id: 'fixed',
                      label: t(language, 'ob_q1_fixed'),
                      Icon: CalendarClock,
                    },
                    {
                      id: 'both',
                      label: t(language, 'ob_q1_both'),
                      Icon: Layers,
                    },
                  ] as const
                ).map(({ id, label, Icon }) => {
                  const active = rhythm === id;
                  return (
                    <button
                      key={id}
                      type="button"
                      onClick={() => setRhythm(id)}
                      className={`min-h-[60px] px-4 py-3 rounded-xl border-2 text-left flex items-center gap-3.5 transition-colors ${
                        active
                          ? 'bg-teal-50 border-[#0D6E6E] text-[#0F2422]'
                          : 'bg-white border-slate-200 text-slate-800 hover:border-slate-400'
                      }`}
                    >
                      <div
                        className={`w-10 h-10 rounded-xl flex items-center justify-center shrink-0 ${
                          active ? 'bg-[#0D6E6E] text-white' : 'bg-slate-100 text-slate-700'
                        }`}
                      >
                        <Icon className="w-5 h-5" />
                      </div>
                      <span className="font-bold text-base flex-1">{label}</span>
                      {active && <Check className="w-5 h-5 text-[#0D6E6E] shrink-0" />}
                    </button>
                  );
                })}
              </div>
            </div>

            <div className="space-y-3 pt-2 border-t border-slate-100">
              <h2 className="text-xl font-extrabold text-slate-900">
                {t(language, 'ob_q2_title')}
              </h2>
              <div className="grid grid-cols-2 gap-3">
                {(
                  [
                    { id: 'mine', label: t(language, 'ob_q2_mine'), Icon: User },
                    { id: 'family', label: t(language, 'ob_q2_family'), Icon: Users },
                  ] as const
                ).map(({ id, label, Icon }) => {
                  const active = scope === id;
                  return (
                    <button
                      key={id}
                      type="button"
                      onClick={() => setScope(id)}
                      className={`min-h-[76px] p-3.5 rounded-xl border-2 flex flex-col items-center justify-center gap-2 transition-colors ${
                        active
                          ? 'bg-teal-50 border-[#0D6E6E] text-[#0F2422]'
                          : 'bg-white border-slate-200 text-slate-800 hover:border-slate-400'
                      }`}
                    >
                      <Icon className={`w-6 h-6 ${active ? 'text-[#0D6E6E]' : 'text-slate-600'}`} />
                      <span className="font-bold text-sm text-center">{label}</span>
                    </button>
                  );
                })}
              </div>
            </div>

            <p className="text-sm font-semibold text-[#0D6E6E]">
              {t(language, 'ob_mode_detected', { mode: t(language, modeLabelKey) })}
            </p>

            <div className="flex gap-3">
              <button
                type="button"
                onClick={() => setStep(1)}
                className="min-h-[54px] px-5 rounded-xl border-2 border-slate-300 bg-white text-slate-800 font-bold flex items-center justify-center gap-2"
              >
                <ArrowLeft className="w-5 h-5" />
                <span>{t(language, 'ob_back')}</span>
              </button>
              <button
                type="button"
                onClick={() => setStep(3)}
                className="flex-1 min-h-[54px] rounded-xl bg-[#0D6E6E] hover:bg-[#095858] text-white font-bold flex items-center justify-center gap-2"
              >
                <span>{t(language, 'ob_next')}</span>
                <ArrowRight className="w-5 h-5" />
              </button>
            </div>
          </div>
        )}

        {/* Step 3: Starting Cash, UPI, Daily Essential + Start empty / Load demo data */}
        {step === 3 && (
          <div className="bg-white rounded-2xl border border-slate-200 p-5 sm:p-6 space-y-5">
            <div>
              <h2 className="text-xl font-extrabold text-slate-900">
                {t(language, 'ob_step3_title')}
              </h2>
              <p className="text-sm text-slate-600 mt-1">
                {t(language, 'ob_mode_detected', { mode: t(language, modeLabelKey) })}
              </p>
            </div>

            <div className="space-y-4">
              <label className="block">
                <span className="block text-sm font-bold text-slate-800 mb-1.5">
                  {t(language, 'ob_starting_cash')}
                </span>
                <input
                  type="number"
                  inputMode="numeric"
                  min={0}
                  value={cashInput}
                  onChange={(e) => setCashInput(e.target.value)}
                  className="w-full min-h-[52px] px-4 rounded-xl border-2 border-slate-300 text-lg font-bold tabular-nums focus:outline-none focus:border-[#0D6E6E]"
                />
              </label>

              <label className="block">
                <span className="block text-sm font-bold text-slate-800 mb-1.5">
                  {t(language, 'ob_starting_upi')}
                </span>
                <input
                  type="number"
                  inputMode="numeric"
                  min={0}
                  value={upiInput}
                  onChange={(e) => setUpiInput(e.target.value)}
                  className="w-full min-h-[52px] px-4 rounded-xl border-2 border-slate-300 text-lg font-bold tabular-nums focus:outline-none focus:border-[#0D6E6E]"
                />
              </label>

              <label className="block">
                <span className="block text-sm font-bold text-slate-800 mb-1.5">
                  {t(language, 'ob_starting_essential')}
                </span>
                <input
                  type="number"
                  inputMode="numeric"
                  min={1}
                  value={essentialInput}
                  onChange={(e) => setEssentialInput(e.target.value)}
                  className="w-full min-h-[52px] px-4 rounded-xl border-2 border-slate-300 text-lg font-bold tabular-nums focus:outline-none focus:border-[#0D6E6E]"
                />
              </label>
            </div>

            <div className="space-y-2.5 pt-2">
              <button
                type="button"
                onClick={() =>
                  onCompleteCustom({
                    mode: resolvedMode,
                    cashPaise: parsePaise(cashInput),
                    upiPaise: parsePaise(upiInput),
                    startingDailyEssentialPaise: Math.max(1000, parsePaise(essentialInput)),
                  })
                }
                className="w-full min-h-[56px] rounded-xl bg-[#0D6E6E] hover:bg-[#095858] text-white font-bold text-base flex items-center justify-center gap-2"
              >
                <Check className="w-5 h-5" />
                <span>{t(language, 'ob_start_with_values')}</span>
              </button>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
                <button
                  type="button"
                  onClick={() => onLoadDemo(resolvedMode)}
                  className="min-h-[52px] px-4 rounded-xl border-2 border-[#0D6E6E] bg-teal-50 text-[#0D6E6E] font-bold flex items-center justify-center gap-2"
                >
                  <Database className="w-5 h-5 shrink-0" />
                  <span>{t(language, 'ob_load_demo')}</span>
                </button>
                <button
                  type="button"
                  onClick={() => onStartEmpty(resolvedMode)}
                  className="min-h-[52px] px-4 rounded-xl border-2 border-slate-300 bg-white text-slate-800 font-bold flex items-center justify-center gap-2"
                >
                  <Wallet className="w-5 h-5 shrink-0" />
                  <span>{t(language, 'ob_start_empty')}</span>
                </button>
              </div>

              <button
                type="button"
                onClick={() => setStep(2)}
                className="w-full min-h-[48px] text-sm font-bold text-slate-600 flex items-center justify-center gap-1.5"
              >
                <ArrowLeft className="w-4 h-4" />
                <span>{t(language, 'ob_back')}</span>
              </button>
            </div>
          </div>
        )}
      </div>

      <p className="text-center text-xs text-slate-500 mt-6">
        {t(language, 'offline_ready')} · {t(language, 'estimate_disclaimer')}
      </p>
    </div>
  );
};
