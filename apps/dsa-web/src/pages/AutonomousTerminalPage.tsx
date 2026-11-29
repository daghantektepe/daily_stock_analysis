import type React from 'react';
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  Activity,
  CheckCircle2,
  Filter,
  Lock,
  Pause,
  Play,
  Radio,
  RefreshCw,
  Scale,
  ScrollText,
  ShieldAlert,
  ShieldCheck,
  Terminal,
  TrendingUp,
  Zap,
} from 'lucide-react';
import { getParsedApiError, type ParsedApiError } from '../api/error';
import {
  buildScannerWsUrl,
  liveScannerApi,
  type LiveCryptoTickItem,
  type ScannerCandidateItem,
  type ScannerSnapshotResponse,
  type WsCryptoTickFrame,
} from '../api/liveScanner';
import { paperTradingApi } from '../api/paperTrading';
import {
  ApiErrorAlert,
  AppPage,
  Badge,
  Button,
  Card,
  ConfirmDialog,
  EmptyState,
  PageHeader,
} from '../components/common';
import { cn } from '../utils/cn';

type FilterTab = 'ALL' | 'PASS' | 'FILTERED' | 'CRYPTO' | 'TR' | 'US';

function fmtNum(val: number | null | undefined, digits = 2): string {
  if (val == null || Number.isNaN(val)) return '--';
  return val.toLocaleString('tr-TR', {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  });
}

function fmtPct(val: number | null | undefined, signed = true): string {
  if (val == null || Number.isNaN(val)) return '--';
  const prefix = signed && val > 0 ? '+' : '';
  return `${prefix}${val.toFixed(2)}%`;
}

function humanizeReason(reason: string): string {
  if (reason.startsWith('regime_risk_off:')) {
    return `Endeks Risk-Off (${reason.split(':')[1]})`;
  }
  if (reason === 'price_below_ma20') return 'Fiyat < MA20';
  if (reason === 'ma5_below_ma20') return 'MA5 < MA20';
  if (reason.startsWith('setup_not_actionable:')) {
    const sub = reason.split(':')[1];
    return sub === 'uptrend_extended' ? 'Trend Uzamış (Geri Çekilme Bekle)' : 'Aksiyon Kurulumu Yok';
  }
  if (reason.startsWith('bias_ma5_chasing:')) {
    return `Tavan Kovalama Koruması (${reason.split(':')[1]})`;
  }
  if (reason.startsWith('rsi_overheated:')) {
    return `RSI Aşırı Alım (${reason.split(':')[1]})`;
  }
  if (reason.startsWith('spread_exceeds_cap:')) {
    return `Makas Sınırı Aşıldı (${reason.split(':')[1]})`;
  }
  if (reason.startsWith('net_rr_below_')) {
    return `Net R/R Yetersiz (${reason.split(':')[1] ?? ''})`;
  }
  if (reason === 'insufficient_bars_or_atr') return 'Yetersiz Bar / ATR';
  if (reason === 'zero_sized_quantity') return 'Birim Boyut = 0';
  if (reason.startsWith('ai_signal_opposing:')) {
    return `AI Ters Yön (${reason.split(':')[1]?.toUpperCase()})`;
  }
  if (reason.startsWith('ai_gate_downgraded:')) {
    return `AI Güvenilirlik İndirgemesi (${reason.split(':')[1]})`;
  }
  return reason;
}

function setupLabel(setup: string): string {
  switch (setup) {
    case 'trend_pullback':
      return 'Trend Geri Çekilme';
    case 'momentum_breakout':
      return 'Hacimli Kırılım';
    case 'uptrend_extended':
      return 'Yükseliş (Uzamış)';
    case 'oversold_watch':
      return 'Aşırı Satım İzleme';
    default:
      return 'Kurulum Yok';
  }
}

