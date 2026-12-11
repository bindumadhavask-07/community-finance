import React, { useRef, useState } from 'react';
import {
  AlertTriangle,
  CalendarDays,
  Check,
  CheckCircle2,
  CloudRain,
  Database,
  Download,
  FlaskConical,
  Languages,
  Lock,
  Plus,
  Settings as SettingsIcon,
  Smartphone,
  Trash2,
  Upload,
  XCircle,
} from 'lucide-react';
import { computeCoverImpactForObligations, formatRupees } from '../core/calculations';
import { AppMode, AppState, Language, Obligation, Recurrence, TextSize } from '../core/models';
import { runAllSelfTests, SelfTestResult } from '../core/selfTests';
import { exportStateAsJson, parseImportedState } from '../core/storage';
import { usePWAInstall } from '../hooks/usePWAInstall';
import { t } from '../i18n/translations';

interface MoreScreenProps {
  state: AppState;
  todayStr: string;
  onAddObligation: (ob: Obligation) => void;
  onMarkObligationPaid: (id: string) => void;
  onDeleteObligation: (id: string) => void;
  onToggleLeanMonth: (monthNum: number) => void;
  onUpdateSettings: (patch: Partial<AppState['settings']>) => void;
  onLoadDemo: (kind: AppMode) => void;
  onImportState: (next: AppState) => void;
  onExportDone: () => void;
  onDeleteAllData: () => void;
}

type MoreSection = 'obligations' | 'lean' | 'settings' | 'backup' | 'privacy' | 'tests';

