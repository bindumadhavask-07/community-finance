/**
 * Core typed data models for Community Finance.
 * All monetary amounts are stored as integer paise (100 paise = ₹1).
 */

export type AccountType = 'cash' | 'upi' | 'bank';

export interface Account {
  id: string;
  type: AccountType;
  name: string;
  openingBalance: number; // integer paise
  memberId?: string; // optional owner for household mode
}

export type TransactionType = 'income' | 'expense' | 'adjustment';
export type EntryMethod = 'tap' | 'voice' | 'cashcount' | 'import';

export interface Transaction {
  id: string;
  occurredAt: string; // ISO-8601 timestamp
  type: TransactionType;
  amount: number; // integer paise (positive for income/expense; signed for adjustment)
  accountId: string;
  categoryId: string;
  sourceId?: string;
  isEssential: boolean;
  note: string;
  entryMethod: EntryMethod;
  dedupeKey: string;
  paidByMemberId?: string;
}

export type IncomeSourceKind = 'wage' | 'gig' | 'stipend' | 'family' | 'other';

export interface IncomeSource {
  id: string;
  name: string;
  kind: IncomeSourceKind;
}

export type DayWorkStatus = 'worked' | 'no_work' | 'unknown';

export interface DayLog {
  date: string; // YYYY-MM-DD local date
  status: DayWorkStatus;
}

export type CashCountTag = 'spent' | 'gave' | 'lost' | 'income' | 'skip';

export interface CashCount {
  id: string;
  date: string; // YYYY-MM-DD
  counted: number; // integer paise
  expected: number; // integer paise
  difference: number; // expected - counted (positive = unaccounted, negative = extra)
  tag: CashCountTag;
}

export interface ReserveMove {
  id: string;
  date: string; // YYYY-MM-DD
  amount: number; // integer paise; label only, remains inside A
  note: string;
}

export type Recurrence = 'once' | 'weekly' | 'monthly';

export interface Obligation {
  id: string;
  title: string;
  amount: number; // integer paise
  dueDate: string; // YYYY-MM-DD
  recurrence: Recurrence;
  isEssential: boolean;
  paid: boolean;
}

export interface DatedAmount {
  date: string; // YYYY-MM-DD
  amount: number; // integer paise
}

export type WageClaimStatus = 'open' | 'settled' | 'disputed';

export interface WageClaim {
  id: string;
  employerName: string;
  ratePerDay: number; // integer paise
  daysWorked: string[]; // YYYY-MM-DD[]
  advances: DatedAmount[];
  payments: DatedAmount[];
  promisedDate?: string; // YYYY-MM-DD
  status: WageClaimStatus;
}

export interface HouseholdMember {
  id: string;
  name: string;
  role: 'earner' | 'member' | 'student';
  upiId?: string;
}

export interface Household {
  members: HouseholdMember[];
  categoryBudgets: Record<string, number>; // categoryId -> monthly budget in paise
}

export interface ExpenseSplit {
  id: string;
  transactionId: string;
  memberId: string; // member who owes this share
  paidByMemberId: string; // member who paid
  share: number; // integer paise
  settled?: boolean;
}

export interface Contribution {
  id: string;
  memberId: string;
  date: string; // YYYY-MM-DD
  amount: number; // integer paise
  purpose: string;
}

export interface ExpectedIncome {
  id: string;
  title: string;
  amount: number; // integer paise
  expectedDate: string; // YYYY-MM-DD
  received: boolean;
}

export interface HelpGroupMember {
  id: string;
  name: string;
  upiId?: string;
}

export interface HelpRequest {
  id: string;
  requesterId: string;
  requesterName: string;
  purpose: string;
  amount: number; // integer paise
  createdAt: string;
  status: 'open' | 'closed';
}

export interface HelpPledge {
  id: string;
  requestId: string;
  pledgerId: string;
  pledgerName: string;
  kind: 'gift' | 'zero_loan';
  amount: number; // integer paise
  repayDate?: string; // YYYY-MM-DD
  status: 'unconfirmed' | 'confirmed' | 'received';
  createdAt: string;
}

export interface HelpLogEntry {
  seq: number;
  timestamp: string;
  action: string;
  payload: string;
  prevHash: string;
  hash: string;
}

