import React, { useEffect, useMemo, useRef, useState } from 'react';
import {
  AlertTriangle,
  ArrowDownLeft,
  ArrowUpRight,
  Banknote,
  BookOpen,
  Briefcase,
  Bus,
  Check,
  Delete,
  GraduationCap,
  HeartPulse,
  Home,
  Keyboard,
  Loader2,
  Mic,
  MicOff,
  MoreHorizontal,
  Phone,
  RotateCcw,
  ShoppingBasket,
  Smartphone,
  Users,
  Utensils,
  Volume2,
  WifiOff,
  Zap,
} from 'lucide-react';
import {
  buildDedupeKey,
  computeCoverImpactForExpense,
  computeCoverSnapshot,
  findDuplicateTransaction,
  formatRupees,
} from '../core/calculations';
import {
  AppState,
  EntryMethod,
  HOUSEHOLD_EXPENSE_CATEGORIES,
  STUDENT_EXPENSE_CATEGORIES,
  Transaction,
  WORKER_EXPENSE_CATEGORIES,
} from '../core/models';
import {
  createSpeechRecognition,
  isSpeechRecognitionSupported,
  speakAloud,
  SpeechRecognitionInstance,
  stopSpeaking,
} from '../core/speech';
import {
  buildSpokenReadback,
  detectVoiceYesNo,
  extractAmountFromSpeech,
  ParsedVoiceEntry,
  parseEntryLocally,
} from '../core/voiceParser';
import { t } from '../i18n/translations';

interface AddEntryScreenProps {
  state: AppState;
  todayStr: string;
  initialType?: 'income' | 'expense';
  onSaveTransaction: (params: {
    tx: Transaction;
    splitWithMemberId?: string;
    paidByMemberId?: string;
  }) => void;
  onCancel?: () => void;
}

function getCategoryIcon(catId: string) {
  switch (catId) {
    case 'food':
      return Utensils;
    case 'travel':
    case 'transport':
      return Bus;
    case 'room':
      return Home;
    case 'phone':
      return Phone;
    case 'health':
    case 'medical':
      return HeartPulse;
    case 'family':
      return Users;
    case 'groceries':
      return ShoppingBasket;
    case 'utilities':
      return Zap;
    case 'school':
    case 'fees':
      return GraduationCap;
    case 'books':
      return BookOpen;
    case 'wage':
    case 'gig':
    case 'salary':
    case 'stipend':
      return Briefcase;
    default:
      return MoreHorizontal;
  }
}

type VoiceStage =
  | 'idle'
  | 'listening'
  | 'thinking'
  | 'missing_field'
  | 'review'
  | 'error';