export const MoreScreen: React.FC<MoreScreenProps> = ({
  state,
  todayStr,
  onAddObligation,
  onMarkObligationPaid,
  onDeleteObligation,
  onToggleLeanMonth,
  onUpdateSettings,
  onLoadDemo,
  onImportState,
  onExportDone,
  onDeleteAllData,
}) => {
  const lang = state.settings.language;
  const [section, setSection] = useState<MoreSection>('obligations');

  // Obligations form
  const [obTitle, setObTitle] = useState('');
  const [obAmountRs, setObAmountRs] = useState('300');
  const [obDueDate, setObDueDate] = useState(todayStr);
  const [obRec, setObRec] = useState<Recurrence>('once');
  const [obEssential, setObEssential] = useState(true);
  const [pendingOb, setPendingOb] = useState<Obligation | null>(null);
  const [obImpact, setObImpact] = useState<{ before: number; after: number } | null>(null);

  // Backup / Delete
  const fileRef = useRef<HTMLInputElement | null>(null);
  const [backupMsg, setBackupMsg] = useState<string | null>(null);
  const [confirmDelete, setConfirmDelete] = useState(false);

  // Self-tests
  const [testResults, setTestResults] = useState<SelfTestResult[] | null>(null);

  // PWA install
  const { isInstallable, isInstalled, isIOS, install } = usePWAInstall();
  const [showIOSGuide, setShowIOSGuide] = useState(false);

  const handleAttemptAddOb = () => {
    const amt = Math.round(Number(obAmountRs || '0') * 100);
    if (!obTitle.trim() || amt <= 0) return;
    const candidate: Obligation = {
      id: `ob_${Date.now()}`,
      title: obTitle.trim(),
      amount: amt,
      dueDate: obDueDate,
      recurrence: obRec,
      isEssential: obEssential,
      paid: false,
    };
    const isLoan = /loan|emi|lender|repay|interest/i.test(candidate.title);
    if (isLoan || candidate.amount >= 20000) {
      const imp = computeCoverImpactForObligations(state, todayStr, [candidate]);
      if (imp.afterDays !== imp.beforeDays || isLoan) {
        setPendingOb(candidate);
        setObImpact({ before: imp.beforeDays, after: imp.afterDays });
        return;
      }
    }
    onAddObligation(candidate);
    setObTitle('');
  };

  const handleConfirmOb = () => {
    if (!pendingOb) return;
    onAddObligation(pendingOb);
    setObTitle('');
    setPendingOb(null);
    setObImpact(null);
  };

  const handleExport = () => {
    const json = exportStateAsJson(state);
    const blob = new Blob([json], { type: 'application/json' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `community-finance-backup-${todayStr}.json`;
    a.click();
    URL.revokeObjectURL(url);
    onExportDone();
    setBackupMsg(t(lang, 'backup_exported'));
  };

  const handleImportFile = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    try {
      const text = await file.text();
      const parsed = parseImportedState(text);
      if (!parsed) {
        setBackupMsg(t(lang, 'backup_import_error'));
        return;
      }
      onImportState(parsed);
      setBackupMsg(t(lang, 'backup_imported'));
    } catch {
      setBackupMsg(t(lang, 'backup_import_error'));
    } finally {
      e.target.value = '';
    }
  };

  const navItems: { id: MoreSection; key: string; Icon: React.ComponentType<{ className?: string }> }[] = [
    { id: 'obligations', key: 'more_obligations', Icon: CalendarDays },
    { id: 'lean', key: 'more_lean_season', Icon: CloudRain },
    { id: 'settings', key: 'more_settings', Icon: SettingsIcon },
    { id: 'backup', key: 'more_backup', Icon: Download },
    { id: 'privacy', key: 'more_privacy', Icon: Lock },
    { id: 'tests', key: 'more_tests', Icon: FlaskConical },
  ];

  return (
    <div className="space-y-4">
      <h1 className="text-2xl font-extrabold text-slate-900">{t(lang, 'more_title')}</h1>

      {/* One-tap Language switch at the top of More */}
      <section className="bg-white rounded-2xl border border-slate-200 p-4 space-y-2.5">
        <div className="flex items-center gap-2 text-sm font-extrabold text-slate-900">
          <Languages className="w-5 h-5 text-[#0D6E6E] shrink-0" />
          <span>{t(lang, 'ob_language')}</span>
        </div>
        <div className="grid grid-cols-3 gap-2.5">
          {(
            [
              { code: 'en', label: 'English' },
              { code: 'kn', label: 'ಕನ್ನಡ' },
              { code: 'hi', label: 'हिन्दी' },
            ] as { code: Language; label: string }[]
          ).map((item) => (
            <button
              key={item.code}
              type="button"
              onClick={() => onUpdateSettings({ language: item.code })}
              className={`min-h-[48px] px-2 rounded-xl border-2 font-extrabold text-base transition-colors ${
                lang === item.code
                  ? 'bg-[#0D6E6E] border-[#0D6E6E] text-white'
                  : 'bg-white border-slate-300 text-slate-900 hover:border-slate-500'
              }`}
            >
              {item.label}
            </button>
          ))}
        </div>
      </section>

      {/* Section selector */}
      <div className="grid grid-cols-2 sm:grid-cols-3 gap-2.5">
        {navItems.map(({ id, key, Icon }) => {
          const active = section === id;
          return (
            <button
              key={id}
              type="button"
              onClick={() => setSection(id)}
              className={`min-h-[48px] px-3 rounded-xl border-2 text-xs font-bold flex items-center justify-center gap-1.5 transition-colors ${
                active
                  ? 'bg-[#0D6E6E] border-[#0D6E6E] text-white'
                  : 'bg-white border-slate-200 text-slate-800 hover:border-slate-400'
              }`}
            >
              <Icon className="w-4 h-4 shrink-0" />
              <span className="truncate">{t(lang, key)}</span>
            </button>
          );
        })}
      </div>

      {/* 1. Bills & Obligations */}
      {section === 'obligations' && (
        <div className="space-y-4">
          <section className="bg-white rounded-2xl border border-slate-200 p-4 sm:p-5 space-y-3">
            <h2 className="text-base font-extrabold text-slate-900">{t(lang, 'ob_add_btn')}</h2>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <label className="block">
                <span className="block text-xs font-bold text-slate-700 mb-1">
                  {t(lang, 'ob_title_label')}
                </span>
                <input
                  type="text"
                  value={obTitle}
                  onChange={(e) => setObTitle(e.target.value)}
                  className="w-full min-h-[48px] px-3 rounded-xl border border-slate-300 text-sm"
                />
              </label>
              <label className="block">
                <span className="block text-xs font-bold text-slate-700 mb-1">
                  {t(lang, 'add_amount_label')}
                </span>
                <input
                  type="number"
                  inputMode="numeric"
                  value={obAmountRs}
                  onChange={(e) => setObAmountRs(e.target.value)}
                  className="w-full min-h-[48px] px-3 rounded-xl border border-slate-300 text-sm font-bold tabular-nums"
                />
              </label>
              <label className="block">
                <span className="block text-xs font-bold text-slate-700 mb-1">
                  {t(lang, 'ob_due_date')}
                </span>
                <input
                  type="date"
                  value={obDueDate}
                  onChange={(e) => setObDueDate(e.target.value)}
                  className="w-full min-h-[48px] px-3 rounded-xl border border-slate-300 text-sm"
                />
              </label>
              <label className="block">
                <span className="block text-xs font-bold text-slate-700 mb-1">
                  {t(lang, 'ob_recurrence')}
                </span>
                <select
                  value={obRec}
                  onChange={(e) => setObRec(e.target.value as Recurrence)}
                  className="w-full min-h-[48px] px-3 rounded-xl border border-slate-300 bg-white text-sm font-bold"
                >
                  <option value="once">{t(lang, 'ob_rec_once')}</option>
                  <option value="weekly">{t(lang, 'ob_rec_weekly')}</option>
                  <option value="monthly">{t(lang, 'ob_rec_monthly')}</option>
                </select>
              </label>
            </div>
            <div className="flex items-center justify-between pt-1">
              <span className="text-sm font-bold text-slate-800">
                {t(lang, 'add_essential_toggle')}
              </span>
              <button
                type="button"
                role="switch"
                aria-checked={obEssential}
                onClick={() => setObEssential((v) => !v)}
                className={`w-14 h-8 rounded-full p-1 transition-colors ${
                  obEssential ? 'bg-[#0D6E6E]' : 'bg-slate-300'
                }`}
              >
                <span
                  className={`block w-6 h-6 rounded-full bg-white shadow-sm transition-transform ${
                    obEssential ? 'translate-x-6' : 'translate-x-0'
                  }`}
                />
              </button>
            </div>
            <button
              type="button"
              onClick={handleAttemptAddOb}
              className="w-full min-h-[50px] rounded-xl bg-[#0D6E6E] text-white font-extrabold text-sm flex items-center justify-center gap-2"
            >
              <Plus className="w-5 h-5" />
              <span>{t(lang, 'ob_add_btn')}</span>
            </button>
          </section>

          <section className="bg-white rounded-2xl border border-slate-200 p-4 sm:p-5 space-y-2.5">
            {state.obligations.length === 0 ? (
              <p className="text-sm text-slate-600">{t(lang, 'ob_empty')}</p>
            ) : (
              <ul className="divide-y divide-slate-100">
                {state.obligations.map((ob) => (
                  <li key={ob.id} className="py-3 flex items-center justify-between gap-2">
                    <div>
                      <p
                        className={`font-bold text-sm ${
                          ob.paid ? 'line-through text-slate-400' : 'text-slate-900'
                        }`}
                      >
                        {ob.title}
                      </p>
                      <p className="text-xs text-slate-500">
                        {ob.dueDate} · {t(lang, `ob_rec_${ob.recurrence}`)}
                      </p>
                    </div>
                    <div className="flex items-center gap-2">
                      <span className="font-extrabold text-sm tabular-nums text-slate-900">
                        {formatRupees(ob.amount)}
                      </span>
                      {!ob.paid && (
                        <button
                          type="button"
                          onClick={() => onMarkObligationPaid(ob.id)}
                          className="min-h-[48px] px-3 rounded-xl bg-teal-50 border border-teal-200 text-[#0D6E6E] font-bold text-xs flex items-center gap-1.5"
                        >
                          <Check className="w-4 h-4 shrink-0" />
                          <span>{t(lang, 'ob_mark_paid')}</span>
                        </button>
                      )}
                      <button
                        type="button"
                        onClick={() => onDeleteObligation(ob.id)}
                        className="min-h-[48px] px-3 rounded-xl bg-red-50 border border-red-200 text-red-800 hover:bg-red-100 font-bold text-xs flex items-center gap-1.5"
                      >
                        <Trash2 className="w-4 h-4 shrink-0" />
                        <span>{t(lang, 'week_delete_tx')}</span>
                      </button>
                    </div>
                  </li>
                ))}
              </ul>
            )}
          </section>
        </div>
      )}

      {/* 2. Lean Season */}
      {section === 'lean' && (
        <section className="bg-white rounded-2xl border border-slate-200 p-4 sm:p-5 space-y-4">
          <div>
            <h2 className="text-base font-extrabold text-slate-900">
              {t(lang, 'more_lean_season')}
            </h2>
            <p className="text-sm text-slate-600 mt-1">{t(lang, 'lean_subtitle')}</p>
          </div>
          <div className="grid grid-cols-3 sm:grid-cols-4 gap-2.5">
            {Array.from({ length: 12 }, (_, i) => i + 1).map((m) => {
              const active = state.settings.leanMonths.includes(m);
              return (
                <button
                  key={m}
                  type="button"
                  onClick={() => onToggleLeanMonth(m)}
                  className={`min-h-[50px] rounded-xl border-2 font-bold text-sm flex items-center justify-center gap-1.5 ${
                    active
                      ? 'bg-amber-600 border-amber-700 text-white'
                      : 'bg-white border-slate-200 text-slate-800 hover:border-slate-400'
                  }`}
                >
                  {active && <CloudRain className="w-4 h-4 shrink-0" />}
                  <span>{t(lang, `month_${m}`)}</span>
                </button>
              );
            })}
          </div>
        </section>
      )}

      {/* 3. Settings, Language, Mode & Demo Loaders */}
      {section === 'settings' && (
        <div className="space-y-4">
          <section className="bg-white rounded-2xl border border-slate-200 p-4 sm:p-5 space-y-5">
            {/* Language */}
            <div>
              <p className="text-sm font-bold text-slate-700 mb-2">{t(lang, 'ob_language')}</p>
              <div className="grid grid-cols-3 gap-2">
                {(
                  [
                    { code: 'en', label: 'English' },
                    { code: 'kn', label: 'ಕನ್ನಡ' },
                    { code: 'hi', label: 'हिन्दी' },
                  ] as { code: Language; label: string }[]
                ).map((item) => (
                  <button
                    key={item.code}
                    type="button"
                    onClick={() => onUpdateSettings({ language: item.code })}
                    className={`min-h-[48px] rounded-xl border-2 font-bold text-sm ${
                      lang === item.code
                        ? 'bg-[#0D6E6E] border-[#0D6E6E] text-white'
                        : 'bg-white border-slate-300 text-slate-800'
                    }`}
                  >
                    {item.label}
                  </button>
                ))}
              </div>
            </div>

            {/* Text Size */}
            <div>
              <p className="text-sm font-bold text-slate-700 mb-2">{t(lang, 'ob_text_size')}</p>
              <div className="grid grid-cols-2 gap-2">
                {(
                  [
                    { id: 'normal', key: 'ob_text_normal' },
                    { id: 'large', key: 'ob_text_large' },
                  ] as { id: TextSize; key: string }[]
                ).map((item) => (
                  <button
                    key={item.id}
                    type="button"
                    onClick={() => onUpdateSettings({ textSize: item.id })}
                    className={`min-h-[48px] rounded-xl border-2 font-bold text-sm ${
                      state.settings.textSize === item.id
                        ? 'bg-teal-50 border-[#0D6E6E] text-[#0D6E6E]'
                        : 'bg-white border-slate-300 text-slate-800'
                    }`}
                  >
                    {t(lang, item.key)}
                  </button>
                ))}
              </div>
            </div>

            {/* App Mode */}
            <div>
              <p className="text-sm font-bold text-slate-700 mb-2">
                {t(lang, 'settings_mode_label')}
              </p>
              <div className="grid grid-cols-1 sm:grid-cols-3 gap-2">
                {(
                  [
                    { id: 'worker', key: 'mode_worker' },
                    { id: 'household', key: 'mode_household' },
                    { id: 'student', key: 'mode_student' },
                  ] as { id: AppMode; key: string }[]
                ).map((m) => (
                  <button
                    key={m.id}
                    type="button"
                    onClick={() => onUpdateSettings({ mode: m.id })}
                    className={`min-h-[48px] px-3 rounded-xl border-2 font-bold text-sm ${
                      state.settings.mode === m.id
                        ? 'bg-[#0D6E6E] border-[#0D6E6E] text-white'
                        : 'bg-white border-slate-300 text-slate-800'
                    }`}
                  >
                    {t(lang, m.key)}
                  </button>
                ))}
              </div>
            </div>

            {/* Cover target & starting essential */}
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <label className="block">
                <span className="block text-xs font-bold text-slate-700 mb-1">
                  {t(lang, 'settings_cover_target')}
                </span>
                <input
                  type="number"
                  min={3}
                  max={60}
                  value={state.settings.coverTargetDays}
                  onChange={(e) =>
                    onUpdateSettings({
                      coverTargetDays: Math.max(3, Number(e.target.value) || 7),
                    })
                  }
                  className="w-full min-h-[48px] px-3.5 rounded-xl border border-slate-300 font-bold tabular-nums"
                />
              </label>
              <label className="block">
                <span className="block text-xs font-bold text-slate-700 mb-1">
                  {t(lang, 'settings_starting_essential')}
                </span>
                <input
                  type="number"
                  min={10}
                  value={Math.round(state.settings.startingDailyEssential / 100)}
                  onChange={(e) =>
                    onUpdateSettings({
                      startingDailyEssential: Math.max(
                        1000,
                        Math.round((Number(e.target.value) || 250) * 100)
                      ),
                    })
                  }
                  className="w-full min-h-[48px] px-3.5 rounded-xl border border-slate-300 font-bold tabular-nums"
                />
              </label>
            </div>

            {/* PWA Install Button */}
            {!isInstalled && (isInstallable || isIOS) && (
              <div className="pt-2 border-t border-slate-100">
                {isInstallable ? (
                  <button
                    type="button"
                    onClick={() => void install()}
                    className="w-full min-h-[50px] rounded-xl bg-slate-900 text-white font-bold text-sm flex items-center justify-center gap-2"
                  >
                    <Smartphone className="w-5 h-5" />
                    <span>{t(lang, 'settings_install_app')}</span>
                  </button>
                ) : (
                  <button
                    type="button"
                    onClick={() => setShowIOSGuide((v) => !v)}
                    className="w-full min-h-[50px] rounded-xl border-2 border-slate-300 text-slate-900 font-bold text-sm flex items-center justify-center gap-2"
                  >
                    <Smartphone className="w-5 h-5" />
                    <span>{t(lang, 'settings_ios_install')}</span>
                  </button>
                )}
                {showIOSGuide && (
                  <p className="mt-2 text-xs text-slate-600 p-3 rounded-xl bg-slate-50 border border-slate-200">
                    Tap Share in Safari → Add to Home Screen.
                  </p>
                )}
              </div>
            )}
          </section>

          {/* Demo Data Loaders */}
          <section className="bg-white rounded-2xl border border-slate-200 p-4 sm:p-5 space-y-3">
            <h3 className="text-base font-extrabold text-slate-900 flex items-center gap-2">
              <Database className="w-5 h-5 text-[#0D6E6E]" />
              <span>{t(lang, 'settings_demo_section')}</span>
            </h3>
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-2.5">
              <button
                type="button"
                onClick={() => onLoadDemo('worker')}
                className="min-h-[50px] px-3 rounded-xl border-2 border-[#0D6E6E] bg-teal-50 text-[#0D6E6E] font-bold text-sm"
              >
                {t(lang, 'settings_demo_worker')}
              </button>
              <button
                type="button"
                onClick={() => onLoadDemo('household')}
                className="min-h-[50px] px-3 rounded-xl border-2 border-slate-300 bg-white text-slate-900 font-bold text-sm"
              >
                {t(lang, 'settings_demo_household')}
              </button>
              <button
                type="button"
                onClick={() => onLoadDemo('student')}
                className="min-h-[50px] px-3 rounded-xl border-2 border-slate-300 bg-white text-slate-900 font-bold text-sm"
              >
                {t(lang, 'settings_demo_student')}
              </button>
            </div>
          </section>
        </div>
      )}

      {/* 4. Backup & Data */}
      {section === 'backup' && (
        <section className="bg-white rounded-2xl border border-slate-200 p-4 sm:p-5 space-y-4">
          <p className="text-sm text-slate-700">{t(lang, 'backup_reminder_body')}</p>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <button
              type="button"
              onClick={handleExport}
              className="min-h-[52px] px-4 rounded-xl bg-[#0D6E6E] text-white font-bold text-sm flex items-center justify-center gap-2"
            >
              <Download className="w-5 h-5" />
              <span>{t(lang, 'backup_export_btn')}</span>
            </button>
            <button
              type="button"
              onClick={() => fileRef.current?.click()}
              className="min-h-[52px] px-4 rounded-xl border-2 border-slate-300 bg-white text-slate-900 font-bold text-sm flex items-center justify-center gap-2"
            >
              <Upload className="w-5 h-5" />
              <span>{t(lang, 'backup_import_btn')}</span>
            </button>
            <input
              ref={fileRef}
              type="file"
              accept="application/json"
              onChange={handleImportFile}
              className="hidden"
            />
          </div>

          {backupMsg && <p className="text-sm font-bold text-[#0D6E6E]">{backupMsg}</p>}

          <div className="pt-4 border-t border-slate-100">
            {!confirmDelete ? (
              <button
                type="button"
                onClick={() => setConfirmDelete(true)}
                className="w-full min-h-[50px] rounded-xl border-2 border-red-300 bg-red-50 text-red-800 font-bold text-sm flex items-center justify-center gap-2"
              >
                <Trash2 className="w-5 h-5" />
                <span>{t(lang, 'backup_delete_btn')}</span>
              </button>
            ) : (
              <button
                type="button"
                onClick={() => {
                  onDeleteAllData();
                  setConfirmDelete(false);
                  setBackupMsg(t(lang, 'backup_deleted'));
                }}
                className="w-full min-h-[52px] rounded-xl bg-red-700 text-white font-extrabold text-sm flex items-center justify-center gap-2"
              >
                <AlertTriangle className="w-5 h-5" />
                <span>{t(lang, 'backup_delete_confirm')}</span>
              </button>
            )}
          </div>
        </section>
      )}

      {/* 5. Privacy & Consent Log */}
      {section === 'privacy' && (
        <section className="bg-white rounded-2xl border border-slate-200 p-4 sm:p-5 space-y-4">
          <h2 className="text-base font-extrabold text-slate-900">{t(lang, 'privacy_heading')}</h2>
          <ul className="space-y-2.5 text-sm text-slate-700 leading-relaxed list-disc pl-5">
            <li>{t(lang, 'privacy_p1')}</li>
            <li>{t(lang, 'privacy_p2')}</li>
            <li>{t(lang, 'privacy_p3')}</li>
            <li>{t(lang, 'privacy_p4')}</li>
          </ul>
          <div className="pt-3 border-t border-slate-100 space-y-2">
            <h3 className="text-sm font-extrabold text-slate-900">
              {t(lang, 'privacy_consent_title')}
            </h3>
            <div className="space-y-1.5 text-xs text-slate-600 max-h-48 overflow-y-auto">
              {state.settings.consentLog.map((c, idx) => (
                <div key={idx} className="p-2 rounded-lg bg-slate-50 border border-slate-200">
                  <span className="font-mono text-slate-500">{c.timestamp.slice(0, 19)}</span> ·{' '}
                  <span className="font-semibold text-slate-800">{c.action}</span>
                </div>
              ))}
            </div>
          </div>
        </section>
      )}

      {/* 6. Browser Self-Tests */}
      {section === 'tests' && (
        <section className="bg-white rounded-2xl border border-slate-200 p-4 sm:p-5 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-base font-extrabold text-slate-900">{t(lang, 'more_tests')}</h2>
            <button
              type="button"
              onClick={() => setTestResults(runAllSelfTests())}
              className="min-h-[48px] px-4 rounded-xl bg-[#0D6E6E] text-white font-bold text-sm flex items-center gap-2"
            >
              <FlaskConical className="w-4 h-4" />
              <span>{t(lang, 'tests_run_btn')}</span>
            </button>
          </div>

          {testResults && (
            <div className="space-y-2.5">
              <p className="text-sm font-extrabold text-slate-900">
                {t(lang, 'tests_summary', {
                  passed: testResults.filter((r) => r.passed).length,
                  total: testResults.length,
                })}
              </p>
              <ul className="space-y-2">
                {testResults.map((res) => (
                  <li
                    key={res.id}
                    className={`p-3 rounded-xl border flex items-start justify-between gap-3 text-sm ${
                      res.passed
                        ? 'bg-teal-50/70 border-teal-200 text-teal-950'
                        : 'bg-red-50 border-red-300 text-red-950'
                    }`}
                  >
                    <div>
                      <p className="font-bold">{res.name}</p>
                      <p className="text-xs text-slate-600 mt-0.5 font-mono">{res.detail}</p>
                    </div>
                    <span className="inline-flex items-center gap-1 font-extrabold text-xs shrink-0">
                      {res.passed ? (
                        <>
                          <CheckCircle2 className="w-4 h-4 text-[#0D6E6E]" />
                          <span>{t(lang, 'tests_pass')}</span>
                        </>
                      ) : (
                        <>
                          <XCircle className="w-4 h-4 text-red-700" />
                          <span>{t(lang, 'tests_fail')}</span>
                        </>
                      )}
                    </span>
                  </li>
                ))}
              </ul>
            </div>
          )}
        </section>
      )}

      {/* Cover Impact Preview modal for Obligations */}
      {obImpact && pendingOb && (
        <div className="fixed inset-0 z-50 bg-black/50 flex items-center justify-center p-4">
          <div className="w-full max-w-md bg-white rounded-2xl p-6 space-y-4 shadow-xl">
            <div className="flex items-center gap-2 text-amber-800">
              <AlertTriangle className="w-6 h-6 shrink-0" />
              <h3 className="text-lg font-extrabold text-slate-900">{t(lang, 'impact_title')}</h3>
            </div>
            <p className="text-base font-bold text-slate-900 tabular-nums">
              {t(lang, 'impact_body', { before: obImpact.before, after: obImpact.after })}
            </p>
            <div className="grid grid-cols-2 gap-3">
              <button
                type="button"
                onClick={() => {
                  setPendingOb(null);
                  setObImpact(null);
                }}
                className="min-h-[48px] rounded-xl border-2 border-slate-300 font-bold text-slate-800"
              >
                {t(lang, 'impact_cancel')}
              </button>
              <button
                type="button"
                onClick={handleConfirmOb}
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