export interface HelpGroupState {
  name: string;
  members: HelpGroupMember[];
  requests: HelpRequest[];
  pledges: HelpPledge[];
  log: HelpLogEntry[];
}

export type AppMode = 'worker' | 'household' | 'student';
export type Language = 'en' | 'kn' | 'hi';
export type TextSize = 'normal' | 'large';

export interface ConsentEntry {
  timestamp: string;
  action: string;
}

export interface Settings {
  mode: AppMode;
  language: Language;
  textSize: TextSize;
  coverTargetDays: number; // default 7
  reserveTargetDays: number; // default 3
  startingDailyEssential: number; // integer paise
  leanMonths: number[]; // 1..12
  includePromisedWagesInCover: boolean;
  onboardingCompleted: boolean;
  lastBackupAt?: string;
  consentLog: ConsentEntry[];
  demoTag: 'worker' | 'household' | 'student' | null;
}

export interface AppState {
  version: number;
  accounts: Account[];
  transactions: Transaction[];
  incomeSources: IncomeSource[];
  dayLogs: DayLog[];
  cashCounts: CashCount[];
  reserveMoves: ReserveMove[];
  obligations: Obligation[];
  wageClaims: WageClaim[];
  household: Household;
  expenseSplits: ExpenseSplit[];
  contributions: Contribution[];
  expectedIncomes: ExpectedIncome[];
  helpGroup: HelpGroupState;
  settings: Settings;
}

export const WORKER_EXPENSE_CATEGORIES = [
  { id: 'food', defaultEssential: true },
  { id: 'travel', defaultEssential: true },
  { id: 'room', defaultEssential: true },
  { id: 'phone', defaultEssential: true },
  { id: 'health', defaultEssential: true },
  { id: 'family', defaultEssential: false },
  { id: 'other', defaultEssential: false },
] as const;

export const HOUSEHOLD_EXPENSE_CATEGORIES = [
  { id: 'groceries', defaultEssential: true },
  { id: 'utilities', defaultEssential: true },
  { id: 'school', defaultEssential: true },
  { id: 'medical', defaultEssential: true },
  { id: 'transport', defaultEssential: true },
  { id: 'other', defaultEssential: false },
] as const;

export const STUDENT_EXPENSE_CATEGORIES = [
  { id: 'food', defaultEssential: true },
  { id: 'transport', defaultEssential: true },
  { id: 'books', defaultEssential: true },
  { id: 'fees', defaultEssential: true },
  { id: 'phone', defaultEssential: true },
  { id: 'other', defaultEssential: false },
] as const;

export function createEmptyState(partialSettings?: Partial<Settings>): AppState {
  return {
    version: 1,
    accounts: [
      { id: 'acc_cash', type: 'cash', name: 'Cash', openingBalance: 0 },
      { id: 'acc_upi', type: 'upi', name: 'UPI', openingBalance: 0 },
    ],
    transactions: [],
    incomeSources: [
      { id: 'src_wage', name: 'Daily wage', kind: 'wage' },
      { id: 'src_gig', name: 'Delivery / gig', kind: 'gig' },
      { id: 'src_family', name: 'Family / salary', kind: 'family' },
      { id: 'src_stipend', name: 'Allowance / stipend', kind: 'stipend' },
      { id: 'src_other', name: 'Other', kind: 'other' },
    ],
    dayLogs: [],
    cashCounts: [],
    reserveMoves: [],
    obligations: [],
    wageClaims: [],
    household: {
      members: [{ id: 'mem_me', name: 'Me', role: 'earner' }],
      categoryBudgets: {
        groceries: 600000,
        utilities: 250000,
        school: 300000,
        medical: 150000,
        transport: 200000,
        other: 150000,
      },
    },
    expenseSplits: [],
    contributions: [],
    expectedIncomes: [],
    helpGroup: {
      name: '',
      members: [{ id: 'hg_me', name: 'Me' }],
      requests: [],
      pledges: [],
      log: [],
    },
    settings: {
      mode: 'worker',
      language: 'en',
      textSize: 'normal',
      coverTargetDays: 7,
      reserveTargetDays: 3,
      startingDailyEssential: 25000, // ₹250
      leanMonths: [],
      includePromisedWagesInCover: false,
      onboardingCompleted: false,
      consentLog: [],
      demoTag: null,
      ...partialSettings,
    },
  };
}
