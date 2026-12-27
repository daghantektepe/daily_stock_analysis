import type React from 'react';
import { useCallback, useEffect, useState } from 'react';
import { Check, ClipboardCopy, Eye, Lock, Send } from 'lucide-react';
import {
  bridgesApi,
  type AdapterPreviewOrder,
  type AdapterPreviewResponse,
  type BrokerAdaptersResponse,
} from '../../api/bridges';
import { Badge, Button, ConfirmDialog, SectionCard } from '../common';
import { tl } from '../../i18n/inline';

const STRATEGY_CHOICES = [
  { key: 'meta_a', label: tl('Meta-Portföy A v2 (ABD ETF Şampiyonu)', 'Meta-Portfolio A v2 (US ETF champion)') },
  { key: 'v3_trp', label: tl('Çok Temkinli Kalkan (v3 Risk Paritesi)', 'Very cautious shield (v3 Risk Parity)') },
  { key: 'balanced', label: tl('Dengeli Kalkan (%50 / %50 Harman)', 'Balanced shield (50% / 50% blend)') },
  { key: 'paa', label: tl('PAA Çöküş Kalkanı', 'PAA Crash Shield') },
  { key: 'crypto_5sma', label: tl('Kripto 5-SMA Trend (BTC / ETH)', 'Crypto 5-SMA trend (BTC / ETH)') },
];

const BROKER_CHOICES = [
  { id: 'alpaca', label: tl('Alpaca ABD Paper', 'Alpaca US Paper') },
  { id: 'binance', label: 'Binance Spot Testnet' },
  { id: 'algolab', label: tl('AlgoLab BIST (Salt-Okunur)', 'AlgoLab BIST (read-only)') },
  { id: 'ibkr', label: 'IBKR Paper 7497' },
];