const AutonomousTerminalPage: React.FC = () => {
  const [snapshot, setSnapshot] = useState<ScannerSnapshotResponse | null>(null);
  const [liveTicks, setLiveTicks] = useState<Record<string, LiveCryptoTickItem>>({});
  const [wsConnected, setWsConnected] = useState<boolean>(false);
  const [wsStreaming, setWsStreaming] = useState<boolean>(true);
  const [wsMessages, setWsMessages] = useState<number>(0);
  const [transportLabel, setTransportLabel] = useState<string>('idle');

  const [maxSpreadBps, setMaxSpreadBps] = useState<number>(15);
  const [minRewardRisk, setMinRewardRisk] = useState<number>(1.5);
  const [activeTab, setActiveTab] = useState<FilterTab>('ALL');
  const [query, setQuery] = useState<string>('');

  const [loading, setLoading] = useState<boolean>(true);
  const [scanning, setScanning] = useState<boolean>(false);
  const [error, setError] = useState<ParsedApiError | null>(null);
  const [paperNotice, setPaperNotice] = useState<string | null>(null);
  const [pendingPaperCandidate, setPendingPaperCandidate] = useState<ScannerCandidateItem | null>(null);
  const [submittingPaper, setSubmittingPaper] = useState<boolean>(false);

  const wsRef = useRef<WebSocket | null>(null);
  const reconnectTimerRef = useRef<number | null>(null);

  const loadSnapshot = useCallback(
    async (silent = false) => {
      if (!silent) setLoading(true);
      setError(null);
      try {
        const data = await liveScannerApi.getSnapshot({
          refreshCrypto: true,
          maxSpreadBps,
          minRewardRisk,
        });
        setSnapshot(data);
        setTransportLabel(data.scanner_meta.transport_status);
        setWsMessages(data.scanner_meta.total_ws_messages);
        const tickMap: Record<string, LiveCryptoTickItem> = {};
        for (const t of data.crypto_live || []) {
          tickMap[t.symbol] = t;
        }
        setLiveTicks((prev) => ({ ...prev, ...tickMap }));
      } catch (err) {
        setError(getParsedApiError(err));
      } finally {
        if (!silent) setLoading(false);
      }
    },
    [maxSpreadBps, minRewardRisk],
  );

  useEffect(() => {
    void loadSnapshot(false);
  }, [loadSnapshot]);

  // Connect live WebSocket stream for 24/7 sub-second/1s crypto bookTicker updates
  useEffect(() => {
    if (!wsStreaming) {
      if (wsRef.current) {
        wsRef.current.close();
        wsRef.current = null;
      }
      setWsConnected(false);
      return undefined;
    }

    let disposed = false;

    const connectWs = () => {
      if (disposed) return;
      try {
        const ws = new WebSocket(buildScannerWsUrl());
        wsRef.current = ws;

        ws.onopen = () => {
          if (!disposed) {
            setWsConnected(true);
          }
        };

        ws.onmessage = (event) => {
          if (disposed) return;
          try {
            const frame = JSON.parse(String(event.data)) as WsCryptoTickFrame;
            if (frame && Array.isArray(frame.ticks)) {
              setTransportLabel(frame.transport_status || 'ws_connected');
              setWsMessages(frame.total_ws_messages || 0);
              setLiveTicks((prev) => {
                const next = { ...prev };
                for (const item of frame.ticks) {
                  next[item.symbol] = item;
                }
                return next;
              });
            }
          } catch {
            // ignore malformed frame
          }
        };

        ws.onclose = () => {
          setWsConnected(false);
          if (!disposed) {
            reconnectTimerRef.current = window.setTimeout(connectWs, 3500);
          }
        };

        ws.onerror = () => {
          ws.close();
        };
      } catch {
        setWsConnected(false);
      }
    };

    connectWs();

    return () => {
      disposed = true;
      if (reconnectTimerRef.current != null) {
        window.clearTimeout(reconnectTimerRef.current);
      }
      if (wsRef.current) {
        wsRef.current.close();
        wsRef.current = null;
      }
    };
  }, [wsStreaming]);

  const handleManualScan = async () => {
    setScanning(true);
    setError(null);
    try {
      const res = await liveScannerApi.triggerScan({
        refresh_crypto: true,
        max_spread_bps: maxSpreadBps,
        min_reward_risk: minRewardRisk,
      });
      setSnapshot(res);
      setTransportLabel(res.scanner_meta.transport_status);
      const tickMap: Record<string, LiveCryptoTickItem> = {};
      for (const t of res.crypto_live || []) {
        tickMap[t.symbol] = t;
      }
      setLiveTicks((prev) => ({ ...prev, ...tickMap }));
    } catch (err) {
      setError(getParsedApiError(err));
    } finally {
      setScanning(false);
    }
  };

  const handleConfirmPaperOrder = async () => {
    if (!pendingPaperCandidate) return;
    setSubmittingPaper(true);
    setPaperNotice(null);
    try {
      const c = pendingPaperCandidate;
      const qty = Math.max(1, Math.floor(c.sizing.quantity || 1));
      const trade = await paperTradingApi.placeManualOrder({
        stock_code: c.symbol,
        action: 'buy',
        quantity: qty,
        price: c.price ?? undefined,
        stop_loss: c.sizing.stop_loss ?? undefined,
        take_profit: c.sizing.take_profit ?? undefined,
        market: c.market === 'tr' ? 'tr' : 'us',
      });
      setPaperNotice(
        `Sanal emir kaydedildi: ${trade.stock_code} · ${trade.quantity} adet @ ${fmtNum(trade.price)} (ZK: ${fmtNum(trade.stop_loss)} / KA: ${fmtNum(trade.take_profit)})`,
      );
      setPendingPaperCandidate(null);
      await loadSnapshot(true);
    } catch (err) {
      setError(getParsedApiError(err));
      setPendingPaperCandidate(null);
    } finally {
      setSubmittingPaper(false);
    }
  };

  const mergedCandidates = useMemo<ScannerCandidateItem[]>(() => {
    if (!snapshot) return [];
    return snapshot.candidates.map((item) => {
      if (item.market === 'crypto' && liveTicks[item.symbol]) {
        const t = liveTicks[item.symbol];
        return {
          ...item,
          price: t.last_price,
          spread_bps: t.spread_bps,
          pct_chg: t.change_24h_pct ?? item.pct_chg,
        };
      }
      return item;
    });
  }, [snapshot, liveTicks]);

  const filteredRows = useMemo(() => {
    const q = query.trim().toUpperCase();
    return mergedCandidates.filter((c) => {
      if (activeTab === 'PASS' && c.verdict !== 'PASS') return false;
      if (activeTab === 'FILTERED' && c.verdict !== 'FILTERED') return false;
      if (activeTab === 'CRYPTO' && c.market !== 'crypto') return false;
      if (activeTab === 'TR' && c.market !== 'tr') return false;
      if (activeTab === 'US' && c.market !== 'us') return false;
      if (q && !c.symbol.toUpperCase().includes(q)) return false;
      return true;
    });
  }, [mergedCandidates, activeTab, query]);

  const cryptoStripList = useMemo(() => {
    const ordered = snapshot?.crypto_live?.map((t) => liveTicks[t.symbol] || t) || Object.values(liveTicks);
    return ordered;
  }, [snapshot, liveTicks]);

  const topRejections = useMemo(() => {
    if (!snapshot?.filter_reason_summary) return [];
    return Object.entries(snapshot.filter_reason_summary)
      .sort((a, b) => b[1] - a[1])
      .slice(0, 6);
  }, [snapshot]);

  const counts = snapshot?.stage_counts;
  const locks = snapshot?.safety_locks;
  const gates = snapshot?.proof_gates;
  const regimes = snapshot?.scanner_meta.regimes;

  return (
    <AppPage>
      <PageHeader
        title="Canlı Kural Tarayıcı & 6 Aşamalı Otonom Terminal"
        description="Sıfır LLM gecikmeli WebSocket / deterministik tarama, şeffaf eleme nedenleri (FILTERED), muhafazakâr ATR boyutlandırma (≤%15 tavan) ve kanıt kapısı denetimi."
        actions={(
          <div className="flex flex-wrap items-center gap-2">
            <Badge variant={wsConnected ? 'success' : 'warning'} glow={wsConnected}>
              <span className="inline-flex items-center gap-1.5 font-mono text-xs">
                <Radio className="h-3.5 w-3.5" />
                {wsConnected ? `WS CANLI (${transportLabel})` : `YEDEK (${transportLabel})`} · #{wsMessages}
              </span>
            </Badge>
            <Button
              variant="secondary"
              size="sm"
              onClick={() => setWsStreaming((prev) => !prev)}
            >
              {wsStreaming ? <Pause className="mr-1.5 h-3.5 w-3.5" /> : <Play className="mr-1.5 h-3.5 w-3.5" />}
              {wsStreaming ? 'Akışı Duraklat' : 'Akışı Başlat'}
            </Button>
            <Button
              variant="primary"
              size="sm"
              onClick={() => void handleManualScan()}
              disabled={scanning || loading}
            >
              <RefreshCw className={cn('mr-1.5 h-3.5 w-3.5', (scanning || loading) && 'animate-spin')} />
              {scanning ? 'Taranıyor...' : 'Deterministik Tara (0 LLM)'}
            </Button>
          </div>
        )}
      />

      {error ? <ApiErrorAlert error={error} /> : null}

      {paperNotice ? (
        <div className="rounded-xl border border-emerald-500/40 bg-emerald-500/10 px-4 py-3 text-xs text-emerald-300">
          {paperNotice}
        </div>
      ) : null}

      {/* 6-Stage Autonomous Pipeline Ribbon */}
      <div className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-6">
        <Card className="border-cyan-500/30 bg-card/80 p-3.5">
          <div className="flex items-center justify-between text-xs text-secondary-text">
            <span className="font-mono uppercase tracking-wider">1. SCANNER</span>
            <Zap className="h-4 w-4 text-cyan-400" />
          </div>
          <p className="mt-1.5 font-mono text-xl font-bold text-foreground">
            {counts ? counts.scanned_total : '--'}
          </p>
          <p className="mt-0.5 text-[11px] text-secondary-text">
            {counts ? `${counts.crypto_stream_count} WS kripto + ${counts.watchlist_count} izleme` : 'Yükleniyor'}
          </p>
        </Card>

        <Card className="border-amber-500/30 bg-card/80 p-3.5">
          <div className="flex items-center justify-between text-xs text-secondary-text">
            <span className="font-mono uppercase tracking-wider">2. GATE FILTER</span>
            <Filter className="h-4 w-4 text-amber-400" />
          </div>
          <p className="mt-1.5 font-mono text-xl font-bold text-foreground">
            <span className="text-emerald-400">{counts?.passed_count ?? 0}</span>
            <span className="mx-1 text-secondary-text">/</span>
            <span className="text-amber-400">{counts?.filtered_count ?? 0} elendi</span>
          </p>
          <p className="mt-0.5 text-[11px] text-secondary-text">
            Fail-closed rejim + MA20 + R/R kapısı
          </p>
        </Card>

        <Card className="border-indigo-500/30 bg-card/80 p-3.5">
          <div className="flex items-center justify-between text-xs text-secondary-text">
            <span className="font-mono uppercase tracking-wider">3. ATR SIZER</span>
            <Scale className="h-4 w-4 text-indigo-400" />
          </div>
          <p className="mt-1.5 font-mono text-xl font-bold text-foreground">
            %{locks?.risk_per_trade_pct ?? 1} risk · ≤%{locks?.max_position_pct_cap ?? 15}
          </p>
          <p className="mt-0.5 text-[11px] text-secondary-text">
            2×ATR stop, 3×ATR hedef, komisyon düşülmüş
          </p>
        </Card>

        <Card className="border-emerald-500/30 bg-card/80 p-3.5">
          <div className="flex items-center justify-between text-xs text-secondary-text">
            <span className="font-mono uppercase tracking-wider">4. EXECUTOR</span>
            <Lock className="h-4 w-4 text-emerald-400" />
          </div>
          <p className="mt-1.5 font-mono text-sm font-bold text-emerald-400">
            {locks?.live_orders_blocked !== false ? 'SANAL / KİLİTLİ' : 'CANLI AÇIK'}
          </p>
          <p className="mt-0.5 text-[11px] text-secondary-text">
            Makas sınırı ≤{maxSpreadBps} bps · Net R/R ≥{minRewardRisk}
          </p>
        </Card>

        <Card className="border-purple-500/30 bg-card/80 p-3.5">
          <div className="flex items-center justify-between text-xs text-secondary-text">
            <span className="font-mono uppercase tracking-wider">5. LOGGER</span>
            <ScrollText className="h-4 w-4 text-purple-400" />
          </div>
          <p className="mt-1.5 font-mono text-xl font-bold text-foreground">
            {counts?.audit_log_count ?? 0} kayıt
          </p>
          <p className="mt-0.5 text-[11px] text-secondary-text">
            Tarayıcı + AI kapısı + broker_audit.jsonl
          </p>
        </Card>

        <Card className="border-sky-500/30 bg-card/80 p-3.5">
          <div className="flex items-center justify-between text-xs text-secondary-text">
            <span className="font-mono uppercase tracking-wider">6. PROOF GATE</span>
            <ShieldCheck className="h-4 w-4 text-sky-400" />
          </div>
          <p className="mt-1.5 font-mono text-sm font-bold text-foreground">
            Sinyal {gates?.prospective_signals.directional_completed ?? 0}/30 · İleri {gates?.frozen_forward_120d?.[0]?.forward_days ?? 0}/120g
          </p>
          <p className="mt-0.5 text-[11px] text-secondary-text">
            %80 doğruluk kanıtlanmadan gerçek emir yok
          </p>
        </Card>
      </div>

      {/* Live 24/7 Binance Spot WebSocket Strip */}
      <Card className="p-4">
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <Terminal className="h-4 w-4 text-cyan-400" />
            <h2 className="font-mono text-xs font-semibold uppercase tracking-wider text-foreground">
              24/7 Canlı Kripto Akışı (Binance Spot bookTicker + miniTicker)
            </h2>
          </div>
          <div className="flex flex-wrap items-center gap-2 text-xs">
            <Badge variant={regimes?.us_spy_ok ? 'success' : 'warning'}>
              SPY Rejim: {regimes?.us_spy_ok ? 'RISK-ON' : 'RISK-OFF'} ({fmtNum(regimes?.spy_close)})
            </Badge>
            <Badge variant={regimes?.tr_xu100_ok ? 'success' : 'warning'}>
              XU100 Rejim: {regimes?.tr_xu100_ok ? 'RISK-ON' : 'RISK-OFF'} ({fmtNum(regimes?.xu100_close)})
            </Badge>
            <Badge variant={regimes?.crypto_btc_ok ? 'success' : 'warning'}>
              BTC Rejim: {regimes?.crypto_btc_ok ? 'RISK-ON' : 'RISK-OFF'} ({fmtNum(regimes?.btcusdt_close)})
            </Badge>
          </div>
        </div>

        {cryptoStripList.length === 0 ? (
          <p className="text-xs text-secondary-text">Canlı kripto kotasyonu bekleniyor...</p>
        ) : (
          <div className="grid grid-cols-2 gap-2.5 sm:grid-cols-4 xl:grid-cols-8">
            {cryptoStripList.map((t) => {
              const chg = t.change_24h_pct ?? 0;
              const digits = t.last_price < 10 ? 4 : 2;
              return (
                <div
                  key={t.symbol}
                  className="rounded-xl border border-border/60 bg-background/60 p-2.5 font-mono transition-colors hover:border-cyan-500/40"
                >
                  <div className="flex items-center justify-between text-[11px]">
                    <span className="font-semibold text-foreground">{t.symbol.replace('USDT', '')}</span>
                    <span className={cn(chg >= 0 ? 'text-emerald-400' : 'text-rose-400')}>
                      {fmtPct(t.change_24h_pct)}
                    </span>
                  </div>
                  <p className="mt-1 text-sm font-bold text-foreground">
                    {fmtNum(t.last_price, digits)}
                  </p>
                  <div className="mt-1 flex items-center justify-between text-[10px] text-secondary-text">
                    <span>Makas: {fmtNum(t.spread_bps, 1)} bps</span>
                    <span>#{t.tick_count}</span>
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </Card>

      {/* Main Workspace: Left Candidates & Filter Table | Right Proof Gate & Audit Log */}
      <div className="grid grid-cols-1 gap-4 xl:grid-cols-12">
        <div className="space-y-4 xl:col-span-8">
          <Card className="p-4">
            {/* Threshold Controls & Filter Tabs */}
            <div className="flex flex-col gap-3 border-b border-border/60 pb-3 lg:flex-row lg:items-center lg:justify-between">
              <div className="flex flex-wrap items-center gap-1.5">
                {(
                  [
                    ['ALL', `Tümü (${mergedCandidates.length})`],
                    ['PASS', `Geçenler (${mergedCandidates.filter((c) => c.verdict === 'PASS').length})`],
                    ['FILTERED', `Elenenler (${mergedCandidates.filter((c) => c.verdict === 'FILTERED').length})`],
                    ['CRYPTO', 'Kripto'],
                    ['TR', 'BIST (.IS)'],
                    ['US', 'ABD'],
                  ] as Array<[FilterTab, string]>
                ).map(([tabId, label]) => (
                  <button
                    key={tabId}
                    type="button"
                    onClick={() => setActiveTab(tabId)}
                    className={cn(
                      'rounded-lg px-2.5 py-1.5 text-xs font-medium transition-colors',
                      activeTab === tabId
                        ? 'bg-primary text-primary-foreground'
                        : 'bg-hover/60 text-secondary-text hover:text-foreground',
                    )}
                  >
                    {label}
                  </button>
                ))}
              </div>

              <div className="flex flex-wrap items-center gap-2 text-xs">
                <label className="flex items-center gap-1.5 text-secondary-text">
                  <span>Maks Makas (bps):</span>
                  <input
                    type="number"
                    min={1}
                    max={100}
                    step={1}
                    value={maxSpreadBps}
                    onChange={(e) => setMaxSpreadBps(Math.max(1, Number(e.target.value) || 15))}
                    className="w-16 rounded-lg border border-border bg-background px-2 py-1 font-mono text-xs text-foreground"
                  />
                </label>
                <label className="flex items-center gap-1.5 text-secondary-text">
                  <span>Min R/R:</span>
                  <input
                    type="number"
                    min={1}
                    max={4}
                    step={0.1}
                    value={minRewardRisk}
                    onChange={(e) => setMinRewardRisk(Math.max(1, Number(e.target.value) || 1.5))}
                    className="w-16 rounded-lg border border-border bg-background px-2 py-1 font-mono text-xs text-foreground"
                  />
                </label>
                <input
                  type="text"
                  placeholder="Sembol ara..."
                  value={query}
                  onChange={(e) => setQuery(e.target.value)}
                  className="w-28 rounded-lg border border-border bg-background px-2.5 py-1 text-xs text-foreground"
                />
              </div>
            </div>

            {/* Top Rejection Reasons Bar */}
            {topRejections.length > 0 ? (
              <div className="mt-3 flex flex-wrap items-center gap-1.5 text-[11px]">
                <span className="text-secondary-text">En sık eleme nedenleri:</span>
                {topRejections.map(([reasonKey, count]) => (
                  <span
                    key={reasonKey}
                    className="rounded-md border border-amber-500/30 bg-amber-500/10 px-2 py-0.5 font-mono text-amber-300"
                  >
                    {humanizeReason(reasonKey)}: {count}
                  </span>
                ))}
              </div>
            ) : null}

            {/* Candidate Table */}
            <div className="mt-3 overflow-x-auto">
              {filteredRows.length === 0 ? (
                <EmptyState
                  title="Eşleşen sembol bulunamadı"
                  description="Filtre sekmesini değiştirin veya tüm sembolleri görüntüleyin."
                />
              ) : (
                <table className="w-full min-w-[820px] text-left text-xs">
                  <thead>
                    <tr className="border-b border-border/60 font-mono text-[11px] uppercase text-secondary-text">
                      <th className="py-2 pr-3">Sembol</th>
                      <th className="py-2 pr-3">Fiyat / Değişim</th>
                      <th className="py-2 pr-3">Teknik (MA / RSI / BIAS)</th>
                      <th className="py-2 pr-3">Karar & Eleme Nedenleri</th>
                      <th className="py-2 pr-3">ATR Boyut (≤%15)</th>
                      <th className="py-2 text-right">Sanal İcra</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-border/40">
                    {filteredRows.map((row) => {
                      const digits = (row.price ?? 100) < 10 ? 4 : 2;
                      const isPass = row.verdict === 'PASS';
                      return (
                        <tr key={`${row.market}-${row.symbol}`} className="hover:bg-hover/30">
                          <td className="py-2.5 pr-3 align-top">
                            <div className="flex items-center gap-1.5">
                              <span className="font-mono font-semibold text-foreground">{row.symbol}</span>
                              <Badge variant="default">{row.market.toUpperCase()}</Badge>
                            </div>
                            <p className="mt-0.5 text-[11px] text-secondary-text">{setupLabel(row.setup)}</p>
                          </td>

                          <td className="py-2.5 pr-3 align-top font-mono">
                            <div className="font-semibold text-foreground">
                              {fmtNum(row.price, digits)} <span className="text-[10px] text-secondary-text">{row.currency}</span>
                            </div>
                            <div className="flex items-center gap-2 text-[11px]">
                              <span className={cn((row.pct_chg ?? 0) >= 0 ? 'text-emerald-400' : 'text-rose-400')}>
                                {fmtPct(row.pct_chg)}
                              </span>
                              {row.spread_bps != null ? (
                                <span className="text-secondary-text">{fmtNum(row.spread_bps, 1)} bps</span>
                              ) : null}
                            </div>
                          </td>

                          <td className="py-2.5 pr-3 align-top font-mono text-[11px]">
                            <div>
                              MA20: {fmtNum(row.ma20, digits)} · RSI: {fmtNum(row.rsi14, 1)}
                            </div>
                            <div className="text-secondary-text">
                              BIAS5: {fmtPct(row.bias_ma5_pct)} · ATR: {fmtPct(row.atr_pct, false)}
                            </div>
                          </td>

                          <td className="py-2.5 pr-3 align-top">
                            <div className="flex flex-wrap items-center gap-1.5">
                              {isPass ? (
                                <Badge variant="success" glow>
                                  <CheckCircle2 className="mr-1 inline h-3 w-3" />
                                  GEÇTİ (Skor {row.score})
                                </Badge>
                              ) : (
                                <Badge variant="warning">ELENDİ ({row.filter_reasons.length})</Badge>
                              )}
                              {row.ai_signal?.action ? (
                                <Badge variant="info">AI: {row.ai_signal.action.toUpperCase()}</Badge>
                              ) : null}
                            </div>
                            {row.filter_reasons.length > 0 ? (
                              <div className="mt-1 flex flex-wrap gap-1">
                                {row.filter_reasons.slice(0, 3).map((r) => (
                                  <span
                                    key={r}
                                    className="rounded bg-hover px-1.5 py-0.5 text-[10px] text-secondary-text"
                                  >
                                    {humanizeReason(r)}
                                  </span>
                                ))}
                              </div>
                            ) : null}
                          </td>

                          <td className="py-2.5 pr-3 align-top font-mono text-[11px]">
                            <div className="text-foreground">
                              Pay: %{fmtNum(row.sizing.position_pct, 1)} · R/R: {fmtNum(row.sizing.reward_risk_ratio, 2)}
                            </div>
                            <div className="text-secondary-text">
                              ZK: {fmtNum(row.sizing.stop_loss, digits)} · KA: {fmtNum(row.sizing.take_profit, digits)}
                            </div>
                          </td>

                          <td className="py-2.5 text-right align-top">
                            {isPass && row.market !== 'crypto' ? (
                              <Button
                                size="sm"
                                variant="secondary"
                                onClick={() => setPendingPaperCandidate(row)}
                              >
                                <TrendingUp className="mr-1 h-3.5 w-3.5" />
                                Sanal Al
                              </Button>
                            ) : (
                              <span className="font-mono text-[11px] text-secondary-text">
                                {isPass ? 'Testnet Önizleme' : 'Kilitli'}
                              </span>
                            )}
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              )}
            </div>
          </Card>
        </div>

        {/* Right Rail: Proof Gates, Safety Locks & Live Audit Logger */}
        <div className="space-y-4 xl:col-span-4">
          <Card className="p-4">
            <div className="flex items-center gap-2 border-b border-border/60 pb-2.5">
              <ShieldAlert className="h-4 w-4 text-emerald-400" />
              <h3 className="font-mono text-xs font-semibold uppercase tracking-wider text-foreground">
                Güvenlik Kilitleri & Kanıt Kapısı
              </h3>
            </div>

            <div className="mt-3 space-y-2.5 text-xs">
              <div className="flex items-center justify-between">
                <span className="text-secondary-text">Canlı Aracı Kurum Emir Kilidi</span>
                <Badge variant={locks?.live_orders_blocked !== false ? 'success' : 'danger'}>
                  {locks?.live_orders_blocked !== false ? 'AKTİF (Paper/Testnet)' : 'DİKKAT: AÇIK'}
                </Badge>
              </div>
              <div className="flex items-center justify-between">
                <span className="text-secondary-text">AI Güvenilirlik Kapısı</span>
                <Badge variant={locks?.signal_reliability_gate_enabled ? 'success' : 'warning'}>
                  {locks?.signal_reliability_gate_enabled ? 'AÇIK (Fail-Closed)' : 'KAPALI'}
                </Badge>
              </div>
              <div className="flex items-center justify-between">
                <span className="text-secondary-text">İleri Sinyal Örneklemi (Hedef %80)</span>
                <span className="font-mono font-semibold text-foreground">
                  {gates?.prospective_signals.directional_completed ?? 0} / {gates?.prospective_signals.min_required_samples ?? 30}
                  {gates?.prospective_signals.hit_rate_pct != null
                    ? ` (%${fmtNum(gates.prospective_signals.hit_rate_pct, 1)})`
                    : ''}
                </span>
              </div>
            </div>

            {/* Walk-Forward Multi-Universe Verdicts */}
            {gates?.walkforward_oos && gates.walkforward_oos.length > 0 ? (
              <div className="mt-4 border-t border-border/60 pt-3">
                <p className="mb-2 font-mono text-[11px] font-semibold uppercase text-secondary-text">
                  2022–2026 Walk-Forward (%80 Kabul Kapısı)
                </p>
                <div className="space-y-1.5">
                  {gates.walkforward_oos.map((wf) => (
                    <div
                      key={wf.universe}
                      className="flex items-center justify-between rounded-lg bg-background/60 px-2.5 py-1.5 text-[11px]"
                    >
                      <span className="font-mono font-medium text-foreground">
                        {wf.universe} ({wf.benchmark})
                      </span>
                      <div className="flex items-center gap-2 font-mono">
                        <span className="text-secondary-text">
                          %{fmtNum(wf.precision_10d_pct, 1)} · PF {fmtNum(wf.profit_factor_net, 2)}
                        </span>
                        <Badge variant={wf.verdict === 'PASS' ? 'success' : 'warning'}>
                          {wf.verdict}
                        </Badge>
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            ) : null}

            {/* Frozen 120d Strategy Gate */}
            {gates?.frozen_forward_120d && gates.frozen_forward_120d.length > 0 ? (
              <div className="mt-4 border-t border-border/60 pt-3">
                <p className="mb-2 font-mono text-[11px] font-semibold uppercase text-secondary-text">
                  Dondurulmuş Kantitatif Portföy (120g İleri Sınav)
                </p>
                <div className="space-y-1.5">
                  {gates.frozen_forward_120d.map((fw) => (
                    <div
                      key={fw.strategy_key || fw.label}
                      className="flex items-center justify-between rounded-lg bg-background/60 px-2.5 py-1.5 text-[11px]"
                    >
                      <span className="truncate pr-2 text-foreground">{fw.label || fw.strategy_key}</span>
                      <span className="shrink-0 font-mono text-secondary-text">
                        {fw.forward_days}/{fw.min_trading_days}g ({fmtPct(fw.forward_return_pct)})
                      </span>
                    </div>
                  ))}
                </div>
              </div>
            ) : null}
          </Card>

          {/* Live Structured Event & Audit Logger */}
          <Card className="p-4">
            <div className="flex items-center justify-between border-b border-border/60 pb-2.5">
              <div className="flex items-center gap-2">
                <Activity className="h-4 w-4 text-purple-400" />
                <h3 className="font-mono text-xs font-semibold uppercase tracking-wider text-foreground">
                  Canlı Denetim & Eleme Günlüğü (LOGGER)
                </h3>
              </div>
              <span className="font-mono text-[10px] text-secondary-text">log-first</span>
            </div>

            <div className="mt-3 max-h-[380px] space-y-1.5 overflow-y-auto pr-1 font-mono text-[11px]">
              {(snapshot?.recent_logs || []).length === 0 ? (
                <p className="text-secondary-text">Henüz günlük kaydı yok.</p>
              ) : (
                snapshot?.recent_logs.map((log, idx) => (
                  <div
                    key={`${log.timestamp}-${log.symbol}-${idx}`}
                    className="rounded-lg border border-border/40 bg-background/50 px-2.5 py-1.5"
                  >
                    <div className="flex items-center justify-between text-[10px] text-secondary-text">
                      <span
                        className={cn(
                          'font-semibold',
                          log.level === 'warning'
                            ? 'text-amber-400'
                            : log.level === 'error'
                              ? 'text-rose-400'
                              : 'text-cyan-400',
                        )}
                      >
                        [{log.stage}] {log.symbol}
                      </span>
                      <span>{log.timestamp.slice(11, 19)}</span>
                    </div>
                    <p className="mt-0.5 text-foreground/90">{log.message}</p>
                  </div>
                ))
              )}
            </div>
          </Card>
        </div>
      </div>

      <ConfirmDialog
        isOpen={pendingPaperCandidate != null}
        title="Sanal Deftere (Paper) Emir Kaydet"
        message={
          pendingPaperCandidate
            ? `${pendingPaperCandidate.symbol} için muhafazakâr ATR boyutlandırmasıyla (${Math.max(1, Math.floor(pendingPaperCandidate.sizing.quantity || 1))} adet @ ${fmtNum(pendingPaperCandidate.price)}, Zarar Kes: ${fmtNum(pendingPaperCandidate.sizing.stop_loss)}, Kâr Al: ${fmtNum(pendingPaperCandidate.sizing.take_profit)}) sanal alım kaydı oluşturulsun mu? Gerçek aracı kurum emri gönderilmez.`
            : ''
        }
        confirmText={submittingPaper ? 'Kaydediliyor...' : 'Sanal Emir Oluştur'}
        cancelText="İptal"
        onConfirm={() => void handleConfirmPaperOrder()}
        onCancel={() => setPendingPaperCandidate(null)}
      />
    </AppPage>
  );
};

export default AutonomousTerminalPage;
