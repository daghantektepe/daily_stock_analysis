import type React from 'react';
import { useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { Bot, Play, Power, Terminal } from 'lucide-react';
import { getParsedApiError, type ParsedApiError } from '../api/error';
import { automationApi, type AutomationJob, type AutomationStatus } from '../api/automation';
import { ApiErrorAlert, AppPage, Badge, Button, PageHeader, SectionCard } from '../components/common';
import { tl } from '../i18n/inline';

const POLL_MS = 5_000;

const JOB_LINKS: Record<string, { to: string; label: string }> = {
  live_scanner: { to: '/scanner', label: tl('Canlı Tarayıcı sayfası', 'Live scanner page') },
  daily_paper_step: { to: '/paper-trading', label: tl('Sanal İşlem sayfası', 'Paper trading page') },
};

const fmtTime = (value?: string | null): string => (value ? value.slice(0, 16).replace('T', ' ') : '—');

const lastRunBadge = (job: AutomationJob): { label: string; variant: 'success' | 'danger' | 'default' | 'warning' | 'info' } => {
  if (job.running) return { label: job.kind === 'service' ? tl('Çalışıyor', 'Running') : tl('Şu an çalışıyor', 'Running now'), variant: 'info' };
  if (job.kind === 'service') return job.enabled ? { label: tl('Başlatılıyor', 'Starting'), variant: 'warning' } : { label: tl('Durdu', 'Stopped'), variant: 'default' };
  if (!job.last_run?.finished_at) return { label: tl('Henüz çalışmadı', 'Not run yet'), variant: 'default' };
  return job.last_run.ok ? { label: tl('Son çalışma başarılı', 'Last run succeeded'), variant: 'success' } : { label: tl('Son çalışma hatalı', 'Last run failed'), variant: 'danger' };
};

const JobCard: React.FC<{
  job: AutomationJob;
  busy: boolean;
  onToggle: (job: AutomationJob) => void;
  onRun: (job: AutomationJob) => void;
}> = ({ job, busy, onToggle, onRun }) => {
  const [showLog, setShowLog] = useState(false);
  const badge = lastRunBadge(job);
  const failed = (job.last_run?.steps ?? []).filter((step) => step.exit_code !== 0);
  const link = JOB_LINKS[job.name];
  return (
    <SectionCard title={job.label} subtitle={job.schedule}>
      <div className="space-y-3" data-testid={`automation-job-${job.name}`}>
        <p className="text-sm text-secondary-text">{job.description}</p>
        <div className="flex flex-wrap items-center gap-2">
          <Badge variant={badge.variant} size="sm">{badge.label}</Badge>
          {job.last_run?.finished_at ? (
            <span className="text-xs text-secondary-text">
              {tl('Son:', 'Last:')} {fmtTime(job.last_run.finished_at)} ({job.last_run.trigger === 'manual' ? 'elle' : 'otomatik'})
            </span>
          ) : null}
          {job.restarts ? <span className="text-xs text-amber-300">{tl('Yeniden başlatma:', 'Restarts:')} {job.restarts}</span> : null}
          {link ? (
            <Link to={link.to} className="text-xs text-sky-300 underline-offset-2 hover:underline">
              {link.label} →
            </Link>
          ) : null}
        </div>
        {failed.length > 0 && !job.running ? (
          <p className="text-xs text-rose-300" data-testid={`automation-failed-${job.name}`}>
            {tl('Hatalı adım:', 'Failed step:')} {failed.map((step) => tl(`${step.command} (çıkış ${step.exit_code})`, `${step.command} (exit ${step.exit_code})`)).join(', ')}{tl('. Ayrıntı logda.', '. Details are in the log.')}
          </p>
        ) : null}
        {job.unavailable_reason ? (
          <p className="rounded-lg border border-amber-500/30 bg-amber-500/[0.06] px-3 py-2 text-xs text-amber-200">
            {job.unavailable_reason}
          </p>
        ) : null}
        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            role="switch"
            aria-checked={job.enabled}
            aria-label={tl(`${job.label} otomatik çalışma`, `${job.label} automatic run`)}
            disabled={busy || Boolean(job.unavailable_reason && !job.enabled)}
            onClick={() => onToggle(job)}
            className={`inline-flex h-9 items-center gap-2 rounded-lg border px-3 text-sm font-medium transition disabled:opacity-50 ${
              job.enabled
                ? 'border-emerald-500/50 bg-emerald-500/15 text-emerald-200'
                : 'border-border bg-card/70 text-secondary-text'
            }`}
          >
            <Power className="h-4 w-4" />
            {job.enabled ? tl('Otomatik: AÇIK', 'Automatic: ON') : tl('Otomatik: KAPALI', 'Automatic: OFF')}
          </button>
          {job.kind !== 'service' ? (
            <Button
              variant="secondary"
              size="sm"
              onClick={() => onRun(job)}
              disabled={busy || job.running || Boolean(job.unavailable_reason)}
              isLoading={job.running}
            >
              <Play className="mr-1.5 h-4 w-4" />
              {tl('Şimdi çalıştır', 'Run now')}
            </Button>
          ) : null}
          <button
            type="button"
            onClick={() => setShowLog((prev) => !prev)}
            className="inline-flex h-9 items-center gap-1.5 rounded-lg border border-border px-3 text-xs text-secondary-text"
          >
            <Terminal className="h-3.5 w-3.5" />
            {showLog ? tl('Logu gizle', 'Hide log') : tl('Logu göster', 'Show log')}
          </button>
        </div>
        {showLog ? (
          <pre
            data-testid={`automation-log-${job.name}`}
            className="max-h-72 overflow-auto rounded-lg border border-border/50 bg-black/40 p-3 font-mono text-[11px] leading-relaxed text-secondary-text"
          >
            {job.log_tail.length > 0 ? job.log_tail.join('\n') : tl('Henüz log yok.', 'No log yet.')}
          </pre>
        ) : null}
      </div>
    </SectionCard>
  );
};

const AutomationPage: React.FC = () => {
  const [status, setStatus] = useState<AutomationStatus | null>(null);
  const [error, setError] = useState<ParsedApiError | null>(null);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      setStatus(await automationApi.getStatus());
      setError(null);
    } catch (err) {
      setError(getParsedApiError(err));
    }
  }, []);

  useEffect(() => {
    void load();
    const timer = window.setInterval(() => {
      if (document.visibilityState === 'visible') void load();
    }, POLL_MS);
    return () => window.clearInterval(timer);
  }, [load]);

  const act = async (fn: () => Promise<AutomationStatus>) => {
    setBusy(true);
    try {
      setStatus(await fn());
      setError(null);
    } catch (err) {
      setError(getParsedApiError(err));
    } finally {
      setBusy(false);
    }
  };

  const windowsAction = async (action: 'register_logon' | 'remove_legacy_daily_task') => {
    setBusy(true);
    try {
      const result = await automationApi.windowsAction(action);
      setStatus(result.status);
      setNotice(result.ok ? tl('Tamamlandı.', 'Completed.') : tl(`Başarısız: ${result.output || tl('çıktı yok', 'no output')}`, `Failed: ${result.output || tl('çıktı yok', 'no output')}`));
      setError(null);
    } catch (err) {
      setError(getParsedApiError(err));
    } finally {
      setBusy(false);
    }
  };

  const windows = status?.windows;
  return (
    <AppPage>
      <PageHeader
        eyebrow={tl('Tek yer · düğmeye bas, gerisi kendiliğinden', 'One place · press the button, the rest runs by itself')}
        title={tl('Otomasyon Merkezi', 'Automation center')}
        description={tl('Tarayıcı, günlük sanal defter adımı ve motor sağlaması bu sunucunun içinde çalışır. Bir kez açın; sunucu her açıldığında kaldığı yerden sürer. Hiçbir görev gerçek emir göndermez.', 'The scanner, the daily paper book step and the engine check run inside this server. Turn them on once; they resume whenever the server starts. No job sends real orders.')}
      />

      {error ? <ApiErrorAlert error={error} /> : null}

      {status && !status.supervisor_active ? (
        <p className="rounded-xl border border-amber-500/30 bg-amber-500/[0.06] px-4 py-2.5 text-sm text-amber-200">
          {tl('Otomatik denetleyici bu sunucuda kapalı: zamanlanmış görevler çalışmaz, yalnızca "Şimdi çalıştır" kullanılabilir.', 'The automatic supervisor is off on this server: scheduled jobs do not run, only "Run now" is available.')}
        </p>
      ) : null}
      {(status?.warnings ?? []).map((warning) => (
        <p key={warning} className="rounded-xl border border-amber-500/30 bg-amber-500/[0.06] px-4 py-2.5 text-sm text-amber-200">
          {warning}
        </p>
      ))}
      {notice ? <p className="text-sm text-secondary-text" data-testid="automation-notice">{notice}</p> : null}

      {windows?.available ? (
        <SectionCard title="Windows" subtitle={tl('Bilgisayar açılınca her şeyin kendiliğinden başlaması için', 'To start everything automatically when the computer starts')}>
          <div className="flex flex-wrap items-center gap-2" data-testid="automation-windows">
            {windows.logon_task ? (
              <Badge variant="success" size="sm">{tl('Açılışta başlıyor', 'Starts with the computer')}</Badge>
            ) : (
              <Button variant="primary" size="sm" disabled={busy} onClick={() => void windowsAction('register_logon')}>
                <Bot className="mr-1.5 h-4 w-4" />
                {tl('Bilgisayar açılınca başlat', 'Start with the computer')}
              </Button>
            )}
            {windows.legacy_daily_task ? (
              <Button variant="secondary" size="sm" disabled={busy} onClick={() => void windowsAction('remove_legacy_daily_task')}>
                {tl('Eski günlük Windows görevini kaldır', 'Remove the old daily Windows task')}
              </Button>
            ) : null}
          </div>
        </SectionCard>
      ) : null}

      {!status ? (
        <p className="text-sm text-secondary-text">{tl('Yükleniyor…', 'Loading…')}</p>
      ) : (
        <div className="grid grid-cols-1 gap-3 xl:grid-cols-3">
          {status.jobs.map((job) => (
            <JobCard
              key={job.name}
              job={job}
              busy={busy}
              onToggle={(target) => void act(() => automationApi.setEnabled(target.name, !target.enabled))}
              onRun={(target) => void act(() => automationApi.runNow(target.name))}
            />
          ))}
        </div>
      )}
    </AppPage>
  );
};

export default AutomationPage;
