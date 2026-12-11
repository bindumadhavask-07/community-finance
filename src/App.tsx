import React, { useEffect, useMemo, useState } from 'react';
import {
  BarChart3,
  Download,
  HelpCircle,
  Home,
  Menu,
  PlusCircle,
  Wallet,
  X,
} from 'lucide-react';
import { AddEntryScreen } from './components/AddEntryScreen';
import { EveningCashCountModal } from './components/EveningCashCountModal';
import { HelpScreen } from './components/HelpScreen';
import { HouseholdHome } from './components/HouseholdHome';
import { MoreScreen } from './components/MoreScreen';
import { Onboarding } from './components/Onboarding';
import { SupportChatWidget } from './components/SupportChatWidget';
import { WeekScreen } from './components/WeekScreen';
import { WorkerHome } from './components/WorkerHome';
import {
  appendHelpLogEntry,
  computeCashCountDifference,
  computeCoverSnapshot,
  formatRupees,
  shouldShowBackupReminder,
  toDateStr,
} from './core/calculations';
import {
  buildDemoHouseholdState,
  buildDemoStudentState,
  buildDemoWorkerState,
} from './core/demoData';
import {
  AppMode,
  AppState,
  CashCountTag,
  Contribution,
  createEmptyState,
  ExpectedIncome,
  HelpGroupMember,
  HelpPledge,
  HelpRequest,
  Language,
  Obligation,
  TextSize,
  Transaction,
  WageClaim,
} from './core/models';
import {
  deleteAllAppData,
  exportStateAsJson,
  loadAppState,
  saveAppState,
} from './core/storage';
import { t } from './i18n/translations';

type ActiveTab = 'home' | 'add' | 'week' | 'help' | 'more';

