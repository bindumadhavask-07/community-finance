/**
 * Demo datasets for Daily-Wage Worker, Household, and Student presets.
 * All sample datasets are clearly flagged via settings.demoTag so UI labels them "DEMO DATA".
 */

import {
  addDays,
  appendHelpLogEntry,
  buildDedupeKey,
  computeBalances,
  toDateStr,
} from './calculations';
import { AppState, createEmptyState, Language, TextSize, Transaction } from './models';

export function buildDemoWorkerState(
  language: Language = 'en',
  textSize: TextSize = 'normal',
  referenceDate = toDateStr(new Date())
): AppState {
  const state = createEmptyState({
    mode: 'worker',
    language,
    textSize,
    coverTargetDays: 7,
    reserveTargetDays: 3,
    startingDailyEssential: 26000, // ₹260
    leanMonths: [6, 7, 8], // Monsoon slow months
    includePromisedWagesInCover: false,
    onboardingCompleted: true,
    demoTag: 'worker',
    consentLog: [
      {
        timestamp: new Date().toISOString(),
        action: 'Demo worker data loaded (local browser only)',
      },
    ],
  });

  // 28 days of construction helper activity:
  // 4 no-work days, incomes ₹0 to ₹900, daily essential expenses around ₹260 (median ₹260)
  // Mixed Cash & UPI, with today having ₹850 earned so Good-Day Set-Aside can also be seen!
  const incomePatternRs = [
    600, 0, 650, 700, 500, 800, 0,
    600, 650, 750, 0, 600, 900, 550,
    600, 650, 0, 700, 600, 800, 500,
    600, 650, 500, 700, 600, 550, 850, // day 27 = today (₹850 > 1.25 * ₹600)
  ];
  const essentialPatternRs = [
    260, 240, 280, 260, 250, 270, 220,
    260, 260, 290, 240, 260, 280, 250,
    260, 250, 240, 260, 270, 260, 250,
    260, 280, 240, 260, 270, 260, 260, // last 14 median is exactly ₹260
  ];

  const transactions: Transaction[] = [];
  let txCounter = 1;

  for (let i = 0; i < 28; i++) {
    const dayOffset = -(27 - i);
    const date = addDays(referenceDate, dayOffset);
    const incRs = incomePatternRs[i];
    const essRs = essentialPatternRs[i];

    if (incRs === 0) {
      state.dayLogs.push({ date, status: 'no_work' });
    } else {
      state.dayLogs.push({ date, status: 'worked' });
      const useUpi = i % 3 === 0;
      const accId = useUpi ? 'acc_upi' : 'acc_cash';
      transactions.push({
        id: `demo_w_tx_${txCounter++}`,
        occurredAt: `${date}T17:30:00.000Z`,
        type: 'income',
        amount: incRs * 100,
        accountId: accId,
        categoryId: 'wage',
        sourceId: 'src_wage',
        isEssential: false,
        note: 'Site work',
        entryMethod: 'tap',
        dedupeKey: buildDedupeKey('income', accId, incRs * 100, 'Site work'),
      });
    }

    // Split daily essentials into food + travel (cash & UPI mix)
    const foodRs = Math.round(essRs * 0.65);
    const travelRs = essRs - foodRs;
    const foodAcc = i % 4 === 0 ? 'acc_upi' : 'acc_cash';

    transactions.push({
      id: `demo_w_tx_${txCounter++}`,
      occurredAt: `${date}T13:15:00.000Z`,
      type: 'expense',
      amount: foodRs * 100,
      accountId: foodAcc,
      categoryId: 'food',
      isEssential: true,
      note: 'Meals and tea',
      entryMethod: 'tap',
      dedupeKey: buildDedupeKey('expense', foodAcc, foodRs * 100, 'Meals and tea'),
    });

    transactions.push({
      id: `demo_w_tx_${txCounter++}`,
      occurredAt: `${date}T08:30:00.000Z`,
      type: 'expense',
      amount: travelRs * 100,
      accountId: 'acc_cash',
      categoryId: 'travel',
      isEssential: true,
      note: 'Bus / auto',
      entryMethod: 'tap',
      dedupeKey: buildDedupeKey('expense', 'acc_cash', travelRs * 100, 'Bus / auto'),
    });

    // Occasional non-essential family / room / recharge spend
    if (i === 6 || i === 13 || i === 20) {
      transactions.push({
        id: `demo_w_tx_${txCounter++}`,
        occurredAt: `${date}T19:00:00.000Z`,
        type: 'expense',
        amount: 150000, // ₹1,500 sent home
        accountId: 'acc_upi',
        categoryId: 'family',
        isEssential: false,
        note: 'Sent to family',
        entryMethod: 'tap',
        dedupeKey: buildDedupeKey('expense', 'acc_upi', 150000, 'Sent to family'),
      });
    }
    if (i === 10 || i === 22) {
      transactions.push({
        id: `demo_w_tx_${txCounter++}`,
        occurredAt: `${date}T18:10:00.000Z`,
        type: 'expense',
        amount: 80000, // ₹800 room share / non-essential extra
        accountId: 'acc_cash',
        categoryId: 'other',
        isEssential: false,
        note: 'Tools & clothes',
        entryMethod: 'tap',
        dedupeKey: buildDedupeKey('expense', 'acc_cash', 80000, 'Tools & clothes'),
      });
    }
  }

  state.transactions = transactions;

  // Calibrate opening balances so ending Cash = EXACTLY ₹640 (64000 paise)
  // and ending UPI = EXACTLY ₹1,100 (110000 paise) -> Total A = ₹1,740
  const rawBal = computeBalances(state.accounts, state.transactions, referenceDate);
  const targetCash = 64000;
  const targetUpi = 110000;
  state.accounts[0].openingBalance = targetCash - rawBal.cash;
  state.accounts[1].openingBalance = targetUpi - rawBal.upi;

  // Electricity ₹300 due in 5 days -> A=1740, E=260, D(5)=300 => Cover = 5 days (amber)
  state.obligations = [
    {
      id: 'demo_ob_elec',
      title: 'Electricity bill',
      amount: 30000, // ₹300
      dueDate: addDays(referenceDate, 5),
      recurrence: 'once',
      isEssential: true,
      paid: false,
    },
    {
      id: 'demo_ob_room',
      title: 'Room rent',
      amount: 220000, // ₹2,200
      dueDate: addDays(referenceDate, 14),
      recurrence: 'monthly',
      isEssential: true,
      paid: false,
    },
  ];

  // Reserve label example from 4 days ago
  state.reserveMoves = [
    {
      id: 'demo_res_1',
      date: addDays(referenceDate, -4),
      amount: 15000, // ₹150
      note: 'Good day set-aside',
    },
  ];

  // Sample evening cash count from 2 days ago
  state.cashCounts = [
    {
      id: 'demo_cc_1',
      date: addDays(referenceDate, -2),
      counted: 48000,
      expected: 51000,
      difference: 3000, // ₹30 unaccounted
      tag: 'spent',
    },
  ];

  // Wage claim: contractor owes 6 days at ₹600 with ₹1,000 advance received -> ₹2,600 owed
  state.wageClaims = [
    {
      id: 'demo_wc_1',
      employerName: 'Ramesh Contractor (Site B)',
      ratePerDay: 60000, // ₹600/day
      daysWorked: [
        addDays(referenceDate, -9),
        addDays(referenceDate, -8),
        addDays(referenceDate, -7),
        addDays(referenceDate, -6),
        addDays(referenceDate, -4),
        addDays(referenceDate, -3),
      ],
      advances: [
        { date: addDays(referenceDate, -6), amount: 100000 }, // ₹1,000 advance
      ],
      payments: [],
      promisedDate: addDays(referenceDate, -1),
      status: 'open',
    },
  ];

  // Demo Help Group with hash-chained log
  let hgLog = appendHelpLogEntry(
    [],
    'GROUP_CREATED',
    { name: 'Site B Friends (DEMO)', members: 4 },
    `${addDays(referenceDate, -5)}T09:00:00.000Z`
  );
  hgLog = appendHelpLogEntry(
    hgLog,
    'REQUEST_POSTED',
    { requestId: 'demo_req_1', purpose: 'Clinic medicine', amount: 80000 },
    `${addDays(referenceDate, -1)}T10:30:00.000Z`
  );
  hgLog = appendHelpLogEntry(
    hgLog,
    'PLEDGE_ADDED',
    { pledgeId: 'demo_pl_1', pledger: 'Suresh', kind: 'zero_loan', amount: 50000 },
    `${addDays(referenceDate, -1)}T12:00:00.000Z`
  );

  state.helpGroup = {
    name: 'Site B Friends (DEMO)',
    members: [
      { id: 'hg_me', name: 'Me', upiId: 'worker.demo@upi' },
      { id: 'hg_2', name: 'Suresh', upiId: 'suresh.demo@upi' },
      { id: 'hg_3', name: 'Kavitha', upiId: 'kavitha.demo@upi' },
      { id: 'hg_4', name: 'Imran', upiId: 'imran.demo@upi' },
    ],
    requests: [
      {
        id: 'demo_req_1',
        requesterId: 'hg_me',
        requesterName: 'Me',
        purpose: 'Clinic medicine',
        amount: 80000, // ₹800
        createdAt: `${addDays(referenceDate, -1)}T10:30:00.000Z`,
        status: 'open',
      },
    ],
    pledges: [
      {
        id: 'demo_pl_1',
        requestId: 'demo_req_1',
        pledgerId: 'hg_2',
        pledgerName: 'Suresh',
        kind: 'zero_loan',
        amount: 50000, // ₹500
        repayDate: addDays(referenceDate, 14),
        status: 'confirmed',
        createdAt: `${addDays(referenceDate, -1)}T12:00:00.000Z`,
      },
      {
        id: 'demo_pl_2',
        requestId: 'demo_req_1',
        pledgerId: 'hg_3',
        pledgerName: 'Kavitha',
        kind: 'gift',
        amount: 30000, // ₹300
        status: 'unconfirmed',
        createdAt: `${referenceDate}T08:00:00.000Z`,
      },
    ],
    log: hgLog,
  };

  return state;
}

