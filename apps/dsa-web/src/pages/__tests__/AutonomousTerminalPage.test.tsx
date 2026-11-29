import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import AutonomousTerminalPage from '../AutonomousTerminalPage';
import type { ScannerSnapshotResponse } from '../../api/liveScanner';

const mockGetSnapshot = vi.fn<() => Promise<ScannerSnapshotResponse>>();
const mockTriggerScan = vi.fn<() => Promise<ScannerSnapshotResponse>>();
const mockPlaceManualOrder = vi.fn();

vi.mock('../../api/liveScanner', () => ({
  buildScannerWsUrl: () => 'ws://localhost:8000/api/v1/scanner/ws',
  liveScannerApi: {
    getSnapshot: () => mockGetSnapshot(),
    triggerScan: () => mockTriggerScan(),
  },
}));

vi.mock('../../api/paperTrading', () => ({
  paperTradingApi: {
    placeManualOrder: (...args: unknown[]) => mockPlaceManualOrder(...args),
  },
}));

class MockWebSocket {
  static instances: MockWebSocket[] = [];
  onopen: (() => void) | null = null;
  onmessage: ((ev: { data: string }) => void) | null = null;
  onclose: (() => void) | null = null;
  onerror: (() => void) | null = null;
  url: string;

  constructor(url: string) {
    this.url = url;
    MockWebSocket.instances.push(this);
    setTimeout(() => this.onopen?.(), 0);
  }

  close() {
    // no-op
  }
}

const sampleSnapshot: ScannerSnapshotResponse = {
  generated_at: '2026-11-28T19:00:00Z',
  scanner_meta: {
    transport_status: 'ws_connected',
    transport_error: null,
    ws_clients: 1,
    total_ws_messages: 12,
    llm_in_hot_loop: false,
    regimes: {
      us_spy_ok: true,
      tr_xu100_ok: true,
      crypto_btc_ok: false,
      spy_close: 598.4,
      xu100_close: 10977.01,
      btcusdt_close: 59920.0,
    },
  },
  stage_counts: {
    scanned_total: 2,
    crypto_stream_count: 1,
    watchlist_count: 1,
    passed_count: 1,
    filtered_count: 1,
    sized_ready_count: 1,
    open_paper_positions: 0,
    audit_log_count: 1,
  },
  filter_reason_summary: {
    regime_risk_off: 1,
    price_below_ma20: 1,
  },
  crypto_live: [
    {
      symbol: 'BTCUSDT',
      bid: 59919.0,
      ask: 59921.0,
      last_price: 59920.0,
      spread_bps: 0.33,
      change_24h_pct: -1.42,
      quote_volume_24h: 1200000000,
      updated_at: '2026-11-28T19:00:00Z',
      tick_count: 5,
      transport: 'binance_ws',
    },
  ],
  candidates: [
    {
      symbol: 'AAPL',
      market: 'us',
      currency: 'USD',
      setup: 'trend_pullback',
      verdict: 'PASS',
      score: 84,
      price: 230.0,
      pct_chg: 0.85,
      spread_bps: null,
      ma5: 229.1,
      ma20: 225.4,
      bias_ma5_pct: 0.39,
      rsi14: 55.2,
      atr14: 3.5,
      atr_pct: 1.52,
      volume_ratio: 1.2,
      bars_count: 45,
      last_bar_date: '2026-11-27',
      benchmark: 'SPY',
      regime_ok: true,
      filter_reasons: [],
      sizing: {
        stop_loss: 223.0,
        take_profit: 240.5,
        reward_risk_ratio: 1.62,
        position_pct: 13.8,
        notional_amount: 1380.0,
        quantity: 6,
        max_loss_amount: 45.0,
        one_way_cost_bps: 10,
        roundtrip_cost_bps: 20,
      },
      ai_signal: {
        action: 'buy',
      },
    },
    {
      symbol: 'BTCUSDT',
      market: 'crypto',
      currency: 'USDT',
      setup: 'none',
      verdict: 'FILTERED',
      score: 28,
      price: 59920.0,
      pct_chg: -1.42,
      spread_bps: 0.33,
      ma5: 60100.0,
      ma20: 61200.0,
      bias_ma5_pct: -0.3,
      rsi14: 41.0,
      atr14: 620.0,
      atr_pct: 1.03,
      volume_ratio: 0.9,
      bars_count: 60,
      last_bar_date: '2026-11-28T19:00:00Z',
      benchmark: 'BTCUSDT',
      regime_ok: false,
      filter_reasons: ['regime_risk_off:BTCUSDT', 'price_below_ma20'],
      sizing: {
        stop_loss: 58680.0,
        take_profit: 61780.0,
        reward_risk_ratio: 1.45,
        position_pct: 8.0,
        notional_amount: 800.0,
        quantity: 0.0133,
        max_loss_amount: 18.0,
        one_way_cost_bps: 10,
        roundtrip_cost_bps: 20,
      },
      ai_signal: null,
    },
  ],
  safety_locks: {
    alpaca_paper: true,
    alpaca_auto_execute: false,
    binance_testnet: true,
    binance_auto_execute: false,
    signal_reliability_gate_enabled: true,
    live_orders_blocked: true,
    max_position_pct_cap: 15,
    risk_per_trade_pct: 1,
    max_crypto_spread_bps: 15,
    min_reward_risk: 1.5,
  },
  proof_gates: {
    paper_summary: {
      trade_count: 0,
      open_count: 0,
      closed_count: 0,
      win_rate_pct: null,
      totals_by_currency: {},
    },
    prospective_signals: {
      directional_completed: 8,
      min_required_samples: 30,
      hit_rate_pct: 25.0,
      target_precision_pct: 80.0,
      weekly_watch_pct: 80.0,
    },
    walkforward_oos: [
      {
        universe: 'bist_liquid',
        benchmark: 'XU100.IS',
        verdict: 'UNPROVEN',
        directional_samples: 363,
        precision_10d_pct: 53.99,
        profit_factor_net: 1.35,
        max_drawdown_pct: -33.81,
      },
    ],
    frozen_forward_120d: [
      {
        strategy_key: 'paa',
        label: 'PAA Çöküş Kalkanı (US ETF)',
        status: 'COLLECTING',
        frozen_date: '2026-11-20',
        fingerprint: '87e22a6b3559',
        forward_days: 4,
        min_trading_days: 120,
        forward_return_pct: 0.01,
        max_drawdown_pct: -0.1,
      },
    ],
  },
  recent_logs: [
    {
      timestamp: '2026-11-28T19:00:00Z',
      stage: 'SCANNER',
      level: 'info',
      symbol: 'BINANCE_WS',
      message: 'Canlı WebSocket akışı bağlandı.',
    },
  ],
};

