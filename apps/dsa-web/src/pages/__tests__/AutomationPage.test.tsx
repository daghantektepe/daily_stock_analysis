import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { automationApi, type AutomationStatus } from '../../api/automation';
import AutomationPage from '../AutomationPage';

vi.mock('../../api/automation', () => ({
  automationApi: { getStatus: vi.fn(), setEnabled: vi.fn(), runNow: vi.fn(), windowsAction: vi.fn() },
}));

const STATUS: AutomationStatus = {
  supervisor_active: true,
  windows: { available: true, logon_task: false, legacy_daily_task: true },
  warnings: ['Eski Windows görevi de kayıtlı: günlük adım iki kez çalışabilir.'],
  jobs: [
    {
      name: 'live_scanner', label: 'Canlı kripto tarayıcı', description: 'Sürekli çalışır', kind: 'service',
      enabled: false, running: false, schedule: 'Otomatik çalışma kapalı', restarts: 0, log_tail: [],
    },
    {
      name: 'daily_paper_step', label: 'Günlük sanal defter adımı', description: 'Her gün', kind: 'daily',
      enabled: true, running: false, schedule: 'Her gün 00:30', log_tail: ['$ python scripts/quant_paper.py step', '[çıkış kodu 1]'],
      last_run: {
        started_at: '2026-12-01T00:30:00', finished_at: '2026-12-01T00:31:10', trigger: 'schedule', ok: false,
        steps: [
          { command: 'scripts/quant_paper.py step --refresh --notify', exit_code: 1 },
          { command: 'scripts/crypto_trend.py paper --notify', exit_code: 0 },
        ],
      },
    },
    {
      name: 'engine_crosscheck', label: 'Motor sağlaması (vectorbt)', description: 'Haftada bir', kind: 'weekly',
      enabled: false, running: false, schedule: 'Otomatik çalışma kapalı', log_tail: [],
      unavailable_reason: 'vectorbt kurulu değil. Bir kez çalıştırın: pip install -r requirements-research.txt',
    },
  ],
};

const renderPage = () =>
  render(
    <MemoryRouter>
      <AutomationPage />
    </MemoryRouter>,
  );

describe('AutomationPage', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(automationApi.getStatus).mockResolvedValue(STATUS);
  });

  it('shows every job with its switch, last result, failing step and warnings', async () => {
    renderPage();
    const daily = await screen.findByTestId('automation-job-daily_paper_step');
    expect(within(daily).getByRole('switch')).toHaveAttribute('aria-checked', 'true');
    expect(within(daily).getByText('Son çalışma hatalı')).toBeInTheDocument();
    expect(screen.getByTestId('automation-failed-daily_paper_step')).toHaveTextContent('quant_paper.py step --refresh --notify (çıkış 1)');
    const scanner = screen.getByTestId('automation-job-live_scanner');
    expect(within(scanner).queryByRole('button', { name: /Şimdi çalıştır/ })).not.toBeInTheDocument();
    const cross = screen.getByTestId('automation-job-engine_crosscheck');
    expect(within(cross).getByRole('switch')).toBeDisabled();
    expect(cross).toHaveTextContent('requirements-research.txt');
    expect(screen.getByText(/iki kez çalışabilir/)).toBeInTheDocument();
    fireEvent.click(within(daily).getByRole('button', { name: /Logu göster/ }));
    expect(screen.getByTestId('automation-log-daily_paper_step')).toHaveTextContent('[çıkış kodu 1]');
  });

  it('turns a job on, runs one now and fires the Windows helpers', async () => {
    vi.mocked(automationApi.setEnabled).mockResolvedValue({
      ...STATUS, jobs: STATUS.jobs.map((job) => (job.name === 'live_scanner' ? { ...job, enabled: true, running: true } : job)),
    });
    vi.mocked(automationApi.runNow).mockResolvedValue(STATUS);
    vi.mocked(automationApi.windowsAction).mockResolvedValue({ ok: true, output: '', status: STATUS });
    renderPage();
    const scanner = await screen.findByTestId('automation-job-live_scanner');
    fireEvent.click(within(scanner).getByRole('switch'));
    await waitFor(() => expect(automationApi.setEnabled).toHaveBeenCalledWith('live_scanner', true));
    await waitFor(() => expect(within(screen.getByTestId('automation-job-live_scanner')).getByText('Çalışıyor')).toBeInTheDocument());

    fireEvent.click(within(screen.getByTestId('automation-job-daily_paper_step')).getByRole('button', { name: /Şimdi çalıştır/ }));
    await waitFor(() => expect(automationApi.runNow).toHaveBeenCalledWith('daily_paper_step'));

    fireEvent.click(screen.getByRole('button', { name: /Bilgisayar açılınca başlat/ }));
    await waitFor(() => expect(automationApi.windowsAction).toHaveBeenCalledWith('register_logon'));
    expect(await screen.findByTestId('automation-notice')).toHaveTextContent('Tamamlandı.');
  });
});
