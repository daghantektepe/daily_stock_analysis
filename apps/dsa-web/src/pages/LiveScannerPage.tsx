import type React from 'react';
import { useCallback, useEffect, useMemo, useState } from 'react';
import { Activity, Lock, Radar, RefreshCw, ShieldAlert } from 'lucide-react';
import { CartesianGrid, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { getParsedApiError, type ParsedApiError } from '../api/error';
import {
  scannerApi,
  type ScannerEvent,
  type ScannerProofGates,
  type ScannerRow,
  type ScannerTerminalResponse,
} from '../api/scanner';
import { ApiErrorAlert, AppPage, Badge, Button, PageHeader, SectionCard, StatCard } from '../components/common';

const POLL_MS = 10_000;

const DECISION_META: Record<string, { label: string; variant: 'success' | 'danger' | 'default' | 'warning' | 'info' }> = {
  buy: { label: 'SANAL ALIŞ', variant: 'success' },
  sell: { label: 'SANAL SATIŞ', variant: 'danger' },
  hold: { label: 'BEKLE', variant: 'default' },
  blocked: { label: 'ENGELLENDİ', variant: 'warning' },
  skip: { label: 'ELENDİ', variant: 'info' },
};

const EVENT_TONE: Record<string, string> = {
  trade: 'text-emerald-300',
  kill_switch: 'text-rose-300',
  error: 'text-rose-300',
  observation: 'text-amber-300',
  observation_result: 'text-amber-200',
  decision: 'text-secondary-text',
};

const EVENT_TAG: Record<string, string> = {
  trade: 'İŞLEM',
  kill_switch: 'SİGORTA',
  error: 'HATA',
  observation: 'GÖZLEM',
  observation_result: 'SONUÇ',
  decision: 'KARAR',
};

const fmtNum = (value?: number | null, digits = 2): string =>
  value === null || value === undefined ? '—' : value.toLocaleString('tr-TR', { maximumFractionDigits: digits, minimumFractionDigits: digits });

const fmtPct = (value?: number | null): string =>
  value === null || value === undefined ? '—' : `${value >= 0 ? '+' : ''}${value.toFixed(2)}%`;

const fmtPrice = (value?: number | null): string => {
  if (value === null || value === undefined) return '—';
  return value >= 100 ? fmtNum(value, 2) : fmtNum(value, value >= 1 ? 4 : 6);
};

const STAGE1_STATUS: Record<string, { label: string; variant: 'success' | 'danger' | 'default' | 'warning' | 'info' }> = {
  not_started: { label: 'Başlamadı', variant: 'default' },
  collecting: { label: 'Ölçülüyor', variant: 'info' },
  waiting_fills: { label: 'Süre doldu, dolum bekleniyor', variant: 'warning' },
  fail_cost: { label: 'Maliyet sınırı aşıldı', variant: 'danger' },
  pass: { label: 'Geçti · karar sizde', variant: 'success' },
};

// Filter reasons carry live numbers ("geniş fiyat farkı 22.1 bps"); group by the text before the first number.
const filterBucket = (reason: string): string => reason.split(/[\d(:]/)[0].trim() || reason;

const ProofGatesCard: React.FC<{ gates: ScannerProofGates }> = ({ gates }) => {
  const stage1 = gates.scanner_stage1;
  const stage1Meta = STAGE1_STATUS[stage1?.status ?? 'not_started'] ?? STAGE1_STATUS.not_started;
  const forward = gates.frozen_forward ?? [];
  const walkforward = gates.walkforward_oos ?? [];
  return (
    <SectionCard title="Gerçek paraya giden kapılar" subtitle="Yalnızca okunur · hiçbir kapı kendiliğinden açılmaz">
      <div className="grid grid-cols-1 gap-3 lg:grid-cols-3" data-testid="scanner-proof-gates">
        <div className="rounded-lg border border-border/50 bg-background/40 px-3 py-2">
          <div className="flex items-center justify-between gap-2">
            <p className="text-xs font-semibold text-foreground">Aşama 1 · Tarayıcı canlı sanal</p>
            <Badge variant={stage1Meta.variant} size="sm">{stage1Meta.label}</Badge>
          </div>
          <p className="mt-1 font-mono text-[11px] text-secondary-text" data-testid="scanner-stage1-progress">
            {stage1?.days_running ?? 0}/{stage1?.min_days ?? 60} gün · {stage1?.fills ?? 0}/{stage1?.min_fills ?? 10} dolum · maliyet{' '}
            {stage1?.avg_cost_bps === null || stage1?.avg_cost_bps === undefined ? '—' : `${stage1.avg_cost_bps.toFixed(1)} bps`} /
            sınır {stage1?.max_cost_bps ?? 15} bps
          </p>
          <p className="mt-1 text-[11px] text-secondary-text">Sonraki adım: Binance Testnet aynası (onayınızla).</p>
        </div>
        <div className="rounded-lg border border-border/50 bg-background/40 px-3 py-2">
          <p className="text-xs font-semibold text-foreground">Hisse · dondurulmuş stratejiler (120 gün)</p>
          {forward.length === 0 ? (
            <p className="mt-1 text-[11px] text-secondary-text">Dondurulmuş strateji kaydı yok.</p>
          ) : (
            <ul className="mt-1 space-y-0.5">
              {forward.map((fw) => (
                <li key={fw.strategy_key} className="font-mono text-[11px] text-secondary-text">
                  <span className="text-foreground">{fw.strategy_key}</span> {fw.forward_days}/{fw.min_trading_days} gün ·{' '}
                  {fmtPct(fw.forward_return_pct)} · {fw.fingerprint ?? '—'}
                </li>
              ))}
            </ul>
          )}
          <p className="mt-1 text-[11px] text-secondary-text">Kesin karar günlük adımdaki ileri sınav raporunda.</p>
        </div>
        <div className="rounded-lg border border-border/50 bg-background/40 px-3 py-2">
          <p className="text-xs font-semibold text-foreground">AI sinyalleri · walk-forward (örneklem dışı)</p>
          {walkforward.length === 0 ? (
            <p className="mt-1 text-[11px] text-secondary-text">
              Sonuç dosyası yok: <code>scripts/run_signal_walkforward.py</code> çalıştırılmadı.
            </p>
          ) : (
            <ul className="mt-1 space-y-0.5">
              {walkforward.map((wf) => (
                <li key={wf.universe} className="font-mono text-[11px] text-secondary-text">
                  <span className="text-foreground">{wf.universe}</span> {wf.verdict} · n={wf.directional_samples} · isabet{' '}
                  {wf.precision_10d_pct === null || wf.precision_10d_pct === undefined ? '—' : `%${wf.precision_10d_pct}`}
                </li>
              ))}
            </ul>
          )}
        </div>
      </div>
    </SectionCard>
  );
};

const PipelineStage: React.FC<{ label: string; value?: number; hint: string; tone?: string }> = ({ label, value, hint, tone }) => (
  <div className="min-w-[120px] flex-1 rounded-xl border border-border/60 bg-background/50 px-3 py-2.5">
    <p className="font-mono text-[10px] uppercase tracking-wider text-secondary-text">{label}</p>
    <p className={`mt-0.5 font-mono text-2xl font-bold ${tone ?? 'text-foreground'}`}>{value ?? 0}</p>
    <p className="text-[10px] leading-snug text-secondary-text">{hint}</p>
  </div>
);

const EventLine: React.FC<{ event: ScannerEvent }> = ({ event }) => (
  <li className="flex gap-2 font-mono text-[11px] leading-relaxed">
    <span className="shrink-0 text-secondary-text/70">{event.ts.slice(5, 19).replace('T', ' ')}</span>
    <span className={`w-16 shrink-0 font-semibold ${EVENT_TONE[event.kind] ?? 'text-secondary-text'}`}>
      {EVENT_TAG[event.kind] ?? event.kind.toUpperCase()}
    </span>
    <span className={EVENT_TONE[event.kind] ?? 'text-foreground'}>{event.message}</span>
  </li>
);

const RowLine: React.FC<{ row: ScannerRow }> = ({ row }) => {
  const meta = DECISION_META[row.decision] ?? DECISION_META.hold;
  return (
    <tr className="border-t border-border/40" data-testid={`scanner-row-${row.asset}`}>
      <td className="py-2 pr-2">
        <div className="font-mono text-xs font-semibold text-foreground">{row.asset}</div>
        <div className="text-[10px] text-secondary-text">{row.tradable ? 'işlem evreni' : 'yalnız izleme'}</div>
      </td>
      <td className="px-2 py-2 text-right font-mono text-xs text-foreground">{fmtPrice(row.price)}</td>
      <td className="px-2 py-2 text-right font-mono text-xs text-secondary-text">
        {row.spread_bps === null || row.spread_bps === undefined ? '—' : row.spread_bps.toFixed(1)}
      </td>
      <td className="px-2 py-2 text-center font-mono text-[10px] text-secondary-text">{row.quote_source ?? '—'}</td>
      <td className="px-2 py-2 text-right font-mono text-xs text-foreground">
        {row.trend_weight === null || row.trend_weight === undefined ? '—' : `${Math.round(row.trend_weight * 100)}%`}
      </td>
      <td className="px-2 py-2 text-right font-mono text-xs text-foreground">
        {row.position_qty ? fmtNum(row.position_qty, 6) : '—'}
      </td>
      <td className="px-2 py-2">
        <Badge variant={meta.variant} size="sm">{meta.label}</Badge>
      </td>
      <td className="py-2 pl-2 text-[11px] text-secondary-text">{row.reason}</td>
    </tr>
  );
};

const LiveScannerPage: React.FC = () => {
  const [data, setData] = useState<ScannerTerminalResponse | null>(null);
  const [error, setError] = useState<ParsedApiError | null>(null);
  const [scanning, setScanning] = useState(false);
  const [polling, setPolling] = useState(true);

  const load = useCallback(async () => {
    try {
      setData(await scannerApi.getTerminal(200));
      setError(null);
    } catch (err) {
      setError(getParsedApiError(err));
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  useEffect(() => {
    if (!polling) return undefined;
    const timer = window.setInterval(() => {
      if (document.visibilityState === 'visible') void load();
    }, POLL_MS);
    return () => window.clearInterval(timer);
  }, [load, polling]);

  const scanNow = async () => {
    setScanning(true);
    try {
      setData(await scannerApi.scanNow());
      setError(null);
    } catch (err) {
      setError(getParsedApiError(err));
    } finally {
      setScanning(false);
    }
  };

  const interval = data?.settings?.interval_seconds ?? 60;
  const recentCycle =
    data?.seconds_since_last_cycle !== null && data?.seconds_since_last_cycle !== undefined && data.seconds_since_last_cycle <= interval * 3;
  const events = useMemo(() => [...(data?.events ?? [])].reverse(), [data]);
  const curve = useMemo(
    () => (data?.equity_curve ?? []).map((p) => ({ ...p, label: p.ts.slice(5, 16).replace('T', ' ') })),
    [data],
  );
  const locks = data?.locks ?? {};
  const filterSummary = useMemo(() => {
    const counts = new Map<string, number>();
    for (const row of data?.rows ?? []) {
      for (const reason of row.filters ?? []) {
        const key = filterBucket(reason);
        counts.set(key, (counts.get(key) ?? 0) + 1);
      }
    }
    return [...counts.entries()].sort((a, b) => b[1] - a[1]);
  }, [data]);

  return (
    <AppPage>
      <PageHeader
        eyebrow="Tarayıcı → Filtre → Boyutlama → Sanal İşlem → Kayıt → Özsermaye"
        title="Canlı Kural Tarayıcı (Kripto)"
        description="Doğrulanmış günlük trend kuralını canlı Binance fiyatlarıyla sanal olarak uygular. Her karar gerekçesiyle kaydedilir; kanıtsız kurallar yalnızca gözlenir."
        actions={(
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={() => setPolling((prev) => !prev)}
              aria-label="Otomatik yenilemeyi aç veya kapat"
              className={`inline-flex h-8 items-center gap-1.5 rounded-lg border px-2.5 text-xs transition ${
                polling ? 'border-emerald-500/40 bg-emerald-500/10 text-emerald-300' : 'border-border bg-card/70 text-secondary-text'
              }`}
            >
              <Activity className="h-3.5 w-3.5" />
              {polling ? 'Canlı 10 sn açık' : 'Canlı 10 sn kapalı'}
            </button>
            <Button variant="primary" size="sm" onClick={() => void scanNow()} isLoading={scanning} disabled={scanning}>
              <RefreshCw className="mr-1.5 h-4 w-4" />
              Şimdi tara
            </Button>
          </div>
        )}
      />

      {error ? <ApiErrorAlert error={error} /> : null}

      <div
        data-testid="scanner-lock-banner"
        className="flex flex-wrap items-center gap-x-4 gap-y-1 rounded-xl border border-emerald-500/30 bg-emerald-500/[0.06] px-4 py-2.5 text-xs text-secondary-text"
      >
        <span className="inline-flex items-center gap-1.5 font-semibold text-emerald-300">
          <Lock className="h-3.5 w-3.5" /> Mod: SANAL — gerçek emir gönderilmez
        </span>
        <span>Binance otomatik emir: {locks.binance_auto_execute ? 'AÇIK' : 'kapalı'}</span>
        <span>Binance testnet: {locks.binance_testnet === false ? 'kapalı' : 'açık'}</span>
        <span>Alpaca otomatik emir: {locks.alpaca_auto_execute ? 'AÇIK' : 'kapalı'}</span>
        <span className="ml-auto" data-testid="scanner-loop-status">
          {data?.ok
            ? recentCycle
              ? `Son tur ${Math.round(data.seconds_since_last_cycle ?? 0)} sn önce`
              : 'Sürekli tarama yok: `python scripts/live_scanner.py run` ile başlatın'
            : 'Henüz tur yok'}
        </span>
      </div>

      {!data?.ok ? (
        <SectionCard title="Tarayıcı henüz çalışmadı">
          <p className="text-sm text-secondary-text" data-testid="scanner-empty">
            {data?.message ?? 'Yükleniyor…'}
          </p>
        </SectionCard>
      ) : (
        <>
          <div className="flex flex-wrap gap-2" data-testid="scanner-pipeline">
            <PipelineStage label="Tarandı" value={data.counts.scanned} hint="canlı fiyatı alınan varlık" />
            <PipelineStage label="Filtreden geçti" value={data.counts.passed} hint="veri, fark, hacim, evren" tone="text-sky-300" />
            <PipelineStage label="Boyutlandı" value={data.counts.sized} hint="trend ağırlığı değişti" tone="text-amber-300" />
            <PipelineStage label="Sanal işlem" value={data.counts.executed} hint="alış/satış fiyatı + komisyon" tone="text-emerald-300" />
            <PipelineStage label="Gözlem" value={data.counts.observed} hint="kanıtsız kural, işlem yok" tone="text-secondary-text" />
          </div>

          <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
            <StatCard
              label="Sanal özsermaye"
              value={`${fmtNum(data.equity)} USDT`}
              hint={`${fmtPct(data.return_pct)} · BTC al-tut ${fmtPct(data.benchmark_return_pct)}`}
              tone={(data.return_pct ?? 0) >= 0 ? 'success' : 'danger'}
            />
            <StatCard
              label="Zirveden düşüş"
              value={fmtPct(data.drawdown_pct)}
              hint={data.kill_switch ? 'Kayıp sigortası DEVREDE: yeni alım yok' : 'Sigorta sınırı −%25'}
              tone={data.kill_switch ? 'danger' : 'default'}
              icon={data.kill_switch ? <ShieldAlert className="h-4 w-4 text-rose-300" /> : undefined}
            />
            <StatCard
              label="Sanal işlem"
              value={String(data.trade_count ?? 0)}
              hint={`Ort. fark ${data.avg_slippage_bps === null || data.avg_slippage_bps === undefined ? '—' : `${data.avg_slippage_bps.toFixed(1)} bps`} · komisyon ${fmtNum(data.fees_paid)} USDT`}
            />
            <StatCard
              label="Tur"
              value={String(data.cycles ?? 0)}
              hint={data.last_cycle_at ? `son: ${data.last_cycle_at.slice(0, 19).replace('T', ' ')} UTC` : '—'}
              icon={<Radar className="h-4 w-4 text-sky-300" />}
            />
          </div>

          <SectionCard title="Varlıklar ve kararlar" subtitle="Her satırın kararı ve gerekçesi bu turdan">
            <div className="overflow-x-auto">
              <table className="w-full min-w-[720px] text-left">
                <thead>
                  <tr className="font-mono text-[10px] uppercase tracking-wider text-secondary-text">
                    <th className="pb-2 pr-2">Varlık</th>
                    <th className="px-2 pb-2 text-right">Fiyat</th>
                    <th className="px-2 pb-2 text-right">Fark bps</th>
                    <th className="px-2 pb-2 text-center">Kaynak</th>
                    <th className="px-2 pb-2 text-right">Trend</th>
                    <th className="px-2 pb-2 text-right">Pozisyon</th>
                    <th className="px-2 pb-2">Karar</th>
                    <th className="pb-2 pl-2">Gerekçe</th>
                  </tr>
                </thead>
                <tbody>
                  {data.rows.map((row) => (
                    <RowLine key={row.asset} row={row} />
                  ))}
                </tbody>
              </table>
            </div>
            {filterSummary.length > 0 ? (
              <div className="mt-3 flex flex-wrap items-center gap-1.5" data-testid="scanner-filter-summary">
                <span className="text-[11px] text-secondary-text">Elenme nedenleri:</span>
                {filterSummary.map(([reason, count]) => (
                  <Badge key={reason} variant="default" size="sm">{reason} ×{count}</Badge>
                ))}
              </div>
            ) : null}
          </SectionCard>

          <div className="grid grid-cols-1 gap-3 xl:grid-cols-2">
            <SectionCard title="Olay akışı" subtitle="İşlemler, karar değişiklikleri, gözlemler ve uyarılar (en yeni üstte)">
              <ol
                data-testid="scanner-event-log"
                className="max-h-[360px] space-y-0.5 overflow-y-auto rounded-lg border border-border/50 bg-black/40 p-3"
              >
                {events.length === 0 ? (
                  <li className="font-mono text-[11px] text-secondary-text">Henüz olay yok.</li>
                ) : (
                  events.map((event, idx) => <EventLine key={`${event.ts}-${idx}`} event={event} />)
                )}
              </ol>
            </SectionCard>

            <SectionCard title="Özsermaye" subtitle="15 dakikada bir nokta · BTC al-tut ile kıyas">
              {curve.length >= 2 ? (
                <div className="h-[300px]">
                  <ResponsiveContainer width="100%" height="100%">
                    <LineChart data={curve} margin={{ top: 8, right: 12, left: 0, bottom: 0 }}>
                      <CartesianGrid strokeDasharray="3 3" stroke="rgba(148,163,184,0.15)" />
                      <XAxis dataKey="label" tick={{ fontSize: 10 }} minTickGap={40} />
                      <YAxis tick={{ fontSize: 10 }} domain={['auto', 'auto']} width={64} />
                      <Tooltip />
                      <Legend wrapperStyle={{ fontSize: 11 }} />
                      <Line type="monotone" dataKey="equity" name="Tarayıcı (sanal)" stroke="#34d399" dot={false} strokeWidth={2} />
                      <Line type="monotone" dataKey="benchmark" name="BTC al-tut" stroke="#94a3b8" dot={false} strokeDasharray="4 3" />
                    </LineChart>
                  </ResponsiveContainer>
                </div>
              ) : (
                <p className="text-sm text-secondary-text">Eğri için en az iki nokta gerekiyor (15 dakikada bir eklenir).</p>
              )}
            </SectionCard>
          </div>

          <SectionCard title="Kurallar ve kanıt" subtitle="Yalnızca doğrulanmış kural işleme girer">
            <ul className="space-y-2" data-testid="scanner-rules">
              {Object.entries(data.rules).map(([id, rule]) => {
                const stats = data.observations[id];
                return (
                  <li key={id} className="flex flex-wrap items-start gap-2 rounded-lg border border-border/50 bg-background/40 px-3 py-2">
                    <Badge variant={rule.evidence === 'validated' ? 'success' : 'warning'} size="sm">
                      {rule.evidence === 'validated' ? 'Doğrulanmış · işlem' : 'Gözlem · işlem yok'}
                    </Badge>
                    <div className="min-w-0 flex-1">
                      <p className="text-xs font-semibold text-foreground">{rule.label}</p>
                      <p className="text-[11px] text-secondary-text">{rule.note}</p>
                      {stats ? (
                        <p className="mt-0.5 font-mono text-[11px] text-secondary-text">
                          Sonuçlanan {stats.resolved}/30 · açık {stats.open} · ort. 24s getiri {fmtPct(stats.avg_return_pct)} · pozitif{' '}
                          {stats.positive_share_pct === null || stats.positive_share_pct === undefined ? '—' : `%${stats.positive_share_pct}`}
                        </p>
                      ) : null}
                    </div>
                  </li>
                );
              })}
            </ul>
          </SectionCard>
        </>
      )}

      {data?.proof_gates ? <ProofGatesCard gates={data.proof_gates} /> : null}
    </AppPage>
  );
};

export default LiveScannerPage;
