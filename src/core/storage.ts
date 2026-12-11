/**
 * Single browser-only storage module behind one clean interface.
 * Uses IndexedDB as primary store with transparent localStorage mirror/fallback.
 * No network calls, no backend, works offline.
 */

import { AppState, createEmptyState } from './models';

const DB_NAME = 'community_finance_db';
const STORE_NAME = 'state_store';
const STATE_KEY = 'app_state_v1';
const LS_KEY = 'community_finance_state_v1';

function openDb(): Promise<IDBDatabase | null> {
  if (typeof indexedDB === 'undefined') return Promise.resolve(null);
  return new Promise((resolve) => {
    try {
      const req = indexedDB.open(DB_NAME, 1);
      req.onupgradeneeded = () => {
        const db = req.result;
        if (!db.objectStoreNames.contains(STORE_NAME)) {
          db.createObjectStore(STORE_NAME);
        }
      };
      req.onsuccess = () => resolve(req.result);
      req.onerror = () => resolve(null);
    } catch {
      resolve(null);
    }
  });
}

export async function loadAppState(): Promise<AppState> {
  const db = await openDb();
  if (db) {
    try {
      const val = await new Promise<AppState | undefined>((resolve) => {
        const tx = db.transaction(STORE_NAME, 'readonly');
        const store = tx.objectStore(STORE_NAME);
        const getReq = store.get(STATE_KEY);
        getReq.onsuccess = () => resolve(getReq.result as AppState | undefined);
        getReq.onerror = () => resolve(undefined);
      });
      if (val && typeof val === 'object' && val.settings) {
        return mergeWithDefaults(val);
      }
    } catch {
      // fall back to localStorage
    }
  }

  try {
    const raw = localStorage.getItem(LS_KEY);
    if (raw) {
      const parsed = JSON.parse(raw) as AppState;
      if (parsed && typeof parsed === 'object' && parsed.settings) {
        return mergeWithDefaults(parsed);
      }
    }
  } catch {
    // ignore corrupted storage
  }

  return createEmptyState();
}

export async function saveAppState(state: AppState): Promise<void> {
  try {
    localStorage.setItem(LS_KEY, JSON.stringify(state));
  } catch {
    // quota or private browsing; IndexedDB still attempted
  }

  const db = await openDb();
  if (db) {
    try {
      await new Promise<void>((resolve) => {
        const tx = db.transaction(STORE_NAME, 'readwrite');
        tx.objectStore(STORE_NAME).put(state, STATE_KEY);
        tx.oncomplete = () => resolve();
        tx.onerror = () => resolve();
      });
    } catch {
      // ignore
    }
  }
}

export async function deleteAllAppData(): Promise<void> {
  try {
    localStorage.removeItem(LS_KEY);
  } catch {
    // ignore
  }
  const db = await openDb();
  if (db) {
    try {
      await new Promise<void>((resolve) => {
        const tx = db.transaction(STORE_NAME, 'readwrite');
        tx.objectStore(STORE_NAME).delete(STATE_KEY);
        tx.oncomplete = () => resolve();
        tx.onerror = () => resolve();
      });
    } catch {
      // ignore
    }
  }
}

export function exportStateAsJson(state: AppState): string {
  return JSON.stringify(
    {
      exportedAt: new Date().toISOString(),
      app: 'Community Finance',
      data: state,
    },
    null,
    2
  );
}

export function parseImportedState(jsonText: string): AppState | null {
  try {
    const parsed = JSON.parse(jsonText);
    const candidate = parsed?.data ? parsed.data : parsed;
    if (
      !candidate ||
      typeof candidate !== 'object' ||
      !Array.isArray(candidate.accounts) ||
      !Array.isArray(candidate.transactions) ||
      !candidate.settings
    ) {
      return null;
    }
    return mergeWithDefaults(candidate as AppState);
  } catch {
    return null;
  }
}

function mergeWithDefaults(raw: Partial<AppState>): AppState {
  const base = createEmptyState();
  return {
    ...base,
    ...raw,
    accounts: Array.isArray(raw.accounts) && raw.accounts.length > 0 ? raw.accounts : base.accounts,
    transactions: Array.isArray(raw.transactions) ? raw.transactions : [],
    incomeSources: Array.isArray(raw.incomeSources) && raw.incomeSources.length > 0 ? raw.incomeSources : base.incomeSources,
    dayLogs: Array.isArray(raw.dayLogs) ? raw.dayLogs : [],
    cashCounts: Array.isArray(raw.cashCounts) ? raw.cashCounts : [],
    reserveMoves: Array.isArray(raw.reserveMoves) ? raw.reserveMoves : [],
    obligations: Array.isArray(raw.obligations) ? raw.obligations : [],
    wageClaims: Array.isArray(raw.wageClaims) ? raw.wageClaims : [],
    household: {
      ...base.household,
      ...(raw.household || {}),
      members:
        raw.household && Array.isArray(raw.household.members) && raw.household.members.length > 0
          ? raw.household.members
          : base.household.members,
      categoryBudgets: {
        ...base.household.categoryBudgets,
        ...(raw.household?.categoryBudgets || {}),
      },
    },
    expenseSplits: Array.isArray(raw.expenseSplits) ? raw.expenseSplits : [],
    contributions: Array.isArray(raw.contributions) ? raw.contributions : [],
    expectedIncomes: Array.isArray(raw.expectedIncomes) ? raw.expectedIncomes : [],
    helpGroup: {
      ...base.helpGroup,
      ...(raw.helpGroup || {}),
      members:
        raw.helpGroup && Array.isArray(raw.helpGroup.members) && raw.helpGroup.members.length > 0
          ? raw.helpGroup.members
          : base.helpGroup.members,
      requests: Array.isArray(raw.helpGroup?.requests) ? raw.helpGroup.requests : [],
      pledges: Array.isArray(raw.helpGroup?.pledges) ? raw.helpGroup.pledges : [],
      log: Array.isArray(raw.helpGroup?.log) ? raw.helpGroup.log : [],
    },
    settings: {
      ...base.settings,
      ...(raw.settings || {}),
      leanMonths: Array.isArray(raw.settings?.leanMonths) ? raw.settings.leanMonths : [],
      consentLog: Array.isArray(raw.settings?.consentLog) ? raw.settings.consentLog : [],
    },
  };
}