export function buildDemoHouseholdState(
  language: Language = 'en',
  textSize: TextSize = 'normal',
  referenceDate = toDateStr(new Date())
): AppState {
  const state = createEmptyState({
    mode: 'household',
    language,
    textSize,
    coverTargetDays: 14,
    reserveTargetDays: 5,
    startingDailyEssential: 65000, // ₹650/day household essentials
    leanMonths: [],
    includePromisedWagesInCover: false,
    onboardingCompleted: true,
    demoTag: 'household',
    consentLog: [
      {
        timestamp: new Date().toISOString(),
        action: 'Demo household data loaded (local browser only)',
      },
    ],
  });

  state.accounts = [
    { id: 'acc_cash', type: 'cash', name: 'Home Cash', openingBalance: 350000, memberId: 'mem_me' },
    { id: 'acc_upi', type: 'upi', name: 'Family UPI', openingBalance: 980000, memberId: 'mem_me' },
    { id: 'acc_bank', type: 'bank', name: 'Bank Savings', openingBalance: 450000, memberId: 'mem_2' },
  ];

  state.household = {
    members: [
      { id: 'mem_me', name: 'Me (Asha)', role: 'earner', upiId: 'asha.demo@upi' },
      { id: 'mem_2', name: 'Ravi', role: 'earner', upiId: 'ravi.demo@upi' },
      { id: 'mem_3', name: 'Amma', role: 'member', upiId: 'amma.demo@upi' },
    ],
    categoryBudgets: {
      groceries: 750000,
      utilities: 280000,
      school: 350000,
      medical: 200000,
      transport: 250000,
      other: 200000,
    },
  };

  const txs: Transaction[] = [];
  let c = 1;
  // Monthly salaries at start of window
  txs.push({
    id: `hh_tx_${c++}`,
    occurredAt: `${addDays(referenceDate, -12)}T09:00:00.000Z`,
    type: 'income',
    amount: 1600000, // ₹16,000
    accountId: 'acc_upi',
    categoryId: 'salary',
    sourceId: 'src_family',
    isEssential: false,
    note: 'Monthly salary',
    entryMethod: 'tap',
    dedupeKey: 'hh_sal_1',
    paidByMemberId: 'mem_me',
  });
  txs.push({
    id: `hh_tx_${c++}`,
    occurredAt: `${addDays(referenceDate, -10)}T09:00:00.000Z`,
    type: 'income',
    amount: 1200000, // ₹12,000
    accountId: 'acc_bank',
    categoryId: 'salary',
    sourceId: 'src_family',
    isEssential: false,
    note: 'Ravi salary share',
    entryMethod: 'tap',
    dedupeKey: 'hh_sal_2',
    paidByMemberId: 'mem_2',
  });

  for (let i = 13; i >= 0; i--) {
    const d = addDays(referenceDate, -i);
    txs.push({
      id: `hh_tx_${c++}`,
      occurredAt: `${d}T10:30:00.000Z`,
      type: 'expense',
      amount: (i % 2 === 0 ? 450 : 400) * 100,
      accountId: 'acc_cash',
      categoryId: 'groceries',
      isEssential: true,
      note: 'Vegetables, milk & ration',
      entryMethod: 'tap',
      dedupeKey: `hh_g_${i}`,
      paidByMemberId: 'mem_me',
    });
    txs.push({
      id: `hh_tx_${c++}`,
      occurredAt: `${d}T17:00:00.000Z`,
      type: 'expense',
      amount: 20000, // ₹200 transport
      accountId: 'acc_upi',
      categoryId: 'transport',
      isEssential: true,
      note: 'Commute',
      entryMethod: 'tap',
      dedupeKey: `hh_t_${i}`,
      paidByMemberId: 'mem_2',
    });
    state.dayLogs.push({ date: d, status: 'worked' });
  }

  // Shared grocery bulk purchase paid by Me, split with Ravi
  const sharedTxId = `hh_tx_${c++}`;
  txs.push({
    id: sharedTxId,
    occurredAt: `${addDays(referenceDate, -2)}T16:00:00.000Z`,
    type: 'expense',
    amount: 240000, // ₹2,400
    accountId: 'acc_upi',
    categoryId: 'groceries',
    isEssential: true,
    note: 'Monthly rice & oil',
    entryMethod: 'tap',
    dedupeKey: 'hh_shared_1',
    paidByMemberId: 'mem_me',
  });

  state.transactions = txs;
  state.expenseSplits = [
    {
      id: 'split_1',
      transactionId: sharedTxId,
      memberId: 'mem_2',
      paidByMemberId: 'mem_me',
      share: 120000, // Ravi owes Me ₹1,200
      settled: false,
    },
  ];

  state.contributions = [
    {
      id: 'cont_1',
      memberId: 'mem_me',
      date: addDays(referenceDate, -11),
      amount: 900000,
      purpose: 'Rent & groceries',
    },
    {
      id: 'cont_2',
      memberId: 'mem_2',
      date: addDays(referenceDate, -9),
      amount: 700000,
      purpose: 'School fees & utilities',
    },
  ];

  state.obligations = [
    {
      id: 'hh_ob_1',
      title: 'Electricity & Water',
      amount: 140000, // ₹1,400
      dueDate: addDays(referenceDate, 3),
      recurrence: 'monthly',
      isEssential: true,
      paid: false,
    },
    {
      id: 'hh_ob_2',
      title: 'School bus fee',
      amount: 180000, // ₹1,800
      dueDate: addDays(referenceDate, 6),
      recurrence: 'monthly',
      isEssential: true,
      paid: false,
    },
    {
      id: 'hh_ob_3',
      title: 'House rent',
      amount: 750000, // ₹7,500
      dueDate: addDays(referenceDate, 18),
      recurrence: 'monthly',
      isEssential: true,
      paid: false,
    },
  ];

  return state;
}

