import apiClient from './index';
import { API_BASE_URL } from '../utils/constants';

export interface LiveCryptoTickItem {
  symbol: string;
  bid: number;
  ask: number;
  last_price: number;
  spread_bps: number;
  change_24h_pct?: number | null;
  quote_volume_24h?: number | null;
  updated_at: string;
  tick_count: number;
  transport: string;
}

export interface CandidateSizing {
  stop_loss?: number | null;
  take_profit?: number | null;
  reward_risk_ratio?: number | null;
  position_pct?: number | null;
  notional_amount?: number | null;
  quantity?: number | null;
  max_loss_amount?: number | null;
  one_way_cost_bps?: number | null;
  roundtrip_cost_bps?: number | null;
}

export interface CandidateAiSignal {
  id?: number | null;
  action?: string | null;
  original_action?: string | null;
  downgrade_reasons?: string[];
  confidence?: number | null;
  stop_loss?: number | null;
  take_profit?: number | null;
  created_at?: string | null;
}

export interface ScannerCandidateItem {
  symbol: string;
  market: 'crypto' | 'tr' | 'us' | 'cn' | string;
  currency: string;
  setup: string;
  verdict: 'PASS' | 'FILTERED';
  score: number;
  price?: number | null;
  pct_chg?: number | null;
  spread_bps?: number | null;
  ma5?: number | null;
  ma20?: number | null;
  bias_ma5_pct?: number | null;
  rsi14?: number | null;
  atr14?: number | null;
  atr_pct?: number | null;
  volume_ratio?: number | null;
  bars_count: number;
  last_bar_date?: string | null;
  benchmark: string;
  regime_ok: boolean;
  filter_reasons: string[];
  sizing: CandidateSizing;
  ai_signal?: CandidateAiSignal | null;
}

export interface ScannerSafetyLocks {
  alpaca_paper: boolean;
  alpaca_auto_execute: boolean;
  binance_testnet: boolean;
  binance_auto_execute: boolean;
  signal_reliability_gate_enabled: boolean;
  live_orders_blocked: boolean;
  max_position_pct_cap: number;
  risk_per_trade_pct: number;
  max_crypto_spread_bps: number;
  min_reward_risk: number;
}

export interface WalkforwardUniverseItem {
  universe: string;
  benchmark?: string | null;
  verdict: string;
  directional_samples: number;
  precision_10d_pct?: number | null;
  profit_factor_net?: number | null;
  max_drawdown_pct?: number | null;
}

export interface FrozenForwardItem {
  strategy_key?: string | null;
  label?: string | null;
  status?: string | null;
  frozen_date?: string | null;
  fingerprint?: string | null;
  forward_days: number;
  min_trading_days: number;
  forward_return_pct?: number | null;
  max_drawdown_pct?: number | null;
}

export interface ScannerLogEntry {
  timestamp: string;
  stage: string;
  level: 'info' | 'warning' | 'error' | string;
  symbol: string;
  message: string;
}

export interface ScannerSnapshotResponse {
  generated_at: string;
  scanner_meta: {
    transport_status: string;
    transport_error?: string | null;
    ws_clients: number;
    total_ws_messages: number;
    llm_in_hot_loop: boolean;
    regimes: {
      us_spy_ok: boolean;
      tr_xu100_ok: boolean;
      crypto_btc_ok: boolean;
      spy_close?: number | null;
      xu100_close?: number | null;
      btcusdt_close?: number | null;
    };
  };
  stage_counts: {
    scanned_total: number;
    crypto_stream_count: number;
    watchlist_count: number;
    passed_count: number;
    filtered_count: number;
    sized_ready_count: number;
    open_paper_positions: number;
    audit_log_count: number;
  };
  filter_reason_summary: Record<string, number>;
  crypto_live: LiveCryptoTickItem[];
  candidates: ScannerCandidateItem[];
  safety_locks: ScannerSafetyLocks;
  proof_gates: {
    paper_summary: {
      trade_count: number;
      open_count: number;
      closed_count: number;
      win_rate_pct?: number | null;
      totals_by_currency: Record<string, {
        cost: number;
        market_value: number;
        realized_pnl: number;
        unrealized_pnl: number;
      }>;
    };
    prospective_signals: {
      directional_completed: number;
      min_required_samples: number;
      hit_rate_pct?: number | null;
      target_precision_pct: number;
      weekly_watch_pct?: number | null;
    };
    walkforward_oos: WalkforwardUniverseItem[];
    frozen_forward_120d: FrozenForwardItem[];
  };
  recent_logs: ScannerLogEntry[];
}

export interface WsCryptoTickFrame {
  type: 'crypto_ticks' | 'heartbeat';
  timestamp: string;
  transport_status: string;
  transport_error?: string | null;
  total_ws_messages: number;
  ticks: LiveCryptoTickItem[];
}

export function buildScannerWsUrl(): string {
  if (API_BASE_URL && /^https?:\/\//i.test(API_BASE_URL)) {
    const wsBase = API_BASE_URL.replace(/^http/i, 'ws').replace(/\/+$/, '');
    return `${wsBase}/api/v1/scanner/ws`;
  }
  const proto = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
  return `${proto}//${window.location.host}/api/v1/scanner/ws`;
}

export const liveScannerApi = {
  async getSnapshot(params?: {
    refreshCrypto?: boolean;
    maxSpreadBps?: number;
    minRewardRisk?: number;
  }): Promise<ScannerSnapshotResponse> {
    const response = await apiClient.get<ScannerSnapshotResponse>('/api/v1/scanner/snapshot', {
      params: {
        refresh_crypto: params?.refreshCrypto ?? true,
        max_spread_bps: params?.maxSpreadBps ?? 15.0,
        min_reward_risk: params?.minRewardRisk ?? 1.5,
      },
    });
    return response.data;
  },

  async triggerScan(payload: {
    refresh_crypto?: boolean;
    max_spread_bps?: number;
    min_reward_risk?: number;
  }): Promise<ScannerSnapshotResponse> {
    const response = await apiClient.post<ScannerSnapshotResponse>('/api/v1/scanner/scan', {
      refresh_crypto: payload.refresh_crypto ?? true,
      max_spread_bps: payload.max_spread_bps ?? 15.0,
      min_reward_risk: payload.min_reward_risk ?? 1.5,
    });
    return response.data;
  },
};