export const AddEntryScreen: React.FC<AddEntryScreenProps> = ({
  state,
  todayStr,
  initialType = 'expense',
  onSaveTransaction,
}) => {
  const lang = state.settings.language;
  const mode = state.settings.mode;
  const speechSupported = useMemo(() => isSpeechRecognitionSupported(), []);
  const snapshot = useMemo(() => computeCoverSnapshot(state, todayStr), [state, todayStr]);

  const [isOnline, setIsOnline] = useState(
    typeof navigator !== 'undefined' ? navigator.onLine : true
  );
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

  // Whether manual keypad form is open (starts open automatically if speech unsupported)
  const [showManualForm, setShowManualForm] = useState<boolean>(!speechSupported);

  // Manual form state
  const [txType, setTxType] = useState<'income' | 'expense'>(initialType);
  const [amountStr, setAmountStr] = useState('');
  const [accountId, setAccountId] = useState<string>(
    state.accounts.find((a) => a.type === 'cash')?.id || state.accounts[0]?.id || 'acc_cash'
  );

  const expenseCategories = useMemo(() => {
    if (mode === 'household') return HOUSEHOLD_EXPENSE_CATEGORIES;
    if (mode === 'student') return STUDENT_EXPENSE_CATEGORIES;
    return WORKER_EXPENSE_CATEGORIES;
  }, [mode]);

  const incomeCategories = [
    { id: 'wage', defaultEssential: false },
    { id: 'gig', defaultEssential: false },
    { id: 'salary', defaultEssential: false },
    { id: 'stipend', defaultEssential: false },
    { id: 'other', defaultEssential: false },
  ] as const;

  const [categoryId, setCategoryId] = useState<string>(
    initialType === 'income' ? 'wage' : expenseCategories[0].id
  );
  const [isEssential, setIsEssential] = useState<boolean>(initialType === 'expense');
  const [note, setNote] = useState('');
  const [entryMethod, setEntryMethod] = useState<EntryMethod>('tap');

  // Household shared split
  const [paidByMemberId, setPaidByMemberId] = useState<string>(
    state.household.members[0]?.id || 'mem_me'
  );
  const [splitWithMemberId, setSplitWithMemberId] = useState<string>('');

  // Voice-First state
  const [voiceStage, setVoiceStage] = useState<VoiceStage>('idle');
  const [liveTranscript, setLiveTranscript] = useState('');
  const [voiceError, setVoiceError] = useState<string | null>(null);
  const [voiceDraft, setVoiceDraft] = useState<ParsedVoiceEntry | null>(null);
  const [missingField, setMissingField] = useState<'amount' | 'type' | null>(null);
  const [usedLocalFallback, setUsedLocalFallback] = useState(false);
  const [confirmVoiceListening, setConfirmVoiceListening] = useState(false);
  const [yesVoiceHeard, setYesVoiceHeard] = useState(false);

  const recRef = useRef<SpeechRecognitionInstance | null>(null);
  const silenceTimerRef = useRef<number | null>(null);

  // Guard modals: Duplicate Guard & Cover Impact Preview
  const [pendingTx, setPendingTx] = useState<Transaction | null>(null);
  const [dupWarning, setDupWarning] = useState<Transaction | null>(null);
  const [impactPreview, setImpactPreview] = useState<{ before: number; after: number } | null>(null);

  const clearTimers = () => {
    if (silenceTimerRef.current !== null) {
      window.clearTimeout(silenceTimerRef.current);
      silenceTimerRef.current = null;
    }
  };

  useEffect(() => {
    return () => {
      clearTimers();
      try {
        recRef.current?.abort();
      } catch {
        // ignore
      }
      stopSpeaking();
    };
  }, []);

  const amountRupees = Number(amountStr || '0');
  const amountPaise = Math.round(amountRupees * 100);

  const resolveCategoryFromParsed = (
    parsedCat: string | null,
    isIncome: boolean
  ): { id: string; defaultEssential: boolean } => {
    if (isIncome) {
      return { id: 'wage', defaultEssential: false };
    }
    const found = expenseCategories.find((c) => c.id === parsedCat);
    if (found) return { id: found.id, defaultEssential: found.defaultEssential };
    if (parsedCat === 'travel') {
      const tr = expenseCategories.find((c) => c.id === 'transport');
      if (tr) return { id: tr.id, defaultEssential: tr.defaultEssential };
    }
    if (parsedCat === 'food') {
      const gr = expenseCategories.find((c) => c.id === 'groceries');
      if (gr) return { id: gr.id, defaultEssential: gr.defaultEssential };
    }
    return { id: 'other', defaultEssential: false };
  };

  const resolveAccountIdFromPot = (pot: 'cash' | 'upi' | null): string => {
    if (pot === 'upi') {
      return state.accounts.find((a) => a.type === 'upi')?.id || state.accounts[0]?.id || 'acc_upi';
    }
    return state.accounts.find((a) => a.type === 'cash')?.id || state.accounts[0]?.id || 'acc_cash';
  };

  const applyDraftToManualForm = (draft: ParsedVoiceEntry | null) => {
    if (draft) {
      const nextType: 'income' | 'expense' = draft.type === 'earned' ? 'income' : 'expense';
      setTxType(nextType);
      if (draft.amount && draft.amount > 0) {
        setAmountStr(String(Math.round(draft.amount)));
      }
      const cat = resolveCategoryFromParsed(draft.category, nextType === 'income');
      setCategoryId(cat.id);
      setIsEssential(
        nextType === 'expense'
          ? draft.essential !== null
            ? draft.essential
            : cat.defaultEssential
          : false
      );
      setAccountId(resolveAccountIdFromPot(draft.pot));
      if (draft.note) setNote(draft.note);
      setEntryMethod('voice');
    }
    stopSpeaking();
    setShowManualForm(true);
  };

  const isAmountUnusuallyLarge = (rupees: number | null) => {
    if (!rupees || rupees <= 0) return false;
    const normalDaily = Math.max(snapshot.dailyEssential, state.settings.startingDailyEssential, 10000);
    return rupees * 100 >= normalDaily * 10;
  };

  const enterReviewStage = (draft: ParsedVoiceEntry) => {
    setVoiceDraft(draft);
    setMissingField(null);
    setYesVoiceHeard(false);
    setVoiceStage('review');

    const catInfo = resolveCategoryFromParsed(draft.category, draft.type === 'earned');
    const catLabel = t(lang, `cat_${catInfo.id}`);
    const potLabel = draft.pot === 'upi' ? t(lang, 'pot_upi') : t(lang, 'pot_cash');
    const readback = buildSpokenReadback(lang, draft, catLabel, potLabel);

    const needsExtraCheck = draft.confidence < 0.6 || isAmountUnusuallyLarge(draft.amount);
    const fullSpoken =
      needsExtraCheck && draft.amount
        ? `${t(lang, 'add_voice_confirm_amount_check', {
            amount: formatRupees(Math.round(draft.amount * 100)),
          })} ${readback}`
        : readback;
    speakAloud(fullSpoken, lang);
  };

  const processTranscriptWithGemini = async (
    transcript: string,
    targetMissingField: 'amount' | 'type' | null
  ) => {
    setVoiceStage('thinking');
    setUsedLocalFallback(false);

    // If filling a single missing field, try fast direct parse first when clear
    if (targetMissingField && voiceDraft) {
      if (targetMissingField === 'amount') {
        const amt = extractAmountFromSpeech(transcript);
        if (amt && amt > 0) {
          const merged: ParsedVoiceEntry = {
            ...voiceDraft,
            amount: amt,
            confidence: Math.max(voiceDraft.confidence, 0.8),
          };
          enterReviewStage(merged);
          return;
        }
      }
      if (targetMissingField === 'type') {
        const local = parseEntryLocally(transcript);
        if (local.type) {
          const merged: ParsedVoiceEntry = {
            ...voiceDraft,
            type: local.type,
            confidence: Math.max(voiceDraft.confidence, 0.8),
          };
          if (!merged.amount) {
            setVoiceDraft(merged);
            setMissingField('amount');
            setVoiceStage('missing_field');
            speakAloud(t(lang, 'add_voice_missing_amount'), lang);
            return;
          }
          enterReviewStage(merged);
          return;
        }
      }
    }

    let parsed: ParsedVoiceEntry | null = null;
    if (isOnline) {
      const controller = new AbortController();
      const timeoutId = window.setTimeout(() => controller.abort(), 9000);
      try {
        const res = await fetch('/api/voice/parse-entry', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ transcript, language: lang, mode }),
          signal: controller.signal,
        });
        window.clearTimeout(timeoutId);
        if (res.ok) {
          const data = await res.json();
          if (data?.parsed && typeof data.parsed === 'object') {
            parsed = {
              type:
                data.parsed.type === 'earned' || data.parsed.type === 'spent'
                  ? data.parsed.type
                  : null,
              amount:
                typeof data.parsed.amount === 'number' && data.parsed.amount > 0
                  ? Math.round(data.parsed.amount)
                  : null,
              category: typeof data.parsed.category === 'string' ? data.parsed.category : null,
              pot:
                data.parsed.pot === 'cash' || data.parsed.pot === 'upi'
                  ? data.parsed.pot
                  : 'cash',
              essential:
                typeof data.parsed.essential === 'boolean' ? data.parsed.essential : null,
              note: typeof data.parsed.note === 'string' ? data.parsed.note : transcript.slice(0, 60),
              confidence:
                typeof data.parsed.confidence === 'number' ? data.parsed.confidence : 0.7,
              source: 'gemini',
            };
          }
        }
      } catch {
        window.clearTimeout(timeoutId);
      }
    }

    if (!parsed) {
      parsed = parseEntryLocally(transcript);
      setUsedLocalFallback(true);
    }

    // Merge with existing draft if answering a missing field
    const combined: ParsedVoiceEntry =
      targetMissingField && voiceDraft
        ? {
            type: voiceDraft.type ?? parsed.type,
            amount: voiceDraft.amount ?? parsed.amount,
            category: voiceDraft.category ?? parsed.category,
            pot: voiceDraft.pot ?? parsed.pot ?? 'cash',
            essential: voiceDraft.essential ?? parsed.essential,
            note: voiceDraft.note || parsed.note,
            confidence: Math.max(voiceDraft.confidence, parsed.confidence),
            source: parsed.source,
          }
        : parsed;

    // Ask ONLY for missing required field (amount or type)
    if (!combined.amount && !combined.type) {
      setVoiceDraft(combined);
      setVoiceError(t(lang, 'add_voice_error_generic'));
      setVoiceStage('error');
      return;
    }
    if (!combined.amount) {
      setVoiceDraft(combined);
      setMissingField('amount');
      setVoiceStage('missing_field');
      speakAloud(t(lang, 'add_voice_missing_amount'), lang);
      return;
    }
    if (!combined.type) {
      setVoiceDraft(combined);
      setMissingField('type');
      setVoiceStage('missing_field');
      speakAloud(t(lang, 'add_voice_missing_type'), lang);
      return;
    }

    enterReviewStage(combined);
  };

  const startVoiceListening = (targetMissing: 'amount' | 'type' | null = null) => {
    if (!speechSupported) {
      setShowManualForm(true);
      return;
    }
    stopSpeaking();
    clearTimers();
    setVoiceError(null);
    setLiveTranscript('');
    setYesVoiceHeard(false);
    setShowManualForm(false);

    const rec = createSpeechRecognition(lang);
    if (!rec) {
      setShowManualForm(true);
      return;
    }
    recRef.current = rec;
    setVoiceStage('listening');

    let latestTranscript = '';
    let gotAnySpeech = false;
    let settled = false;

    const resetSilenceTimer = () => {
      clearTimers();
      silenceTimerRef.current = window.setTimeout(() => {
        if (settled) return;
        settled = true;
        try {
          rec.stop();
        } catch {
          // ignore
        }
        if (latestTranscript.trim()) {
          void processTranscriptWithGemini(latestTranscript.trim(), targetMissing);
        } else {
          setVoiceError(t(lang, 'add_voice_error_silence'));
          setVoiceStage('error');
        }
      }, 8000);
    };

    resetSilenceTimer();

    rec.onresult = (ev) => {
      let combined = '';
      for (let i = 0; i < ev.results.length; i++) {
        combined += ev.results[i][0].transcript + ' ';
      }
      latestTranscript = combined.trim();
      if (latestTranscript) {
        gotAnySpeech = true;
        setLiveTranscript(latestTranscript);
        resetSilenceTimer();
      }
    };

    rec.onerror = (ev) => {
      if (settled) return;
      settled = true;
      clearTimers();
      if (ev.error === 'not-allowed' || ev.error === 'service-not-allowed') {
        setVoiceError(t(lang, 'add_voice_error_permission'));
        setVoiceStage('error');
        setShowManualForm(true);
      } else if (ev.error === 'no-speech') {
        setVoiceError(t(lang, 'add_voice_error_silence'));
        setVoiceStage('error');
      } else if (ev.error === 'network' || !navigator.onLine) {
        setVoiceError(t(lang, 'add_voice_error_offline'));
        setVoiceStage('error');
        setShowManualForm(true);
      } else {
        setVoiceError(t(lang, 'add_voice_error_generic'));
        setVoiceStage('error');
      }
    };

    rec.onend = () => {
      if (settled) return;
      settled = true;
      clearTimers();
      if (gotAnySpeech && latestTranscript.trim()) {
        void processTranscriptWithGemini(latestTranscript.trim(), targetMissing);
      } else {
        setVoiceError(t(lang, 'add_voice_error_silence'));
        setVoiceStage('error');
      }
    };

    try {
      rec.start();
    } catch {
      clearTimers();
      setVoiceError(t(lang, 'add_voice_error_generic'));
      setVoiceStage('error');
    }
  };

  const stopVoiceListening = () => {
    clearTimers();
    try {
      recRef.current?.stop();
    } catch {
      // ignore
    }
  };

  // Optional voice yes/no listener on Review card ("haudu/illa", "haan/nahin", "yes/no")
  const startYesNoVoice = () => {
    if (!speechSupported) return;
    stopSpeaking();
    const rec = createSpeechRecognition(lang);
    if (!rec) return;
    setConfirmVoiceListening(true);
    let heard = '';
    const timer = window.setTimeout(() => {
      try {
        rec.stop();
      } catch {
        // ignore
      }
    }, 6000);
    rec.onresult = (ev) => {
      heard = ev.results?.[0]?.[0]?.transcript || '';
    };
    rec.onerror = () => {
      window.clearTimeout(timer);
      setConfirmVoiceListening(false);
    };
    rec.onend = () => {
      window.clearTimeout(timer);
      setConfirmVoiceListening(false);
      const ans = detectVoiceYesNo(heard);
      if (ans === 'no') {
        setVoiceDraft(null);
        startVoiceListening(null);
      } else if (ans === 'yes') {
        // Respect rule: never save without explicit "Yes, correct" tap!
        setYesVoiceHeard(true);
        speakAloud(t(lang, 'add_voice_yes_heard'), lang);
      }
    };
    try {
      rec.start();
    } catch {
      window.clearTimeout(timer);
      setConfirmVoiceListening(false);
    }
  };

  // Manual Keypad handlers
  const handleSwitchType = (next: 'income' | 'expense') => {
    setTxType(next);
    if (next === 'income') {
      setCategoryId('wage');
      setIsEssential(false);
    } else {
      setCategoryId(expenseCategories[0].id);
      setIsEssential(expenseCategories[0].defaultEssential);
    }
  };

  const handleSelectCategory = (id: string, defaultEssential: boolean) => {
    setCategoryId(id);
    if (txType === 'expense') {
      setIsEssential(defaultEssential);
    }
  };

  const handleDigit = (d: string) => {
    setAmountStr((prev) => {
      if (prev.length >= 7) return prev;
      if (prev === '0') return d;
      return prev + d;
    });
  };

  const handleShortcut = (rs: number) => {
    setAmountStr((prev) => String(Number(prev || '0') + rs));
  };

  const finalizeSave = (tx: Transaction) => {
    stopSpeaking();
    onSaveTransaction({
      tx,
      splitWithMemberId:
        mode === 'household' && tx.type === 'expense' && splitWithMemberId
          ? splitWithMemberId
          : undefined,
      paidByMemberId: mode === 'household' ? paidByMemberId : undefined,
    });
    setAmountStr('');
    setNote('');
    setVoiceDraft(null);
    setVoiceStage('idle');
    setPendingTx(null);
    setDupWarning(null);
    setImpactPreview(null);
  };

  const runGuardsAndSave = (candidate: Transaction) => {
    const dup = findDuplicateTransaction(state.transactions, candidate);
    if (dup) {
      setPendingTx(candidate);
      setDupWarning(dup);
      return;
    }
    if (candidate.type === 'expense' && !candidate.isEssential && candidate.amount >= 20000) {
      const impact = computeCoverImpactForExpense(state, todayStr, candidate.amount);
      setPendingTx(candidate);
      setImpactPreview({ before: impact.beforeDays, after: impact.afterDays });
      return;
    }
    finalizeSave(candidate);
  };

  const handleConfirmVoiceEntry = () => {
    if (!voiceDraft || !voiceDraft.amount || !voiceDraft.type) return;
    const isInc = voiceDraft.type === 'earned';
    const cat = resolveCategoryFromParsed(voiceDraft.category, isInc);
    const accId = resolveAccountIdFromPot(voiceDraft.pot);
    const amtP = Math.round(voiceDraft.amount * 100);
    const cleanNote = voiceDraft.note?.trim() || t(lang, `cat_${cat.id}`);
    const tx: Transaction = {
      id: `tx_${Date.now()}_${Math.random().toString(36).slice(2, 6)}`,
      occurredAt: new Date().toISOString(),
      type: isInc ? 'income' : 'expense',
      amount: amtP,
      accountId: accId,
      categoryId: cat.id,
      isEssential: isInc
        ? false
        : voiceDraft.essential !== null
        ? voiceDraft.essential
        : cat.defaultEssential,
      note: cleanNote,
      entryMethod: 'voice',
      dedupeKey: buildDedupeKey(isInc ? 'income' : 'expense', accId, amtP, cleanNote),
      paidByMemberId: mode === 'household' ? paidByMemberId : undefined,
    };
    runGuardsAndSave(tx);
  };

  const handleManualSave = () => {
    if (amountPaise <= 0) return;
    const cleanNote = note.trim() || t(lang, `cat_${categoryId}`);
    const candidate: Transaction = {
      id: `tx_${Date.now()}_${Math.random().toString(36).slice(2, 6)}`,
      occurredAt: new Date().toISOString(),
      type: txType,
      amount: amountPaise,
      accountId,
      categoryId,
      isEssential: txType === 'expense' ? isEssential : false,
      note: cleanNote,
      entryMethod,
      dedupeKey: buildDedupeKey(txType, accountId, amountPaise, cleanNote),
      paidByMemberId: mode === 'household' ? paidByMemberId : undefined,
    };
    runGuardsAndSave(candidate);
  };

  const handleContinueAfterDup = () => {
    if (!pendingTx) return;
    setDupWarning(null);
    if (pendingTx.type === 'expense' && !pendingTx.isEssential && pendingTx.amount >= 20000) {
      const impact = computeCoverImpactForExpense(state, todayStr, pendingTx.amount);
      setImpactPreview({ before: impact.beforeDays, after: impact.afterDays });
      return;
    }
    finalizeSave(pendingTx);
  };

  const activeCategories = txType === 'income' ? incomeCategories : expenseCategories;

  return (
    <div className="space-y-4">
      {/* 1. VOICE-FIRST TOP HERO CARD (only shown if SpeechRecognition is supported) */}
      {speechSupported && (
        <section className="bg-white rounded-2xl border-2 border-[#0D6E6E]/30 p-5 space-y-4">
          {!isOnline && (
            <div className="p-3 rounded-xl bg-amber-50 border border-amber-300 flex items-center gap-2.5 text-sm font-bold text-amber-950">
              <WifiOff className="w-5 h-5 text-amber-700 shrink-0" />
              <span>{t(lang, 'add_voice_error_offline')}</span>
            </div>
          )}

          {/* Idle state: Large >= 72px Mic Button */}
          {voiceStage === 'idle' && (
            <div className="space-y-3 text-center">
              <button
                type="button"
                onClick={() => startVoiceListening(null)}
                className="w-full min-h-[84px] px-5 py-4 rounded-2xl bg-[#0D6E6E] hover:bg-[#095858] text-white font-extrabold text-xl flex items-center justify-center gap-3.5 shadow-sm"
              >
                <span className="w-14 h-14 rounded-full bg-white/15 flex items-center justify-center shrink-0">
                  <Mic className="w-8 h-8" />
                </span>
                <span>{t(lang, 'add_voice_btn')}</span>
              </button>
              <p className="text-sm text-slate-700 font-medium">{t(lang, 'add_voice_hint')}</p>
              <p className="text-xs text-slate-500">{t(lang, 'add_voice_privacy')}</p>
            </div>
          )}

          {/* Listening state: Pulsing mic + live transcript */}
          {voiceStage === 'listening' && (
            <div className="space-y-4 text-center py-2">
              <div className="relative w-24 h-24 mx-auto flex items-center justify-center">
                <span className="absolute inset-0 rounded-full bg-red-500/25 animate-ping" />
                <button
                  type="button"
                  onClick={stopVoiceListening}
                  className="relative w-20 h-20 rounded-full bg-red-700 text-white flex items-center justify-center shadow-md"
                  aria-label={t(lang, 'add_voice_stop')}
                >
                  <Mic className="w-9 h-9" />
                </button>
              </div>
              <p className="text-lg font-extrabold text-red-800">
                {t(lang, 'add_voice_listening')}
              </p>
              <div className="min-h-[56px] p-3.5 rounded-xl bg-slate-50 border border-slate-200 text-base font-bold text-slate-900">
                {liveTranscript || '...'}
              </div>
              <button
                type="button"
                onClick={stopVoiceListening}
                className="min-h-[48px] px-5 rounded-xl border-2 border-slate-300 bg-white text-slate-900 font-bold text-sm inline-flex items-center gap-2"
              >
                <MicOff className="w-5 h-5" />
                <span>{t(lang, 'add_voice_stop')}</span>
              </button>
            </div>
          )}

          {/* Thinking / Skeleton state */}
          {voiceStage === 'thinking' && (
            <div className="py-5 space-y-3 text-center">
              <Loader2 className="w-10 h-10 text-[#0D6E6E] animate-spin mx-auto" />
              <p className="text-base font-extrabold text-slate-900">
                {t(lang, 'add_voice_thinking')}
              </p>
              {liveTranscript && (
                <p className="text-sm text-slate-600">
                  {t(lang, 'add_voice_heard', { text: liveTranscript })}
                </p>
              )}
            </div>
          )}

          {/* Missing single required field (ask ONLY that field by voice) */}
          {voiceStage === 'missing_field' && missingField && (
            <div className="space-y-4">
              <div className="p-4 rounded-xl bg-amber-50 border-2 border-amber-300 space-y-1.5">
                <p className="text-base font-extrabold text-amber-950">
                  {missingField === 'amount'
                    ? t(lang, 'add_voice_missing_amount')
                    : t(lang, 'add_voice_missing_type')}
                </p>
                {liveTranscript && (
                  <p className="text-xs text-slate-700">
                    {t(lang, 'add_voice_heard', { text: liveTranscript })}
                  </p>
                )}
              </div>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
                <button
                  type="button"
                  onClick={() => startVoiceListening(missingField)}
                  className="min-h-[56px] px-4 rounded-xl bg-[#0D6E6E] text-white font-extrabold flex items-center justify-center gap-2"
                >
                  <Mic className="w-6 h-6" />
                  <span>{t(lang, 'add_voice_speak_missing')}</span>
                </button>
                <button
                  type="button"
                  onClick={() => applyDraftToManualForm(voiceDraft)}
                  className="min-h-[56px] px-4 rounded-xl border-2 border-slate-300 bg-white text-slate-900 font-bold flex items-center justify-center gap-2"
                >
                  <Keyboard className="w-5 h-5" />
                  <span>{t(lang, 'add_voice_type_instead')}</span>
                </button>
              </div>
            </div>
          )}

          {/* Error state (friendly, kind, no jargon) */}
          {voiceStage === 'error' && (
            <div className="space-y-3">
              <div className="p-4 rounded-xl bg-amber-50 border border-amber-300 flex items-start gap-2.5 text-sm font-bold text-amber-950">
                <AlertTriangle className="w-5 h-5 text-amber-700 shrink-0 mt-0.5" />
                <span>{voiceError || t(lang, 'add_voice_error_generic')}</span>
              </div>
              <div className="grid grid-cols-2 gap-2.5">
                <button
                  type="button"
                  onClick={() => startVoiceListening(null)}
                  className="min-h-[52px] px-4 rounded-xl bg-[#0D6E6E] text-white font-bold flex items-center justify-center gap-2"
                >
                  <RotateCcw className="w-5 h-5" />
                  <span>{t(lang, 'add_voice_try_again')}</span>
                </button>
                <button
                  type="button"
                  onClick={() => applyDraftToManualForm(voiceDraft)}
                  className="min-h-[52px] px-4 rounded-xl border-2 border-slate-300 bg-white text-slate-900 font-bold flex items-center justify-center gap-2"
                >
                  <Keyboard className="w-5 h-5" />
                  <span>{t(lang, 'add_voice_type_instead')}</span>
                </button>
              </div>
            </div>
          )}

          {/* Review Extracted Values as Large Icon Cards */}
          {voiceStage === 'review' && voiceDraft && voiceDraft.amount && voiceDraft.type && (
            <div className="space-y-4">
              {usedLocalFallback && (
                <p className="text-xs font-bold text-amber-900 bg-amber-50 border border-amber-200 p-2.5 rounded-xl">
                  {t(lang, 'add_voice_fallback_local')}
                </p>
              )}

              {(voiceDraft.confidence < 0.6 || isAmountUnusuallyLarge(voiceDraft.amount)) && (
                <div className="p-3.5 rounded-xl bg-amber-100 border-2 border-amber-400 flex items-start gap-2.5 text-sm font-extrabold text-amber-950">
                  <AlertTriangle className="w-5 h-5 text-amber-800 shrink-0 mt-0.5" />
                  <span>
                    {t(lang, 'add_voice_confirm_amount_check', {
                      amount: formatRupees(Math.round(voiceDraft.amount * 100)),
                    })}
                  </span>
                </div>
              )}

              {/* Large Icon Cards */}
              {(() => {
                const isInc = voiceDraft.type === 'earned';
                const catInfo = resolveCategoryFromParsed(voiceDraft.category, isInc);
                const CatIcon = getCategoryIcon(catInfo.id);
                const potIsUpi = voiceDraft.pot === 'upi';
                return (
                  <div className="grid grid-cols-2 gap-2.5">
                    <div className="p-3.5 rounded-xl bg-slate-50 border border-slate-200 flex items-center gap-3">
                      <div
                        className={`w-11 h-11 rounded-xl flex items-center justify-center shrink-0 ${
                          isInc ? 'bg-[#0D6E6E] text-white' : 'bg-slate-900 text-white'
                        }`}
                      >
                        {isInc ? (
                          <ArrowDownLeft className="w-6 h-6" />
                        ) : (
                          <ArrowUpRight className="w-6 h-6" />
                        )}
                      </div>
                      <div className="min-w-0">
                        <span className="text-xs text-slate-600 block">
                          {isInc ? t(lang, 'btn_i_earned') : t(lang, 'btn_i_spent')}
                        </span>
                        <span className="text-xl font-extrabold tabular-nums text-slate-900">
                          {formatRupees(Math.round(voiceDraft.amount * 100))}
                        </span>
                      </div>
                    </div>

                    <div className="p-3.5 rounded-xl bg-slate-50 border border-slate-200 flex items-center gap-3">
                      <div className="w-11 h-11 rounded-xl bg-teal-100 text-[#0D6E6E] flex items-center justify-center shrink-0">
                        <CatIcon className="w-6 h-6" />
                      </div>
                      <div className="min-w-0">
                        <span className="text-xs text-slate-600 block">
                          {t(lang, 'add_category_label')}
                        </span>
                        <span className="text-base font-extrabold text-slate-900 truncate block">
                          {t(lang, `cat_${catInfo.id}`)}
                        </span>
                      </div>
                    </div>

                    <div className="p-3.5 rounded-xl bg-slate-50 border border-slate-200 flex items-center gap-3">
                      <div className="w-11 h-11 rounded-xl bg-teal-100 text-[#0D6E6E] flex items-center justify-center shrink-0">
                        {potIsUpi ? (
                          <Smartphone className="w-6 h-6" />
                        ) : (
                          <Banknote className="w-6 h-6" />
                        )}
                      </div>
                      <div className="min-w-0">
                        <span className="text-xs text-slate-600 block">
                          {t(lang, 'add_pot_label')}
                        </span>
                        <span className="text-base font-extrabold text-slate-900">
                          {potIsUpi ? t(lang, 'pot_upi') : t(lang, 'pot_cash')}
                        </span>
                      </div>
                    </div>

                    <button
                      type="button"
                      onClick={() => {
                        const catLabel = t(lang, `cat_${catInfo.id}`);
                        const potLabel = potIsUpi ? t(lang, 'pot_upi') : t(lang, 'pot_cash');
                        speakAloud(buildSpokenReadback(lang, voiceDraft, catLabel, potLabel), lang);
                      }}
                      className="p-3.5 rounded-xl bg-teal-50 border border-teal-200 flex items-center justify-center gap-2 text-[#0D6E6E] font-bold text-sm"
                    >
                      <Volume2 className="w-5 h-5 shrink-0" />
                      <span>{t(lang, 'home_read_aloud')}</span>
                    </button>
                  </div>
                );
              })()}

              {yesVoiceHeard && (
                <p className="text-sm font-extrabold text-emerald-900 bg-emerald-50 border border-emerald-300 p-3 rounded-xl">
                  {t(lang, 'add_voice_yes_heard')}
                </p>
              )}

              {/* Two Big Confirmation Buttons: Green "Yes, correct" & "No, speak again" */}
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <button
                  type="button"
                  onClick={handleConfirmVoiceEntry}
                  className={`min-h-[60px] px-4 rounded-xl bg-emerald-700 hover:bg-emerald-800 text-white font-extrabold text-lg flex items-center justify-center gap-2.5 shadow-sm ${
                    yesVoiceHeard ? 'ring-4 ring-emerald-300' : ''
                  }`}
                >
                  <Check className="w-6 h-6 shrink-0" />
                  <span>{t(lang, 'add_voice_confirm')}</span>
                </button>
                <button
                  type="button"
                  onClick={() => {
                    setVoiceDraft(null);
                    startVoiceListening(null);
                  }}
                  className="min-h-[60px] px-4 rounded-xl border-2 border-slate-300 bg-white text-slate-900 font-extrabold text-base flex items-center justify-center gap-2"
                >
                  <RotateCcw className="w-5 h-5 shrink-0" />
                  <span>{t(lang, 'add_voice_retry')}</span>
                </button>
              </div>

              {/* Optional Speak Yes/No helper */}
              <div className="flex flex-wrap items-center justify-between gap-2 pt-1">
                <button
                  type="button"
                  onClick={startYesNoVoice}
                  className="min-h-[48px] px-3.5 rounded-xl bg-slate-100 text-slate-800 font-bold text-xs flex items-center gap-2"
                >
                  <Mic className="w-4 h-4 text-[#0D6E6E]" />
                  <span>
                    {confirmVoiceListening
                      ? t(lang, 'add_voice_listening')
                      : t(lang, 'add_voice_say_yes_no')}
                  </span>
                </button>
              </div>
            </div>
          )}

          {/* Always-visible "Type instead" toggle */}
          <div className="pt-2 border-t border-slate-100 flex items-center justify-between gap-2">
            <button
              type="button"
              onClick={() =>
                showManualForm
                  ? setShowManualForm(false)
                  : applyDraftToManualForm(voiceDraft)
              }
              className="min-h-[48px] px-3 rounded-xl text-[#0D6E6E] font-extrabold text-sm inline-flex items-center gap-2 hover:bg-teal-50"
            >
              <Keyboard className="w-5 h-5" />
              <span>{t(lang, 'add_voice_type_instead')}</span>
            </button>
          </div>
        </section>
      )}

      {/* 2. EXISTING KEYPAD FORM (always accessible via "Type instead", or open directly if speech unsupported) */}
      {showManualForm && (
        <div className="space-y-4">
          {/* Income / Expense Segmented Switch */}
          <div className="grid grid-cols-2 gap-2 p-1.5 bg-slate-200/80 rounded-2xl">
            <button
              type="button"
              onClick={() => handleSwitchType('income')}
              className={`min-h-[54px] rounded-xl font-extrabold text-base flex items-center justify-center gap-2 ${
                txType === 'income'
                  ? 'bg-[#0D6E6E] text-white shadow-sm'
                  : 'text-slate-800 hover:text-slate-900'
              }`}
            >
              <ArrowDownLeft className="w-5 h-5" />
              <span>{t(lang, 'add_title_earned')}</span>
            </button>
            <button
              type="button"
              onClick={() => handleSwitchType('expense')}
              className={`min-h-[54px] rounded-xl font-extrabold text-base flex items-center justify-center gap-2 ${
                txType === 'expense'
                  ? 'bg-slate-900 text-white shadow-sm'
                  : 'text-slate-800 hover:text-slate-900'
              }`}
            >
              <ArrowUpRight className="w-5 h-5" />
              <span>{t(lang, 'add_title_spent')}</span>
            </button>
          </div>

          <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
            {/* Left: Amount Display + Shortcuts + Big Number Pad */}
            <section className="bg-white rounded-2xl border border-slate-200 p-4 sm:p-5 space-y-4">
              <div className="flex items-center justify-between gap-2">
                <span className="text-sm font-bold text-slate-700">
                  {t(lang, 'add_amount_label')}
                </span>
                {!speechSupported && (
                  <span className="text-xs text-slate-600">{t(lang, 'add_voice_unavailable')}</span>
                )}
              </div>

              {/* Big Amount Readout */}
              <div className="p-4 rounded-xl bg-slate-50 border border-slate-200 text-right">
                <span className="text-4xl font-extrabold tabular-nums text-slate-900">
                  ₹{amountStr ? Number(amountStr).toLocaleString('en-IN') : '0'}
                </span>
              </div>

              {/* Quick Amount Shortcuts: ₹50, ₹100, ₹200, ₹500 */}
              <div className="grid grid-cols-4 gap-2">
                {[50, 100, 200, 500].map((rs) => (
                  <button
                    key={rs}
                    type="button"
                    onClick={() => handleShortcut(rs)}
                    className="min-h-[50px] rounded-xl bg-teal-50 hover:bg-teal-100 border border-teal-200 text-[#0D6E6E] font-extrabold text-sm tabular-nums"
                  >
                    +₹{rs}
                  </button>
                ))}
              </div>

              {/* Big Number Pad */}
              <div className="grid grid-cols-3 gap-2">
                {['1', '2', '3', '4', '5', '6', '7', '8', '9'].map((d) => (
                  <button
                    key={d}
                    type="button"
                    onClick={() => handleDigit(d)}
                    className="min-h-[56px] rounded-xl bg-slate-100 hover:bg-slate-200 active:bg-slate-300 text-slate-900 font-extrabold text-xl tabular-nums"
                  >
                    {d}
                  </button>
                ))}
                <button
                  type="button"
                  onClick={() => setAmountStr('')}
                  className="min-h-[56px] rounded-xl bg-slate-100 hover:bg-slate-200 text-slate-800 font-bold text-sm"
                >
                  {t(lang, 'add_clear')}
                </button>
                <button
                  type="button"
                  onClick={() => handleDigit('0')}
                  className="min-h-[56px] rounded-xl bg-slate-100 hover:bg-slate-200 text-slate-900 font-extrabold text-xl tabular-nums"
                >
                  0
                </button>
                <button
                  type="button"
                  onClick={() => setAmountStr((p) => p.slice(0, -1))}
                  className="min-h-[56px] rounded-xl bg-slate-100 hover:bg-slate-200 text-slate-800 font-bold text-xs flex items-center justify-center gap-1"
                >
                  <Delete className="w-5 h-5 shrink-0" />
                  <span>{t(lang, 'add_backspace')}</span>
                </button>
              </div>
            </section>

            {/* Right: Categories, Cash or UPI?, Must-have today, Note, Save */}
            <section className="bg-white rounded-2xl border border-slate-200 p-4 sm:p-5 space-y-5">
              {/* Categories */}
              <div>
                <p className="text-sm font-bold text-slate-700 mb-2.5">
                  {t(lang, 'add_category_label')}
                </p>
                <div className="grid grid-cols-3 sm:grid-cols-4 gap-2">
                  {activeCategories.map((cat) => {
                    const Icon = getCategoryIcon(cat.id);
                    const active = categoryId === cat.id;
                    return (
                      <button
                        key={cat.id}
                        type="button"
                        onClick={() => handleSelectCategory(cat.id, cat.defaultEssential)}
                        className={`min-h-[66px] p-2 rounded-xl border-2 flex flex-col items-center justify-center gap-1.5 text-xs font-bold ${
                          active
                            ? 'bg-teal-50 border-[#0D6E6E] text-[#0D6E6E]'
                            : 'bg-white border-slate-200 text-slate-800 hover:border-slate-400'
                        }`}
                      >
                        <Icon className="w-5 h-5 shrink-0" />
                        <span className="truncate max-w-full">{t(lang, `cat_${cat.id}`)}</span>
                      </button>
                    );
                  })}
                </div>
              </div>

              {/* Cash or UPI? */}
              <div>
                <p className="text-sm font-bold text-slate-700 mb-2">{t(lang, 'add_pot_label')}</p>
                <div className="grid grid-cols-2 sm:grid-cols-3 gap-2">
                  {state.accounts.map((acc) => {
                    const active = accountId === acc.id;
                    const Icon = acc.type === 'cash' ? Banknote : Smartphone;
                    return (
                      <button
                        key={acc.id}
                        type="button"
                        onClick={() => setAccountId(acc.id)}
                        className={`min-h-[50px] px-3 rounded-xl border-2 font-bold text-sm flex items-center justify-center gap-2 ${
                          active
                            ? 'bg-[#0D6E6E] border-[#0D6E6E] text-white'
                            : 'bg-white border-slate-300 text-slate-800'
                        }`}
                      >
                        <Icon className="w-4 h-4 shrink-0" />
                        <span className="truncate">
                          {acc.type === 'cash'
                            ? t(lang, 'pot_cash')
                            : acc.type === 'upi'
                            ? t(lang, 'pot_upi')
                            : acc.name}
                        </span>
                      </button>
                    );
                  })}
                </div>
              </div>

              {/* Must-have today toggle */}
              {txType === 'expense' && (
                <div className="flex items-center justify-between gap-3 py-2 border-y border-slate-100">
                  <div>
                    <p className="font-bold text-sm text-slate-900">
                      {t(lang, 'add_essential_toggle')}
                    </p>
                    <p className="text-xs text-slate-600">{t(lang, 'add_essential_hint')}</p>
                  </div>
                  <button
                    type="button"
                    role="switch"
                    aria-checked={isEssential}
                    onClick={() => setIsEssential((v) => !v)}
                    className={`w-14 h-8 rounded-full p-1 transition-colors shrink-0 ${
                      isEssential ? 'bg-[#0D6E6E]' : 'bg-slate-300'
                    }`}
                  >
                    <span
                      className={`block w-6 h-6 rounded-full bg-white shadow-sm transition-transform ${
                        isEssential ? 'translate-x-6' : 'translate-x-0'
                      }`}
                    />
                  </button>
                </div>
              )}

              {/* Household shared split optional controls */}
              {mode === 'household' &&
                txType === 'expense' &&
                state.household.members.length > 1 && (
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                    <label className="block">
                      <span className="block text-xs font-bold text-slate-700 mb-1">
                        {t(lang, 'add_paid_by')}
                      </span>
                      <select
                        value={paidByMemberId}
                        onChange={(e) => setPaidByMemberId(e.target.value)}
                        className="w-full min-h-[48px] px-3 rounded-xl border border-slate-300 bg-white text-sm font-semibold"
                      >
                        {state.household.members.map((m) => (
                          <option key={m.id} value={m.id}>
                            {m.name}
                          </option>
                        ))}
                      </select>
                    </label>
                    <label className="block">
                      <span className="block text-xs font-bold text-slate-700 mb-1">
                        {t(lang, 'add_split_label')}
                      </span>
                      <select
                        value={splitWithMemberId}
                        onChange={(e) => setSplitWithMemberId(e.target.value)}
                        className="w-full min-h-[48px] px-3 rounded-xl border border-slate-300 bg-white text-sm font-semibold"
                      >
                        <option value="">{t(lang, 'add_split_none')}</option>
                        {state.household.members
                          .filter((m) => m.id !== paidByMemberId)
                          .map((m) => (
                            <option key={m.id} value={m.id}>
                              {m.name} (50/50)
                            </option>
                          ))}
                      </select>
                    </label>
                  </div>
                )}

              {/* Note input */}
              <label className="block">
                <span className="block text-sm font-bold text-slate-700 mb-1.5">
                  {t(lang, 'add_note_label')}
                </span>
                <input
                  type="text"
                  value={note}
                  onChange={(e) => setNote(e.target.value)}
                  placeholder={t(lang, 'add_note_placeholder')}
                  className="w-full min-h-[48px] px-3.5 rounded-xl border border-slate-300 text-base focus:outline-none focus:border-[#0D6E6E]"
                />
              </label>

              {/* Primary Save CTA */}
              <button
                type="button"
                disabled={amountPaise <= 0}
                onClick={handleManualSave}
                className="w-full min-h-[58px] rounded-xl bg-[#0D6E6E] hover:bg-[#095858] disabled:bg-slate-300 text-white font-extrabold text-base flex items-center justify-center gap-2"
              >
                <Check className="w-5 h-5" />
                <span>
                  {t(lang, 'add_save_btn')}{' '}
                  {amountPaise > 0 ? `(${formatRupees(amountPaise)})` : ''}
                </span>
              </button>
            </section>
          </div>
        </div>
      )}

      {/* Duplicate Guard Modal */}
      {dupWarning && pendingTx && (
        <div className="fixed inset-0 z-50 bg-black/50 flex items-center justify-center p-4">
          <div className="w-full max-w-md bg-white rounded-2xl p-6 space-y-4 shadow-xl">
            <div className="flex items-center gap-2.5 text-amber-800">
              <AlertTriangle className="w-6 h-6 shrink-0" />
              <h3 className="text-lg font-extrabold text-slate-900">{t(lang, 'dup_title')}</h3>
            </div>
            <p className="text-sm text-slate-700 leading-relaxed">
              {t(lang, 'dup_body', {
                amount: formatRupees(dupWarning.amount),
                note: dupWarning.note,
              })}
            </p>
            <div className="grid grid-cols-2 gap-3 pt-2">
              <button
                type="button"
                onClick={() => {
                  setDupWarning(null);
                  setPendingTx(null);
                }}
                className="min-h-[48px] rounded-xl border-2 border-slate-300 font-bold text-slate-800"
              >
                {t(lang, 'dup_cancel')}
              </button>
              <button
                type="button"
                onClick={handleContinueAfterDup}
                className="min-h-[48px] rounded-xl bg-[#0D6E6E] text-white font-bold"
              >
                {t(lang, 'dup_add_again')}
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Cover Impact Preview Modal */}
      {impactPreview && pendingTx && (
        <div className="fixed inset-0 z-50 bg-black/50 flex items-center justify-center p-4">
          <div className="w-full max-w-md bg-white rounded-2xl p-6 space-y-4 shadow-xl">
            <div className="flex items-center gap-2.5 text-amber-800">
              <AlertTriangle className="w-6 h-6 shrink-0" />
              <h3 className="text-lg font-extrabold text-slate-900">{t(lang, 'impact_title')}</h3>
            </div>
            <p className="text-base font-bold text-slate-900 tabular-nums">
              {t(lang, 'impact_body', {
                before: impactPreview.before,
                after: impactPreview.after,
              })}
            </p>
            <p className="text-xs text-slate-500">{t(lang, 'estimate_disclaimer')}</p>
            <div className="grid grid-cols-2 gap-3 pt-2">
              <button
                type="button"
                onClick={() => {
                  setImpactPreview(null);
                  setPendingTx(null);
                }}
                className="min-h-[48px] rounded-xl border-2 border-slate-300 font-bold text-slate-800"
              >
                {t(lang, 'impact_cancel')}
              </button>
              <button
                type="button"
                onClick={() => finalizeSave(pendingTx)}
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
