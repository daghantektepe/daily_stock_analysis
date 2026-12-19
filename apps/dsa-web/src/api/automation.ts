import apiClient from './index';

export interface AutomationStep {
  command: string;
  exit_code: number;
  seconds?: number;
  error?: string;
}

export interface AutomationLastRun {
  started_at?: string | null;
  finished_at?: string | null;
  trigger?: 'manual' | 'schedule' | string;
  ok?: boolean;
  running?: boolean;
  steps?: AutomationStep[];
}

export interface AutomationJob {
  name: string;
  label: string;
  description: string;
  kind: 'service' | 'daily' | 'weekly' | string;
  enabled: boolean;
  running: boolean;
  unavailable_reason?: string | null;
  schedule: string;
  last_run?: AutomationLastRun | null;
  last_success_at?: string | null;
  restarts?: number | null;
  log_tail: string[];
}

export interface AutomationStatus {
  supervisor_active: boolean;
  jobs: AutomationJob[];
  windows: { available: boolean; logon_task?: boolean; legacy_daily_task?: boolean };
  warnings: string[];
}

export interface AutomationWindowsResult {
  ok: boolean;
  output: string;
  status: AutomationStatus;
}

export const automationApi = {
  async getStatus(): Promise<AutomationStatus> {
    const response = await apiClient.get<AutomationStatus>('/api/v1/automation/status');
    return response.data;
  },

  async setEnabled(name: string, enabled: boolean): Promise<AutomationStatus> {
    const response = await apiClient.post<AutomationStatus>(`/api/v1/automation/jobs/${name}/enabled`, { enabled });
    return response.data;
  },

  async runNow(name: string): Promise<AutomationStatus> {
    const response = await apiClient.post<AutomationStatus>(`/api/v1/automation/jobs/${name}/run`);
    return response.data;
  },

  async windowsAction(action: 'register_logon' | 'remove_legacy_daily_task'): Promise<AutomationWindowsResult> {
    const response = await apiClient.post<AutomationWindowsResult>(`/api/v1/automation/windows/${action}`, undefined, {
      timeout: 90000,
    });
    return response.data;
  },
};
