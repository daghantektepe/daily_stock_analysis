import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { scannerApi, type ScannerTerminalResponse } from '../../api/scanner';
import LiveScannerPage from '../LiveScannerPage';

vi.mock('../../api/scanner', () => ({
  scannerApi: { getTerminal: vi.fn(), scanNow: vi.fn() },
}));

const BASE: ScannerTerminalResponse = {
  ok: true,
  mode: 'paper',
  cycles: 12,
  last_cycle_at: '2026-11-28T22:01:55+00:00',
  seconds_since_last_cycle: 20,
  counts: { scanned: 5, passed: 2, sized: 1, executed: 1, observed: 1 },
  rows: [
    {
      asset: 'BTC-USD', tradable: true, price: 59361.87, spread_bps: 0.0, quote_source: 'websocket',
      trend_weight: 0.6, position_qty: 0.05, filters: [], decision: 'buy', reason: 'trend ağırlığı 0% → 60%: alım',
    },
    {
      asset: 'SOL-USD', tradable: false, price: 70.37, spread_bps: 1.4, quote_source: 'rest',
      trend_weight: 0, position_qty: 0, filters: ['doğrulanmamış varlık (yalnız izleme)'], decision: 'skip',
      reason: 'doğrulanmamış varlık (yalnız izleme)',
    },
  ],
  equity: 9995.1,
  capital: 10000,
  return_pct: -0.05,
  benchmark_return_pct: 0.4,
  drawdown_pct: -0.05,
  kill_switch: false,
  positions: { 'BTC-USD': { qty: 0.05, avg_price: 59362 } },
  trades: [],
  trade_count: 1,
  avg_slippage_bps: 0.1,
  fees_paid: 3,
  equity_curve: [],
  observations: {
    breakout_1h: { label: 'Saatlik kırılım + hacim', open: 1, resolved: 0, avg_return_pct: null, positive_share_pct: null, enough_evidence: false },
  },
  rules: {
    trend_ensemble_daily: { label: 'Trend topluluğu (SMA 50-250, günlük)', evidence: 'validated', note: 'Turnuva OOS' },
    breakout_1h: { label: 'Saatlik kırılım + hacim', evidence: 'observational', note: 'Kanıtsız' },
  },
  events: [
    { ts: '2026-11-28T22:01:55+00:00', kind: 'trade', message: 'SANAL ALIŞ BTC-USD 0.050000 @ 59,362.00' },
    { ts: '2026-11-28T22:01:56+00:00', kind: 'observation', message: 'SOL-USD saatlik kırılım — GÖZLEM, işlem yok' },
  ],
  locks: { execution: 'paper', binance_testnet: true, binance_auto_execute: false, alpaca_auto_execute: false },
  settings: { interval_seconds: 60 },
};

const renderPage = () =>
  render(
    <MemoryRouter>
      <LiveScannerPage />
    </MemoryRouter>,
  );

describe('LiveScannerPage', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(scannerApi.getTerminal).mockResolvedValue(BASE);
  });

  it('shows the pipeline, decisions with reasons, events and the paper-only lock', async () => {
    renderPage();
    const pipeline = await screen.findByTestId('scanner-pipeline');
    expect(within(pipeline).getByText('Sanal işlem').nextSibling).toHaveTextContent('1');
    expect(screen.getByTestId('scanner-lock-banner')).toHaveTextContent('Mod: SANAL — gerçek emir gönderilmez');
    expect(screen.getByTestId('scanner-loop-status')).toHaveTextContent('Son tur 20 sn önce');
    const btc = screen.getByTestId('scanner-row-BTC-USD');
    expect(btc).toHaveTextContent('SANAL ALIŞ');
    expect(btc).toHaveTextContent('60%');
    expect(screen.getByTestId('scanner-row-SOL-USD')).toHaveTextContent('yalnız izleme');
    const log = screen.getByTestId('scanner-event-log');
    expect(log.firstChild).toHaveTextContent('GÖZLEM'); // newest first
    expect(screen.getByTestId('scanner-rules')).toHaveTextContent('Gözlem · işlem yok');
    expect(screen.getByTestId('scanner-rules')).toHaveTextContent('Sonuçlanan 0/30');
  });

  it('flags a stopped loop and the kill switch', async () => {
    vi.mocked(scannerApi.getTerminal).mockResolvedValue({ ...BASE, seconds_since_last_cycle: 3600, kill_switch: true });
    renderPage();
    expect(await screen.findByTestId('scanner-loop-status')).toHaveTextContent('Sürekli tarama yok');
    expect(screen.getByText('Kayıp sigortası DEVREDE: yeni alım yok')).toBeInTheDocument();
  });

  it('groups filter reasons and shows read-only proof gate progress', async () => {
    vi.mocked(scannerApi.getTerminal).mockResolvedValue({
      ...BASE,
      rows: [
        { ...BASE.rows[1], asset: 'XRP-USD', filters: ['geniş fiyat farkı 22.1 bps'] },
        { ...BASE.rows[1], asset: 'BNB-USD', filters: ['geniş fiyat farkı 31.0 bps', 'düşük hacim (12M USDT)'] },
      ],
      proof_gates: {
        scanner_stage1: { days_running: 3, min_days: 60, min_fills: 10, fills: 2, avg_cost_bps: 10.4, max_cost_bps: 15, status: 'collecting' },
        frozen_forward: [
          { strategy_key: 'paa', label: 'PAA', fingerprint: '87e22a6b3559', forward_days: 6, min_trading_days: 120, forward_return_pct: 0.3 },
        ],
        walkforward_oos: [],
      },
    });
    renderPage();
    const summary = await screen.findByTestId('scanner-filter-summary');
    expect(summary).toHaveTextContent('geniş fiyat farkı ×2');
    expect(summary).toHaveTextContent('düşük hacim ×1');
    const gates = screen.getByTestId('scanner-proof-gates');
    expect(screen.getByTestId('scanner-stage1-progress')).toHaveTextContent('3/60 gün · 2/10 dolum · maliyet 10.4 bps');
    expect(gates).toHaveTextContent('Ölçülüyor');
    expect(gates).toHaveTextContent('paa 6/120 gün');
    expect(gates).toHaveTextContent('87e22a6b3559');
    expect(gates).toHaveTextContent('run_signal_walkforward.py çalıştırılmadı');
  });

  it('explains how to start when there is no state and runs a scan on demand', async () => {
    vi.mocked(scannerApi.getTerminal).mockResolvedValue({
      ...BASE, ok: false, message: 'Tarayıcı henüz çalışmadı.', rows: [], counts: {},
    });
    vi.mocked(scannerApi.scanNow).mockResolvedValue(BASE);
    renderPage();
    expect(await screen.findByTestId('scanner-empty')).toHaveTextContent('Tarayıcı henüz çalışmadı.');
    fireEvent.click(screen.getByRole('button', { name: /Şimdi tara/ }));
    await waitFor(() => expect(screen.getByTestId('scanner-row-BTC-USD')).toBeInTheDocument());
    expect(scannerApi.scanNow).toHaveBeenCalledTimes(1);
  });
});
