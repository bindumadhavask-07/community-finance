import React, { useEffect, useMemo, useRef, useState } from 'react';
import {
  ChevronDown,
  ChevronUp,
  Loader2,
  MessageCircle,
  Mic,
  MicOff,
  Phone,
  Send,
  Volume2,
  WifiOff,
  X,
} from 'lucide-react';
import {
  computeWageClaimOwed,
  CoverSnapshot,
  isoToDateStr,
} from '../core/calculations';
import { AppState } from '../core/models';
import {
  createSpeechRecognition,
  isSpeechRecognitionSupported,
  speakAloud,
  SpeechRecognitionInstance,
  stopSpeaking,
} from '../core/speech';
import { t } from '../i18n/translations';

interface SupportChatWidgetProps {
  state: AppState;
  snapshot: CoverSnapshot;
  todayStr: string;
}

interface ChatMessage {
  id: string;
  role: 'user' | 'assistant';
  text: string;
}

const HUMAN_PHONE_HREF = 'tel:+910000000000';
const HUMAN_WA_HREF = 'https://wa.me/910000000000';

export const SupportChatWidget: React.FC<SupportChatWidgetProps> = ({
  state,
  snapshot,
  todayStr,
}) => {
  const lang = state.settings.language;
  const speechSupported = useMemo(() => isSpeechRecognitionSupported(), []);

  const [open, setOpen] = useState(false);
  const [isOnline, setIsOnline] = useState(
    typeof navigator !== 'undefined' ? navigator.onLine : true
  );
  const [inputText, setInputText] = useState('');
  const [loading, setLoading] = useState(false);
  const [listening, setListening] = useState(false);
  const [voiceNote, setVoiceNote] = useState<string | null>(null);
  const [expandedFaq, setExpandedFaq] = useState<number | null>(1);
  const [messages, setMessages] = useState<ChatMessage[]>([]);

  const recRef = useRef<SpeechRecognitionInstance | null>(null);
  const scrollRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    const onOn = () => setIsOnline(true);
    const onOff = () => setIsOnline(false);
    window.addEventListener('online', onOn);
    window.addEventListener('offline', onOff);
    return () => {
      window.removeEventListener('online', onOn);
      window.removeEventListener('offline', onOff);
    };
  }, []);

  useEffect(() => {
    if (open && scrollRef.current) {
      scrollRef.current.scrollTop = scrollRef.current.scrollHeight;
    }
  }, [open, messages, loading]);

  // Read-only JSON summary of current app numbers passed to Gemini
  const accountSummary = useMemo(() => {
    const todayEssentialPaise = state.transactions
      .filter(
        (tx) =>
          tx.type === 'expense' &&
          tx.isEssential &&
          isoToDateStr(tx.occurredAt) === todayStr
      )
      .reduce((sum, tx) => sum + tx.amount, 0);

    const unpaidWagesPaise = state.wageClaims
      .filter((c) => c.status === 'open')
      .reduce((sum, c) => sum + computeWageClaimOwed(c).owed, 0);

    return {
      mode: state.settings.mode,
      cashRupees: Math.round(snapshot.balances.cash / 100),
      upiRupees: Math.round(snapshot.balances.upi / 100),
      totalMoneyRupees: Math.round(snapshot.balances.totalA / 100),
      badDayCoverDays: snapshot.coverDays,
      coverStatus: snapshot.status,
      todayEssentialSpendRupees: Math.round(todayEssentialPaise / 100),
      dailyEssentialMedianRupees: Math.round(snapshot.dailyEssential / 100),
      safeToSpendTodayRupees: Math.round(snapshot.safeToSpend.safeToday / 100),
      spendOnlyOnMustHavesToday: snapshot.safeToSpend.essentialsOnly,
      billsDueNext7DaysRupees: Math.round(snapshot.obligationsDue7Days / 100),
      unpaidWagesOwedRupees: Math.round(unpaidWagesPaise / 100),
    };
  }, [state, snapshot, todayStr]);

  const faqIndices = [1, 2, 3, 4, 5, 6, 7];

  const quickChips = [
    t(lang, 'chat_quick_1'),
    t(lang, 'chat_quick_2', { days: snapshot.coverDays }),
    t(lang, 'chat_quick_3'),
  ];

  const sendMessage = async (rawText: string) => {
    const trimmed = rawText.trim();
    if (!trimmed || loading) return;
    setInputText('');
    setVoiceNote(null);

    const userMsg: ChatMessage = {
      id: `u_${Date.now()}`,
      role: 'user',
      text: trimmed,
    };
    const nextHistory = [...messages, userMsg];
    setMessages(nextHistory);

    if (!isOnline) {
      setMessages((prev) => [
        ...prev,
        {
          id: `a_${Date.now()}`,
          role: 'assistant',
          text: t(lang, 'chat_offline_banner'),
        },
      ]);
      return;
    }

    setLoading(true);
    try {
      const controller = new AbortController();
      const tid = window.setTimeout(() => controller.abort(), 12000);
      const res = await fetch('/api/support/chat', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          message: trimmed,
          history: nextHistory.slice(-6).map((m) => ({ role: m.role, text: m.text })),
          language: lang,
          accountSummary,
        }),
        signal: controller.signal,
      });
      window.clearTimeout(tid);
      if (!res.ok) {
        throw new Error('Chat request failed');
      }
      const data = await res.json();
      const replyText =
        typeof data?.reply === 'string' && data.reply.trim()
          ? data.reply.trim()
          : t(lang, 'chat_error_fallback');
      setMessages((prev) => [
        ...prev,
        { id: `a_${Date.now()}`, role: 'assistant', text: replyText },
      ]);
    } catch {
      setMessages((prev) => [
        ...prev,
        {
          id: `a_${Date.now()}`,
          role: 'assistant',
          text: t(lang, 'chat_error_fallback'),
        },
      ]);
    } finally {
      setLoading(false);
    }
  };

  const handleVoiceQuestion = () => {
    if (!speechSupported) return;
    if (listening) {
      try {
        recRef.current?.stop();
      } catch {
        // ignore
      }
      return;
    }
    if (!isOnline) {
      setVoiceNote(t(lang, 'add_voice_error_offline'));
      return;
    }
    stopSpeaking();
    setVoiceNote(null);
    const rec = createSpeechRecognition(lang);
    if (!rec) return;
    recRef.current = rec;
    setListening(true);

    let heard = '';
    let settled = false;
    const timer = window.setTimeout(() => {
      if (settled) return;
      settled = true;
      try {
        rec.stop();
      } catch {
        // ignore
      }
      setListening(false);
      setVoiceNote(t(lang, 'add_voice_error_silence'));
    }, 8000);

    rec.onresult = (ev) => {
      let all = '';
      for (let i = 0; i < ev.results.length; i++) {
        all += ev.results[i][0].transcript + ' ';
      }
      heard = all.trim();
      setInputText(heard);
    };

    rec.onerror = (ev) => {
      if (settled) return;
      settled = true;
      window.clearTimeout(timer);
      setListening(false);
      if (ev.error === 'not-allowed' || ev.error === 'service-not-allowed') {
        setVoiceNote(t(lang, 'add_voice_error_permission'));
      } else {
        setVoiceNote(t(lang, 'add_voice_error_generic'));
      }
    };

    rec.onend = () => {
      if (settled) return;
      settled = true;
      window.clearTimeout(timer);
      setListening(false);
      if (heard.trim()) {
        void sendMessage(heard.trim());
      } else {
        setVoiceNote(t(lang, 'add_voice_error_silence'));
      }
    };

    try {
      rec.start();
    } catch {
      window.clearTimeout(timer);
      setListening(false);
      setVoiceNote(t(lang, 'add_voice_error_generic'));
    }
  };

  return (
    <>
      {/* Floating Round Help Button (56px+, bottom-right above bottom nav, never covering main buttons) */}
      {!open && (
        <button
          type="button"
          onClick={() => setOpen(true)}
          aria-label={t(lang, 'chat_fab_label')}
          className="fixed bottom-[76px] right-4 lg:bottom-6 lg:right-6 z-40 min-w-[56px] h-[56px] px-4 rounded-full bg-[#0D6E6E] hover:bg-[#095858] text-white shadow-lg flex items-center justify-center gap-2 font-extrabold text-sm no-print"
        >
          <span className="relative flex items-center justify-center">
            <MessageCircle className="w-5 h-5" />
            <Mic className="w-3 h-3 -ml-1.5 mt-2.5 bg-[#0D6E6E] rounded-full" />
          </span>
          <span>{t(lang, 'chat_fab_label')}</span>
        </button>
      )}

      {/* Full-Height Chat Sheet */}
      {open && (
        <div
          role="dialog"
          aria-modal="true"
          aria-label={t(lang, 'chat_title')}
          className="fixed inset-0 z-50 bg-black/50 flex justify-end no-print"
        >
          <div className="w-full lg:max-w-lg h-full bg-[#F6F8F7] flex flex-col shadow-2xl">
            {/* Header */}
            <header className="bg-[#0D6E6E] text-white px-4 py-3.5 flex items-center justify-between gap-2 shrink-0">
              <div className="min-w-0">
                <h2 className="text-lg font-extrabold truncate">{t(lang, 'chat_title')}</h2>
                <p className="text-xs text-teal-100 truncate">{t(lang, 'chat_subtitle')}</p>
              </div>
              <button
                type="button"
                onClick={() => {
                  stopSpeaking();
                  setOpen(false);
                }}
                className="min-h-[48px] px-3.5 rounded-xl bg-white/15 hover:bg-white/25 text-white font-bold text-sm flex items-center gap-1.5 shrink-0"
              >
                <X className="w-5 h-5" />
                <span>{t(lang, 'wages_close_btn')}</span>
              </button>
            </header>

            {/* Always-Visible "Talk to a human" Bar */}
            <div className="bg-amber-50 border-b border-amber-200 px-4 py-3 flex flex-wrap items-center justify-between gap-2 shrink-0">
              <div className="text-xs sm:text-sm font-extrabold text-amber-950">
                <span>{t(lang, 'chat_human_btn')}</span>
                <span className="block text-xs font-semibold text-amber-900">
                  {t(lang, 'chat_human_number_label')}
                </span>
              </div>
              <div className="flex items-center gap-2">
                <a
                  href={HUMAN_PHONE_HREF}
                  className="min-h-[48px] px-3.5 rounded-xl bg-slate-900 text-white font-bold text-xs flex items-center gap-1.5"
                >
                  <Phone className="w-4 h-4 shrink-0" />
                  <span>{t(lang, 'chat_human_call')}</span>
                </a>
                <a
                  href={HUMAN_WA_HREF}
                  target="_blank"
                  rel="noreferrer"
                  className="min-h-[48px] px-3.5 rounded-xl bg-emerald-700 text-white font-bold text-xs flex items-center gap-1.5"
                >
                  <MessageCircle className="w-4 h-4 shrink-0" />
                  <span>{t(lang, 'chat_human_wa')}</span>
                </a>
              </div>
            </div>

            {/* Scrollable Body */}
            <div ref={scrollRef} className="flex-1 overflow-y-auto p-4 space-y-4">
              {/* Offline Banner + 7 Pre-written FAQs */}
              {!isOnline && (
                <div className="p-3.5 rounded-2xl bg-amber-100 border border-amber-300 flex items-start gap-2.5 text-sm font-bold text-amber-950">
                  <WifiOff className="w-5 h-5 shrink-0 mt-0.5" />
                  <span>{t(lang, 'chat_offline_banner')}</span>
                </div>
              )}

              {/* Welcome message */}
              <div className="bg-white rounded-2xl border border-slate-200 p-4 space-y-2.5">
                <p className="text-base font-medium text-slate-900 leading-relaxed">
                  {t(lang, 'chat_welcome')}
                </p>
                <button
                  type="button"
                  onClick={() => speakAloud(t(lang, 'chat_welcome'), lang)}
                  className="min-h-[44px] px-3 rounded-xl bg-teal-50 text-[#0D6E6E] font-bold text-xs inline-flex items-center gap-1.5"
                >
                  <Volume2 className="w-4 h-4" />
                  <span>{t(lang, 'chat_listen_reply')}</span>
                </button>
              </div>

              {/* Quick-Question Chips */}
              <div className="flex flex-wrap gap-2">
                {quickChips.map((q) => (
                  <button
                    key={q}
                    type="button"
                    onClick={() => void sendMessage(q)}
                    className="min-h-[48px] px-4 py-2 rounded-xl bg-white border-2 border-[#0D6E6E]/40 text-[#0D6E6E] font-bold text-sm text-left hover:bg-teal-50"
                  >
                    {q}
                  </button>
                ))}
              </div>

              {/* Chat Thread */}
              {messages.map((msg) => (
                <div
                  key={msg.id}
                  className={`flex ${msg.role === 'user' ? 'justify-end' : 'justify-start'}`}
                >
                  <div
                    className={`max-w-[90%] rounded-2xl p-4 space-y-2 ${
                      msg.role === 'user'
                        ? 'bg-[#0D6E6E] text-white'
                        : 'bg-white border border-slate-200 text-slate-900'
                    }`}
                  >
                    <p className="text-base leading-relaxed whitespace-pre-wrap">{msg.text}</p>
                    {msg.role === 'assistant' && (
                      <button
                        type="button"
                        onClick={() => speakAloud(msg.text, lang)}
                        className="min-h-[44px] px-3 rounded-xl bg-teal-50 text-[#0D6E6E] font-bold text-xs inline-flex items-center gap-1.5"
                      >
                        <Volume2 className="w-4 h-4" />
                        <span>{t(lang, 'chat_listen_reply')}</span>
                      </button>
                    )}
                  </div>
                </div>
              ))}

              {loading && (
                <div className="bg-white rounded-2xl border border-slate-200 p-4 inline-flex items-center gap-2.5 text-sm font-bold text-slate-700">
                  <Loader2 className="w-5 h-5 animate-spin text-[#0D6E6E]" />
                  <span>{t(lang, 'chat_thinking')}</span>
                </div>
              )}

              {/* Offline / Common Pre-Written Answers (always available below when offline or before chatting) */}
              {(!isOnline || messages.length === 0) && (
                <section className="space-y-2 pt-2">
                  <h3 className="text-sm font-extrabold text-slate-700">
                    {t(lang, 'chat_faq_heading')}
                  </h3>
                  <div className="space-y-2">
                    {faqIndices.map((idx) => {
                      const isExp = expandedFaq === idx;
                      const qText = t(lang, `faq_q${idx}`);
                      const aText = t(lang, `faq_a${idx}`);
                      return (
                        <div
                          key={idx}
                          className="bg-white rounded-2xl border border-slate-200 overflow-hidden"
                        >
                          <button
                            type="button"
                            onClick={() => setExpandedFaq(isExp ? null : idx)}
                            className="w-full min-h-[52px] px-4 py-3 text-left font-bold text-sm text-slate-900 flex items-center justify-between gap-2"
                          >
                            <span>{qText}</span>
                            {isExp ? (
                              <ChevronUp className="w-5 h-5 shrink-0 text-slate-500" />
                            ) : (
                              <ChevronDown className="w-5 h-5 shrink-0 text-slate-500" />
                            )}
                          </button>
                          {isExp && (
                            <div className="px-4 pb-4 space-y-2 border-t border-slate-100 pt-3">
                              <p className="text-sm text-slate-700 leading-relaxed">{aText}</p>
                              <button
                                type="button"
                                onClick={() => speakAloud(aText, lang)}
                                className="min-h-[44px] px-3 rounded-xl bg-teal-50 text-[#0D6E6E] font-bold text-xs inline-flex items-center gap-1.5"
                              >
                                <Volume2 className="w-4 h-4" />
                                <span>{t(lang, 'chat_listen_reply')}</span>
                              </button>
                            </div>
                          )}
                        </div>
                      );
                    })}
                  </div>
                </section>
              )}
            </div>

            {/* Bottom Input Composer */}
            <div className="bg-white border-t border-slate-200 p-3 space-y-2 shrink-0 pb-safe">
              {voiceNote && (
                <p className="text-xs font-bold text-amber-900 px-1">{voiceNote}</p>
              )}
              <form
                onSubmit={(e) => {
                  e.preventDefault();
                  void sendMessage(inputText);
                }}
                className="flex items-center gap-2"
              >
                {speechSupported && (
                  <button
                    type="button"
                    onClick={handleVoiceQuestion}
                    className={`min-h-[52px] px-3.5 rounded-xl font-bold text-xs flex items-center gap-1.5 shrink-0 ${
                      listening
                        ? 'bg-red-700 text-white'
                        : 'bg-teal-50 border border-teal-300 text-[#0D6E6E]'
                    }`}
                  >
                    {listening ? (
                      <>
                        <MicOff className="w-5 h-5" />
                        <span>{t(lang, 'add_voice_stop')}</span>
                      </>
                    ) : (
                      <>
                        <Mic className="w-5 h-5" />
                        <span>{t(lang, 'chat_speak')}</span>
                      </>
                    )}
                  </button>
                )}
                <input
                  type="text"
                  value={inputText}
                  onChange={(e) => setInputText(e.target.value)}
                  placeholder={t(lang, 'chat_placeholder')}
                  className="flex-1 min-w-0 min-h-[52px] px-3.5 rounded-xl border border-slate-300 text-base focus:outline-none focus:border-[#0D6E6E]"
                />
                <button
                  type="submit"
                  disabled={!inputText.trim() || loading}
                  className="min-h-[52px] px-4 rounded-xl bg-[#0D6E6E] disabled:bg-slate-300 text-white font-bold text-sm flex items-center gap-1.5 shrink-0"
                >
                  <Send className="w-4 h-4" />
                  <span>{t(lang, 'chat_send')}</span>
                </button>
              </form>
            </div>
          </div>
        </div>
      )}
    </>
  );
};