export function buildDemoStudentState(
  language: Language = 'en',
  textSize: TextSize = 'normal',
  referenceDate = toDateStr(new Date())
): AppState {
  const state = createEmptyState({
    mode: 'student',
    language,
    textSize,
    coverTargetDays: 10,
    reserveTargetDays: 3,
    startingDailyEssential: 18000, // ₹180/day
    leanMonths: [],
    includePromisedWagesInCover: false,
    onboardingCompleted: true,
    demoTag: 'student',
    consentLog: [
      {
        timestamp: new Date().toISOString(),
        action: 'Demo student data loaded (local browser only)',
      },
    ],
  });

  state.accounts = [
    { id: 'acc_cash', type: 'cash', name: 'Cash', openingBalance: 120000 },
    { id: 'acc_upi', type: 'upi', name: 'UPI', openingBalance: 340000 },
  ];

  state.household = {
    members: [{ id: 'mem_me', name: 'Me', role: 'student' }],
    categoryBudgets: {
      food: 350000,
      transport: 120000,
      books: 150000,
      fees: 300000,
      phone: 40000,
      other: 100000,
    },
  };

  const txs: Transaction[] = [];
  let c = 1;
  txs.push({
    id: `st_tx_${c++}`,
    occurredAt: `${addDays(referenceDate, -11)}T10:00:00.000Z`,
    type: 'income',
    amount: 550000, // ₹5,500 monthly allowance
    accountId: 'acc_upi',
    categoryId: 'stipend',
    sourceId: 'src_stipend',
    isEssential: false,
    note: 'Monthly allowance',
    entryMethod: 'tap',
    dedupeKey: 'st_inc_1',
  });

  for (let i = 10; i >= 0; i--) {
    const d = addDays(referenceDate, -i);
    txs.push({
      id: `st_tx_${c++}`,
      occurredAt: `${d}T13:00:00.000Z`,
      type: 'expense',
      amount: 14000, // ₹140 mess/canteen
      accountId: 'acc_upi',
      categoryId: 'food',
      isEssential: true,
      note: 'Mess & canteen',
      entryMethod: 'tap',
      dedupeKey: `st_f_${i}`,
    });
    txs.push({
      id: `st_tx_${c++}`,
      occurredAt: `${d}T09:00:00.000Z`,
      type: 'expense',
      amount: 4000, // ₹40 bus pass/auto
      accountId: 'acc_cash',
      categoryId: 'transport',
      isEssential: true,
      note: 'Bus ticket',
      entryMethod: 'tap',
      dedupeKey: `st_t_${i}`,
    });
    state.dayLogs.push({ date: d, status: 'worked' });
  }

  state.transactions = txs;
  state.obligations = [
    {
      id: 'st_ob_1',
      title: 'Exam registration fee',
      amount: 150000, // ₹1,500
      dueDate: addDays(referenceDate, 5),
      recurrence: 'once',
      isEssential: true,
      paid: false,
    },
    {
      id: 'st_ob_2',
      title: 'Hostel mess bill',
      amount: 220000, // ₹2,200
      dueDate: addDays(referenceDate, 15),
      recurrence: 'monthly',
      isEssential: true,
      paid: false,
    },
  ];

  state.expectedIncomes = [
    {
      id: 'st_exp_1',
      title: 'Next month allowance',
      amount: 550000, // ₹5,500
      expectedDate: addDays(referenceDate, 12),
      received: false,
    },
    {
      id: 'st_exp_2',
      title: 'Post-matric scholarship',
      amount: 300000, // ₹3,000
      expectedDate: addDays(referenceDate, 22),
      received: false,
    },
  ];

  return state;
}