export default function App() {
  const [state, setState] = useState<AppState | null>(null);
  const [activeTab, setActiveTab] = useState<ActiveTab>('home');
  const [addInitialType, setAddInitialType] = useState<'income' | 'expense'>('expense');
  const [showCashCount, setShowCashCount] = useState(false);
  const [toast, setToast] = useState<string | null>(null);
  const [backupBannerDismissed, setBackupBannerDismissed] = useState(false);

  const todayStr = toDateStr(new Date());
  const isAfter6Pm = new Date().getHours() >= 18;

  useEffect(() => {
    void loadAppState().then((loaded) => setState(loaded));
  }, []);

  // Sync textSize class on <html> and persist state changes offline
  useEffect(() => {
    if (!state) return;
    const root = document.documentElement;
    if (state.settings.textSize === 'large') {
      root.classList.add('text-scale-large');
    } else {
      root.classList.remove('text-scale-large');
    }
    void saveAppState(state);
  }, [state]);

  const showToast = (msg: string) => {
    setToast(msg);
    setTimeout(() => setToast((cur) => (cur === msg ? null : cur)), 3200);
  };

  const snapshot = useMemo(
    () => (state ? computeCoverSnapshot(state, todayStr) : null),
    [state, todayStr]
  );

  if (!state || !snapshot) {
    return (
      <div className="min-h-screen bg-[#F6F8F7] flex items-center justify-center p-6">
        <div className="text-center space-y-2">
          <div className="w-12 h-12 rounded-2xl bg-[#0D6E6E] text-white flex items-center justify-center mx-auto">
            <Wallet className="w-6 h-6" />
          </div>
          <p className="font-bold text-slate-700">Community Finance</p>
        </div>
      </div>
    );
  }

  const lang = state.settings.language;

  const updateState = (updater: (prev: AppState) => AppState) => {
    setState((prev) => (prev ? updater(prev) : prev));
  };

  const loadDemoByMode = (mode: AppMode) => {
    const next =
      mode === 'household'
        ? buildDemoHouseholdState(lang, state.settings.textSize, todayStr)
        : mode === 'student'
        ? buildDemoStudentState(lang, state.settings.textSize, todayStr)
        : buildDemoWorkerState(lang, state.settings.textSize, todayStr);
    setState(next);
    setActiveTab('home');
  };

  // First-launch Onboarding
  if (!state.settings.onboardingCompleted) {
    return (
      <>
        <Onboarding
          language={lang}
          textSize={state.settings.textSize}
          onChangeLanguage={(language: Language) =>
            updateState((s) => ({ ...s, settings: { ...s.settings, language } }))
          }
          onChangeTextSize={(textSize: TextSize) =>
            updateState((s) => ({ ...s, settings: { ...s.settings, textSize } }))
          }
          onCompleteCustom={({ mode, cashPaise, upiPaise, startingDailyEssentialPaise }) => {
            const fresh = createEmptyState({
              mode,
              language: lang,
              textSize: state.settings.textSize,
              startingDailyEssential: startingDailyEssentialPaise,
              onboardingCompleted: true,
              demoTag: null,
              consentLog: [
                {
                  timestamp: new Date().toISOString(),
                  action: `Onboarding completed (${mode}, local storage only)`,
                },
              ],
            });
            fresh.accounts[0].openingBalance = cashPaise;
            fresh.accounts[1].openingBalance = upiPaise;
            setState(fresh);
            setActiveTab('home');
          }}
          onStartEmpty={(mode) => {
            const fresh = createEmptyState({
              mode,
              language: lang,
              textSize: state.settings.textSize,
              onboardingCompleted: true,
              demoTag: null,
              consentLog: [
                {
                  timestamp: new Date().toISOString(),
                  action: `Started empty (${mode}, local storage only)`,
                },
              ],
            });
            setState(fresh);
            setActiveTab('home');
          }}
          onLoadDemo={loadDemoByMode}
        />
        <SupportChatWidget state={state} snapshot={snapshot} todayStr={todayStr} />
      </>
    );
  }

  // Action Handlers
  const handleQuickAdd = (type: 'income' | 'expense') => {
    setAddInitialType(type);
    setActiveTab('add');
  };

  const handleSaveTransaction = ({
    tx,
    splitWithMemberId,
    paidByMemberId,
  }: {
    tx: Transaction;
    splitWithMemberId?: string;
    paidByMemberId?: string;
  }) => {
    updateState((prev) => {
      const nextLogs = [...prev.dayLogs];
      if (tx.type === 'income') {
        const idx = nextLogs.findIndex((l) => l.date === todayStr);
        if (idx >= 0) nextLogs[idx] = { date: todayStr, status: 'worked' };
        else nextLogs.push({ date: todayStr, status: 'worked' });
      }
      const nextSplits = [...prev.expenseSplits];
      if (splitWithMemberId && paidByMemberId) {
        nextSplits.push({
          id: `sp_${Date.now()}`,
          transactionId: tx.id,
          memberId: splitWithMemberId,
          paidByMemberId,
          share: Math.round(tx.amount / 2),
          settled: false,
        });
      }
      return {
        ...prev,
        transactions: [...prev.transactions, tx],
        dayLogs: nextLogs,
        expenseSplits: nextSplits,
      };
    });
    setActiveTab('home');
    showToast(`${tx.note} (${formatRupees(tx.amount)})`);
  };

  const handleToggleNoWorkToday = () => {
    updateState((prev) => {
      const exists = prev.dayLogs.find((l) => l.date === todayStr);
      let nextLogs;
      if (exists?.status === 'no_work') {
        nextLogs = prev.dayLogs.filter((l) => l.date !== todayStr);
      } else {
        nextLogs = [
          ...prev.dayLogs.filter((l) => l.date !== todayStr),
          { date: todayStr, status: 'no_work' as const },
        ];
      }
      return { ...prev, dayLogs: nextLogs };
    });
    showToast(t(lang, 'no_work_logged'));
  };

  const handleSaveCashCount = ({
    countedPaise,
    tag,
  }: {
    countedPaise: number;
    tag: CashCountTag;
  }) => {
    const cashAcc = state.accounts.find((a) => a.type === 'cash') || state.accounts[0];
    const expected = snapshot.balances.cash;
    const diff = computeCashCountDifference(expected, countedPaise);
    updateState((prev) => {
      const nextTxs = [...prev.transactions];
      if (diff.adjustmentAmount !== 0) {
        nextTxs.push({
          id: `tx_cc_${Date.now()}`,
          occurredAt: new Date().toISOString(),
          type: 'adjustment',
          amount: diff.adjustmentAmount,
          accountId: cashAcc.id,
          categoryId: 'other',
          isEssential: false,
          note: `${t(lang, 'cc_card_title')} (${t(lang, `cc_tag_${tag}`)})`,
          entryMethod: 'cashcount',
          dedupeKey: `cc_${Date.now()}`,
        });
      }
      return {
        ...prev,
        transactions: nextTxs,
        cashCounts: [
          ...prev.cashCounts,
          {
            id: `cc_${Date.now()}`,
            date: todayStr,
            counted: countedPaise,
            expected,
            difference: diff.difference,
            tag,
          },
        ],
      };
    });
    setShowCashCount(false);
    showToast(t(lang, 'cc_saved_toast'));
  };

  const handleAcceptSetAside = (amountPaise: number) => {
    updateState((prev) => ({
      ...prev,
      reserveMoves: [
        ...prev.reserveMoves,
        {
          id: `res_${Date.now()}`,
          date: todayStr,
          amount: amountPaise,
          note: 'Good-day set-aside',
        },
      ],
    }));
    showToast(t(lang, 'sa_done_toast', { amount: formatRupees(amountPaise) }));
  };

  const handleDeleteTransaction = (txId: string) => {
    updateState((prev) => ({
      ...prev,
      transactions: prev.transactions.filter((tx) => tx.id !== txId),
      expenseSplits: prev.expenseSplits.filter((sp) => sp.transactionId !== txId),
    }));
  };

  const handleAddClaim = (claim: WageClaim) => {
    updateState((prev) => ({ ...prev, wageClaims: [claim, ...prev.wageClaims] }));
  };

  const handleUpdateClaim = (claim: WageClaim) => {
    updateState((prev) => ({
      ...prev,
      wageClaims: prev.wageClaims.map((c) => (c.id === claim.id ? claim : c)),
    }));
  };

  const handleAddObligations = (obs: Obligation[]) => {
    updateState((prev) => ({ ...prev, obligations: [...prev.obligations, ...obs] }));
  };

  const handleAddHelpMember = (member: HelpGroupMember) => {
    updateState((prev) => ({
      ...prev,
      helpGroup: {
        ...prev.helpGroup,
        members: [...prev.helpGroup.members, member],
        log: appendHelpLogEntry(prev.helpGroup.log, 'MEMBER_ADDED', { name: member.name }),
      },
    }));
  };

  const handlePostHelpRequest = (req: HelpRequest) => {
    updateState((prev) => ({
      ...prev,
      helpGroup: {
        ...prev.helpGroup,
        requests: [req, ...prev.helpGroup.requests],
        log: appendHelpLogEntry(prev.helpGroup.log, 'REQUEST_POSTED', {
          requestId: req.id,
          purpose: req.purpose,
          amount: req.amount,
        }),
      },
    }));
  };

  const handleAddHelpPledge = (pledge: HelpPledge) => {
    updateState((prev) => ({
      ...prev,
      helpGroup: {
        ...prev.helpGroup,
        pledges: [...prev.helpGroup.pledges, pledge],
        log: appendHelpLogEntry(prev.helpGroup.log, 'PLEDGE_ADDED', {
          pledgeId: pledge.id,
          pledger: pledge.pledgerName,
          kind: pledge.kind,
          amount: pledge.amount,
        }),
      },
    }));
  };

  const handleUpdateHelpPledgeStatus = (pledgeId: string, status: HelpPledge['status']) => {
    updateState((prev) => ({
      ...prev,
      helpGroup: {
        ...prev.helpGroup,
        pledges: prev.helpGroup.pledges.map((p) => (p.id === pledgeId ? { ...p, status } : p)),
        log: appendHelpLogEntry(prev.helpGroup.log, `PLEDGE_${status.toUpperCase()}`, {
          pledgeId,
          status,
        }),
      },
    }));
  };

  const handleSettleSplitPair = (fromMemberId: string, toMemberId: string) => {
    updateState((prev) => ({
      ...prev,
      expenseSplits: prev.expenseSplits.map((s) =>
        (s.memberId === fromMemberId && s.paidByMemberId === toMemberId) ||
        (s.memberId === toMemberId && s.paidByMemberId === fromMemberId)
          ? { ...s, settled: true }
          : s
      ),
    }));
  };

  const handleAddContribution = (contrib: Contribution) => {
    updateState((prev) => ({
      ...prev,
      contributions: [contrib, ...prev.contributions],
    }));
  };

  const handleAddExpectedIncome = (inc: ExpectedIncome) => {
    updateState((prev) => ({
      ...prev,
      expectedIncomes: [...prev.expectedIncomes, inc],
    }));
  };

  const handleMarkExpectedIncomeReceived = (id: string) => {
    const found = state.expectedIncomes.find((e) => e.id === id);
    if (!found) return;
    const upiAcc = state.accounts.find((a) => a.type === 'upi') || state.accounts[0];
    updateState((prev) => ({
      ...prev,
      expectedIncomes: prev.expectedIncomes.map((e) =>
        e.id === id ? { ...e, received: true } : e
      ),
      transactions: [
        ...prev.transactions,
        {
          id: `tx_ei_${Date.now()}`,
          occurredAt: new Date().toISOString(),
          type: 'income',
          amount: found.amount,
          accountId: upiAcc.id,
          categoryId: 'stipend',
          isEssential: false,
          note: found.title,
          entryMethod: 'tap',
          dedupeKey: `ei_${id}`,
        },
      ],
    }));
  };

  const handleQuickBackupDownload = () => {
    const json = exportStateAsJson(state);
    const blob = new Blob([json], { type: 'application/json' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `community-finance-backup-${todayStr}.json`;
    a.click();
    URL.revokeObjectURL(url);
    updateState((prev) => ({
      ...prev,
      settings: {
        ...prev.settings,
        lastBackupAt: new Date().toISOString(),
        consentLog: [
          ...prev.settings.consentLog,
          { timestamp: new Date().toISOString(), action: 'Backup exported (JSON)' },
        ],
      },
    }));
    showToast(t(lang, 'backup_exported'));
  };

  const showBackupBanner =
    !backupBannerDismissed && shouldShowBackupReminder(state, todayStr);

  const bottomTabs: { id: ActiveTab; key: string; Icon: React.ComponentType<{ className?: string }> }[] =
    [
      { id: 'home', key: 'tab_home', Icon: Home },
      { id: 'add', key: 'tab_add', Icon: PlusCircle },
      { id: 'week', key: 'tab_week', Icon: BarChart3 },
      { id: 'help', key: 'tab_help', Icon: HelpCircle },
    ];

  return (
    <div className="min-h-screen bg-[#F6F8F7] text-[#0F2422] flex flex-col lg:flex-row">
      {/* Desktop Left Navigation Rail (expands cleanly on desktop; hidden on mobile) */}
      <aside className="hidden lg:flex lg:flex-col lg:w-64 lg:shrink-0 lg:sticky lg:top-0 lg:h-screen bg-white border-r border-slate-200 p-5 justify-between no-print">
        <div className="space-y-6">
          <div className="flex items-center gap-2.5">
            <div className="w-10 h-10 rounded-xl bg-[#0D6E6E] text-white flex items-center justify-center shrink-0">
              <Wallet className="w-5 h-5" />
            </div>
            <span className="font-extrabold text-lg tracking-tight truncate">
              {t(lang, 'app_name')}
            </span>
          </div>

          <nav className="space-y-1.5">
            {[...bottomTabs, { id: 'more' as ActiveTab, key: 'tab_more', Icon: Menu }].map(
              ({ id, key, Icon }) => {
                const active = activeTab === id;
                return (
                  <button
                    key={id}
                    type="button"
                    onClick={() => setActiveTab(id)}
                    className={`w-full min-h-[50px] px-4 rounded-xl font-bold text-sm flex items-center gap-3 transition-colors ${
                      active
                        ? 'bg-[#0D6E6E] text-white'
                        : 'text-slate-700 hover:bg-slate-100 hover:text-slate-900'
                    }`}
                  >
                    <Icon className="w-5 h-5 shrink-0" />
                    <span>{t(lang, key)}</span>
                  </button>
                );
              }
            )}
          </nav>
        </div>

        <div className="space-y-2 text-xs text-slate-500 pt-4 border-t border-slate-100">
          {state.settings.demoTag && (
            <p className="font-extrabold text-amber-800">{t(lang, 'demo_data_badge')}</p>
          )}
          <p>{t(lang, 'records_only_banner')}</p>
        </div>
      </aside>

      {/* Main Column */}
      <div className="flex-1 flex flex-col min-w-0">
        {/* Compact Mobile Top Bar (<= 52px so top + bottom stays well under 15% mobile height) */}
        <header className="lg:hidden sticky top-0 z-30 h-[52px] bg-white/95 backdrop-blur border-b border-slate-200 px-4 flex items-center justify-between gap-2 no-print">
          <div className="flex items-center gap-2 min-w-0">
            <span className="font-extrabold text-base tracking-tight truncate">
              {t(lang, 'app_name')}
            </span>
            {state.settings.demoTag && (
              <span className="text-[11px] font-extrabold text-amber-800 whitespace-nowrap shrink-0">
                · {t(lang, 'demo_data_badge')}
              </span>
            )}
          </div>
          <button
            type="button"
            onClick={() => setActiveTab('more')}
            className={`min-h-[44px] px-3 rounded-xl font-bold text-xs flex items-center gap-1.5 shrink-0 ${
              activeTab === 'more'
                ? 'bg-[#0D6E6E] text-white'
                : 'bg-slate-100 text-slate-800'
            }`}
          >
            <Menu className="w-4 h-4" />
            <span>{t(lang, 'tab_more')}</span>
          </button>
        </header>

        {/* Scrollable Content (extra bottom clearance so floating Help button never covers main actions) */}
        <main className="flex-1 w-full max-w-5xl mx-auto px-4 pt-4 pb-36 lg:p-8 lg:pb-24 space-y-4">
          {/* Demo Data quiet notice on desktop/mobile when active */}
          {state.settings.demoTag && (
            <div className="flex flex-wrap items-center justify-between gap-2 px-4 py-2.5 rounded-xl bg-amber-50 border border-amber-200 text-xs font-bold text-amber-950 no-print">
              <span>
                {t(lang, 'demo_data_badge')} ·{' '}
                {t(
                  lang,
                  state.settings.mode === 'worker'
                    ? 'mode_worker'
                    : state.settings.mode === 'household'
                    ? 'mode_household'
                    : 'mode_student'
                )}
              </span>
              <button
                type="button"
                onClick={() => setActiveTab('more')}
                className="underline text-[#0D6E6E]"
              >
                {t(lang, 'more_settings')}
              </button>
            </div>
          )}

          {/* Weekly Backup Reminder */}
          {showBackupBanner && (
            <div className="p-3.5 rounded-2xl bg-white border border-slate-200 flex flex-wrap items-center justify-between gap-3 no-print">
              <div className="text-sm">
                <p className="font-extrabold text-slate-900">
                  {t(lang, 'backup_reminder_title')}
                </p>
                <p className="text-slate-600">{t(lang, 'backup_reminder_body')}</p>
              </div>
              <div className="flex items-center gap-2">
                <button
                  type="button"
                  onClick={handleQuickBackupDownload}
                  className="min-h-[48px] px-3.5 rounded-xl bg-[#0D6E6E] text-white font-bold text-xs flex items-center gap-1.5"
                >
                  <Download className="w-4 h-4" />
                  <span>{t(lang, 'backup_export_btn')}</span>
                </button>
                <button
                  type="button"
                  onClick={() => setBackupBannerDismissed(true)}
                  className="min-h-[48px] px-3 rounded-xl bg-slate-100 text-slate-800 font-bold text-xs flex items-center gap-1"
                >
                  <X className="w-4 h-4" />
                  <span>{t(lang, 'wages_close_btn')}</span>
                </button>
              </div>
            </div>
          )}

          {/* Active Screen */}
          {activeTab === 'home' &&
            (state.settings.mode === 'worker' ? (
              <WorkerHome
                state={state}
                snapshot={snapshot}
                todayStr={todayStr}
                isAfter6Pm={isAfter6Pm}
                onQuickAdd={handleQuickAdd}
                onToggleNoWorkToday={handleToggleNoWorkToday}
                onOpenCashCount={() => setShowCashCount(true)}
                onAcceptSetAside={handleAcceptSetAside}
              />
            ) : (
              <HouseholdHome
                state={state}
                snapshot={snapshot}
                todayStr={todayStr}
                onQuickAdd={handleQuickAdd}
                onSettleSplitPair={handleSettleSplitPair}
                onAddContribution={handleAddContribution}
                onAddExpectedIncome={handleAddExpectedIncome}
                onMarkExpectedIncomeReceived={handleMarkExpectedIncomeReceived}
              />
            ))}

          {activeTab === 'add' && (
            <AddEntryScreen
              state={state}
              todayStr={todayStr}
              initialType={addInitialType}
              onSaveTransaction={handleSaveTransaction}
            />
          )}

          {activeTab === 'week' && (
            <WeekScreen
              state={state}
              todayStr={todayStr}
              onDeleteTransaction={handleDeleteTransaction}
              onAddTodayMoney={() => {
                setAddInitialType('expense');
                setActiveTab('add');
              }}
            />
          )}

          {activeTab === 'help' && (
            <HelpScreen
              state={state}
              todayStr={todayStr}
              onAddClaim={handleAddClaim}
              onUpdateClaim={handleUpdateClaim}
              onToggleIncludePromised={(val) =>
                updateState((prev) => ({
                  ...prev,
                  settings: { ...prev.settings, includePromisedWagesInCover: val },
                }))
              }
              onAddObligations={handleAddObligations}
              onAddHelpMember={handleAddHelpMember}
              onPostHelpRequest={handlePostHelpRequest}
              onAddHelpPledge={handleAddHelpPledge}
              onUpdateHelpPledgeStatus={handleUpdateHelpPledgeStatus}
            />
          )}

          {activeTab === 'more' && (
            <MoreScreen
              state={state}
              todayStr={todayStr}
              onAddObligation={(ob) => handleAddObligations([ob])}
              onMarkObligationPaid={(id) =>
                updateState((prev) => ({
                  ...prev,
                  obligations: prev.obligations.map((o) =>
                    o.id === id ? { ...o, paid: true } : o
                  ),
                }))
              }
              onDeleteObligation={(id) =>
                updateState((prev) => ({
                  ...prev,
                  obligations: prev.obligations.filter((o) => o.id !== id),
                }))
              }
              onToggleLeanMonth={(m) =>
                updateState((prev) => {
                  const has = prev.settings.leanMonths.includes(m);
                  const leanMonths = has
                    ? prev.settings.leanMonths.filter((x) => x !== m)
                    : [...prev.settings.leanMonths, m].sort((a, b) => a - b);
                  return { ...prev, settings: { ...prev.settings, leanMonths } };
                })
              }
              onUpdateSettings={(patch) =>
                updateState((prev) => ({
                  ...prev,
                  settings: { ...prev.settings, ...patch },
                }))
              }
              onLoadDemo={loadDemoByMode}
              onImportState={(next) => {
                setState({
                  ...next,
                  settings: {
                    ...next.settings,
                    onboardingCompleted: true,
                    consentLog: [
                      ...next.settings.consentLog,
                      { timestamp: new Date().toISOString(), action: 'Backup imported (JSON)' },
                    ],
                  },
                });
                setActiveTab('home');
              }}
              onExportDone={() =>
                updateState((prev) => ({
                  ...prev,
                  settings: {
                    ...prev.settings,
                    lastBackupAt: new Date().toISOString(),
                    consentLog: [
                      ...prev.settings.consentLog,
                      { timestamp: new Date().toISOString(), action: 'Backup exported (JSON)' },
                    ],
                  },
                }))
              }
              onDeleteAllData={() => {
                void deleteAllAppData();
                setState(createEmptyState({ language: lang, textSize: state.settings.textSize }));
                setActiveTab('home');
              }}
            />
          )}
        </main>
      </div>

      {/* Mobile Fixed Bottom Bar: EXACTLY 4 tabs (Home, Add, Week, Help) */}
      <nav
        aria-label="Primary navigation"
        className="lg:hidden fixed bottom-0 left-0 right-0 z-40 bg-white/95 backdrop-blur border-t border-slate-200 pb-safe no-print"
      >
        <div className="grid grid-cols-4 h-[60px]">
          {bottomTabs.map(({ id, key, Icon }) => {
            const active = activeTab === id;
            return (
              <button
                key={id}
                type="button"
                onClick={() => setActiveTab(id)}
                className={`flex flex-col items-center justify-center gap-0.5 text-xs font-bold transition-colors ${
                  active ? 'text-[#0D6E6E]' : 'text-slate-600'
                }`}
              >
                <Icon className={`w-5 h-5 ${active ? 'stroke-[2.5]' : ''}`} />
                <span className="truncate max-w-full px-1">{t(lang, key)}</span>
              </button>
            );
          })}
        </div>
      </nav>

      {/* Evening Cash Count Modal */}
      {showCashCount && (
        <EveningCashCountModal
          language={lang}
          expectedCashPaise={snapshot.balances.cash}
          onSave={handleSaveCashCount}
          onClose={() => setShowCashCount(false)}
        />
      )}

      {/* Floating Support Chatbot (visible on every screen) */}
      <SupportChatWidget state={state} snapshot={snapshot} todayStr={todayStr} />

      {/* Toast Feedback */}
      {toast && (
        <div
          role="status"
          className="fixed bottom-20 lg:bottom-6 left-1/2 -translate-x-1/2 z-50 px-4 py-2.5 rounded-xl bg-slate-900 text-white text-sm font-bold shadow-lg no-print"
        >
          {toast}
        </div>
      )}
    </div>
  );
}
