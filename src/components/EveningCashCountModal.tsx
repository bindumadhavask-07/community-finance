import React, { useState } from 'react';
import { Banknote, Check, Coins, X } from 'lucide-react';
import { computeCashCountDifference, formatRupees } from '../core/calculations';
import { CashCountTag, Language } from '../core/models';
import { t } from '../i18n/translations';

interface EveningCashCountModalProps {
  language: Language;
  expectedCashPaise: number;
  onSave: (params: { countedPaise: number; tag: CashCountTag }) => void;
  onClose: () => void;
}

export const EveningCashCountModal: React.FC<EveningCashCountModalProps> = ({
  language,
  expectedCashPaise,
  onSave,
  onClose,
}) => {
  const [countedStr, setCountedStr] = useState(
    String(Math.max(0, Math.round(expectedCashPaise / 100)))
  );
  const [selectedTag, setSelectedTag] = useState<CashCountTag>('skip');

  const countedRupees = Number(countedStr || '0');
  const countedPaise = Number.isFinite(countedRupees) && countedRupees >= 0
    ? Math.round(countedRupees * 100)
    : 0;

  const diff = computeCashCountDifference(expectedCashPaise, countedPaise);

  const positiveTags: { id: CashCountTag; key: string }[] = [
    { id: 'spent', key: 'cc_tag_spent' },
    { id: 'gave', key: 'cc_tag_gave' },
    { id: 'lost', key: 'cc_tag_lost' },
    { id: 'skip', key: 'cc_tag_skip' },
  ];

  const negativeTags: { id: CashCountTag; key: string }[] = [
    { id: 'income', key: 'cc_tag_income' },
    { id: 'skip', key: 'cc_tag_skip' },
  ];

  const availableTags =
    diff.direction === 'unaccounted'
      ? positiveTags
      : diff.direction === 'extra'
      ? negativeTags
      : [];

  return (
    <div className="fixed inset-0 z-50 bg-black/50 flex items-end sm:items-center justify-center p-0 sm:p-4">
      <div className="w-full max-w-md bg-white rounded-t-3xl sm:rounded-2xl p-5 sm:p-6 space-y-5 shadow-xl max-h-[92vh] overflow-y-auto">
        <div className="flex items-center justify-between gap-2">
          <div className="flex items-center gap-2.5">
            <div className="w-10 h-10 rounded-xl bg-amber-100 text-amber-800 flex items-center justify-center">
              <Coins className="w-5 h-5" />
            </div>
            <h2 className="text-lg font-extrabold text-slate-900">
              {t(language, 'cc_card_title')}
            </h2>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="min-h-[48px] px-3.5 rounded-xl bg-slate-100 hover:bg-slate-200 text-slate-900 font-bold text-sm flex items-center gap-1.5 shrink-0"
          >
            <X className="w-4 h-4" />
            <span>{t(language, 'wages_close_btn')}</span>
          </button>
        </div>

        <div className="p-3.5 rounded-xl bg-slate-50 border border-slate-200 flex items-center justify-between">
          <span className="text-sm font-bold text-slate-600">
            {t(language, 'cc_expected_label')}
          </span>
          <span className="text-lg font-extrabold tabular-nums text-slate-900">
            {formatRupees(expectedCashPaise)}
          </span>
        </div>

        <label className="block">
          <span className="block text-sm font-bold text-slate-800 mb-1.5">
            {t(language, 'cc_counted_label')}
          </span>
          <input
            type="number"
            inputMode="numeric"
            min={0}
            value={countedStr}
            onChange={(e) => setCountedStr(e.target.value)}
            className="w-full min-h-[56px] px-4 rounded-xl border-2 border-slate-300 text-2xl font-extrabold tabular-nums focus:outline-none focus:border-[#0D6E6E]"
          />
        </label>

        {/* Neutral difference readout */}
        <div
          className={`p-4 rounded-xl border font-bold text-sm ${
            diff.direction === 'match'
              ? 'bg-teal-50 border-teal-200 text-teal-900'
              : 'bg-amber-50 border-amber-200 text-amber-950'
          }`}
        >
          {diff.direction === 'unaccounted' &&
            t(language, 'cc_diff_unaccounted', { amount: formatRupees(diff.difference) })}
          {diff.direction === 'extra' &&
            t(language, 'cc_diff_extra', { amount: formatRupees(Math.abs(diff.difference)) })}
          {diff.direction === 'match' && t(language, 'cc_diff_exact')}
        </div>

        {availableTags.length > 0 && (
          <div className="space-y-2">
            <p className="text-xs font-bold text-slate-600">{t(language, 'cc_pick_tag')}</p>
            <div className="grid grid-cols-2 gap-2">
              {availableTags.map((item) => {
                const active = selectedTag === item.id;
                return (
                  <button
                    key={item.id}
                    type="button"
                    onClick={() => setSelectedTag(item.id)}
                    className={`min-h-[48px] px-3 rounded-xl border-2 font-bold text-sm flex items-center justify-center gap-1.5 ${
                      active
                        ? 'bg-[#0D6E6E] border-[#0D6E6E] text-white'
                        : 'bg-white border-slate-200 text-slate-800'
                    }`}
                  >
                    {active && <Check className="w-4 h-4 shrink-0" />}
                    <span>{t(language, item.key)}</span>
                  </button>
                );
              })}
            </div>
          </div>
        )}

        <button
          type="button"
          onClick={() => onSave({ countedPaise, tag: selectedTag })}
          className="w-full min-h-[54px] rounded-xl bg-[#0D6E6E] hover:bg-[#095858] text-white font-extrabold text-base flex items-center justify-center gap-2"
        >
          <Banknote className="w-5 h-5" />
          <span>{t(language, 'cc_save_btn')}</span>
        </button>
      </div>
    </div>
  );
};
