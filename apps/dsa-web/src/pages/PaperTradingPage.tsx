import type React from 'react';
import { useCallback, useEffect, useState } from 'react';
import {
  Activity,
  ExternalLink,
  Pencil,
  Plus,
  RefreshCw,
  ShieldAlert,
  TrendingDown,
  TrendingUp,
  X,
} from 'lucide-react';
import {
  Area,
  AreaChart,
  CartesianGrid,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { getParsedApiError, type ParsedApiError } from '../api/error';
import {
  paperTradingApi,
  type AlpacaStatusResponse,
  type DisclosureCandidateItem,
  type KapAlertItem,
  type PaperEquityPoint,
  type PaperManualOrderPayload,
  type PaperPositionItem,
  type PaperTradeItem,
  type PaperTradingSummaryResponse,
} from '../api/paperTrading';
import {
  ApiErrorAlert,
  AppPage,
  Badge,
  Button,
  Card,
  ConfirmDialog,
  EmptyState,
  PageHeader,
  SectionCard,
  StatCard,
} from '../components/common';
import { BrokerAdaptersPanel } from '../components/bridges/BrokerAdaptersPanel';
import { tl } from '../i18n/inline';

function fmtNumber(value: number | null | undefined, digits = 2): string {
  if (value == null || Number.isNaN(value)) return '--';
  return value.toLocaleString('tr-TR', {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  });
}

function fmtPct(value: number | null | undefined, signed = true): string {
  if (value == null || Number.isNaN(value)) return '--';
  const sign = signed && value > 0 ? '+' : '';
  return `${sign}${value.toFixed(2)}%`;
}

function actionBadge(action: string) {
  const norm = (action || '').toLowerCase();
  switch (norm) {
    case 'buy':
      return <Badge variant="success">{tl('AL (Buy)', 'BUY')}</Badge>;
    case 'add':
      return <Badge variant="success">{tl('EKLE (Add)', 'ADD')}</Badge>;
    case 'reduce':
      return <Badge variant="warning">{tl('AZALT (Reduce)', 'REDUCE')}</Badge>;
    case 'sell':
      return <Badge variant="danger">{tl('SAT (Sell)', 'SELL')}</Badge>;
    case 'stop_loss':
      return <Badge variant="danger" glow>{tl('ZARAR KES (Stop)', 'STOP LOSS')}</Badge>;
    case 'take_profit':
      return <Badge variant="success" glow>{tl('KÂR AL (Target)', 'TAKE PROFIT')}</Badge>;
    default:
      return <Badge variant="default">{action}</Badge>;
  }
}

function alertKindBadge(item: KapAlertItem) {
  if (item.kind === 'rumor') {
    return <Badge variant="warning" glow>{tl('SÖYLENTİ (', 'RUMOR (')}{item.source_count} {tl('kaynak)', 'sources)')}</Badge>;
  }
  if (item.kind === 'news') {
    return <Badge variant="info" glow>{tl('ÇOK KAYNAKLI HABER (', 'MULTI-SOURCE NEWS (')}{item.source_count} {tl('kaynak)', 'sources)')}</Badge>;
  }
  return <Badge variant="success">{tl('RESMÎ KAP', 'OFFICIAL KAP')}</Badge>;
}

function computeStopRangeProgress(pos: PaperPositionItem): number | null {
  const sl = pos.stop_loss;
  const tp = pos.take_profit;
  const price = pos.last_close ?? pos.avg_cost;
  if (sl == null || tp == null || price == null || tp <= sl) {
    return null;
  }
  const pct = ((price - sl) / (tp - sl)) * 100;
  return Math.max(0, Math.min(100, pct));
}

type PendingTradeConfirm = {
  title: string;
  message: string;
  payload: PaperManualOrderPayload;
};

const PaperTradingPage: React.FC = () => {
  const [summary, setSummary] = useState<PaperTradingSummaryResponse | null>(null);
  const [alpacaStatus, setAlpacaStatus] = useState<AlpacaStatusResponse | null>(null);
  const [trades, setTrades] = useState<PaperTradeItem[]>([]);
  const [kapAlerts, setKapAlerts] = useState<KapAlertItem[]>([]);
  const [disclosureCandidates, setDisclosureCandidates] = useState<DisclosureCandidateItem[]>([]);
  const [disclosureNote, setDisclosureNote] = useState('');
  const [equityPoints, setEquityPoints] = useState<PaperEquityPoint[]>([]);
  const [equityCurrencies, setEquityCurrencies] = useState<string[]>([]);
  const [loading, setLoading] = useState<boolean>(true);
  const [error, setError] = useState<ParsedApiError | null>(null);
  const [actionMsg, setActionMsg] = useState<string | null>(null);
  const [livePolling, setLivePolling] = useState<boolean>(true);

  // Quick manual order composer
  const [showOrderBox, setShowOrderBox] = useState<boolean>(false);
  const [orderCode, setOrderCode] = useState<string>('');
  const [orderQty, setOrderQty] = useState<string>('');
  const [orderPrice, setOrderPrice] = useState<string>('');
  const [orderStopLoss, setOrderStopLoss] = useState<string>('');
  const [orderTakeProfit, setOrderTakeProfit] = useState<string>('');

  // Inline ZK / KA editor per stock_code
  const [editingStopsCode, setEditingStopsCode] = useState<string | null>(null);
  const [editSlValue, setEditSlValue] = useState<string>('');
  const [editTpValue, setEditTpValue] = useState<string>('');
  const [savingAction, setSavingAction] = useState<boolean>(false);

  // ConfirmDialog state
  const [pendingConfirm, setPendingConfirm] = useState<PendingTradeConfirm | null>(null);

  const loadAll = useCallback(async (silent = false) => {
    if (!silent) {
      setLoading(true);
    }
    setError(null);
    try {
      const [summaryRes, tradesRes, alertsRes, equityRes, alpacaRes, candidateRes] = await Promise.all([
        paperTradingApi.getSummary(true, true),
        paperTradingApi.listTrades(100),
        paperTradingApi.listKapAlerts(30, true),
        paperTradingApi.getEquityCurve(90).catch(() => ({ points: [], currencies: [] })),
        paperTradingApi.getAlpacaStatus().catch(() => null),
        (paperTradingApi.listDisclosureCandidates?.(50) ?? Promise.resolve({
          order_allowed: false,
          note: '',
          items: [],
        })).catch(() => ({ order_allowed: false, note: '', items: [] })),
      ]);
      setSummary(summaryRes);
      setAlpacaStatus(alpacaRes);
      setTrades(tradesRes.items || []);
      setKapAlerts(alertsRes.items || []);
      setDisclosureCandidates(candidateRes.items || []);
      setDisclosureNote(candidateRes.note || '');
      setEquityPoints(equityRes.points || []);
      setEquityCurrencies(equityRes.currencies || []);
    } catch (err) {
      setError(getParsedApiError(err));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  useEffect(() => {
    if (!livePolling) return undefined;
    const timer = window.setInterval(() => {
      if (document.visibilityState === 'visible') {
        void loadAll(true);
      }
    }, 30_000);
    return () => window.clearInterval(timer);
  }, [livePolling, loadAll]);

  const executeConfirmedOrder = async () => {
    if (!pendingConfirm) return;
    setSavingAction(true);
    setError(null);
    setActionMsg(null);
    try {
      const res = await paperTradingApi.placeOrder(pendingConfirm.payload);
      setActionMsg(
        tl(`Sanal emir işlendi: ${res.action.toUpperCase()} ${res.stock_code} x${res.quantity} @ ${fmtNumber(res.price)}`, `Paper order executed: ${res.action.toUpperCase()} ${res.stock_code} x${res.quantity} @ ${fmtNumber(res.price)}`),
      );
      setPendingConfirm(null);
      setShowOrderBox(false);
      setOrderCode('');
      setOrderQty('');
      setOrderPrice('');
      setOrderStopLoss('');
      setOrderTakeProfit('');
      await loadAll(true);
    } catch (err) {
      setError(getParsedApiError(err));
      setPendingConfirm(null);
    } finally {
      setSavingAction(false);
    }
  };

  const handleOpenManualOrderConfirm = (e: React.FormEvent) => {
    e.preventDefault();
    const code = orderCode.trim().toUpperCase();
    if (!code) return;
    const qty = orderQty.trim() ? Number(orderQty) : undefined;
    const price = orderPrice.trim() ? Number(orderPrice) : undefined;
    const sl = orderStopLoss.trim() ? Number(orderStopLoss) : undefined;
    const tp = orderTakeProfit.trim() ? Number(orderTakeProfit) : undefined;

    setPendingConfirm({
      title: tl(`Sanal AL Emri Onayı: ${code}`, `Confirm paper BUY order: ${code}`),
      message: tl(`${code} için sanal AL emri girilsin mi?${qty ? ` Adet: ${qty}.` : tl(' Adet ATR risk planına göre otomatik hesaplanacak.', ' The quantity will be calculated automatically from the ATR risk plan.')}${price ? ` Fiyat: ${price}.` : tl(' Fiyat son kapanışa göre alınacak.', ' The last close will be used as the price.')}`, `Place a paper BUY order for ${code}?${qty ? ` Adet: ${qty}.` : tl(' Adet ATR risk planına göre otomatik hesaplanacak.', ' The quantity will be calculated automatically from the ATR risk plan.')}${price ? ` Fiyat: ${price}.` : tl(' Fiyat son kapanışa göre alınacak.', ' The last close will be used as the price.')}`),
      payload: {
        stock_code: code,
        action: 'buy',
        quantity: qty,
        price,
        stop_loss: sl,
        take_profit: tp,
      },
    });
  };

  const handleSaveStops = async (stockCode: string) => {
    setSavingAction(true);
    setError(null);
    setActionMsg(null);
    try {
      const sl = editSlValue.trim() ? Number(editSlValue) : undefined;
      const tp = editTpValue.trim() ? Number(editTpValue) : undefined;
      await paperTradingApi.updatePositionStops(stockCode, {
        stop_loss: sl,
        take_profit: tp,
      });
      setActionMsg(tl(`${stockCode} için Zarar Kes / Kâr Al hedefleri güncellendi.`, `Stop-loss / take-profit targets updated for ${stockCode}.`));
      setEditingStopsCode(null);
      await loadAll(true);
    } catch (err) {
      setError(getParsedApiError(err));
    } finally {
      setSavingAction(false);
    }
  };

  const benchmarks = Object.entries(summary?.benchmarks || {});
  const currencies = Object.entries(summary?.totals_by_currency || {});
  const outcomes = summary?.signal_outcomes;
  const horizonLabels: Record<string, string> = {
    '1d': tl('1 Gün', '1 day'),
    '3d': tl('3 Gün', '3 days'),
    '5d': tl('5 Gün', '5 days'),
    '10d': tl('10 Gün', '10 days'),
  };

  return (
    <AppPage>
      <PageHeader
        title={tl('Sanal İşlem, Kıyaslar ve KAP / Haber Uyarıları', 'Paper trading, benchmarks and KAP / news alerts')}
        description={tl('Karar sinyallerinin sanal işlem defteri, ATR bazlı zarar kes / kâr al takibi, BIST 100 & SPY kıyasları ve canlı KAP / haber akışı.', 'Paper trading book for decision signals, ATR-based stop-loss / take-profit tracking, BIST 100 & SPY benchmarks and a live KAP / news feed.')}
        actions={(
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={() => setLivePolling((prev) => !prev)}
              className={`inline-flex h-8 items-center gap-1.5 rounded-lg border px-2.5 text-xs transition ${
                livePolling
                  ? 'border-emerald-500/40 bg-emerald-500/10 text-emerald-300'
                  : 'border-border bg-card/70 text-secondary-text'
              }`}
              title={tl('Görünür sekmede 30 saniyede bir otomatik güncelleme', 'Updates every 30 seconds while the tab is visible')}
            >
              <Activity className="h-3.5 w-3.5" />
              {livePolling ? tl('Canlı 30s Açık', 'Live 30s on') : tl('Canlı 30s Kapalı', 'Live 30s off')}
            </button>
            <Button
              variant="secondary"
              size="sm"
              onClick={() => setShowOrderBox((prev) => !prev)}
            >
              <Plus className="mr-1.5 h-4 w-4" />
              {tl('Yeni Sanal Emir', 'New paper order')}
            </Button>
            <Button
              variant="secondary"
              size="sm"
              onClick={() => void loadAll()}
              disabled={loading}
            >
              <RefreshCw className={`mr-1.5 h-4 w-4 ${loading ? 'animate-spin' : ''}`} />
              {tl('Yenile', 'Refresh')}
            </Button>
          </div>
        )}
      />

      {error ? <ApiErrorAlert error={error} /> : null}
      {actionMsg ? (
        <div className="rounded-xl border border-emerald-500/30 bg-emerald-500/10 px-4 py-2.5 text-xs text-emerald-200 flex items-center justify-between">
          <span>{actionMsg}</span>
          <button type="button" onClick={() => setActionMsg(null)} aria-label={tl('Kapat', 'Close')}>
            <X className="h-3.5 w-3.5" />
          </button>
        </div>
      ) : null}

      {/* Quick Manual Order Box */}
      {showOrderBox ? (
        <SectionCard title={tl('Yeni Sanal İşlem Emri (Simülasyon)', 'New paper order (simulation)')} subtitle={tl('Gerçek Emir Gönderilmez', 'No real order is sent')}>
          <form onSubmit={handleOpenManualOrderConfirm} className="grid grid-cols-1 gap-3 sm:grid-cols-6 items-end">
            <div>
              <label className="mb-1 block text-[11px] text-secondary-text">{tl('Hisse Kodu *', 'Stock code *')}</label>
              <input
                type="text"
                required
                value={orderCode}
                onChange={(e) => setOrderCode(e.target.value)}
                placeholder="NVDA, THYAO.IS..."
                className="input-surface h-9 w-full rounded-lg border border-border bg-base/50 px-3 text-xs uppercase text-foreground"
              />
            </div>
            <div>
              <label className="mb-1 block text-[11px] text-secondary-text">{tl('Adet (Opsiyonel)', 'Quantity (optional)')}</label>
              <input
                type="number"
                step="any"
                min="0.01"
                value={orderQty}
                onChange={(e) => setOrderQty(e.target.value)}
                placeholder={tl('ATR otomatik', 'Automatic (ATR)')}
                className="input-surface h-9 w-full rounded-lg border border-border bg-base/50 px-3 text-xs text-foreground"
              />
            </div>
            <div>
              <label className="mb-1 block text-[11px] text-secondary-text">{tl('Fiyat (Opsiyonel)', 'Price (optional)')}</label>
              <input
                type="number"
                step="any"
                min="0.01"
                value={orderPrice}
                onChange={(e) => setOrderPrice(e.target.value)}
                placeholder={tl('Son kapanış', 'Last close')}
                className="input-surface h-9 w-full rounded-lg border border-border bg-base/50 px-3 text-xs text-foreground"
              />
            </div>
            <div>
              <label className="mb-1 block text-[11px] text-secondary-text">{tl('Zarar Kes (ZK)', 'Stop loss (SL)')}</label>
              <input
                type="number"
                step="any"
                min="0.01"
                value={orderStopLoss}
                onChange={(e) => setOrderStopLoss(e.target.value)}
                placeholder="ATR 2x"
                className="input-surface h-9 w-full rounded-lg border border-border bg-base/50 px-3 text-xs text-foreground"
              />
            </div>
            <div>
              <label className="mb-1 block text-[11px] text-secondary-text">{tl('Kâr Al (KA)', 'Take profit (TP)')}</label>
              <input
                type="number"
                step="any"
                min="0.01"
                value={orderTakeProfit}
                onChange={(e) => setOrderTakeProfit(e.target.value)}
                placeholder="ATR 3x"
                className="input-surface h-9 w-full rounded-lg border border-border bg-base/50 px-3 text-xs text-foreground"
              />
            </div>
            <div className="flex gap-2">
              <Button type="submit" size="sm" variant="primary" className="flex-1">
                {tl('Sanal AL', 'Paper BUY')}
              </Button>
              <Button type="button" size="sm" variant="ghost" onClick={() => setShowOrderBox(false)}>
                {tl('Vazgeç', 'Cancel')}
              </Button>
            </div>
          </form>
        </SectionCard>
      ) : null}

      {/* Risk Guardrails & Broker Bridge Strip */}
      <div className="grid grid-cols-1 gap-3 lg:grid-cols-2">
        <SectionCard
          title={tl('Risk Kalkanı & ABD Piyasa Rejimi', 'Risk shield & US market regime')}
          subtitle={tl('Kantitatif giriş kapısı, sektör/pozisyon limitleri ve drawdown devre kesici', 'Quantitative entry gate, sector/position limits and drawdown circuit breaker')}
        >
          <div className="flex flex-wrap items-center gap-2 text-xs">
            <Badge
              variant={
                summary?.risk_status?.market_regime?.regime === 'risk_off'
                  ? 'danger'
                  : summary?.risk_status?.market_regime?.regime === 'caution'
                    ? 'warning'
                    : 'success'
              }
            >
              {tl('Rejim:', 'Regime:')} {(summary?.risk_status?.market_regime?.regime ?? (summary?.risk_status?.market_regime_filter ? tl('kontrol ediliyor', 'checking') : 'serbest')).toUpperCase()}
            </Badge>
            <Badge variant={summary?.risk_status?.circuit_breaker_triggered ? 'danger' : 'info'}>
              Drawdown: {summary?.risk_status?.current_drawdown_pct != null ? tl(`%${summary.risk_status.current_drawdown_pct.toFixed(2)}`, `${summary.risk_status.current_drawdown_pct.toFixed(2)}%`) : '%0.00'}
              {summary?.risk_status?.max_drawdown_pct != null ? tl(` / Maks %${summary.risk_status.max_drawdown_pct}`, ` / Max ${summary.risk_status.max_drawdown_pct}%`) : ''}
            </Badge>
            <Badge variant="default">
              {tl('Pozisyon Limiti:', 'Position limit:')} {summary?.open_position_count ?? 0}/{summary?.risk_status?.max_open_positions ?? '∞'}
            </Badge>
            <Badge variant="default">
              {tl('Sektör Tavanı:', 'Sector cap:')} {summary?.risk_status?.max_sector_positions ?? '∞'}
            </Badge>
            <Badge variant={summary?.risk_status?.quant_gate_enabled ? 'success' : 'default'}>
              {tl('Quant Kapı:', 'Quant gate:')} {summary?.risk_status?.quant_gate_enabled ? tl(`Aktif (≥${summary.risk_status.quant_min_score ?? 40})`, `On (≥${summary.risk_status.quant_min_score ?? 40})`) : tl('Kapalı', 'Off')}
            </Badge>
          </div>
        </SectionCard>

        <SectionCard
          title={tl('Alpaca US Broker Köprüsü', 'Alpaca US broker bridge')}
          subtitle={tl('Gerçek ABD piyasa defteri, bracket stop/kâr-al ve emir yönlendirme', 'Real US market book, bracket stop/take-profit and order routing')}
        >
          {alpacaStatus?.configured ? (
            <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
              <div className="flex flex-wrap items-center gap-2">
                <Badge variant={alpacaStatus.paper ? 'info' : 'danger'}>
                  {alpacaStatus.paper ? tl('PAPER MOD', 'PAPER MODE') : tl('CANLI HESAP', 'LIVE ACCOUNT')}
                </Badge>
                <Badge variant={alpacaStatus.clock?.is_open ? 'success' : 'default'}>
                  {tl('Piyasa:', 'Market:')} {alpacaStatus.clock?.is_open ? tl('Açık', 'Open') : tl('Kapalı', 'Off')}
                </Badge>
                <Badge variant={alpacaStatus.auto_execute ? 'warning' : 'default'}>
                  {tl('Oto-Emir:', 'Auto order:')} {alpacaStatus.auto_execute ? tl('Açık', 'Open') : tl('Manuel', 'Manual')}
                </Badge>
              </div>
              {alpacaStatus.account ? (
                <span className="font-mono text-foreground">
                  {tl('Özsermaye: $', 'Equity: $')}{fmtNumber(alpacaStatus.account.equity)} {tl('| Nakit: $', '| Cash: $')}{fmtNumber(alpacaStatus.account.cash)}
                </span>
              ) : alpacaStatus.error ? (
                <span className="text-danger">{alpacaStatus.error}</span>
              ) : null}
            </div>
          ) : (
            <p className="text-xs text-secondary-text">
              {tl('Bağlı değil. Ücretsiz ABD Paper Trading için', 'Not connected. For free US paper trading, open')} <code>.env</code> {tl('dosyasına', 'and add')} <code>ALPACA_API_KEY</code> {tl('ve', 'and')}{' '}
              <code>ALPACA_SECRET_KEY</code> {tl('ekleyebilirsin.', 'to it.')}
            </p>
          )}
        </SectionCard>
      </div>

      {/* Top KPI Cards */}
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-5">
        <StatCard
          label={tl('Sanal İşlem Durumu', 'Paper trading status')}
          value={summary?.enabled ? tl('Aktif', 'On') : tl('Pasif', 'Off')}
          hint={tl(`Bütçe: ${fmtNumber(summary?.position_size, 0)} | Risk: %${fmtNumber(summary?.risk_pct, 1)}`, `Budget: ${fmtNumber(summary?.position_size, 0)} | Risk: ${fmtNumber(summary?.risk_pct, 1)}%`)}
        />
        <StatCard
          label={tl('Toplam / Açık İşlem', 'Total / open trades')}
          value={`${summary?.trade_count ?? 0} / ${summary?.open_position_count ?? 0}`}
          hint={tl(`Kapanan: ${summary?.closed_trade_count ?? 0}`, `Closed: ${summary?.closed_trade_count ?? 0}`)}
        />
        <StatCard
          label={tl('Kazanma Oranı', 'Win rate')}
          value={summary?.win_rate_pct != null ? tl(`%${summary.win_rate_pct.toFixed(0)}`, `${summary.win_rate_pct.toFixed(0)}%`) : '--'}
          hint={`ZK: ${summary?.stop_loss_count ?? 0} | KA: ${summary?.take_profit_count ?? 0}`}
        />
        <StatCard
          label={tl('Sinyal İsabeti (±%2)', 'Signal accuracy (±2%)')}
          value={outcomes?.hit_rate_pct != null ? tl(`%${outcomes.hit_rate_pct.toFixed(0)}`, `${outcomes.hit_rate_pct.toFixed(0)}%`) : '--'}
          hint={tl(`${outcomes?.completed ?? 0} değerlendirme (${outcomes?.hit ?? 0} doğru / ${outcomes?.miss ?? 0} yanlış)`, `${outcomes?.completed ?? 0} evaluated (${outcomes?.hit ?? 0} right / ${outcomes?.miss ?? 0} wrong)`)}
        />
        <StatCard
          label={tl('KAP & Haber Uyarıları', 'KAP & news alerts')}
          value={`${kapAlerts.length}`}
          hint={tl('Son önemli bildirim, teyitli haber ve söylentiler', 'Latest important filings, confirmed news and rumors')}
        />
      </div>

      {/* Equity Curve Chart */}
      {equityPoints.length > 0 ? (
        <SectionCard
          title={tl('Sanal Portföy Getiri & K/Z Eğrisi (Son 90 Gün)', 'Paper portfolio return & P/L curve (last 90 days)')}
          subtitle={equityCurrencies.length > 0 ? tl(`Birimler: ${equityCurrencies.join(', ')}`, `Units: ${equityCurrencies.join(', ')}`) : tl('Simülasyon Performansı', 'Simulation performance')}
        >
          <div className="h-56 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <AreaChart data={equityPoints} margin={{ top: 8, right: 16, left: 0, bottom: 0 }}>
                <defs>
                  <linearGradient id="paperReturnGrad" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="5%" stopColor="#10b981" stopOpacity={0.35} />
                    <stop offset="95%" stopColor="#10b981" stopOpacity={0.02} />
                  </linearGradient>
                </defs>
                <CartesianGrid strokeDasharray="3 3" stroke="rgba(148,163,184,0.14)" />
                <XAxis
                  dataKey="date"
                  tick={{ fontSize: 10, fill: '#94a3b8' }}
                  tickFormatter={(val: string) => (typeof val === 'string' ? val.slice(5) : '')}
                  minTickGap={24}
                />
                <YAxis
                  tick={{ fontSize: 10, fill: '#94a3b8' }}
                  tickFormatter={(v: number) => `${v}%`}
                  width={48}
                />
                <ReferenceLine y={0} stroke="rgba(148,163,184,0.4)" strokeDasharray="3 3" />
                <Tooltip
                  contentStyle={{
                    backgroundColor: '#0f172a',
                    borderColor: 'rgba(148,163,184,0.25)',
                    borderRadius: '10px',
                    fontSize: '12px',
                  }}
                  formatter={(val, name) => {
                    const num = typeof val === 'number' ? val : Number(val);
                    if (name === 'Getiri %') return [`${Number.isFinite(num) ? num.toFixed(2) : '--'}%`, name];
                    return [fmtNumber(num), name];
                  }}
                />
                <Area
                  type="monotone"
                  dataKey="return_pct"
                  name={tl('Getiri %', 'Return %')}
                  stroke="#10b981"
                  strokeWidth={2}
                  fill="url(#paperReturnGrad)"
                  isAnimationActive={false}
                />
              </AreaChart>
            </ResponsiveContainer>
          </div>
        </SectionCard>
      ) : null}

      {/* Currency Totals & Benchmark Comparison */}
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <SectionCard
          title={tl('Para Birimi Bazında Kâr / Zarar', 'Profit / loss by currency')}
          subtitle={tl('Sanal Muhasebe', 'Paper accounting')}
        >
          {currencies.length === 0 ? (
            <EmptyState
              title={tl('Henüz sanal işlem kaydı yok', 'No paper trades yet')}
              description={tl('PAPER_TRADING_ENABLED=true iken yeni analiz sinyalleri otomatik olarak sanal deftere işlenir.', 'With PAPER_TRADING_ENABLED=true, new analysis signals are entered in the paper book automatically.')}
            />
          ) : (
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
              {currencies.map(([currency, totals]) => (
                <Card key={currency} variant="bordered" padding="sm">
                  <div className="flex items-center justify-between">
                    <span className="text-sm font-semibold text-foreground">{currency} {tl('Portföyü', 'Portfolio')}</span>
                    <Badge variant={totals.realized_pnl + totals.unrealized_pnl >= 0 ? 'success' : 'danger'}>
                      {tl('Toplam:', 'Total:')} {fmtNumber(totals.realized_pnl + totals.unrealized_pnl)} {currency}
                    </Badge>
                  </div>
                  <div className="mt-3 space-y-1.5 text-xs text-secondary-text">
                    <div className="flex justify-between">
                      <span>{tl('Açık Maliyet:', 'Open cost:')}</span>
                      <span className="font-mono text-foreground">{fmtNumber(totals.cost)} {currency}</span>
                    </div>
                    <div className="flex justify-between">
                      <span>{tl('Piyasa Değeri:', 'Market value:')}</span>
                      <span className="font-mono text-foreground">{fmtNumber(totals.market_value)} {currency}</span>
                    </div>
                    <div className="flex justify-between">
                      <span>{tl('Gerçekleşen K/Z:', 'Realized P/L:')}</span>
                      <span className={`font-mono ${totals.realized_pnl >= 0 ? 'text-emerald-400' : 'text-rose-400'}`}>
                        {fmtNumber(totals.realized_pnl)} {currency}
                      </span>
                    </div>
                    <div className="flex justify-between">
                      <span>{tl('Gerçekleşmeyen K/Z:', 'Unrealized P/L:')}</span>
                      <span className={`font-mono ${totals.unrealized_pnl >= 0 ? 'text-emerald-400' : 'text-rose-400'}`}>
                        {fmtNumber(totals.unrealized_pnl)} {currency}
                      </span>
                    </div>
                  </div>
                </Card>
              ))}
            </div>
          )}
        </SectionCard>

        <SectionCard
          title={tl('Endeks & Dolar Kıyaslaması', 'Index & dollar comparison')}
          subtitle={tl('BIST 100 / SPY / USD Bazlı', 'BIST 100 / SPY / in USD')}
        >
          {benchmarks.length === 0 ? (
            <EmptyState
              title={tl('Kıyas verisi bekleniyor', 'Waiting for benchmark data')}
              description={tl('İşlemler biriktikçe strateji getirisi endeks ve USD bazında karşılaştırılır.', 'As trades accumulate, the strategy return is compared with the index and in USD.')}
            />
          ) : (
            <div className="space-y-3">
              {benchmarks.map(([marketKey, bm]) => (
                <Card key={marketKey} variant="bordered" padding="sm">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-2">
                      <TrendingUp className="h-4 w-4 text-primary" />
                      <span className="text-sm font-semibold text-foreground">
                        {marketKey.toUpperCase()} vs {bm.benchmark_name}
                      </span>
                    </div>
                    <Badge variant={(bm.excess_return_pct ?? 0) >= 0 ? 'success' : 'danger'} glow>
                      {tl('Endekse Fark:', 'vs index:')} {fmtPct(bm.excess_return_pct)}
                    </Badge>
                  </div>
                  <div className="mt-3 grid grid-cols-2 gap-3 text-xs sm:grid-cols-3">
                    <div>
                      <p className="text-secondary-text">{tl('Strateji Getirisi (', 'Strategy return (')}{bm.currency})</p>
                      <p className={`mt-0.5 font-mono text-sm font-semibold ${bm.strategy_return_pct >= 0 ? 'text-emerald-400' : 'text-rose-400'}`}>
                        {fmtPct(bm.strategy_return_pct)}
                      </p>
                    </div>
                    <div>
                      <p className="text-secondary-text">{bm.benchmark_name} {tl('Gölge Getirisi', 'Shadow return')}</p>
                      <p className="mt-0.5 font-mono text-sm font-semibold text-foreground">
                        {fmtPct(bm.benchmark_return_pct)}
                      </p>
                    </div>
                    <div>
                      <p className="text-secondary-text">{tl('Dolar Bazında Getiri (USD)', 'Return in dollars (USD)')}</p>
                      <p className={`mt-0.5 font-mono text-sm font-semibold ${(bm.usd_return_pct ?? 0) >= 0 ? 'text-emerald-400' : 'text-rose-400'}`}>
                        {fmtPct(bm.usd_return_pct)}
                      </p>
                    </div>
                    <div>
                      <p className="text-secondary-text">{tl('USD/TRY Kur Değişimi', 'USD/TRY change')}</p>
                      <p className="mt-0.5 font-mono text-xs text-foreground">{fmtPct(bm.fx_change_pct)}</p>
                    </div>
                    <div>
                      <p className="text-secondary-text">{tl('Bağlanan Sermaye', 'Capital invested')}</p>
                      <p className="mt-0.5 font-mono text-xs text-foreground">
                        {fmtNumber(bm.capital_deployed)} {bm.currency}
                      </p>
                    </div>
                  </div>
                </Card>
              ))}
            </div>
          )}

          {outcomes && ((outcomes.completed ?? 0) > 0 || (outcomes.weekly_watch?.total ?? 0) > 0) ? (
            <div className="mt-3 space-y-2.5 rounded-xl border border-border/60 bg-card/50 p-3 text-xs">
              {(outcomes.completed ?? 0) > 0 ? (
                <div>
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <p className="font-semibold text-foreground">{tl('Ufuk Bazında Sinyal İsabeti (±%2 nötr bant)', 'Signal accuracy by horizon (±2% neutral band)')}</p>
                    {(outcomes.duplicate_checks_merged ?? 0) > 0 ? (
                      <span className="text-[11px] text-secondary-text">
                        {tl('Aynı gün tekrarlanan', 'Repeated on the same day:')} {outcomes.duplicate_checks_merged} {tl('kontrol birleştirildi', 'checks merged')}
                      </span>
                    ) : null}
                  </div>
                  {(outcomes.hit ?? 0) + (outcomes.miss ?? 0) < 30 ? (
                    <p className="mt-1 text-[11px] text-secondary-text">
                      {tl('Not: yönlü sonuç sayısı', 'Note: directional outcomes so far:')} {(outcomes.hit ?? 0) + (outcomes.miss ?? 0)} {tl('(< 30); isabet oranı henüz istatistiksel olarak anlamlı değil.', '(< 30); the accuracy is not statistically meaningful yet.')}
                    </p>
                  ) : null}
                  <div className="mt-2 grid grid-cols-2 gap-2 sm:grid-cols-4">
                    {Object.entries(horizonLabels).map(([hKey, hLabel]) => {
                      const bucket = outcomes.by_horizon?.[hKey];
                      return (
                        <div key={hKey} className="rounded-lg border border-border/40 px-2.5 py-1.5">
                          <span className="text-secondary-text">{hLabel}</span>
                          <p className="mt-0.5 font-mono text-sm font-semibold text-foreground">
                            {bucket?.hit_rate_pct != null ? tl(`%${bucket.hit_rate_pct.toFixed(0)}`, `${bucket.hit_rate_pct.toFixed(0)}%`) : '--'}
                          </p>
                          <p className="text-[11px] text-secondary-text">
                            {tl('Ort:', 'Avg:')} {fmtPct(bucket?.avg_stock_return_pct)} ({bucket?.hit ?? 0}/
                            {(bucket?.hit ?? 0) + (bucket?.miss ?? 0)})
                          </p>
                        </div>
                      );
                    })}
                  </div>
                </div>
              ) : null}

              {(() => {
                const bench = outcomes.benchmark_comparison;
                if (!bench) return null;
                const primaryGroups = bench.groups ?? {};
                const primaryEntries = (
                  [
                    ['buy', tl('Al Sinyalleri', 'Buy signals')],
                    ['sell', tl('Azalt / Sat Sinyalleri', 'Reduce / sell signals')],
                  ] as const
                ).filter(([k]) => (primaryGroups[k]?.n ?? 0) > 0);

                let previewHorizonLabel: string | null = null;
                let previewEntries: Array<readonly ['buy' | 'sell', string]> = [];
                if (primaryEntries.length === 0 && bench.by_horizon) {
                  for (const hKey of ['5d', '3d', '1d']) {
                    const hGroups = bench.by_horizon[hKey] ?? {};
                    const found = (
                      [
                        ['buy', tl('Al Sinyalleri', 'Buy signals')],
                        ['sell', tl('Azalt / Sat Sinyalleri', 'Reduce / sell signals')],
                      ] as const
                    ).filter(([k]) => (hGroups[k]?.n ?? 0) > 0);
                    if (found.length > 0) {
                      previewHorizonLabel = horizonLabels[hKey] ?? hKey;
                      previewEntries = [...found];
                      break;
                    }
                  }
                }

                const activeGroups =
                  primaryEntries.length > 0
                    ? primaryGroups
                    : previewHorizonLabel
                      ? bench.by_horizon?.[
                          Object.keys(horizonLabels).find((k) => horizonLabels[k] === previewHorizonLabel) ?? '1d'
                        ] ?? {}
                      : {};
                const activeEntries = primaryEntries.length > 0 ? primaryEntries : previewEntries;
                const noBenchCount = bench.no_benchmark_count ?? 0;
                const noBenchMarkets = bench.no_benchmark_markets ?? [];

                if (activeEntries.length === 0 && noBenchCount === 0) return null;

                return (
                  <div
                    className="rounded-lg border border-border/50 bg-background/40 px-3 py-2"
                    data-testid="paper-signal-benchmark"
                  >
                    <p className="font-semibold text-foreground">
                      {primaryEntries.length > 0
                        ? tl('Endekse Göre Sinyal Başarısı (10 Gün · BIST 100 / SPY)', 'Signal performance vs index (10 days · BIST 100 / SPY)')
                        : tl(`Endekse Göre Sinyal Başarısı (10g henüz dolmadı · ${previewHorizonLabel} ön izleme)`, `Signal performance vs index (10 days not reached yet · ${previewHorizonLabel} preview)`)}
                    </p>
                    {activeEntries.length > 0 ? (
                      <div className="mt-1.5 grid grid-cols-1 gap-2 sm:grid-cols-2">
                        {activeEntries.map(([key, label]) => {
                          const bucket = activeGroups[key];
                          if (!bucket) return null;
                          const ci = bucket.beat_rate_ci90_pct;
                          const ciText =
                            bucket.sample_sufficient && Array.isArray(ci) && ci.length === 2
                              ? tl(`%90 GA %${Number(ci[0]).toFixed(0)}–%${Number(ci[1]).toFixed(0)}`, `90% CI ${Number(ci[0]).toFixed(0)}%–${Number(ci[1]).toFixed(0)}%`)
                              : tl('örnek yetersiz (<30)', 'too few samples (<30)');
                          return (
                            <div key={key} className="rounded border border-border/40 px-2.5 py-1.5">
                              <div className="flex items-center justify-between gap-2">
                                <span className="text-secondary-text">{label}</span>
                                <span className="font-mono font-semibold text-foreground">
                                  {bucket.beat_rate_pct != null ? tl(`%${bucket.beat_rate_pct.toFixed(0)}`, `${bucket.beat_rate_pct.toFixed(0)}%`) : '--'} {tl('endeksi geçti', 'beat the index')}
                                </span>
                              </div>
                              <p className="mt-0.5 text-[11px] text-secondary-text">
                                n={bucket.n ?? 0} {tl('· ort. fark', '· avg. difference')} {fmtPct(bucket.avg_excess_pct)} · {ciText}
                              </p>
                            </div>
                          );
                        })}
                      </div>
                    ) : null}
                    {noBenchCount > 0 ? (
                      <p className="mt-1 text-[11px] text-secondary-text">
                        {tl('Endekse göre:', 'vs index:')} {noBenchMarkets.join(', ')} {tl('pazarı için endeks yok (n=', 'market has no index (n=')}{noBenchCount})
                      </p>
                    ) : null}
                  </div>
                );
              })()}

              {outcomes.weekly_watch?.line ? (
                <div
                  className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-border/40 bg-background/30 px-3 py-1.5 text-[11px]"
                  data-testid="paper-weekly-watch"
                >
                  <span className="text-secondary-text">{outcomes.weekly_watch.line}</span>
                  {outcomes.weekly_watch.alert_line ? (
                    <span className="font-medium text-amber-300">{outcomes.weekly_watch.alert_line}</span>
                  ) : null}
                </div>
              ) : null}
            </div>
          ) : null}
        </SectionCard>
      </div>

      {/* Open Positions with ATR Risk Management + Interactive Controls */}
      <SectionCard
        title={tl('Açık Pozisyonlar ve ATR Risk Seviyeleri', 'Open positions and ATR risk levels')}
        subtitle={tl('ZK ← Fiyat → KA Takibi & Hızlı Kontrol', 'SL ← price → TP tracking & quick controls')}
      >
        {(summary?.positions?.length ?? 0) === 0 ? (
          <EmptyState
            title={tl('Açık sanal pozisyon bulunmuyor', 'No open paper positions')}
            description={tl("Yeni bir AL sinyali oluştuğunda veya üstten 'Yeni Sanal Emir' girdiğinizde pozisyon burada listelenir.", "Positions appear here when a new BUY signal arrives or you place a 'New paper order' above.")}
          />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead>
                <tr className="border-b border-border/60 text-secondary-text">
                  <th className="pb-2 pr-3 font-medium">{tl('Hisse', 'Stock')}</th>
                  <th className="pb-2 px-3 font-medium text-right">{tl('Adet', 'Quantity')}</th>
                  <th className="pb-2 px-3 font-medium text-right">{tl('Maliyet / Son Fiyat', 'Cost / last price')}</th>
                  <th className="pb-2 px-3 font-medium min-w-[160px]">{tl('ZK ← Konum → KA', 'SL ← position → TP')}</th>
                  <th className="pb-2 px-3 font-medium text-right">{tl('ATR / Maks. Risk', 'ATR / max. risk')}</th>
                  <th className="pb-2 px-3 font-medium text-right">{tl('Gerçekleşmeyen K/Z', 'Unrealized P/L')}</th>
                  <th className="pb-2 pl-3 font-medium text-right">{tl('İşlem', 'Action')}</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border/40">
                {summary?.positions.map((pos: PaperPositionItem) => {
                  const progressPct = computeStopRangeProgress(pos);
                  const isEditing = editingStopsCode === pos.stock_code;
                  return (
                    <tr key={pos.stock_code} className="hover:bg-hover/40">
                      <td className="py-2.5 pr-3">
                        <div className="font-semibold text-foreground">{pos.stock_code}</div>
                        {pos.stock_name ? <div className="text-[11px] text-secondary-text">{pos.stock_name}</div> : null}
                      </td>
                      <td className="py-2.5 px-3 text-right font-mono text-foreground">{pos.quantity}</td>
                      <td className="py-2.5 px-3 text-right font-mono text-foreground">
                        <div>{fmtNumber(pos.avg_cost)}</div>
                        <div className="text-[11px] text-secondary-text">
                          {pos.last_close != null ? `${fmtNumber(pos.last_close)} ${pos.currency || ''}` : tl('Maliyette', 'At cost')}
                        </div>
                      </td>
                      <td className="py-2.5 px-3">
                        {isEditing ? (
                          <div className="flex flex-col gap-1">
                            <div className="flex items-center gap-1">
                              <input
                                type="number"
                                step="any"
                                value={editSlValue}
                                onChange={(e) => setEditSlValue(e.target.value)}
                                placeholder={tl('ZK', 'SL')}
                                className="w-20 rounded border border-border bg-base/60 px-1.5 py-0.5 font-mono text-[11px] text-rose-300"
                              />
                              <input
                                type="number"
                                step="any"
                                value={editTpValue}
                                onChange={(e) => setEditTpValue(e.target.value)}
                                placeholder={tl('KA', 'TP')}
                                className="w-20 rounded border border-border bg-base/60 px-1.5 py-0.5 font-mono text-[11px] text-emerald-300"
                              />
                            </div>
                            <div className="flex gap-1">
                              <button
                                type="button"
                                disabled={savingAction}
                                onClick={() => void handleSaveStops(pos.stock_code)}
                                className="rounded bg-primary/20 px-2 py-0.5 text-[10px] text-primary hover:bg-primary/30"
                              >
                                {tl('Kaydet', 'Save')}
                              </button>
                              <button
                                type="button"
                                onClick={() => setEditingStopsCode(null)}
                                className="rounded bg-hover px-2 py-0.5 text-[10px] text-secondary-text"
                              >
                                {tl('İptal', 'Cancel')}
                              </button>
                            </div>
                          </div>
                        ) : (
                          <div>
                            <div className="flex justify-between font-mono text-[10px]">
                              <span className="text-rose-400">{fmtNumber(pos.stop_loss)}</span>
                              <span className="text-emerald-400">{fmtNumber(pos.take_profit)}</span>
                            </div>
                            <div className="relative mt-1 h-2 w-full overflow-hidden rounded-full bg-border/60">
                              {progressPct != null ? (
                                <div
                                  className="h-full rounded-full bg-gradient-to-r from-rose-500 via-sky-400 to-emerald-500"
                                  style={{ width: `${progressPct}%` }}
                                />
                              ) : null}
                            </div>
                          </div>
                        )}
                      </td>
                      <td className="py-2.5 px-3 text-right font-mono text-secondary-text">
                        <div>{pos.atr_pct != null ? tl(`%${pos.atr_pct.toFixed(1)}`, `${pos.atr_pct.toFixed(1)}%`) : '--'}</div>
                        <div className="text-[11px]">
                          {pos.max_loss_amount != null ? `${fmtNumber(pos.max_loss_amount)} ${pos.currency || ''}` : '--'}
                        </div>
                      </td>
                      <td className="py-2.5 px-3 text-right font-mono">
                        <span className={pos.unrealized_pnl >= 0 ? 'text-emerald-400' : 'text-rose-400'}>
                          {fmtNumber(pos.unrealized_pnl)} ({fmtPct(pos.unrealized_pnl_pct)})
                        </span>
                      </td>
                      <td className="py-2.5 pl-3 text-right">
                        <div className="inline-flex items-center gap-1">
                          <button
                            type="button"
                            onClick={() => {
                              setEditingStopsCode(pos.stock_code);
                              setEditSlValue(pos.stop_loss != null ? String(pos.stop_loss) : '');
                              setEditTpValue(pos.take_profit != null ? String(pos.take_profit) : '');
                            }}
                            className="rounded border border-border/70 px-1.5 py-1 text-[11px] text-secondary-text hover:text-foreground"
                            title={tl('ZK / KA Düzenle', 'Edit SL / TP')}
                          >
                            <Pencil className="h-3 w-3" />
                          </button>
                          <button
                            type="button"
                            onClick={() =>
                              setPendingConfirm({
                                title: tl(`${pos.stock_code} Pozisyonunu Yarıla`, `Halve the ${pos.stock_code} position`),
                                message: tl(`${pos.stock_code} açık pozisyonunun yaklaşık yarısı (${Math.floor(pos.quantity / 2) || pos.quantity} adet) sanal olarak satılsın mı?`, `Sell about half of the open ${pos.stock_code} position (${Math.floor(pos.quantity / 2) || pos.quantity} shares) on paper?`),
                                payload: { stock_code: pos.stock_code, action: 'reduce' },
                              })
                            }
                            className="rounded border border-amber-500/40 bg-amber-500/10 px-2 py-1 text-[11px] text-amber-300 hover:bg-amber-500/20"
                          >
                            -%50
                          </button>
                          <button
                            type="button"
                            onClick={() =>
                              setPendingConfirm({
                                title: tl(`${pos.stock_code} Pozisyonunu Kapat`, `Close the ${pos.stock_code} position`),
                                message: tl(`${pos.stock_code} (${pos.quantity} adet) tamamen sanal olarak satılsın mı?`, `Sell all of ${pos.stock_code} (${pos.quantity} shares) on paper?`),
                                payload: { stock_code: pos.stock_code, action: 'sell' },
                              })
                            }
                            className="inline-flex items-center gap-1 rounded border border-rose-500/40 bg-rose-500/10 px-2 py-1 text-[11px] text-rose-300 hover:bg-rose-500/20"
                          >
                            <TrendingDown className="h-3 w-3" />
                            {tl('Kapat', 'Close')}
                          </button>
                        </div>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </SectionCard>

      <SectionCard
        title={tl('Kamuya açıklanmış adaylar', 'Publicly disclosed candidates')}
        subtitle={tl('Form 4 ve KAP. Emir değildir.', 'Form 4 and KAP. Not an order.')}
      >
        <p className="mb-3 text-xs text-secondary-text" data-testid="disclosure-candidate-note">
          {disclosureNote || tl('Tek bir açıklama al veya sat emri değildir. Gizli bilgi kabul edilmez.', 'A single disclosure is not a buy or sell order. No inside information is accepted.')}
        </p>
        {disclosureCandidates.length === 0 ? (
          <EmptyState
            title={tl('Kayıtlı aday yok', 'No candidates recorded')}
            description={tl('Açık piyasa yönetici alımı, gerçekleşen geri alım veya sayısal bilanço sürprizi geldiğinde burada görünür. Satışlar ve program açıklamaları elenir.', 'Open-market insider purchases, completed buybacks and numeric earnings surprises appear here. Sales and program announcements are filtered out.')}
          />
        ) : (
          <div className="space-y-2">
            {disclosureCandidates.map((item) => (
              <Card key={item.id} variant="bordered" padding="sm">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="font-mono text-xs font-bold text-primary">{item.symbol}</span>
                  <Badge variant="default">{item.kind}</Badge>
                  <Badge variant={item.status === 'candidate' ? 'warning' : 'default'}>{item.status}</Badge>
                  <Badge variant="danger">{tl('emir yok', 'no order')}</Badge>
                </div>
                <p className="mt-1 text-sm text-foreground">{item.reason}</p>
              </Card>
            ))}
          </div>
        )}
      </SectionCard>

      {/* KAP Disclosures, Multi-Source News & Rumor Alerts */}
      <SectionCard
        title={tl('KAP Bildirimleri, Çok Kaynaklı Haberler ve Söylenti Uyarıları', 'KAP filings, multi-source news and rumor alerts')}
        subtitle={tl('Canlı Bildirim & Haber Akışı', 'Live filings & news feed')}
      >
        {kapAlerts.length === 0 ? (
          <EmptyState
            title={tl('Henüz KAP veya haber uyarısı yok', 'No KAP or news alerts yet')}
            description={tl('İzlenen BIST hisseleri için yeni önemli KAP bildirimi, çok kaynaklı haber veya söylenti tespit edildiğinde burada listelenir.', 'New important KAP filings, multi-source news and rumors about the BIST stocks you follow are listed here.')}
          />
        ) : (
          <div className="space-y-2.5">
            {kapAlerts.map((item, idx) => (
              <Card key={`${item.stock_code}-${item.index ?? item.story_key ?? idx}`} variant="bordered" padding="sm">
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="font-mono text-xs font-bold text-primary">{item.stock_code}</span>
                    {alertKindBadge(item)}
                    {item.tag_labels_tr?.map((tagLabel) => (
                      <Badge key={tagLabel} variant="default">{tagLabel}</Badge>
                    ))}
                  </div>
                  <span className="text-[11px] text-secondary-text">{item.published_date}</span>
                </div>
                <p className="mt-1.5 text-sm font-medium text-foreground">{item.title}</p>
                {item.kind === 'rumor' ? (
                  <p className="mt-1 flex items-center gap-1.5 text-xs text-amber-400">
                    <ShieldAlert className="h-3.5 w-3.5 shrink-0" />
                    {tl('Resmî KAP teyidi yoktur; birden fazla yayında geçen kulis/iddia haberidir.', 'No official KAP confirmation; this is a rumor reported by more than one outlet.')}
                  </p>
                ) : null}
                {item.details ? (
                  <p className="mt-1 text-xs text-secondary-text line-clamp-2">{item.details}</p>
                ) : null}
                <div className="mt-2 flex flex-wrap items-center justify-between gap-2 text-[11px] text-secondary-text">
                  <span>
                    {tl('Kaynaklar:', 'Sources:')} <strong className="text-foreground">{(item.sources || []).join(', ') || 'KAP'}</strong>
                  </span>
                  {item.url ? (
                    <a
                      href={item.url}
                      target="_blank"
                      rel="noreferrer"
                      className="inline-flex items-center gap-1 text-primary hover:underline"
                    >
                      {tl('Kaynağı Aç', 'Open source')} <ExternalLink className="h-3 w-3" />
                    </a>
                  ) : null}
                </div>
              </Card>
            ))}
          </div>
        )}
      </SectionCard>

      {/* Recent Paper Trades History */}
      <SectionCard
        title={tl('Sanal İşlem Geçmişi', 'Paper trade history')}
        subtitle={tl('Gerçekleşen Emirler', 'Executed orders')}
      >
        {trades.length === 0 ? (
          <EmptyState
            title={tl('Henüz işlem gerçekleşmedi', 'No trades yet')}
            description={tl('Sanal işlem defterinde kayıtlı alım veya satım bulunmuyor.', 'The paper trading book has no buys or sells.')}
          />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead>
                <tr className="border-b border-border/60 text-secondary-text">
                  <th className="pb-2 pr-3 font-medium">{tl('Tarih', 'Date')}</th>
                  <th className="pb-2 px-3 font-medium">{tl('Hisse', 'Stock')}</th>
                  <th className="pb-2 px-3 font-medium">{tl('İşlem Türü', 'Trade type')}</th>
                  <th className="pb-2 px-3 font-medium text-right">{tl('Adet', 'Quantity')}</th>
                  <th className="pb-2 px-3 font-medium text-right">{tl('Fiyat', 'Price')}</th>
                  <th className="pb-2 px-3 font-medium text-right">{tl('Zarar Kes / Kâr Al', 'Stop loss / take profit')}</th>
                  <th className="pb-2 pl-3 font-medium text-right">{tl('Tutar', 'Amount')}</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border/40">
                {trades.map((trade) => (
                  <tr key={trade.id} className="hover:bg-hover/40">
                    <td className="py-2 pr-3 font-mono text-secondary-text">{trade.trade_date || '--'}</td>
                    <td className="py-2 px-3 font-semibold text-foreground">{trade.stock_code}</td>
                    <td className="py-2 px-3">{actionBadge(trade.action)}</td>
                    <td className="py-2 px-3 text-right font-mono text-foreground">{trade.quantity}</td>
                    <td className="py-2 px-3 text-right font-mono text-foreground">
                      {fmtNumber(trade.price)} {trade.currency}
                    </td>
                    <td className="py-2 px-3 text-right font-mono text-secondary-text">
                      {trade.stop_loss != null || trade.take_profit != null
                        ? `${fmtNumber(trade.stop_loss)} / ${fmtNumber(trade.take_profit)}`
                        : '--'}
                    </td>
                    <td className="py-2 pl-3 text-right font-mono text-foreground">
                      {fmtNumber(trade.quantity * trade.price)} {trade.currency}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </SectionCard>

      <BrokerAdaptersPanel />

      <ConfirmDialog
        isOpen={pendingConfirm !== null}
        title={pendingConfirm?.title || tl('Sanal Emir Onayı', 'Confirm paper order')}
        message={pendingConfirm?.message || ''}
        confirmText={savingAction ? tl('Uygulanıyor...', 'Applying...') : tl('Evet, Sanal İşlemi Uygula', 'Yes, apply the paper trade')}
        cancelText={tl('İptal', 'Cancel')}
        confirmDisabled={savingAction}
        cancelDisabled={savingAction}
        onConfirm={() => void executeConfirmedOrder()}
        onCancel={() => setPendingConfirm(null)}
      />
    </AppPage>
  );
};

export default PaperTradingPage;
