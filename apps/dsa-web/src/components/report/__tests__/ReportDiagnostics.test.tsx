import { StrictMode } from 'react';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { historyApi } from '../../../api/history';
import { UiLanguageProvider } from '../../../contexts/UiLanguageContext';
import type { RunDiagnosticSummary } from '../../../types/analysis';
import { UI_LANGUAGE_STORAGE_KEY } from '../../../utils/uiLanguage';
import { ReportDiagnostics } from '../ReportDiagnostics';

vi.mock('../../../api/history', () => ({
  historyApi: {
    getDiagnostics: vi.fn(),
  },
}));

const diagnosticSummary: RunDiagnosticSummary = {
  traceId: 'trace-1234567890abcdef',
  taskId: 'task-1',
  queryId: 'query-1',
  stockCode: '600519',
  triggerSource: 'web',
  status: 'degraded',
  statusLabel: '部分降级',
  reason: '实时行情 baostock 成功，前置数据源失败后已继续',
  copyText: 'trace_id: trace-1234567890abcdef\ndata_status: degraded\nnotification: not_configured - 通知未配置或本次跳过',
  components: {
    realtimeQuote: {
      key: 'realtime_quote',
      label: '实时行情',
      status: 'degraded',
      message: '实时行情 baostock 成功，前置数据源失败后已继续',
      details: {
        provider: 'baostock',
        attempts: 2,
      },
    },
    notification: {
      key: 'notification',
      label: '通知',
      status: 'not_configured',
      message: '通知未配置或本次跳过',
    },
  },
};

describe('ReportDiagnostics', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    localStorage.clear();
    Object.defineProperty(navigator, 'clipboard', {
      configurable: true,
      value: {
        writeText: vi.fn().mockResolvedValue(undefined),
      },
    });
  });

  it('loads historical diagnostics in a collapsed panel and copies sanitized text', async () => {
    vi.mocked(historyApi.getDiagnostics).mockResolvedValue(diagnosticSummary);

    render(<ReportDiagnostics recordId={1} />);

    expect(historyApi.getDiagnostics).toHaveBeenCalledWith(1);
    expect(await screen.findByText('Çalışma durumu')).toBeInTheDocument();
    const panel = screen.getByTestId('run-diagnostics');
    expect(panel).not.toHaveAttribute('open');
    expect(screen.getByText('Kısmen aksadı')).toBeInTheDocument();

    fireEvent.click(screen.getByText('Çalışma durumu'));

    expect(panel).toHaveAttribute('open');
    expect(screen.getByText('Yakın zamanda hata')).toBeInTheDocument();
    expect(screen.getByText('Ayarlanmamış')).toBeInTheDocument();
    expect(screen.getByText('Anlık fiyat')).toBeInTheDocument();
    expect(screen.getByText('Bildirim ayarlanmamış veya bu kez atlandı')).toBeInTheDocument();
    expect(panel.textContent).not.toMatch(/[\u3400-\u9fff]/);

    fireEvent.click(screen.getByRole('button', { name: 'Tanı bilgilerini kopyala' }));

    await waitFor(() => {
      expect(navigator.clipboard.writeText).toHaveBeenCalledWith(
        'trace_id: trace-1234567890abcdef\ndata_status: degraded\nnotification: not_configured - bildirim ayarlanmamış veya bu kez atlandı',
      );
    });
    await waitFor(() => {
      expect(screen.getByRole('button', { name: 'Kopyalandı' })).toBeInTheDocument();
    });
  });

  it('uses the provided summary without fetching history diagnostics', () => {
    localStorage.setItem(UI_LANGUAGE_STORAGE_KEY, 'en');
    render(<UiLanguageProvider><ReportDiagnostics summary={diagnosticSummary} /></UiLanguageProvider>);

    expect(historyApi.getDiagnostics).not.toHaveBeenCalled();
    expect(screen.getByText('Run Status')).toBeInTheDocument();
    expect(screen.getByText('Degraded')).toBeInTheDocument();
    expect(screen.getByText('Fetch / LLM / save / notification path')).toBeInTheDocument();
    expect(screen.getByText('Live quote')).toBeInTheDocument();
    expect(screen.getByTestId('run-diagnostics').textContent).not.toMatch(/[\u3400-\u9fff]/);
  });

  it('opens historical run flow from the diagnostics body', async () => {
    const onOpenRunFlow = vi.fn();
    vi.mocked(historyApi.getDiagnostics).mockResolvedValue(diagnosticSummary);

    render(<ReportDiagnostics recordId={1} onOpenRunFlow={onOpenRunFlow} />);

    fireEvent.click(await screen.findByText('Çalışma durumu'));
    fireEvent.click(screen.getByRole('button', { name: '1 numaralı geçmiş kaydın çalışma akışını gör' }));

    expect(onOpenRunFlow).toHaveBeenCalledWith(1);
  });

  it('refetches diagnostics after StrictMode cleans up the first effect run', async () => {
    vi.mocked(historyApi.getDiagnostics).mockResolvedValue(diagnosticSummary);

    render(
      <StrictMode>
        <ReportDiagnostics recordId={1} />
      </StrictMode>,
    );

    await waitFor(() => {
      expect(historyApi.getDiagnostics).toHaveBeenCalledTimes(2);
    });
    expect(await screen.findByText('Çalışma durumu')).toBeInTheDocument();
  });
});
