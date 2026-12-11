import React, { useMemo, useRef, useState } from 'react';
import {
  CalendarCheck,
  Check,
  Copy,
  ExternalLink,
  FileText,
  Loader2,
  MessageCircle,
  Mic,
  MicOff,
  Plus,
  Printer,
  X,
} from 'lucide-react';
import {
  addDays,
  computeCoverDeltaForExtraCash,
  computeWageClaimOwed,
  formatRupees,
} from '../core/calculations';
import { AppState, WageClaim } from '../core/models';
import {
  createSpeechRecognition,
  isSpeechRecognitionSupported,
  speakAloud,
  SpeechRecognitionInstance,
} from '../core/speech';
import { ParsedVoiceWage, parseWageLocally } from '../core/voiceParser';
import { t } from '../i18n/translations';

interface WagesOwedPanelProps {
  state: AppState;
  todayStr: string;
  onAddClaim: (claim: WageClaim) => void;
  onUpdateClaim: (claim: WageClaim) => void;
  onToggleIncludePromised: (val: boolean) => void;
}

export const WagesOwedPanel: React.FC<WagesOwedPanelProps> = ({
  state,
  todayStr,
  onAddClaim,
  onUpdateClaim,
  onToggleIncludePromised,
}) => {
  const lang = state.settings.language;
  const speechSupported = useMemo(() => isSpeechRecognitionSupported(), []);

  const [showAddForm, setShowAddForm] = useState(false);
  const [employerName, setEmployerName] = useState('');
  const [rateRupees, setRateRupees] = useState('600');
  const [advanceRupees, setAdvanceRupees] = useState('');
  const [selectedDays, setSelectedDays] = useState<string[]>([]);
  const [promisedDate, setPromisedDate] = useState('');

  // Voice fill for Add Wage Record
  const [wageListening, setWageListening] = useState(false);
  const [wageThinking, setWageThinking] = useState(false);
  const [wageVoiceMsg, setWageVoiceMsg] = useState<string | null>(null);
  const recRef = useRef<SpeechRecognitionInstance | null>(null);

  // Advance / payment quick inline modal
  const [entryModal, setEntryModal] = useState<{
    claim: WageClaim;
    kind: 'advance' | 'payment';
  } | null>(null);
  const [entryAmountRs, setEntryAmountRs] = useState('');

  // Summary card print view
  const [summaryClaim, setSummaryClaim] = useState<WageClaim | null>(null);
  const [copiedId, setCopiedId] = useState<string | null>(null);

  const last21Days = useMemo(() => {
    const arr: string[] = [];
    for (let i = 20; i >= 0; i--) {
      arr.push(addDays(todayStr, -i));
    }
    return arr;
  }, [todayStr]);

  const toggleDay = (d: string) => {
    setSelectedDays((prev) =>
      prev.includes(d) ? prev.filter((x) => x !== d) : [...prev, d].sort()
    );
  };

  const applyParsedWage = (parsed: ParsedVoiceWage) => {
    if (parsed.employerName) setEmployerName(parsed.employerName);
    const days = parsed.daysWorked && parsed.daysWorked > 0 ? Math.min(21, Math.round(parsed.daysWorked)) : null;
    if (days) {
      setSelectedDays(last21Days.slice(-days));
    }
    if (parsed.ratePerDay && parsed.ratePerDay > 0) {
      setRateRupees(String(Math.round(parsed.ratePerDay)));
    } else if (parsed.amountPromised && parsed.amountPromised > 0 && days) {
      setRateRupees(String(Math.round(parsed.amountPromised / days)));
    }
    if (parsed.advanceTaken && parsed.advanceTaken > 0) {
      setAdvanceRupees(String(Math.round(parsed.advanceTaken)));
    }
    setWageVoiceMsg(t(lang, 'wages_voice_filled'));
    speakAloud(t(lang, 'wages_voice_filled'), lang);
  };

  const handleVoiceFillWage = () => {
    if (!speechSupported) return;
    if (wageListening) {
      try {
        recRef.current?.stop();
      } catch {
        // ignore
      }
      return;
    }
    setWageVoiceMsg(null);
    const rec = createSpeechRecognition(lang);
    if (!rec) return;
    recRef.current = rec;
    setWageListening(true);

    let transcript = '';
    let settled = false;
    const timer = window.setTimeout(() => {
      if (settled) return;
      settled = true;
      try {
        rec.stop();
      } catch {
        // ignore
      }
      setWageListening(false);
      setWageVoiceMsg(t(lang, 'add_voice_error_silence'));
    }, 8000);

    rec.onresult = (ev) => {
      let all = '';
      for (let i = 0; i < ev.results.length; i++) {
        all += ev.results[i][0].transcript + ' ';
      }
      transcript = all.trim();
    };

    rec.onerror = (ev) => {
      if (settled) return;
      settled = true;
      window.clearTimeout(timer);
      setWageListening(false);
      if (ev.error === 'not-allowed' || ev.error === 'service-not-allowed') {
        setWageVoiceMsg(t(lang, 'add_voice_error_permission'));
      } else {
        setWageVoiceMsg(t(lang, 'add_voice_error_generic'));
      }
    };

    rec.onend = async () => {
      if (settled) return;
      settled = true;
      window.clearTimeout(timer);
      setWageListening(false);
      if (!transcript.trim()) {
        setWageVoiceMsg(t(lang, 'add_voice_error_silence'));
        return;
      }

      setWageThinking(true);
      let parsed: ParsedVoiceWage | null = null;
      if (navigator.onLine) {
        try {
          const controller = new AbortController();
          const tid = window.setTimeout(() => controller.abort(), 8000);
          const res = await fetch('/api/voice/parse-wage', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ transcript, language: lang }),
            signal: controller.signal,
          });
          window.clearTimeout(tid);
          if (res.ok) {
            const data = await res.json();
            if (data?.parsed) parsed = data.parsed as ParsedVoiceWage;
          }
        } catch {
          // fallback below
        }
      }
      if (!parsed) {
        parsed = parseWageLocally(transcript);
      }
      setWageThinking(false);
      applyParsedWage(parsed);
    };

    try {
      rec.start();
    } catch {
      window.clearTimeout(timer);
      setWageListening(false);
      setWageVoiceMsg(t(lang, 'add_voice_error_generic'));
    }
  };

  const handleSaveClaim = () => {
    const ratePaise = Math.round(Number(rateRupees || '0') * 100);
    const advPaise = Math.round(Number(advanceRupees || '0') * 100);
    if (!employerName.trim() || ratePaise <= 0 || selectedDays.length === 0) return;
    onAddClaim({
      id: `wc_${Date.now()}`,
      employerName: employerName.trim(),
      ratePerDay: ratePaise,
      daysWorked: [...selectedDays].sort(),
      advances: advPaise > 0 ? [{ date: todayStr, amount: advPaise }] : [],
      payments: [],
      promisedDate: promisedDate || undefined,
      status: 'open',
    });
    setEmployerName('');
    setAdvanceRupees('');
    setSelectedDays([]);
    setPromisedDate('');
    setWageVoiceMsg(null);
    setShowAddForm(false);
  };

  const handleSaveAdvanceOrPayment = () => {
    if (!entryModal) return;
    const amtPaise = Math.round(Number(entryAmountRs || '0') * 100);
    if (amtPaise <= 0) return;
    const item = { date: todayStr, amount: amtPaise };
    const updated: WageClaim =
      entryModal.kind === 'advance'
        ? { ...entryModal.claim, advances: [...entryModal.claim.advances, item] }
        : { ...entryModal.claim, payments: [...entryModal.claim.payments, item] };
    onUpdateClaim(updated);
    setEntryAmountRs('');
    setEntryModal(null);
  };

  const buildReminderText = (claim: WageClaim) => {
    const totals = computeWageClaimOwed(claim);
    return t(lang, 'wages_reminder_template', {
      employer: claim.employerName,
      days: claim.daysWorked.length,
      rate: formatRupees(claim.ratePerDay),
      dates: claim.daysWorked.join(', '),
      received: formatRupees(totals.totalAdvances + totals.totalPayments),
      owed: formatRupees(totals.owed),
    });
  };

  const handleCopyReminder = async (claim: WageClaim) => {
    const msg = buildReminderText(claim);
    try {
      await navigator.clipboard.writeText(msg);
      setCopiedId(claim.id);
      setTimeout(() => setCopiedId(null), 2000);
    } catch {
      // ignore clipboard restriction
    }
  };

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="text-xl font-extrabold text-slate-900">{t(lang, 'wages_title')}</h2>
        <button
          type="button"
          onClick={() => setShowAddForm((v) => !v)}
          className="min-h-[48px] px-4 rounded-xl bg-[#0D6E6E] text-white font-bold text-sm flex items-center gap-2"
        >
          <Plus className="w-5 h-5" />
          <span>{t(lang, 'wages_add_btn')}</span>
        </button>
      </div>

      {/* Plain-language toggle: Count unpaid wages as half-money */}
      <div className="bg-white rounded-2xl border border-slate-200 p-4 flex items-center justify-between gap-3">
        <span className="text-sm font-bold text-slate-800">{t(lang, 'wages_toggle_50pct')}</span>
        <button
          type="button"
          role="switch"
          aria-checked={state.settings.includePromisedWagesInCover}
          onClick={() => onToggleIncludePromised(!state.settings.includePromisedWagesInCover)}
          className={`w-14 h-8 rounded-full p-1 transition-colors shrink-0 ${
            state.settings.includePromisedWagesInCover ? 'bg-[#0D6E6E]' : 'bg-slate-300'
          }`}
        >
          <span
            className={`block w-6 h-6 rounded-full bg-white shadow-sm transition-transform ${
              state.settings.includePromisedWagesInCover ? 'translate-x-6' : 'translate-x-0'
            }`}
          />
        </button>
      </div>

      {/* Add Wage Record Form with Voice Fill */}
      {showAddForm && (
        <div className="bg-white rounded-2xl border-2 border-[#0D6E6E] p-4 sm:p-5 space-y-4">
          {speechSupported && (
            <div className="space-y-2 pb-3 border-b border-slate-100">
              <button
                type="button"
                onClick={handleVoiceFillWage}
                disabled={wageThinking}
                className={`w-full min-h-[60px] px-4 rounded-xl font-extrabold text-base flex items-center justify-center gap-2.5 ${
                  wageListening
                    ? 'bg-red-700 text-white'
                    : 'bg-teal-50 border-2 border-[#0D6E6E] text-[#0D6E6E]'
                }`}
              >
                {wageThinking ? (
                  <>
                    <Loader2 className="w-5 h-5 animate-spin" />
                    <span>{t(lang, 'add_voice_thinking')}</span>
                  </>
                ) : wageListening ? (
                  <>
                    <MicOff className="w-5 h-5" />
                    <span>{t(lang, 'add_voice_listening')}</span>
                  </>
                ) : (
                  <>
                    <Mic className="w-6 h-6" />
                    <span>{t(lang, 'wages_voice_fill_btn')}</span>
                  </>
                )}
              </button>
              <p className="text-xs text-slate-600">{t(lang, 'wages_voice_hint')}</p>
              {wageVoiceMsg && (
                <p className="text-xs font-bold text-[#0D6E6E]">{wageVoiceMsg}</p>
              )}
            </div>
          )}

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <label className="block">
              <span className="block text-sm font-bold text-slate-700 mb-1">
                {t(lang, 'wages_employer')}
              </span>
              <input
                type="text"
                value={employerName}
                onChange={(e) => setEmployerName(e.target.value)}
                className="w-full min-h-[48px] px-3.5 rounded-xl border border-slate-300 text-base"
              />
            </label>
            <label className="block">
              <span className="block text-sm font-bold text-slate-700 mb-1">
                {t(lang, 'wages_rate')}
              </span>
              <input
                type="number"
                inputMode="numeric"
                value={rateRupees}
                onChange={(e) => setRateRupees(e.target.value)}
                className="w-full min-h-[48px] px-3.5 rounded-xl border border-slate-300 text-base font-bold tabular-nums"
              />
            </label>
          </div>

          <label className="block">
            <span className="block text-sm font-bold text-slate-700 mb-1">
              {t(lang, 'wages_advance_optional')}
            </span>
            <input
              type="number"
              inputMode="numeric"
              value={advanceRupees}
              onChange={(e) => setAdvanceRupees(e.target.value)}
              placeholder="0"
              className="w-full min-h-[48px] px-3.5 rounded-xl border border-slate-300 text-base font-bold tabular-nums"
            />
          </label>

          <div>
            <p className="text-sm font-bold text-slate-700 mb-2">{t(lang, 'wages_tap_days')}</p>
            <div className="grid grid-cols-7 gap-1.5">
              {last21Days.map((d) => {
                const picked = selectedDays.includes(d);
                return (
                  <button
                    key={d}
                    type="button"
                    onClick={() => toggleDay(d)}
                    className={`min-h-[48px] rounded-xl text-xs font-bold tabular-nums border ${
                      picked
                        ? 'bg-[#0D6E6E] border-[#0D6E6E] text-white'
                        : 'bg-slate-50 border-slate-200 text-slate-800 hover:border-slate-400'
                    }`}
                  >
                    {d.slice(8)}/{d.slice(5, 7)}
                  </button>
                );
              })}
            </div>
          </div>

          <label className="block">
            <span className="block text-sm font-bold text-slate-700 mb-1">
              {t(lang, 'wages_promised_date')}
            </span>
            <input
              type="date"
              value={promisedDate}
              onChange={(e) => setPromisedDate(e.target.value)}
              className="w-full min-h-[48px] px-3.5 rounded-xl border border-slate-300 text-base"
            />
          </label>

          <button
            type="button"
            disabled={!employerName.trim() || selectedDays.length === 0}
            onClick={handleSaveClaim}
            className="w-full min-h-[54px] rounded-xl bg-[#0D6E6E] disabled:bg-slate-300 text-white font-extrabold flex items-center justify-center gap-2"
          >
            <CalendarCheck className="w-5 h-5" />
            <span>{t(lang, 'wages_save_claim')}</span>
          </button>
        </div>
      )}

      {/* Existing Wage Claims */}
      {state.wageClaims.length === 0 ? (
        <div className="bg-white rounded-2xl border border-slate-200 p-6 text-center text-sm text-slate-600">
          {t(lang, 'wages_empty')}
        </div>
      ) : (
        <div className="space-y-3">
          {state.wageClaims.map((claim) => {
            const totals = computeWageClaimOwed(claim);
            const coverDelta = computeCoverDeltaForExtraCash(state, todayStr, totals.owed);
            const waUrl = `https://wa.me/?text=${encodeURIComponent(buildReminderText(claim))}`;

            return (
              <article
                key={claim.id}
                className="bg-white rounded-2xl border border-slate-200 p-4 sm:p-5 space-y-3.5"
              >
                <div className="flex items-start justify-between gap-3">
                  <div>
                    <h3 className="text-lg font-extrabold text-slate-900">{claim.employerName}</h3>
                    <p className="text-xs text-slate-600 mt-0.5 tabular-nums">
                      {t(lang, 'wages_days_count', {
                        count: claim.daysWorked.length,
                        rate: formatRupees(claim.ratePerDay),
                      })}{' '}
                      · {t(lang, 'wages_advances_label')}: {formatRupees(totals.totalAdvances)} ·{' '}
                      {t(lang, 'wages_payments_label')}: {formatRupees(totals.totalPayments)}
                    </p>
                  </div>
                  <div className="text-right shrink-0">
                    <span className="text-xs font-bold text-slate-500 block">
                      {t(lang, 'wages_owed_label')}
                    </span>
                    <span className="text-2xl font-extrabold tabular-nums text-amber-900">
                      {formatRupees(totals.owed)}
                    </span>
                  </div>
                </div>

                {totals.owed > 0 && (
                  <p className="text-sm font-bold text-[#0D6E6E]">
                    {t(lang, 'wages_if_paid', { days: coverDelta.deltaDays })}
                  </p>
                )}

                <div className="grid grid-cols-2 sm:grid-cols-4 gap-2">
                  <button
                    type="button"
                    onClick={() => setEntryModal({ claim, kind: 'advance' })}
                    className="min-h-[48px] px-3 rounded-xl border border-slate-300 bg-white text-slate-900 font-bold text-xs flex items-center justify-center gap-1.5"
                  >
                    <Plus className="w-4 h-4" />
                    <span>{t(lang, 'wages_add_advance')}</span>
                  </button>
                  <button
                    type="button"
                    onClick={() => setEntryModal({ claim, kind: 'payment' })}
                    className="min-h-[48px] px-3 rounded-xl border border-slate-300 bg-white text-slate-900 font-bold text-xs flex items-center justify-center gap-1.5"
                  >
                    <Check className="w-4 h-4 text-[#0D6E6E]" />
                    <span>{t(lang, 'wages_add_payment')}</span>
                  </button>
                  <a
                    href={waUrl}
                    target="_blank"
                    rel="noreferrer"
                    className="min-h-[48px] px-3 rounded-xl bg-[#0D6E6E] text-white font-bold text-xs flex items-center justify-center gap-1.5"
                  >
                    <MessageCircle className="w-4 h-4" />
                    <span>{t(lang, 'wages_send_reminder')}</span>
                  </a>
                  <button
                    type="button"
                    onClick={() => setSummaryClaim(claim)}
                    className="min-h-[48px] px-3 rounded-xl border border-slate-300 bg-slate-50 text-slate-900 font-bold text-xs flex items-center justify-center gap-1.5"
                  >
                    <FileText className="w-4 h-4" />
                    <span>{t(lang, 'wages_summary_card')}</span>
                  </button>
                </div>

                <div className="flex flex-wrap items-center justify-between gap-2 pt-2 border-t border-slate-100">
                  <button
                    type="button"
                    onClick={() => handleCopyReminder(claim)}
                    className="min-h-[48px] px-3 rounded-lg text-xs font-bold text-[#0D6E6E] flex items-center gap-1.5"
                  >
                    <Copy className="w-4 h-4" />
                    <span>
                      {copiedId === claim.id
                        ? t(lang, 'wages_copied')
                        : t(lang, 'wages_copy_reminder')}
                    </span>
                  </button>
                  {claim.status !== 'settled' && (
                    <button
                      type="button"
                      onClick={() => onUpdateClaim({ ...claim, status: 'settled' })}
                      className="min-h-[48px] px-3 rounded-lg text-xs font-bold text-slate-700 hover:text-slate-900 flex items-center gap-1.5"
                    >
                      <Check className="w-4 h-4" />
                      <span>{t(lang, 'wages_mark_settled')}</span>
                    </button>
                  )}
                </div>
              </article>
            );
          })}
        </div>
      )}

      {/* Legal Disclaimer & Labour Office TODO link */}
      <footer className="bg-slate-100 rounded-2xl p-4 space-y-2 text-xs text-slate-700">
        <p>{t(lang, 'wages_footer_notice')}</p>
        <a
          href="#labour-office-todo"
          onClick={(e) => e.preventDefault()}
          className="inline-flex items-center gap-1.5 font-bold text-[#0D6E6E] underline"
        >
          <ExternalLink className="w-3.5 h-3.5" />
          <span>{t(lang, 'wages_labour_office_todo')}</span>
        </a>
      </footer>

      {/* Advance / Payment Modal */}
      {entryModal && (
        <div className="fixed inset-0 z-50 bg-black/50 flex items-center justify-center p-4">
          <div className="w-full max-w-sm bg-white rounded-2xl p-5 space-y-4 shadow-xl">
            <div className="flex items-center justify-between gap-2">
              <h3 className="font-extrabold text-base text-slate-900">
                {entryModal.kind === 'advance'
                  ? t(lang, 'wages_add_advance')
                  : t(lang, 'wages_add_payment')}
              </h3>
              <button
                type="button"
                onClick={() => setEntryModal(null)}
                className="min-h-[48px] px-3 rounded-xl bg-slate-100 text-slate-800 font-bold text-xs flex items-center gap-1"
              >
                <X className="w-4 h-4" />
                <span>{t(lang, 'wages_close_btn')}</span>
              </button>
            </div>
            <label className="block">
              <span className="block text-sm font-bold text-slate-700 mb-1">
                {t(lang, 'wages_amount_prompt')}
              </span>
              <input
                type="number"
                inputMode="numeric"
                value={entryAmountRs}
                onChange={(e) => setEntryAmountRs(e.target.value)}
                className="w-full min-h-[52px] px-4 rounded-xl border-2 border-slate-300 text-xl font-bold tabular-nums"
              />
            </label>
            <button
              type="button"
              onClick={handleSaveAdvanceOrPayment}
              className="w-full min-h-[52px] rounded-xl bg-[#0D6E6E] text-white font-extrabold flex items-center justify-center gap-2"
            >
              <Check className="w-5 h-5" />
              <span>{t(lang, 'wages_save')}</span>
            </button>
          </div>
        </div>
      )}

      {/* Printable One-Page Summary Card Modal */}
      {summaryClaim && (
        <div className="fixed inset-0 z-50 bg-black/60 flex items-center justify-center p-4">
          <div className="w-full max-w-lg bg-white rounded-2xl p-6 space-y-4 shadow-xl max-h-[90vh] overflow-y-auto">
            {(() => {
              const totals = computeWageClaimOwed(summaryClaim);
              return (
                <>
                  <div className="flex items-center justify-between no-print">
                    <h3 className="text-lg font-extrabold text-slate-900">
                      {t(lang, 'wages_summary_card')}
                    </h3>
                    <button
                      type="button"
                      onClick={() => setSummaryClaim(null)}
                      className="min-h-[48px] px-3 rounded-xl bg-slate-100 text-slate-800 font-bold text-xs flex items-center gap-1"
                    >
                      <X className="w-4 h-4" />
                      <span>{t(lang, 'wages_close_btn')}</span>
                    </button>
                  </div>
                  <div className="border border-slate-300 rounded-xl p-4 space-y-3">
                    <div className="flex justify-between items-start border-b border-slate-200 pb-3">
                      <div>
                        <p className="font-extrabold text-lg">{summaryClaim.employerName}</p>
                        <p className="text-xs text-slate-600">
                          {t(lang, 'wages_days_count', {
                            count: summaryClaim.daysWorked.length,
                            rate: formatRupees(summaryClaim.ratePerDay),
                          })}
                        </p>
                      </div>
                      <p className="text-xl font-extrabold tabular-nums">
                        {formatRupees(totals.owed)}
                      </p>
                    </div>
                    <div className="text-xs space-y-1">
                      <p className="font-bold text-slate-700">{t(lang, 'wages_tap_days')}:</p>
                      <p className="tabular-nums text-slate-800">
                        {summaryClaim.daysWorked.join(', ')}
                      </p>
                    </div>
                    <div className="grid grid-cols-3 gap-2 pt-2 border-t border-slate-200 text-xs tabular-nums">
                      <div>
                        <span className="text-slate-500 block">{t(lang, 'pot_total')}</span>
                        <strong>{formatRupees(totals.grossEarned)}</strong>
                      </div>
                      <div>
                        <span className="text-slate-500 block">
                          {t(lang, 'wages_advances_label')}
                        </span>
                        <strong>{formatRupees(totals.totalAdvances)}</strong>
                      </div>
                      <div>
                        <span className="text-slate-500 block">
                          {t(lang, 'wages_payments_label')}
                        </span>
                        <strong>{formatRupees(totals.totalPayments)}</strong>
                      </div>
                    </div>
                    <p className="text-[11px] text-slate-500 pt-2 border-t border-slate-100">
                      {t(lang, 'wages_footer_notice')}
                    </p>
                  </div>
                  <div className="flex gap-2 no-print">
                    <button
                      type="button"
                      onClick={() => window.print()}
                      className="flex-1 min-h-[48px] rounded-xl bg-[#0D6E6E] text-white font-bold flex items-center justify-center gap-2"
                    >
                      <Printer className="w-5 h-5" />
                      <span>{t(lang, 'wages_print_btn')}</span>
                    </button>
                    <button
                      type="button"
                      onClick={() => setSummaryClaim(null)}
                      className="min-h-[48px] px-5 rounded-xl border border-slate-300 font-bold text-slate-800"
                    >
                      {t(lang, 'wages_close_btn')}
                    </button>
                  </div>
                </>
              );
            })()}
          </div>
        </div>
      )}
    </div>
  );
};
