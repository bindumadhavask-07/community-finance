import React, { useState } from 'react';
import { AlertTriangle, CheckSquare, FileCheck, Globe, Square } from 'lucide-react';
import { Language } from '../core/models';
import { DEMO_WORKER_SCHEMES } from '../core/schemesData';
import { t } from '../i18n/translations';

interface SchemesPanelProps {
  language: Language;
}

export const SchemesPanel: React.FC<SchemesPanelProps> = ({ language }) => {
  const [checkedDocs, setCheckedDocs] = useState<Record<string, boolean>>({});

  const toggleDoc = (key: string) => {
    setCheckedDocs((prev) => ({ ...prev, [key]: !prev[key] }));
  };

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="text-xl font-extrabold text-slate-900">{t(language, 'schemes_title')}</h2>
        <span className="text-xs font-extrabold text-amber-900">
          {t(language, 'demo_data_badge')}
        </span>
      </div>

      <div className="p-4 rounded-2xl bg-amber-50 border border-amber-300 flex items-start gap-2.5 text-sm text-amber-950 font-medium">
        <AlertTriangle className="w-5 h-5 text-amber-700 shrink-0 mt-0.5" />
        <span>{t(language, 'schemes_verify_notice')}</span>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        {DEMO_WORKER_SCHEMES.map((scheme) => (
          <article
            key={scheme.id}
            className="bg-white rounded-2xl border border-slate-200 p-4 sm:p-5 space-y-3"
          >
            <div>
              <div className="flex items-center justify-between gap-2 text-xs font-bold text-amber-800">
                <span>{t(language, 'demo_data_badge')}</span>
                <span className="inline-flex items-center gap-1 text-[#0D6E6E]">
                  <Globe className="w-3.5 h-3.5" />
                  {scheme.officialPortalLabel}
                </span>
              </div>
              <h3 className="text-lg font-extrabold text-slate-900 mt-1">
                {t(language, scheme.titleKey)}
              </h3>
              <p className="text-xs font-semibold text-slate-600 mt-0.5">
                {t(language, scheme.whoKey)}
              </p>
              <p className="text-sm text-slate-700 mt-2 leading-relaxed">
                {t(language, scheme.whatKey)}
              </p>
            </div>

            <div className="pt-3 border-t border-slate-100 space-y-2">
              <p className="text-xs font-bold text-slate-600 flex items-center gap-1.5">
                <FileCheck className="w-4 h-4 text-[#0D6E6E] shrink-0" />
                <span>{t(language, 'schemes_checklist_heading')}</span>
              </p>
              <div className="space-y-1.5">
                {scheme.documentNamesKeys.map((docKey) => {
                  const id = `${scheme.id}_${docKey}`;
                  const checked = !!checkedDocs[id];
                  return (
                    <button
                      key={id}
                      type="button"
                      onClick={() => toggleDoc(id)}
                      className="w-full min-h-[44px] px-2.5 rounded-xl hover:bg-slate-50 flex items-center gap-2.5 text-left text-sm text-slate-800"
                    >
                      {checked ? (
                        <CheckSquare className="w-5 h-5 text-[#0D6E6E] shrink-0" />
                      ) : (
                        <Square className="w-5 h-5 text-slate-400 shrink-0" />
                      )}
                      <span className={checked ? 'line-through text-slate-500' : 'font-medium'}>
                        {t(language, docKey)}
                      </span>
                    </button>
                  );
                })}
              </div>
            </div>
          </article>
        ))}
      </div>
    </div>
  );
};