export const BrokerAdaptersPanel: React.FC = () => {
  const [adaptersData, setAdaptersData] = useState<BrokerAdaptersResponse | null>(null);
  const [selectedBroker, setSelectedBroker] = useState<string>('alpaca');
  const [selectedStrategy, setSelectedStrategy] = useState<string>('meta_a');
  const [capitalInput, setCapitalInput] = useState<string>('10000');
  const [preview, setPreview] = useState<AdapterPreviewResponse | null>(null);
  const [previewLoading, setPreviewLoading] = useState(false);
  const [copied, setCopied] = useState(false);
  const [pendingOrder, setPendingOrder] = useState<AdapterPreviewOrder | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [feedback, setFeedback] = useState<string | null>(null);

  const loadAdapters = useCallback(async () => {
    try {
      const data = await bridgesApi.getAdapters();
      setAdaptersData(data);
    } catch {
      // silent fail-open on status card
    }
  }, []);

  useEffect(() => {
    const timer = window.setTimeout(() => {
      void loadAdapters();
    }, 0);
    return () => window.clearTimeout(timer);
  }, [loadAdapters]);

  const handlePreview = async () => {
    setPreviewLoading(true);
    setFeedback(null);
    const cap = Number.parseFloat(capitalInput.replace(',', '.'));
    try {
      const res = await bridgesApi.previewAdapterPlan({
        brokerId: selectedBroker,
        strategyKey: selectedStrategy,
        capital: Number.isFinite(cap) && cap > 0 ? cap : undefined,
      });
      setPreview(res);
      void loadAdapters();
    } catch (err) {
      setFeedback(err instanceof Error ? err.message : tl('Emir önizlemesi hesaplanamadı.', 'The order preview could not be calculated.'));
    } finally {
      setPreviewLoading(false);
    }
  };

  const handleCopyList = async () => {
    if (!preview?.copyText) return;
    try {
      await navigator.clipboard.writeText(preview.copyText);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1800);
    } catch {
      setFeedback(preview.copyText);
    }
  };

  const confirmSubmitSandboxOrder = async () => {
    if (!pendingOrder || !preview) return;
    setSubmitting(true);
    setFeedback(null);
    try {
      const quoteAmt = Math.abs(
        pendingOrder.notionalUsdt ?? pendingOrder.deltaNotional ?? pendingOrder.targetNotional ?? 0,
      );
      await bridgesApi.submitAdapterPaperOrder(preview.brokerId, {
        symbol: pendingOrder.symbol,
        side: pendingOrder.side,
        quantity: pendingOrder.quantity,
        quoteOrderQty: quoteAmt > 0 ? quoteAmt : undefined,
        confirmed: true,
        testOnly: true,
      });
      setFeedback(tl(`${pendingOrder.symbol} için sanal/test emri doğrulandı ve denetim günlüğüne kaydedildi.`, `The paper/test order for ${pendingOrder.symbol} was validated and written to the audit log.`));
      void loadAdapters();
    } catch (err) {
      setFeedback(err instanceof Error ? err.message : tl('Sanal emir reddedildi (güvenlik kilidi aktif olabilir).', 'The paper order was rejected (the safety lock may be on).'));
    } finally {
      setSubmitting(false);
      setPendingOrder(null);
    }
  };

  const canSendSandbox =
    preview && (preview.brokerId === 'alpaca' || preview.brokerId === 'binance') && preview.sandbox && !preview.readOnlyEnforced;

  return (
    <SectionCard
      title={tl('Aracı Kurum Bağlantıları & Emir Önizleme', 'Broker connections & order preview')}
      subtitle={tl('Birleşik BrokerAdapter mimarisi · Tüm canlı işlemler çift kilitli · Denetim günlüğü aktif', 'Unified BrokerAdapter architecture · All live trades are double-locked · Audit log on')}
    >
      {/* 5 Adapter Status Cards */}
      <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2 xl:grid-cols-5">
        {(adaptersData?.adapters ?? []).map((item) => (
          <div
            key={item.brokerId}
            className="rounded-xl border border-border/60 bg-background/45 p-3 text-xs"
          >
            <div className="flex items-start justify-between gap-2">
              <span className="font-semibold text-foreground">{item.displayName}</span>
              <Badge variant={item.configured ? 'success' : item.readOnlyEnforced ? 'warning' : 'info'}>
                {item.modeLabel}
              </Badge>
            </div>
            <div className="mt-1.5 flex items-center gap-1.5 text-[11px] text-secondary-text">
              <Lock className="h-3 w-3 shrink-0" />
              <span>{item.readOnlyEnforced ? tl('Salt-Okunur Kilitli', 'Read-only lock') : item.sandbox ? tl('Sanal Sandbox', 'Paper sandbox') : tl('Özel Onaylı', 'Special approval')}</span>
            </div>
            {item.note ? <p className="mt-1.5 text-[11px] leading-snug text-secondary-text">{item.note}</p> : null}
          </div>
        ))}
      </div>

      {/* Preview Controls */}
      <div className="mt-4 flex flex-wrap items-end gap-2.5 rounded-xl border border-border/50 bg-background/40 p-3">
        <div className="min-w-[180px] flex-1">
          <label className="mb-1 block text-[11px] text-secondary-text" htmlFor="adapter-broker-select">
            {tl('Hedef Aracı Kurum', 'Target broker')}
          </label>
          <select
            id="adapter-broker-select"
            value={selectedBroker}
            onChange={(e) => setSelectedBroker(e.target.value)}
            className="input-surface h-9 w-full rounded-lg border px-2.5 text-xs"
          >
            {BROKER_CHOICES.map((b) => (
              <option key={b.id} value={b.id}>
                {b.label}
              </option>
            ))}
          </select>
        </div>

        <div className="min-w-[220px] flex-1">
          <label className="mb-1 block text-[11px] text-secondary-text" htmlFor="adapter-strategy-select">
            {tl('Strateji Sepeti', 'Strategy basket')}
          </label>
          <select
            id="adapter-strategy-select"
            value={selectedStrategy}
            onChange={(e) => setSelectedStrategy(e.target.value)}
            className="input-surface h-9 w-full rounded-lg border px-2.5 text-xs"
          >
            {STRATEGY_CHOICES.map((s) => (
              <option key={s.key} value={s.key}>
                {s.label}
              </option>
            ))}
          </select>
        </div>

        <div className="w-32">
          <label className="mb-1 block text-[11px] text-secondary-text" htmlFor="adapter-capital-input">
            {tl('Sermaye Tutarı', 'Capital')}
          </label>
          <input
            id="adapter-capital-input"
            type="text"
            inputMode="decimal"
            value={capitalInput}
            onChange={(e) => setCapitalInput(e.target.value)}
            className="input-surface h-9 w-full rounded-lg border px-2.5 font-mono text-xs"
          />
        </div>

        <Button variant="primary" size="sm" onClick={() => void handlePreview()} disabled={previewLoading}>
          <Eye className="mr-1.5 h-3.5 w-3.5" />
          {previewLoading ? tl('Hesaplanıyor...', 'Calculating...') : tl('Emir Planını Hesapla (Sadece Önizle)', 'Calculate the order plan (preview only)')}
        </Button>
      </div>

      {feedback ? (
        <div className="mt-3 rounded-xl border border-sky-500/40 bg-sky-500/10 px-3 py-2 text-xs text-foreground">
          {feedback}
        </div>
      ) : null}

      {/* Preview Table */}
      {preview ? (
        <div className="mt-3 space-y-2 rounded-xl border border-border/60 bg-background/50 p-3">
          <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
            <div>
              <strong className="text-foreground">{tl('Önizleme:', 'Preview:')} {preview.brokerId.toUpperCase()}</strong>
              <span className="ml-2 text-secondary-text">
                {tl('Sermaye:', 'Capital:')} {preview.capital.toLocaleString('tr-TR')} {preview.currency} · {preview.orders.length} {tl('kalem', 'items')}
              </span>
            </div>
            <Button variant="secondary" size="sm" onClick={() => void handleCopyList()}>
              {copied ? <Check className="mr-1 h-3.5 w-3.5 text-emerald-400" /> : <ClipboardCopy className="mr-1 h-3.5 w-3.5" />}
              {copied ? tl('Kopyalandı', 'Copied') : tl('Midas / Kurum İçin Kopyala', 'Copy for Midas / broker')}
            </Button>
          </div>

          {preview.orders.length === 0 ? (
            <p className="text-xs text-secondary-text">{tl('Mevcut dağılım zaten hedef sepete uygun — ek işlem gerekmiyor.', 'The current allocation already matches the target basket — no trade needed.')}</p>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead>
                  <tr className="border-b border-border/60 text-[11px] text-secondary-text">
                    <th className="py-1.5 pr-3">{tl('Varlık', 'Asset')}</th>
                    <th className="py-1.5 pr-3">{tl('Yön', 'Side')}</th>
                    <th className="py-1.5 pr-3 text-right">{tl('Hedef %', 'Target %')}</th>
                    <th className="py-1.5 pr-3 text-right">{tl('Tutar', 'Amount')}</th>
                    <th className="py-1.5 text-right">{tl('İşlem', 'Action')}</th>
                  </tr>
                </thead>
                <tbody>
                  {preview.orders.map((ord) => {
                    const amount = ord.notionalUsdt ?? ord.deltaNotional ?? ord.targetNotional ?? 0;
                    return (
                      <tr key={`${ord.symbol}-${ord.side}`} className="border-b border-border/30">
                        <td className="py-2 pr-3 font-mono font-semibold text-foreground">{ord.symbol}</td>
                        <td className="py-2 pr-3">
                          <Badge variant={ord.side.toUpperCase() === 'BUY' ? 'success' : 'warning'}>{ord.side}</Badge>
                        </td>
                        <td className="py-2 pr-3 text-right font-mono text-secondary-text">
                          {ord.targetWeightPct != null ? tl(`%${ord.targetWeightPct.toFixed(1)}`, `${ord.targetWeightPct.toFixed(1)}%`) : '—'}
                        </td>
                        <td className="py-2 pr-3 text-right font-mono text-foreground">
                          {Math.abs(amount).toLocaleString('tr-TR', { maximumFractionDigits: 2 })} {ord.currency || preview.currency}
                        </td>
                        <td className="py-2 text-right">
                          {canSendSandbox ? (
                            <Button
                              variant="secondary"
                              size="sm"
                              onClick={() => setPendingOrder(ord)}
                            >
                              <Send className="mr-1 h-3 w-3" />
                              {tl('Sanal Onay', 'Paper approval')}
                            </Button>
                          ) : (
                            <span className="text-[11px] text-secondary-text">{tl('Sadece Plan (Salt-Okunur)', 'Plan only (read-only)')}</span>
                          )}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </div>
      ) : null}

      <ConfirmDialog
        isOpen={pendingOrder !== null}
        title={tl('Sanal / Testnet Emir Doğrulama Onayı', 'Confirm paper / testnet order validation')}
        message={
          pendingOrder
            ? tl(`${pendingOrder.symbol} için ${pendingOrder.side} emrini sanal/test ortamında (${preview?.brokerId.toUpperCase()}) doğrulamak istiyor musun? Gerçek para hesabı kullanılmaz.`, `Validate the ${pendingOrder.side} order for ${pendingOrder.symbol} in the paper/test environment (${preview?.brokerId.toUpperCase()})? No real-money account is used.`)
            : ''
        }
        confirmText={submitting ? tl('Doğrulanıyor...', 'Validating...') : tl('Evet, Sanal Test Emrini Gönder', 'Yes, send the paper test order')}
        cancelText={tl('İptal', 'Cancel')}
        confirmDisabled={submitting}
        cancelDisabled={submitting}
        onConfirm={() => void confirmSubmitSandboxOrder()}
        onCancel={() => setPendingOrder(null)}
      />
    </SectionCard>
  );
};
