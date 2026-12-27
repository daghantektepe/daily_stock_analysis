import type React from 'react';
import { useCallback, useEffect, useMemo, useState } from 'react';
import {
  AlertTriangle,
  ArrowRight,
  BookOpen,
  Check,
  CheckCircle2,
  ClipboardCopy,
  RefreshCw,
  ShieldCheck,
  Sparkles,
  Terminal,
  Wallet,
  X,
} from 'lucide-react';
import { Link } from 'react-router-dom';
import {
  alphaApi,
  type SimpleBriefResponse,
  type SimpleProfileOption,
} from '../api/alpha';
import { bridgesApi, type MacroTrResponse, type TefasFundItem } from '../api/bridges';
import { getParsedApiError, type ParsedApiError } from '../api/error';
import { ApiErrorAlert, Button } from '../components/common';
import { PlainTermTooltip } from '../components/common/PlainTermTooltip';
import { openCopilotDrawer } from '../components/chat/copilotEvents';
import { cn } from '../utils/cn';
import { tl } from '../i18n/inline';

const TOUR_STORAGE_KEY = 'dsa.simpleWelcomeDismissed';

const TRY_PRESETS = [10_000, 50_000, 100_000, 500_000];
const USD_PRESETS = [1_000, 5_000, 10_000, 25_000];

const fmtMoney = (amount: number, currency: 'TRY' | 'USD'): string => {
  const formatted = amount.toLocaleString('tr-TR', {
    minimumFractionDigits: 0,
    maximumFractionDigits: 0,
  });
  return currency === 'TRY' ? `${formatted} ₺` : `$${formatted}`;
};