describe('AutonomousTerminalPage', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    MockWebSocket.instances = [];
    vi.stubGlobal('WebSocket', MockWebSocket);
    mockGetSnapshot.mockResolvedValue(sampleSnapshot);
    mockTriggerScan.mockResolvedValue(sampleSnapshot);
    mockPlaceManualOrder.mockResolvedValue({
      stock_code: 'AAPL',
      quantity: 6,
      price: 230.0,
      stop_loss: 223.0,
      take_profit: 240.5,
    });
  });

  it('renders 6 pipeline stages, PASS/FILTERED rows, proof gates, and handles paper order confirmation', async () => {
    render(<AutonomousTerminalPage />);

    expect(await screen.findByText('1. SCANNER')).toBeInTheDocument();
    expect(screen.getByText('2. GATE FILTER')).toBeInTheDocument();
    expect(screen.getByText('6. PROOF GATE')).toBeInTheDocument();
    expect(screen.getByText('AAPL')).toBeInTheDocument();
    expect(screen.getByText('Endeks Risk-Off (BTCUSDT)')).toBeInTheDocument();
    expect(screen.getByText('UNPROVEN')).toBeInTheDocument();

    // Filter to PASS only
    fireEvent.click(screen.getByRole('button', { name: /Geçenler \(1\)/i }));
    expect(screen.getByText('AAPL')).toBeInTheDocument();
    expect(screen.queryByText('Endeks Risk-Off (BTCUSDT)')).not.toBeInTheDocument();

    // Open paper order confirmation and confirm
    fireEvent.click(screen.getByRole('button', { name: /Sanal Al/i }));
    expect(await screen.findByRole('heading', { name: 'Sanal Deftere (Paper) Emir Kaydet' })).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Sanal Emir Oluştur' }));

    await waitFor(() => expect(mockPlaceManualOrder).toHaveBeenCalledTimes(1));
  });
});
