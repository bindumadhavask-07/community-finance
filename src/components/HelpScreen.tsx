import React, { useState } from 'react';
import { BookOpenCheck, Calculator, ClipboardList, Handshake } from 'lucide-react';
import { AppState, HelpGroupMember, HelpPledge, HelpRequest, Obligation, WageClaim } from '../core/models';
import { t } from '../i18n/translations';
import { HelpGroupPanel } from './HelpGroupPanel';
import { LenderCheckPanel } from './LenderCheckPanel';
import { SchemesPanel } from './SchemesPanel';
import { WagesOwedPanel } from './WagesOwedPanel';

interface HelpScreenProps {
  state: AppState;
  todayStr: string;
  onAddClaim: (claim: WageClaim) => void;
  onUpdateClaim: (claim: WageClaim) => void;
  onToggleIncludePromised: (val: boolean) => void;
  onAddObligations: (obligations: Obligation[]) => void;
  onAddHelpMember: (member: HelpGroupMember) => void;
  onPostHelpRequest: (req: HelpRequest) => void;
  onAddHelpPledge: (pledge: HelpPledge) => void;
  onUpdateHelpPledgeStatus: (pledgeId: string, status: HelpPledge['status']) => void;
}

type HelpSubTab = 'wages' | 'lender' | 'schemes' | 'group';

export const HelpScreen: React.FC<HelpScreenProps> = (props) => {
  const lang = props.state.settings.language;
  const [subTab, setSubTab] = useState<HelpSubTab>('wages');

  const tabs: { id: HelpSubTab; key: string; Icon: React.ComponentType<{ className?: string }> }[] =
    [
      { id: 'wages', key: 'help_sub_wages', Icon: ClipboardList },
      { id: 'lender', key: 'help_sub_lender', Icon: Calculator },
      { id: 'schemes', key: 'help_sub_schemes', Icon: BookOpenCheck },
      { id: 'group', key: 'help_sub_group', Icon: Handshake },
    ];

  return (
    <div className="space-y-4">
      <h1 className="text-2xl font-extrabold text-slate-900">{t(lang, 'help_title')}</h1>

      {/* 4 Sub-tabs */}
      <div className="grid grid-cols-2 sm:grid-cols-4 gap-2">
        {tabs.map(({ id, key, Icon }) => {
          const active = subTab === id;
          return (
            <button
              key={id}
              type="button"
              onClick={() => setSubTab(id)}
              className={`min-h-[50px] px-3 rounded-xl border-2 font-bold text-xs sm:text-sm flex items-center justify-center gap-2 transition-colors ${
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

      {subTab === 'wages' && (
        <WagesOwedPanel
          state={props.state}
          todayStr={props.todayStr}
          onAddClaim={props.onAddClaim}
          onUpdateClaim={props.onUpdateClaim}
          onToggleIncludePromised={props.onToggleIncludePromised}
        />
      )}
      {subTab === 'lender' && (
        <LenderCheckPanel
          state={props.state}
          todayStr={props.todayStr}
          onAddObligations={props.onAddObligations}
        />
      )}
      {subTab === 'schemes' && <SchemesPanel language={lang} />}
      {subTab === 'group' && (
        <HelpGroupPanel
          state={props.state}
          todayStr={props.todayStr}
          onAddMember={props.onAddHelpMember}
          onPostRequest={props.onPostHelpRequest}
          onAddPledge={props.onAddHelpPledge}
          onUpdatePledgeStatus={props.onUpdateHelpPledgeStatus}
        />
      )}
    </div>
  );
};
