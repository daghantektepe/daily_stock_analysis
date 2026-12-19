import apiClient from './index';

export interface ScannerRow {
  asset: string;
  tradable: boolean;
  price?: number | null;
  spread_bps?: number | null;
  quote_source?: string | null;
  quote_age_s?: number | null;
  trend_weight?: number | null;
  trend_date?: string | null;
  applied_weight?: number | null;
  position_qty?: number | null;
  current_value?: number | null;
  quote_volume_usdt?: number | null;
  filters: string[];
  decision: 'buy' | 'sell' | 'hold' | 'blocked' | 'skip' | string;
  reason: string;
  observation?: string;
}

export interface ScannerEvent {
  ts: string;
  kind: 'trade' | 'decision' | 'observation' | 'observation_result' | 'kill_switch' | 'error' | string;
  message: string;
  data?: Record<string, unknown>;
}

export interface ScannerTrade {
  ts: string;
  asset: string;
  side: 'buy' | 'sell';
  qty: number;
  price: number;
  mid: number;
  notional: number;
  fee: number;
  slippage_bps: number;
  reason: string;
}

export interface ScannerRule {
  label: string;
  evidence: 'validated' | 'observational' | string;
  note: string;
}

export interface ScannerObservationStats {
  label: string;
  open: number;
  resolved: number;
  avg_return_pct?: number | null;
  positive_share_pct?: number | null;
  enough_evidence: boolean;
}

export interface ScannerStage1Gate {
  days_running: number;
  min_days: number;
  min_fills: number;
  fills: number;
  avg_cost_bps?: number | null;
  max_cost_bps: number;
  status: 'not_started' | 'collecting' | 'waiting_fills' | 'fail_cost' | 'pass' | string;
}

export interface ScannerForwardProgress {
  strategy_key: string;
  label: string;
  frozen_date?: string | null;
  fingerprint?: string | null;
  forward_days: number;
  min_trading_days: number;
  forward_return_pct?: number | null;
  last_date?: string | null;
}

export interface ScannerWalkforwardVerdict {
  universe: string;
  benchmark?: string | null;
  verdict: string;
  directional_samples: number;
  precision_10d_pct?: number | null;
  profit_factor_net?: number | null;
}

export interface ScannerProofGates {
  scanner_stage1?: ScannerStage1Gate;
  frozen_forward?: ScannerForwardProgress[];
  walkforward_oos?: ScannerWalkforwardVerdict[];
}

export interface ScannerTerminalResponse {
  ok: boolean;
  mode: string;
  message?: string | null;
  cycles?: number;
  last_cycle_at?: string | null;
  seconds_since_last_cycle?: number | null;
  counts: Partial<Record<'scanned' | 'passed' | 'sized' | 'executed' | 'observed', number>>;
  rows: ScannerRow[];
  equity?: number | null;
  capital?: number | null;
  return_pct?: number | null;
  benchmark_return_pct?: number | null;
  drawdown_pct?: number | null;
  kill_switch: boolean;
  cash?: number;
  positions: Record<string, { qty: number; avg_price: number }>;
  trades: ScannerTrade[];
  trade_count?: number;
  avg_slippage_bps?: number | null;
  fees_paid?: number;
  equity_curve: Array<{ ts: string; equity: number; benchmark?: number | null }>;
  observations: Record<string, ScannerObservationStats>;
  rules: Record<string, ScannerRule>;
  events: ScannerEvent[];
  locks: Record<string, boolean | string>;
  settings?: { interval_seconds?: number; max_spread_bps?: number; fee_bps?: number; trade_assets?: string[] };
  transport?: string | null;
  proof_gates?: ScannerProofGates;
}

export const scannerApi = {
  async getTerminal(events = 200): Promise<ScannerTerminalResponse> {
    const response = await apiClient.get<ScannerTerminalResponse>('/api/v1/scanner/terminal', { params: { events } });
    return response.data;
  },

  async scanNow(): Promise<ScannerTerminalResponse> {
    const response = await apiClient.post<ScannerTerminalResponse>('/api/v1/scanner/scan', undefined, { timeout: 120000 });
    return response.data;
  },
};