const SimpleInvestorHomePage: React.FC = () => {
  const [brief, setBrief] = useState<SimpleBriefResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<ParsedApiError | null>(null);
  const [selectedProfileId, setSelectedProfileId] = useState<string>('balanced');
  const [currency, setCurrency] = useState<'TRY' | 'USD'>('TRY');
  const [budgetRaw, setBudgetRaw] = useState<string>('100000');
  const [copied, setCopied] = useState(false);
  const [liveTefasByProxy, setLiveTefasByProxy] = useState<Record<string, TefasFundItem[]>>({});
  const [liveMacro, setLiveMacro] = useState<MacroTrResponse | null>(null);
  const [showWelcome, setShowWelcome] = useState<boolean>(() => {
    try {
      return window.localStorage.getItem(TOUR_STORAGE_KEY) !== '1';
    } catch {
      return true;
    }
  });

  const loadBrief = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [briefRes, tefasRes, macroRes] = await Promise.allSettled([
        alphaApi.getSimpleBrief(),
        bridgesApi.getTefasFunds(),
        bridgesApi.getMacroTr(),
      ]);
      if (briefRes.status === 'rejected') {
        throw briefRes.reason;
      }
      setBrief(briefRes.value);
      if (tefasRes.status === 'fulfilled' && Array.isArray(tefasRes.value?.funds)) {
        const grouped: Record<string, TefasFundItem[]> = {};
        for (const fund of tefasRes.value.funds) {
          const proxy = (fund.globalProxy || '').toUpperCase();
          if (!proxy) continue;
          if (!grouped[proxy]) grouped[proxy] = [];
          grouped[proxy].push(fund);
        }
        setLiveTefasByProxy(grouped);
      }
      if (macroRes.status === 'fulfilled' && macroRes.value) {
        setLiveMacro(macroRes.value);
      }
    } catch (err) {
      setError(getParsedApiError(err));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    const timer = window.setTimeout(() => {
      void loadBrief();
    }, 0);
    return () => window.clearTimeout(timer);
  }, [loadBrief]);

  const dismissWelcome = () => {
    setShowWelcome(false);
    try {
      window.localStorage.setItem(TOUR_STORAGE_KEY, '1');
    } catch {
      // ignore storage errors
    }
  };

  const budgetNumber = useMemo(() => {
    const cleaned = budgetRaw.replace(/[^0-9.,]/g, '').replace(',', '.');
    const parsed = Number.parseFloat(cleaned);
    return Number.isFinite(parsed) && parsed > 0 ? parsed : 0;
  }, [budgetRaw]);

  // No invented FX: without a live or snapshot rate the TL/USD conversion is hidden.
  const usdtry: number | null =
    (liveMacro?.usdTry && liveMacro.usdTry > 0 ? liveMacro.usdTry : null) ??
    (brief?.usdtry_rate && brief.usdtry_rate > 0 ? brief.usdtry_rate : null);
  const convert = (amount: number): number | null =>
    usdtry === null ? null : currency === 'TRY' ? amount / usdtry : amount * usdtry;
  const dataStatus = brief?.data_status;
  const asOfLabel = brief?.as_of_date || 'bilinmiyor';

  const activeProfile: SimpleProfileOption | null = useMemo(() => {
    const list = brief?.profiles ?? [];
    if (list.length === 0) return null;
    return list.find((p) => p.id === selectedProfileId) ?? list.find((p) => p.recommended) ?? list[0];
  }, [brief, selectedProfileId]);

  const estimatedAnnualCost = useMemo(() => {
    if (!activeProfile || budgetNumber <= 0) return 0;
    return budgetNumber * (activeProfile.estimated_annual_cost_pct / 100);
  }, [activeProfile, budgetNumber]);

  const handleCurrencySwitch = (nextCurrency: 'TRY' | 'USD') => {
    if (nextCurrency === currency) return;
    setCurrency(nextCurrency);
    setBudgetRaw(nextCurrency === 'TRY' ? '100000' : '5000');
  };

  const buildShoppingListText = (): string => {
    if (!activeProfile || !brief) return '';
    const lines: string[] = [
      tl(`Yatırım Sepeti Özeti (veri tarihi: ${asOfLabel}) — ${activeProfile.title}`, `Investment basket summary (data date: ${asOfLabel}) — ${activeProfile.title}`),
      tl(`Piyasa Hava Durumu: ${brief.weather.emoji} ${brief.weather.badge_label}`, `Market weather: ${brief.weather.emoji} ${brief.weather.badge_label}`),
      tl(`Bütçe: ${fmtMoney(budgetNumber, currency)}${usdtry !== null ? tl(` (Kur referansı: 1 $ ≈ ${usdtry.toFixed(2)} ₺)`, ` (Reference rate: $1 ≈ ${usdtry.toFixed(2)} ₺)`) : ''}`, `Budget: ${fmtMoney(budgetNumber, currency)}${usdtry !== null ? tl(` (Kur referansı: 1 $ ≈ ${usdtry.toFixed(2)} ₺)`, ` (Reference rate: $1 ≈ ${usdtry.toFixed(2)} ₺)`) : ''}`),
      ...(dataStatus && dataStatus.state !== 'ok' && dataStatus.message ? [tl(`Uyarı: ${dataStatus.message}`, `Warning: ${dataStatus.message}`)] : []),
      '',
    ];
    for (const item of activeProfile.assets) {
      const sliceAmount = (budgetNumber * item.weight_pct) / 100;
      const altAmount = convert(sliceAmount);
      const altCurrency = currency === 'TRY' ? 'USD' : 'TRY';
      lines.push(
        `- ${tl('%', '')}${item.weight_pct.toFixed(1)}${tl('', '%')} → ${fmtMoney(sliceAmount, currency)}${altAmount !== null ? ` (~${fmtMoney(altAmount, altCurrency)})` : ''} | ${item.symbol} (${item.plain_name})`,
      );
      lines.push(tl(`  Midas / Banka karşılığı: ${item.midas_hint}`, `  Midas / bank equivalent: ${item.midas_hint}`));
    }
    lines.push('', tl('Not: Yalnızca karar destek amaçlıdır; otomatik emir gönderilmez.', 'Note: For decision support only; no automatic orders are sent.'));
    return lines.join('\n');
  };

  const handleCopyShoppingList = async () => {
    const text = buildShoppingListText();
    if (!text) return;
    try {
      await navigator.clipboard.writeText(text);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 2400);
    } catch {
      // Clipboard fallback ignored
    }
  };

  const askAssistantPlain = () => {
    const profileLabel = activeProfile?.title ?? tl('Dengeli Kalkan', 'Balanced shield');
    openCopilotDrawer(
      tl(`Finans terimi kullanmadan, anneme anlatır gibi sade Türkçe ile açıkla: Bugünkü piyasa hava durumu (${brief?.weather.badge_label ?? tl('güncel', 'current')}), "${profileLabel}" sepeti ve ${fmtMoney(budgetNumber, currency)} bütçe için neden bu dağılım öneriliyor? Midas veya Türk bankasındaki TEFAS fonlarıyla bunu nasıl sakin şekilde uygularım?`, `Explain in plain English without financial jargon, as if to a parent: why is this allocation suggested for today's market weather (${brief?.weather.badge_label ?? tl('güncel', 'current')}), the "${profileLabel}" basket and a budget of ${fmtMoney(budgetNumber, currency)}? How can I follow it calmly with Midas or the TEFAS funds at a Turkish bank?`),
    );
  };

  const weatherToneClass =
    brief?.weather.status === 'sunny'
      ? 'border-emerald-500/40 bg-emerald-500/8'
      : brief?.weather.status === 'cloudy'
        ? 'border-sky-500/40 bg-sky-500/8'
        : brief?.weather.status === 'unknown'
          ? 'border-border/70 bg-card/80'
          : 'border-amber-500/40 bg-amber-500/8';

  const weatherBadgeClass =
    brief?.weather.status === 'sunny'
      ? 'border-emerald-500/40 bg-emerald-500/15 text-emerald-400'
      : brief?.weather.status === 'cloudy'
        ? 'border-sky-500/40 bg-sky-500/15 text-sky-400'
        : brief?.weather.status === 'unknown'
          ? 'border-border/70 bg-background/60 text-secondary-text'
          : 'border-amber-500/40 bg-amber-500/15 text-amber-400';

  return (
    <div className="mx-auto max-w-6xl space-y-5 px-3 pb-10 pt-2 sm:px-6 lg:px-4">
      {/* Header */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <span className="inline-flex items-center gap-1.5 rounded-full border border-emerald-500/30 bg-emerald-500/10 px-2.5 py-0.5 text-[11px] font-semibold text-emerald-400">
            <Sparkles className="h-3 w-3" />
            {tl('Basit Mod · Herkes İçin Sade Yatırım Rehberi', 'Simple mode · Plain investing guide for everyone')}
          </span>
          <h1 className="mt-1.5 text-xl font-bold tracking-tight text-foreground sm:text-2xl">
            {tl('Bugün Ne Yapmalıyım?', 'What should I do today?')}
          </h1>
          <p className="mt-0.5 text-sm text-secondary-text">
            {tl('Karmaşık grafikler ve borsa jargonu olmadan, paranı koruyarak adım adım ne yapacağını gör.', 'See what to do step by step while protecting your money, without complex charts or market jargon.')}
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <Link
            to="/guide"
            className="inline-flex items-center gap-1.5 rounded-xl border border-border/70 bg-card px-3 py-2 text-xs font-medium text-foreground transition-colors hover:bg-hover"
          >
            <BookOpen className="h-3.5 w-3.5 text-primary" />
            <span>{tl('30 Saniyede Öğren', 'Learn in 30 seconds')}</span>
          </Link>
          <Button
            variant="secondary"
            size="sm"
            onClick={() => void loadBrief()}
            disabled={loading}
          >
            <RefreshCw className={cn('mr-1.5 h-3.5 w-3.5', loading && 'animate-spin')} />
            {tl('Yenile', 'Refresh')}
          </Button>
        </div>
      </div>

      {error ? <ApiErrorAlert error={error} /> : null}

      {/* Dismissible 3-Step Welcome Tour */}
      {showWelcome ? (
        <div className="relative rounded-2xl border border-primary/35 bg-primary/5 p-4">
          <button
            type="button"
            onClick={dismissWelcome}
            aria-label={tl('Hoş geldin rehberini gizle', 'Hide the welcome guide')}
            className="absolute right-3 top-3 rounded-lg p-1 text-secondary-text hover:bg-hover hover:text-foreground"
          >
            <X className="h-4 w-4" />
          </button>
          <p className="text-xs font-semibold uppercase tracking-wide text-primary">
            {tl('İlk Kez Geliyorsan — 3 Adımda Başla', 'New here? Start in 3 steps')}
          </p>
          <div className="mt-2.5 grid grid-cols-1 gap-3 text-xs sm:grid-cols-3">
            <div className="rounded-xl border border-border/50 bg-card/80 p-3">
              <p className="font-semibold text-foreground">{tl('1. Hava Durumuna Bak', '1. Check the weather')}</p>
              <p className="mt-1 text-secondary-text">
                {tl('Fırtınalıysa sistem kalkanı açar; güneşliyse büyüme sepetini önerir.', 'If it is stormy the system raises its shield; if it is sunny it suggests the growth basket.')}
              </p>
            </div>
            <div className="rounded-xl border border-border/50 bg-card/80 p-3">
              <p className="font-semibold text-foreground">{tl('2. Bütçeni Yaz', '2. Enter your budget')}</p>
              <p className="mt-1 text-secondary-text">
                {tl('Aşağıya TL veya Dolar tutarını gir; program her kalemi kuruşu kuruşuna bölsün.', 'Enter an amount in lira or dollars below; the program splits it across the items to the cent.')}
              </p>
            </div>
            <div className="rounded-xl border border-border/50 bg-card/80 p-3">
              <p className="font-semibold text-foreground">{tl('3. Ayda 1 Kez Kontrol Et', '3. Check once a month')}</p>
              <p className="mt-1 text-secondary-text">
                {tl('Her gün ekran izleme. Anlamadığın her kelimenin yanındaki ? işaretine tıkla.', "Don't watch the screen every day. Click the ? next to any word you don't know.")}
              </p>
            </div>
          </div>
        </div>
      ) : null}

      {/* Loading skeleton */}
      {loading && !brief ? (
        <div className="rounded-2xl border border-border/60 bg-card/70 p-8 text-center text-sm text-secondary-text">
          {tl('Güncel piyasa hava durumu ve güvenli sepetler hazırlanıyor...', "Preparing today's market weather and the safe baskets...")}
        </div>
      ) : null}

      {brief ? (
        <>
          {dataStatus && dataStatus.state !== 'ok' && dataStatus.message ? (
            <div
              role="status"
              data-testid="simple-data-status"
              className={cn(
                'flex items-start gap-2.5 rounded-2xl border px-4 py-3 text-xs leading-relaxed',
                dataStatus.state === 'missing'
                  ? 'border-rose-500/40 bg-rose-500/10 text-rose-200'
                  : 'border-amber-500/40 bg-amber-500/10 text-amber-200',
              )}
            >
              <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
              <span>{dataStatus.message}</span>
            </div>
          ) : null}

          {/* CARD 1: Market Weather Traffic Light */}
          <section
            aria-label={tl('Piyasa Hava Durumu', 'Market weather')}
            className={cn('rounded-3xl border p-5 shadow-soft-card sm:p-6', weatherToneClass)}
          >
            <div className="flex flex-wrap items-start justify-between gap-4">
              <div className="flex items-start gap-4">
                <div
                  className="flex h-14 w-14 shrink-0 items-center justify-center rounded-2xl border border-border/50 bg-card/90 text-3xl shadow-sm"
                  aria-hidden="true"
                >
                  {brief.weather.emoji}
                </div>
                <div className="space-y-1.5">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className={cn('rounded-full border px-2.5 py-0.5 text-xs font-semibold', weatherBadgeClass)}>
                      {brief.weather.badge_label}
                    </span>
                    <span className="text-xs text-secondary-text">
                      {tl('Veri tarihi:', 'Data date:')} <strong className="text-foreground">{asOfLabel}</strong>
                    </span>
                    <PlainTermTooltip termKey="risk_off" label={tl('Bu ne demek?', 'What does this mean?')} />
                  </div>
                  <h2 className="text-lg font-bold text-foreground sm:text-xl">
                    {brief.weather.headline}
                  </h2>
                  <p className="max-w-3xl text-sm leading-relaxed text-foreground/90">
                    {brief.weather.plain_summary}
                  </p>
                </div>
              </div>

              <div className="rounded-2xl border border-border/60 bg-card/85 px-4 py-3 text-right">
                <p className="text-[11px] font-medium text-secondary-text">{tl('Güvenli Liman Payı', 'Safe haven share')}</p>
                <p className="mt-0.5 font-mono text-2xl font-bold text-foreground">
                  {brief.weather.protection_pct !== null && brief.weather.protection_pct !== undefined
                    ? tl(`%${brief.weather.protection_pct.toFixed(0)}`, `${brief.weather.protection_pct.toFixed(0)}%`)
                    : '—'}
                </p>
                <p className="text-[11px] text-emerald-400">{tl('Otomatik emir kapalı', 'Automatic orders off')}</p>
              </div>
            </div>

            <div className="mt-4 flex items-start gap-2.5 rounded-2xl border border-border/50 bg-card/75 px-4 py-3 text-xs leading-relaxed text-secondary-text">
              <ShieldCheck className="mt-0.5 h-4 w-4 shrink-0 text-emerald-400" />
              <span>{brief.weather.behavioral_guard}</span>
            </div>
          </section>

          {/* CARD 2: Composer-Style Visual Decision Flow */}
          <section className="rounded-2xl border border-border/70 bg-card/80 p-5 shadow-soft-card">
            <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
              <div>
                <h2 className="text-base font-semibold text-foreground">
                  {tl('Robot Neden Bu Kararı Verdi?', 'Why did the robot decide this?')}
                </h2>
                <p className="text-xs text-secondary-text">
                  {tl('Tahmin ya da duyum değil; 3 basit ve şeffaf kural adımı.', 'No forecasts or tips; 3 simple, transparent rule steps.')}
                </p>
              </div>
              <button
                type="button"
                onClick={askAssistantPlain}
                className="inline-flex cursor-pointer items-center gap-1.5 rounded-xl border border-emerald-500/40 bg-emerald-500/10 px-3 py-1.5 text-xs font-medium text-emerald-400 transition-colors hover:bg-emerald-500/20"
              >
                <Terminal className="h-3.5 w-3.5" />
                <span>{tl('Asistana Sade Anlattır', 'Ask the assistant to explain')}</span>
              </button>
            </div>

            <div className="grid grid-cols-1 gap-3 md:grid-cols-3">
              {brief.decision_steps.map((step, idx) => (
                <div
                  key={step.step}
                  className="relative flex flex-col justify-between rounded-2xl border border-border/60 bg-background/55 p-4"
                >
                  <div>
                    <div className="flex items-center justify-between gap-2">
                      <span className="inline-flex h-6 w-6 items-center justify-center rounded-full bg-primary/15 font-mono text-xs font-bold text-primary">
                        {step.step}
                      </span>
                      {step.glossary_term ? <PlainTermTooltip termKey={step.glossary_term} /> : null}
                    </div>
                    <h3 className="mt-2.5 text-sm font-semibold text-foreground">{step.title}</h3>
                    <p className="mt-1 text-xs leading-relaxed text-secondary-text">{step.explanation}</p>
                  </div>
                  {idx < brief.decision_steps.length - 1 ? (
                    <ArrowRight
                      className="mt-3 hidden h-4 w-4 self-end text-secondary-text/50 md:block"
                      aria-hidden="true"
                    />
                  ) : null}
                </div>
              ))}
            </div>
          </section>

          {/* CARD 3: Interactive Budget Calculator & Turkish Equivalents */}
          <section className="rounded-2xl border border-border/70 bg-card/85 p-5 shadow-soft-card">
            <div className="flex flex-wrap items-start justify-between gap-3">
              <div>
                <h2 className="flex items-center gap-2 text-base font-semibold text-foreground">
                  <Wallet className="h-4 w-4 text-primary" />
                  <span>{tl('Paramı Nasıl Böleyim? (Adım Adım Sepet Hesaplayıcı)', 'How should I split my money? (Step-by-step basket calculator)')}</span>
                </h2>
                <p className="mt-0.5 text-xs text-secondary-text">
                  {tl('Tutarını yaz ve sana uyan sakinlik düzeyini seç — hem Midas ABD hem Türk Bankası TEFAS karşılığını gör.', 'Enter an amount and choose the calm level that suits you — see both the Midas US and the Turkish bank TEFAS equivalents.')}
                </p>
              </div>

              {/* Currency Switch */}
              <div className="inline-flex rounded-xl border border-border/70 bg-background/60 p-1 text-xs">
                <button
                  type="button"
                  onClick={() => handleCurrencySwitch('TRY')}
                  className={cn(
                    'cursor-pointer rounded-lg px-3 py-1 font-semibold transition-colors',
                    currency === 'TRY'
                      ? 'bg-primary text-primary-foreground'
                      : 'text-secondary-text hover:text-foreground',
                  )}
                >
                  {tl('TL (₺)', 'Lira (₺)')}
                </button>
                <button
                  type="button"
                  onClick={() => handleCurrencySwitch('USD')}
                  className={cn(
                    'cursor-pointer rounded-lg px-3 py-1 font-semibold transition-colors',
                    currency === 'USD'
                      ? 'bg-primary text-primary-foreground'
                      : 'text-secondary-text hover:text-foreground',
                  )}
                >
                  {tl('Dolar ($)', 'Dollar ($)')}
                </button>
              </div>
            </div>

            {/* Budget Input + Quick Presets */}
            <div className="mt-4 flex flex-wrap items-center gap-3 rounded-2xl border border-border/60 bg-background/50 p-3.5">
              <div className="min-w-[180px] flex-1">
                <label htmlFor="simple-budget-input" className="block text-[11px] font-medium text-secondary-text">
                  {tl('Yatırmayı düşündüğün tutar (', 'Amount you plan to invest (')}{currency === 'TRY' ? tl('Türk Lirası', 'Turkish lira') : tl('ABD Doları', 'US dollars')})
                </label>
                <input
                  id="simple-budget-input"
                  type="text"
                  inputMode="decimal"
                  value={budgetRaw}
                  onChange={(e) => setBudgetRaw(e.target.value)}
                  className="mt-1 w-full rounded-xl border border-border/70 bg-card px-3 py-2 font-mono text-base font-bold text-foreground focus:border-primary focus:outline-none"
                />
              </div>
              <div className="flex flex-wrap items-center gap-1.5">
                {(currency === 'TRY' ? TRY_PRESETS : USD_PRESETS).map((preset) => (
                  <button
                    key={preset}
                    type="button"
                    onClick={() => setBudgetRaw(String(preset))}
                    className={cn(
                      'cursor-pointer rounded-xl border px-2.5 py-1.5 font-mono text-xs font-medium transition-colors',
                      budgetNumber === preset
                        ? 'border-primary bg-primary/15 text-primary'
                        : 'border-border/60 bg-card text-secondary-text hover:bg-hover hover:text-foreground',
                    )}
                  >
                    {fmtMoney(preset, currency)}
                  </button>
                ))}
              </div>
              <p className="w-full text-[11px] text-secondary-text sm:w-auto">
                {tl('Yaklaşık karşılık:', 'Approximate equivalent:')}{' '}
                <strong className="font-mono text-foreground">
                  {usdtry !== null ? fmtMoney(convert(budgetNumber) ?? 0, currency === 'TRY' ? 'USD' : 'TRY') : '—'}
                </strong>{' '}
                {usdtry !== null ? `(1 $ ≈ ${usdtry.toFixed(2)} ₺)` : tl('(kur verisi yok)', '(no exchange rate)')}
              </p>
            </div>

            {brief.profiles.length === 0 ? (
              <p
                data-testid="simple-no-profiles"
                className="mt-4 rounded-2xl border border-border/60 bg-background/50 px-4 py-3 text-xs text-secondary-text"
              >
                {tl('Strateji verisi olmadığı için bugün önerilecek bir sepet yok. Tahmine dayalı bir dağılım göstermiyoruz.', "There is no strategy data, so there is no basket to suggest today. We don't show guesses.")}
              </p>
            ) : null}

            {/* Risk Profile Selector Cards */}
            <div
              className={cn(
                'mt-4 grid grid-cols-1 gap-3',
                brief.profiles.length >= 4 ? 'md:grid-cols-2 xl:grid-cols-4' : 'md:grid-cols-3',
              )}
            >
              {brief.profiles.map((profile) => {
                const selected = activeProfile?.id === profile.id;
                return (
                  <button
                    key={profile.id}
                    type="button"
                    onClick={() => setSelectedProfileId(profile.id)}
                    className={cn(
                      'cursor-pointer rounded-2xl border p-4 text-left transition-all',
                      selected
                        ? 'border-primary bg-primary/10 ring-1 ring-primary/40'
                        : 'border-border/60 bg-background/45 hover:border-border hover:bg-hover/40',
                    )}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-lg" aria-hidden="true">{profile.emoji}</span>
                      {profile.recommended ? (
                        <span className="rounded-full border border-emerald-500/40 bg-emerald-500/15 px-2 py-0.5 text-[10px] font-semibold text-emerald-400">
                          {tl('Standart Öneri', 'Standard suggestion')}
                        </span>
                      ) : null}
                    </div>
                    <p className="mt-2 text-sm font-bold text-foreground">{profile.title}</p>
                    <p className="mt-1 text-xs leading-relaxed text-secondary-text">{profile.subtitle}</p>
                    <div className="mt-3 flex flex-wrap items-center gap-x-3 gap-y-1 text-[11px] text-secondary-text">
                      <span>
                        {tl('En kötü kriz:', 'Worst crisis:')}{' '}
                        <strong className="font-mono text-foreground">
                          {profile.historical_max_dd_pct !== null && profile.historical_max_dd_pct !== undefined
                            ? tl(`%${profile.historical_max_dd_pct.toFixed(1)}`, `${profile.historical_max_dd_pct.toFixed(1)}%`)
                            : '—'}
                        </strong>
                      </span>
                      <span>·</span>
                      <span>{profile.rebalance_cadence}</span>
                    </div>
                  </button>
                );
              })}
            </div>

            {/* Concrete Basket Breakdown */}
            {activeProfile ? (
              <div className="mt-5 space-y-3">
                <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-border/50 bg-background/40 px-3.5 py-2.5 text-xs">
                  <div className="flex flex-wrap items-center gap-2 text-secondary-text">
                    <span>
                      {tl('Seçili sepet:', 'Selected basket:')} <strong className="text-foreground">{activeProfile.title}</strong>
                    </span>
                    <span>·</span>
                    <span>
                      {tl('Tahmini yıllık işlem masrafı:', 'Estimated yearly trading cost:')}{' '}
                      <strong className="font-mono text-foreground">
                        ~{fmtMoney(Math.max(1, Math.round(estimatedAnnualCost)), currency)}
                      </strong>{' '}
                      ({tl('%', '')}{activeProfile.estimated_annual_cost_pct.toFixed(2)}{tl('', '%')})
                    </span>
                    <PlainTermTooltip termKey="slippage" />
                  </div>
                  <div className="flex flex-wrap items-center gap-2">
                    <Button variant="primary" size="sm" onClick={() => void handleCopyShoppingList()}>
                      {copied ? (
                        <>
                          <Check className="mr-1.5 h-3.5 w-3.5" />
                          {tl('Liste Kopyalandı!', 'List copied!')}
                        </>
                      ) : (
                        <>
                          <ClipboardCopy className="mr-1.5 h-3.5 w-3.5" />
                          {tl('Midas / Banka Listesini Kopyala', 'Copy the Midas / bank list')}
                        </>
                      )}
                    </Button>
                  </div>
                </div>

                <div className="space-y-2.5">
                  {activeProfile.assets.map((asset) => {
                    const primaryAmt = (budgetNumber * asset.weight_pct) / 100;
                    const altAmt = convert(primaryAmt);
                    const altCur = currency === 'TRY' ? 'USD' : 'TRY';
                    return (
                      <div
                        key={asset.symbol}
                        className="rounded-2xl border border-border/60 bg-background/55 p-4"
                      >
                        <div className="flex flex-wrap items-start justify-between gap-3">
                          <div className="min-w-0 flex-1">
                            <div className="flex flex-wrap items-center gap-2">
                              <span className="rounded-lg bg-primary/15 px-2 py-0.5 font-mono text-xs font-bold text-primary">
                                {asset.symbol}
                              </span>
                              <span className="text-sm font-semibold text-foreground">{asset.plain_name}</span>
                              <span className="rounded-full border border-border/60 bg-card px-2 py-0.5 text-[10px] text-secondary-text">
                                Risk: {asset.risk_level}
                              </span>
                            </div>
                            <p className="mt-1 text-xs leading-relaxed text-secondary-text">{asset.role}</p>
                            <div className="mt-2 inline-flex flex-wrap items-center gap-1.5 rounded-xl border border-sky-500/30 bg-sky-500/8 px-2.5 py-1 text-[11px] text-sky-300">
                              <span className="font-semibold">{tl('Türkiye Banka / Midas Karşılığı:', 'Turkish bank / Midas equivalent:')}</span>
                              <span>{asset.tr_equivalent}</span>
                              <PlainTermTooltip termKey="tefas" />
                            </div>
                            {liveTefasByProxy[asset.symbol] && liveTefasByProxy[asset.symbol].length > 0 ? (
                              <div className="mt-1.5 flex flex-wrap gap-1.5 text-[11px]">
                                {liveTefasByProxy[asset.symbol].slice(0, 2).map((fund) => (
                                  <span
                                    key={fund.code}
                                    className="inline-flex items-center gap-1 rounded-lg border border-border/50 bg-card px-2 py-0.5 font-mono text-secondary-text"
                                  >
                                    <strong className="text-foreground">{fund.code}</strong>
                                    {fund.priceTry !== null ? (
                                      <span>· {fund.priceTry.toFixed(4)} ₺</span>
                                    ) : null}
                                    {fund.dailyReturnPct !== null ? (
                                      <span className={fund.dailyReturnPct >= 0 ? 'text-emerald-400' : 'text-rose-400'}>
                                        ({fund.dailyReturnPct >= 0 ? '+' : ''}
                                        {fund.dailyReturnPct.toFixed(2)}%)
                                      </span>
                                    ) : null}
                                  </span>
                                ))}
                              </div>
                            ) : null}
                          </div>

                          <div className="shrink-0 text-right">
                            <p className="font-mono text-lg font-bold text-foreground">
                              {fmtMoney(primaryAmt, currency)}
                            </p>
                            <p className="font-mono text-xs text-secondary-text">
                              {tl('%', '')}{asset.weight_pct.toFixed(1)}{tl('', '%')}
                              {altAmt !== null ? ` · ~${fmtMoney(altAmt, altCur)}` : ''}
                            </p>
                          </div>
                        </div>

                        <div className="mt-2.5 h-1.5 w-full overflow-hidden rounded-full bg-border/40">
                          <div
                            className="h-full rounded-full bg-primary"
                            style={{ width: `${Math.min(100, asset.weight_pct)}%` }}
                          />
                        </div>
                      </div>
                    );
                  })}
                </div>
              </div>
            ) : null}
          </section>

          {/* CARD 4: Live 120-Day Forward Exam Transparency */}
          {brief.paper_exam.length > 0 ? (
            <section className="rounded-2xl border border-border/70 bg-card/80 p-5 shadow-soft-card">
              <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
                <div>
                  <h2 className="flex items-center gap-2 text-base font-semibold text-foreground">
                    <CheckCircle2 className="h-4 w-4 text-sky-400" />
                    <span>{tl('Sanal Kasa Canlı Sınavı (Şeffaflık Paneli)', 'Live paper test (transparency panel)')}</span>
                    <PlainTermTooltip termKey="forward_gate" label={tl('Nedir?', 'What is it?')} />
                  </h2>
                  <p className="mt-0.5 text-xs text-secondary-text">
                    {tl('Sadece geçmiş testlere güvenmiyoruz — dondurulmuş stratejiler gerçek piyasa fiyatlarıyla her gün sanal kasada sınanıyor.', "We don't rely on backtests alone — frozen strategies are tested every day at real market prices in a paper account.")}
                  </p>
                </div>
                <Link
                  to="/discover"
                  className="text-xs font-medium text-primary hover:underline"
                >
                  {tl('Detaylı Uzman Raporunu Aç →', 'Open the detailed expert report →')}
                </Link>
              </div>

              <div
                className={cn(
                  'grid grid-cols-1 gap-3',
                  brief.paper_exam.length >= 4 ? 'md:grid-cols-2 xl:grid-cols-4' : 'md:grid-cols-3',
                )}
              >
                {brief.paper_exam.map((item) => {
                  const pct = Math.min(100, Math.round((item.forward_days / item.target_days) * 100));
                  return (
                    <div
                      key={item.strategy_key}
                      className="rounded-2xl border border-border/60 bg-background/50 p-4"
                    >
                      <p className="text-sm font-semibold text-foreground">{item.plain_label}</p>
                      <p className="mt-0.5 text-[11px] text-secondary-text">{item.status_plain}</p>

                      <div className="mt-3 flex items-baseline justify-between">
                        <span className="font-mono text-lg font-bold text-foreground">
                          ${item.nav_usd.toLocaleString('tr-TR', { maximumFractionDigits: 0 })}
                        </span>
                        <span
                          className={cn(
                            'font-mono text-xs font-semibold',
                            item.return_pct >= 0 ? 'text-emerald-400' : 'text-rose-400',
                          )}
                        >
                          {item.return_pct >= 0 ? '+' : ''}
                          {item.return_pct.toFixed(2)}%
                        </span>
                      </div>
                      <p className="mt-1 text-[11px] text-secondary-text">
                        {tl('100.000 ₺ başlangıçla karşılığı:', 'Value of a 100,000 ₺ start:')}{' '}
                        <strong className="font-mono text-foreground">
                          {Math.round(100000 * (1 + item.return_pct / 100)).toLocaleString('tr-TR')} ₺
                        </strong>
                      </p>
                      {item.benchmark_return_pct !== null && item.benchmark_return_pct !== undefined ? (
                        <p className="mt-0.5 text-[11px] text-secondary-text">
                          {tl('Aynı sürede ABD Borsası (SPY):', 'US market (SPY) over the same period:')}{' '}
                          <strong className="font-mono text-foreground">
                            {item.benchmark_return_pct >= 0 ? '+' : ''}
                            {item.benchmark_return_pct.toFixed(2)}%
                          </strong>
                        </p>
                      ) : null}

                      <div className="mt-3">
                        <div className="mb-1 flex justify-between font-mono text-[10px] text-secondary-text">
                          <span>{tl('120 Günlük Sınav', '120-day test')}</span>
                          <span>{item.forward_days} / {item.target_days}</span>
                        </div>
                        <div className="h-1.5 w-full overflow-hidden rounded-full bg-border/50">
                          <div className="h-full rounded-full bg-sky-400" style={{ width: `${pct}%` }} />
                        </div>
                      </div>
                    </div>
                  );
                })}
              </div>
            </section>
          ) : null}

          {/* Honest AI Signal Accuracy vs Index Line */}
          {brief.signal_accuracy ? (
            <div
              data-testid="simple-signal-accuracy"
              className={cn(
                'rounded-2xl border px-4 py-3 text-xs',
                brief.signal_accuracy.data_status === 'ok'
                  ? brief.signal_accuracy.proven_vs_benchmark
                    ? 'border-emerald-500/35 bg-emerald-500/10 text-emerald-200'
                    : 'border-amber-500/35 bg-amber-500/10 text-amber-200'
                  : 'border-border/60 bg-card/75 text-secondary-text',
              )}
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex flex-wrap items-center gap-2">
                  <Sparkles className="h-3.5 w-3.5 shrink-0 text-primary" />
                  <span className="font-medium text-foreground">{brief.signal_accuracy.summary_line}</span>
                  {brief.signal_accuracy.data_status === 'ok' && brief.signal_accuracy.proven_vs_benchmark === false ? (
                    <span className="rounded-md border border-amber-500/40 bg-amber-500/15 px-2 py-0.5 font-mono text-[10px] font-semibold text-amber-300">
                      {tl('başarısı kanıtlanmadı', 'not proven')}
                    </span>
                  ) : null}
                  {brief.signal_accuracy.data_status === 'ok' && brief.signal_accuracy.proven_vs_benchmark === true ? (
                    <span className="rounded-md border border-emerald-500/40 bg-emerald-500/15 px-2 py-0.5 font-mono text-[10px] font-semibold text-emerald-300">
                      {tl('endeksi geçti (%90 GA)', 'beat the index (90% CI)')}
                    </span>
                  ) : null}
                </div>
                <span className="font-mono text-[11px] text-secondary-text">
                  {brief.signal_accuracy.data_status === 'missing'
                    ? tl('Veri yok', 'No data')
                    : tl(`${brief.signal_accuracy.n}/${brief.signal_accuracy.min_sample} yönlü öneri`, `${brief.signal_accuracy.n}/${brief.signal_accuracy.min_sample} directional calls`)}
                </span>
              </div>
              {brief.signal_accuracy.preview_line || brief.signal_accuracy.weekly_watch_line ? (
                <div className="mt-1.5 flex flex-wrap items-center justify-between gap-2 text-[11px] text-secondary-text">
                  {brief.signal_accuracy.preview_line ? <span>{brief.signal_accuracy.preview_line}</span> : <span />}
                  {brief.signal_accuracy.weekly_watch_line ? (
                    <span className="font-mono">{brief.signal_accuracy.weekly_watch_line}</span>
                  ) : null}
                </div>
              ) : null}
            </div>
          ) : null}

          {/* Honest Disclaimer Footer */}
          <div className="rounded-2xl border border-border/60 bg-background/50 px-4 py-3 text-xs leading-relaxed text-secondary-text">
            <strong className="text-foreground">{tl('Güvenlik & Şeffaflık Notu:', 'Safety & transparency note:')} </strong>
            {brief.disclaimer}
          </div>
        </>
      ) : null}
    </div>
  );
};

export default SimpleInvestorHomePage;
