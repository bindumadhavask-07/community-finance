import React, { useEffect, useState } from 'react';
import QRCode from 'qrcode';
import {
  Check,
  ExternalLink,
  Handshake,
  Plus,
  QrCode,
  ShieldAlert,
  ShieldCheck,
  UserPlus,
  X,
} from 'lucide-react';
import {
  buildUpiPayLink,
  computeCoverDeltaForExtraCash,
  computeHelpPledgesEffectiveValue,
  formatRupees,
  verifyHelpLogChain,
} from '../core/calculations';
import { AppState, HelpGroupMember, HelpPledge, HelpRequest } from '../core/models';
import { t } from '../i18n/translations';

interface HelpGroupPanelProps {
  state: AppState;
  todayStr: string;
  onAddMember: (member: HelpGroupMember) => void;
  onPostRequest: (req: HelpRequest) => void;
  onAddPledge: (pledge: HelpPledge) => void;
  onUpdatePledgeStatus: (pledgeId: string, status: HelpPledge['status']) => void;
}

export const HelpGroupPanel: React.FC<HelpGroupPanelProps> = ({
  state,
  todayStr,
  onAddMember,
  onPostRequest,
  onAddPledge,
  onUpdatePledgeStatus,
}) => {
  const lang = state.settings.language;
  const hg = state.helpGroup;

  const [memberName, setMemberName] = useState('');
  const [memberUpi, setMemberUpi] = useState('');
  const [showAddMember, setShowAddMember] = useState(false);

  const [showNewReq, setShowNewReq] = useState(false);
  const [purpose, setPurpose] = useState('');
  const [reqAmountRs, setReqAmountRs] = useState('500');

  const [pledgeForReqId, setPledgeForReqId] = useState<string | null>(null);
  const [pledgerId, setPledgerId] = useState<string>(hg.members[1]?.id || hg.members[0]?.id || 'hg_me');
  const [pledgeKind, setPledgeKind] = useState<'gift' | 'zero_loan'>('zero_loan');
  const [pledgeAmountRs, setPledgeAmountRs] = useState('300');
  const [repayDate, setRepayDate] = useState('');

  const [qrModal, setQrModal] = useState<{ title: string; upiUrl: string; dataUrl: string } | null>(
    null
  );
  const [verifyResult, setVerifyResult] = useState<{
    valid: boolean;
    checkedCount: number;
    brokenAtSeq: number | null;
  } | null>(null);

  useEffect(() => {
    setVerifyResult(null);
  }, [hg.log.length]);

  const activePledges = hg.pledges.filter((p) => p.status !== 'received');
  const weighted = computeHelpPledgesEffectiveValue(activePledges);
  const coverImpact = computeCoverDeltaForExtraCash(state, todayStr, weighted.totalWeightedPaise);

  const handleAddMember = () => {
    if (!memberName.trim() || hg.members.length >= 8) return;
    onAddMember({
      id: `hg_${Date.now()}`,
      name: memberName.trim(),
      upiId: memberUpi.trim() || undefined,
    });
    setMemberName('');
    setMemberUpi('');
    setShowAddMember(false);
  };

  const handlePostRequest = () => {
    const amt = Math.round(Number(reqAmountRs || '0') * 100);
    if (!purpose.trim() || amt <= 0) return;
    const me = hg.members[0];
    onPostRequest({
      id: `req_${Date.now()}`,
      requesterId: me?.id || 'hg_me',
      requesterName: me?.name || 'Me',
      purpose: purpose.trim(),
      amount: amt,
      createdAt: new Date().toISOString(),
      status: 'open',
    });
    setPurpose('');
    setShowNewReq(false);
  };

  const handleAddPledge = () => {
    if (!pledgeForReqId) return;
    const amt = Math.round(Number(pledgeAmountRs || '0') * 100);
    if (amt <= 0) return;
    const pledger = hg.members.find((m) => m.id === pledgerId) || hg.members[0];
    onAddPledge({
      id: `pl_${Date.now()}`,
      requestId: pledgeForReqId,
      pledgerId: pledger?.id || 'hg_me',
      pledgerName: pledger?.name || 'Member',
      kind: pledgeKind,
      amount: amt,
      repayDate: pledgeKind === 'zero_loan' && repayDate ? repayDate : undefined,
      status: 'unconfirmed',
      createdAt: new Date().toISOString(),
    });
    setPledgeForReqId(null);
  };

  const handleOpenQr = async (title: string, upiUrl: string) => {
    try {
      const dataUrl = await QRCode.toDataURL(upiUrl, { width: 240, margin: 2 });
      setQrModal({ title, upiUrl, dataUrl });
    } catch {
      // ignore
    }
  };

  const handleVerifyLog = () => {
    setVerifyResult(verifyHelpLogChain(hg.log));
  };

  return (
    <div className="space-y-4">
      {/* Mandatory Banner on every screen of Help Group */}
      <div className="p-4 rounded-2xl bg-amber-50 border-2 border-amber-300 flex items-start gap-2.5 text-sm font-bold text-amber-950">
        <ShieldAlert className="w-5 h-5 text-amber-700 shrink-0 mt-0.5" />
        <div>
          <p>{t(lang, 'records_only_banner')}</p>
          <p className="text-xs font-medium text-amber-900 mt-1">{t(lang, 'hg_rules_note')}</p>
        </div>
      </div>

      {/* Header & Members (up to 8) */}
      <section className="bg-white rounded-2xl border border-slate-200 p-4 sm:p-5 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="text-lg font-extrabold text-slate-900 flex items-center gap-2">
              <Handshake className="w-5 h-5 text-[#0D6E6E]" />
              <span>{hg.name || t(lang, 'hg_title')}</span>
            </h2>
            <p className="text-xs font-bold text-slate-600 mt-0.5">
              {t(lang, 'hg_members_count', { count: hg.members.length })}
            </p>
          </div>
          {hg.members.length < 8 && (
            <button
              type="button"
              onClick={() => setShowAddMember((v) => !v)}
              className="min-h-[48px] px-3.5 rounded-xl border border-slate-300 bg-white text-slate-900 font-bold text-xs flex items-center gap-1.5"
            >
              <UserPlus className="w-4 h-4 text-[#0D6E6E]" />
              <span>{t(lang, 'hg_add_member')}</span>
            </button>
          )}
        </div>

        <div className="flex flex-wrap gap-x-3 gap-y-1 text-sm text-slate-700">
          {hg.members.map((m, idx) => (
            <span key={m.id} className="font-semibold">
              {m.name}
              {idx < hg.members.length - 1 ? ' ·' : ''}
            </span>
          ))}
        </div>

        {showAddMember && (
          <div className="pt-3 border-t border-slate-100 grid grid-cols-1 sm:grid-cols-3 gap-2">
            <input
              type="text"
              placeholder={t(lang, 'hg_member_name')}
              value={memberName}
              onChange={(e) => setMemberName(e.target.value)}
              className="min-h-[48px] px-3 rounded-xl border border-slate-300 text-sm"
            />
            <input
              type="text"
              placeholder={t(lang, 'hg_member_upi')}
              value={memberUpi}
              onChange={(e) => setMemberUpi(e.target.value)}
              className="min-h-[48px] px-3 rounded-xl border border-slate-300 text-sm"
            />
            <button
              type="button"
              onClick={handleAddMember}
              className="min-h-[48px] rounded-xl bg-[#0D6E6E] text-white font-bold text-sm"
            >
              {t(lang, 'wages_save')}
            </button>
          </div>
        )}

        {weighted.totalWeightedPaise > 0 && (
          <p className="text-sm font-extrabold text-[#0D6E6E] pt-2 border-t border-slate-100">
            {t(lang, 'hg_pledges_impact', { days: coverImpact.deltaDays })}
          </p>
        )}
      </section>

      {/* Emergency Requests */}
      <div className="flex items-center justify-between gap-2">
        <h3 className="text-base font-extrabold text-slate-900">{t(lang, 'hg_title')}</h3>
        <button
          type="button"
          onClick={() => setShowNewReq((v) => !v)}
          className="min-h-[48px] px-4 rounded-xl bg-[#0D6E6E] text-white font-bold text-sm flex items-center gap-1.5"
        >
          <Plus className="w-4 h-4" />
          <span>{t(lang, 'hg_post_request')}</span>
        </button>
      </div>

      {showNewReq && (
        <div className="bg-white rounded-2xl border-2 border-[#0D6E6E] p-4 space-y-3">
          <input
            type="text"
            placeholder={t(lang, 'hg_purpose')}
            value={purpose}
            onChange={(e) => setPurpose(e.target.value)}
            className="w-full min-h-[48px] px-3.5 rounded-xl border border-slate-300 text-sm"
          />
          <input
            type="number"
            inputMode="numeric"
            placeholder={t(lang, 'hg_amount')}
            value={reqAmountRs}
            onChange={(e) => setReqAmountRs(e.target.value)}
            className="w-full min-h-[48px] px-3.5 rounded-xl border border-slate-300 text-base font-bold tabular-nums"
          />
          <button
            type="button"
            onClick={handlePostRequest}
            className="w-full min-h-[50px] rounded-xl bg-[#0D6E6E] text-white font-extrabold text-sm"
          >
            {t(lang, 'hg_post_request')}
          </button>
        </div>
      )}

      {hg.requests.length === 0 ? (
        <div className="bg-white rounded-2xl border border-slate-200 p-6 text-center text-sm text-slate-600">
          {t(lang, 'hg_empty_requests')}
        </div>
      ) : (
        <div className="space-y-3">
          {hg.requests.map((req) => {
            const reqPledges = hg.pledges.filter((p) => p.requestId === req.id);
            const requester = hg.members.find((m) => m.id === req.requesterId);

            return (
              <article
                key={req.id}
                className="bg-white rounded-2xl border border-slate-200 p-4 sm:p-5 space-y-3.5"
              >
                <div className="flex items-start justify-between gap-3">
                  <div>
                    <h4 className="font-extrabold text-base text-slate-900">{req.purpose}</h4>
                    <p className="text-xs text-slate-600">{req.requesterName}</p>
                  </div>
                  <span className="text-xl font-extrabold tabular-nums text-slate-900">
                    {formatRupees(req.amount)}
                  </span>
                </div>

                {/* Pledges list */}
                <div className="space-y-2.5 pt-2 border-t border-slate-100">
                  {reqPledges.map((pl) => {
                    const upiUrl = buildUpiPayLink({
                      upiId: requester?.upiId,
                      name: req.requesterName,
                      amountPaise: pl.amount,
                      note: `Help: ${req.purpose}`,
                    });
                    const statusKey =
                      pl.status === 'received'
                        ? 'hg_status_received'
                        : pl.status === 'confirmed'
                        ? 'hg_status_confirmed'
                        : 'hg_status_unconfirmed';
                    return (
                      <div
                        key={pl.id}
                        className="p-3 rounded-xl bg-slate-50 border border-slate-200 space-y-2"
                      >
                        <div className="flex items-center justify-between gap-2 text-sm">
                          <div>
                            <span className="font-extrabold text-slate-900">{pl.pledgerName}</span>
                            <span className="text-slate-500"> · </span>
                            <span className="text-xs font-bold text-slate-700">
                              {pl.kind === 'gift' ? t(lang, 'hg_pledge_gift') : t(lang, 'hg_pledge_loan')}
                              {pl.repayDate ? ` (${pl.repayDate})` : ''}
                            </span>
                          </div>
                          <span className="font-extrabold tabular-nums text-[#0D6E6E]">
                            {formatRupees(pl.amount)}
                          </span>
                        </div>

                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <span className="text-xs font-bold text-slate-600">
                            {t(lang, statusKey)}
                          </span>
                          <div className="flex flex-wrap gap-2">
                            {pl.status === 'unconfirmed' && (
                              <button
                                type="button"
                                onClick={() => onUpdatePledgeStatus(pl.id, 'confirmed')}
                                className="min-h-[48px] px-3 rounded-xl bg-[#0D6E6E] text-white font-bold text-xs flex items-center gap-1.5"
                              >
                                <Check className="w-4 h-4" />
                                <span>{t(lang, 'hg_confirm_pledge')}</span>
                              </button>
                            )}
                            {pl.status !== 'received' && (
                              <>
                                <a
                                  href={upiUrl}
                                  className="min-h-[48px] px-3 rounded-xl border border-slate-300 bg-white text-slate-900 font-bold text-xs flex items-center gap-1.5"
                                >
                                  <ExternalLink className="w-4 h-4" />
                                  <span>{t(lang, 'hg_pay_upi')}</span>
                                </a>
                                <button
                                  type="button"
                                  onClick={() =>
                                    handleOpenQr(`${pl.pledgerName} → ${req.requesterName}`, upiUrl)
                                  }
                                  className="min-h-[48px] px-3 rounded-xl border border-slate-300 bg-white text-slate-900 font-bold text-xs flex items-center gap-1.5"
                                >
                                  <QrCode className="w-4 h-4" />
                                  <span>{t(lang, 'hg_show_qr')}</span>
                                </button>
                                <button
                                  type="button"
                                  onClick={() => onUpdatePledgeStatus(pl.id, 'received')}
                                  className="min-h-[48px] px-3 rounded-xl bg-slate-900 text-white font-bold text-xs flex items-center gap-1.5"
                                >
                                  <Check className="w-4 h-4" />
                                  <span>{t(lang, 'hg_confirm_receipt')}</span>
                                </button>
                              </>
                            )}
                          </div>
                        </div>
                      </div>
                    );
                  })}
                </div>

                <button
                  type="button"
                  onClick={() => setPledgeForReqId(req.id)}
                  className="w-full min-h-[48px] rounded-xl border-2 border-[#0D6E6E] text-[#0D6E6E] font-bold text-sm flex items-center justify-center gap-1.5"
                >
                  <Plus className="w-4 h-4" />
                  <span>{t(lang, 'hg_pledge_btn')}</span>
                </button>
              </article>
            );
          })}
        </div>
      )}

      {/* Append-only SHA-256 Event Log + Verify button */}
      <section className="bg-white rounded-2xl border border-slate-200 p-4 sm:p-5 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h3 className="text-base font-extrabold text-slate-900">{t(lang, 'hg_log_title')}</h3>
          <button
            type="button"
            onClick={handleVerifyLog}
            className="min-h-[48px] px-4 rounded-xl bg-slate-900 text-white font-bold text-xs flex items-center gap-1.5"
          >
            <ShieldCheck className="w-4 h-4" />
            <span>{t(lang, 'hg_verify_log')}</span>
          </button>
        </div>

        {verifyResult && (
          <div
            className={`p-3 rounded-xl text-sm font-bold flex items-center gap-2 ${
              verifyResult.valid
                ? 'bg-teal-50 border border-teal-300 text-teal-900'
                : 'bg-red-50 border border-red-300 text-red-900'
            }`}
          >
            {verifyResult.valid ? (
              <ShieldCheck className="w-5 h-5 shrink-0" />
            ) : (
              <ShieldAlert className="w-5 h-5 shrink-0" />
            )}
            <span>
              {verifyResult.valid
                ? t(lang, 'hg_log_verified', { count: verifyResult.checkedCount })
                : t(lang, 'hg_log_broken', { seq: verifyResult.brokenAtSeq ?? 0 })}
            </span>
          </div>
        )}

        <div className="space-y-1.5 max-h-48 overflow-y-auto text-xs font-mono">
          {hg.log.slice(-8).map((entry) => (
            <div key={entry.seq} className="p-2 rounded-lg bg-slate-50 border border-slate-200">
              <div className="flex justify-between font-bold text-slate-800">
                <span>
                  #{entry.seq} {entry.action}
                </span>
                <span className="text-slate-500">{entry.timestamp.slice(0, 10)}</span>
              </div>
              <div className="text-[11px] text-slate-500 truncate">
                SHA-256: {entry.hash.slice(0, 24)}…
              </div>
            </div>
          ))}
        </div>
      </section>

      {/* Add Pledge Modal */}
      {pledgeForReqId && (
        <div className="fixed inset-0 z-50 bg-black/50 flex items-center justify-center p-4">
          <div className="w-full max-w-md bg-white rounded-2xl p-5 space-y-4 shadow-xl">
            <div className="flex items-center justify-between">
              <h3 className="font-extrabold text-base text-slate-900">
                {t(lang, 'hg_pledge_btn')}
              </h3>
              <button
                type="button"
                onClick={() => setPledgeForReqId(null)}
                className="min-h-[48px] px-3 rounded-xl bg-slate-100 text-slate-900 font-bold text-sm flex items-center gap-1.5"
              >
                <X className="w-4 h-4" />
                <span>{t(lang, 'wages_close_btn')}</span>
              </button>
            </div>
            <select
              value={pledgerId}
              onChange={(e) => setPledgerId(e.target.value)}
              className="w-full min-h-[48px] px-3 rounded-xl border border-slate-300 bg-white font-bold text-sm"
            >
              {hg.members.map((m) => (
                <option key={m.id} value={m.id}>
                  {m.name}
                </option>
              ))}
            </select>
            <div className="grid grid-cols-2 gap-2">
              <button
                type="button"
                onClick={() => setPledgeKind('gift')}
                className={`min-h-[48px] rounded-xl border-2 font-bold text-sm ${
                  pledgeKind === 'gift'
                    ? 'bg-[#0D6E6E] border-[#0D6E6E] text-white'
                    : 'bg-white border-slate-300 text-slate-800'
                }`}
              >
                {t(lang, 'hg_pledge_gift')}
              </button>
              <button
                type="button"
                onClick={() => setPledgeKind('zero_loan')}
                className={`min-h-[48px] rounded-xl border-2 font-bold text-sm ${
                  pledgeKind === 'zero_loan'
                    ? 'bg-[#0D6E6E] border-[#0D6E6E] text-white'
                    : 'bg-white border-slate-300 text-slate-800'
                }`}
              >
                {t(lang, 'hg_pledge_loan')}
              </button>
            </div>
            <input
              type="number"
              inputMode="numeric"
              value={pledgeAmountRs}
              onChange={(e) => setPledgeAmountRs(e.target.value)}
              placeholder={t(lang, 'wages_amount_prompt')}
              className="w-full min-h-[48px] px-3.5 rounded-xl border border-slate-300 text-lg font-bold tabular-nums"
            />
            {pledgeKind === 'zero_loan' && (
              <label className="block">
                <span className="block text-xs font-bold text-slate-700 mb-1">
                  {t(lang, 'hg_repay_date')}
                </span>
                <input
                  type="date"
                  value={repayDate}
                  onChange={(e) => setRepayDate(e.target.value)}
                  className="w-full min-h-[48px] px-3.5 rounded-xl border border-slate-300 text-sm"
                />
              </label>
            )}
            <button
              type="button"
              onClick={handleAddPledge}
              className="w-full min-h-[52px] rounded-xl bg-[#0D6E6E] text-white font-extrabold"
            >
              {t(lang, 'wages_save')}
            </button>
          </div>
        </div>
      )}

      {/* UPI QR Modal */}
      {qrModal && (
        <div className="fixed inset-0 z-50 bg-black/60 flex items-center justify-center p-4">
          <div className="w-full max-w-sm bg-white rounded-2xl p-6 space-y-4 text-center shadow-xl">
            <div className="flex items-center justify-between">
              <h3 className="font-extrabold text-base text-slate-900">{qrModal.title}</h3>
              <button
                type="button"
                onClick={() => setQrModal(null)}
                className="min-h-[48px] px-3 rounded-xl bg-slate-100 text-slate-900 font-bold text-sm flex items-center gap-1.5"
              >
                <X className="w-4 h-4" />
                <span>{t(lang, 'wages_close_btn')}</span>
              </button>
            </div>
            <p className="text-xs font-bold text-amber-900 bg-amber-50 p-2 rounded-lg">
              {t(lang, 'records_only_banner')}
            </p>
            <img
              src={qrModal.dataUrl}
              alt="UPI payment QR code"
              className="mx-auto w-56 h-56 rounded-xl border border-slate-200"
            />
            <a
              href={qrModal.upiUrl}
              className="w-full min-h-[48px] rounded-xl bg-[#0D6E6E] text-white font-bold text-sm flex items-center justify-center gap-2"
            >
              <ExternalLink className="w-4 h-4" />
              <span>{t(lang, 'hg_pay_upi')}</span>
            </a>
          </div>
        </div>
      )}
    </div>
  );
};
