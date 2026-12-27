import type React from 'react';
import { useCallback, useState } from 'react';
import {
  BarChart3,
  Compass,
  ExternalLink,
  FileText,
  Play,
  RefreshCw,
  Sparkles,
  TrendingUp,
  Trophy,
  UserCheck,
} from 'lucide-react';
import { useNavigate } from 'react-router-dom';
import {
  alphaApi,
  type BistCandidateItem,
  type CryptoTrendResponse,
  type Form4ClusterItem,
  type Form4StudyResponse,
  type KapContractItem,
  type PeadCandidateItem,
  type PeadStudyResponse,
  type UsQuantCandidateItem,
} from '../api/alpha';
import { analysisApi } from '../api/analysis';
import { getParsedApiError, type ParsedApiError } from '../api/error';
import {
  ApiErrorAlert,
  AppPage,
  Badge,
  Button,
  Card,
  ConfirmDialog,
  EmptyState,
  InlineAlert,
  PageHeader,
  SectionCard,
  StatCard,
} from '../components/common';
import { TournamentTabPanel } from '../components/quant/TournamentTabPanel';
import { tl } from '../i18n/inline';

type DiscoverTab = 'tournament' | 'claude' | 'us' | 'form4' | 'pead' | 'bist';

function fmtPct(val?: number | null, digits = 1): string {
  if (val == null || Number.isNaN(val)) return '--';
  return `${val > 0 ? '+' : ''}${val.toFixed(digits)}%`;
}

function fmtUsd(val?: number | null): string {
  if (val == null || Number.isNaN(val)) return '--';
  if (Math.abs(val) >= 1_000_000) return `$${(val / 1_000_000).toFixed(2)}M`;
  if (Math.abs(val) >= 1_000) return `$${(val / 1_000).toFixed(0)}k`;
  return `$${val.toFixed(0)}`;
}

const AlphaDiscoveryPage: React.FC = () => {
  const navigate = useNavigate();
  const [activeTab, setActiveTab] = useState<DiscoverTab>('claude');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<ParsedApiError | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  // Claude Verification & Crypto Trend state
  const [cryptoData, setCryptoData] = useState<CryptoTrendResponse | null>(null);
  const [cryptoLoading, setCryptoLoading] = useState(false);

  const [form4Quarters, setForm4Quarters] = useState('2023q1..2026q3');
  const [form4StudyMinVal, setForm4StudyMinVal] = useState(50000);
  const [form4StudyLimit, setForm4StudyLimit] = useState(0);
  const [form4StudyRes, setForm4StudyRes] = useState<Form4StudyResponse | null>(null);
  const [form4StudyLoading, setForm4StudyLoading] = useState(false);

  const [peadUnbiasedUniv, setPeadUnbiasedUniv] = useState<'smid' | 'sp400' | 'sp600' | 'sp500'>('smid');
  const [peadUnbiasedSample, setPeadUnbiasedSample] = useState(400);
  const [peadUnbiasedRes, setPeadUnbiasedRes] = useState<PeadStudyResponse | null>(null);
  const [peadUnbiasedLoading, setPeadUnbiasedLoading] = useState(false);

  // US Quant state
  const [usTopN, setUsTopN] = useState(12);
  const [includePead, setIncludePead] = useState(true);
  const [includeForm4, setIncludeForm4] = useState(true);
  const [useSecXbrl, setUseSecXbrl] = useState(true);
  const [usItems, setUsItems] = useState<UsQuantCandidateItem[]>([]);
  const [selectedSymbols, setSelectedSymbols] = useState<string[]>([]);

  // Batch confirmation safety dialog
  const [batchConfirmOpen, setBatchConfirmOpen] = useState(false);
  const [batchRunning, setBatchRunning] = useState(false);

  // Form 4 state
  const [form4MinVal, setForm4MinVal] = useState(10000);
  const [form4Items, setForm4Items] = useState<Form4ClusterItem[]>([]);

  // PEAD + Event Study state
  const [peadUniverse, setPeadUniverse] = useState<'all' | 'midcap' | 'megacap'>('all');
  const [peadMaxDays, setPeadMaxDays] = useState(21);
  const [peadItems, setPeadItems] = useState<PeadCandidateItem[]>([]);
  const [studySymbolsInput, setStudySymbolsInput] = useState('NVDA, META, AMZN, AVGO, AXON');
  const [studyResult, setStudyResult] = useState<PeadStudyResponse | null>(null);
  const [studyLoading, setStudyLoading] = useState(false);

  // BIST + KAP state
  const [bistCandidates, setBistCandidates] = useState<BistCandidateItem[]>([]);
  const [bistScanned, setBistScanned] = useState<number>(0);
  const [kapContracts, setKapContracts] = useState<KapContractItem[]>([]);

  const goAnalyze = useCallback(
    (code: string, name?: string) => {
      navigate('/', {
        state: {
          stockCode: code,
          stockName: name || '',
          autoAnalyze: true,
          selectionSource: 'autocomplete',
        },
      });
    },
    [navigate]
  );

  const toggleSelect = useCallback((symbol: string) => {
    setSelectedSymbols((prev) =>
      prev.includes(symbol) ? prev.filter((s) => s !== symbol) : [...prev, symbol]
    );
  }, []);

  const runUsScreen = async () => {
    setLoading(true);
    setError(null);
    setNotice(null);
    try {
      const res = await alphaApi.runUsScreen({
        top_n: usTopN,
        include_pead: includePead,
        include_form4: includeForm4,
        use_sec_xbrl: useSecXbrl,
      });
      setUsItems(res.items || []);
      setSelectedSymbols((res.items || []).slice(0, 5).map((x) => x.symbol));
      setNotice(tl(`ABD Yüksek Alfa taraması tamamlandı: ${res.count} aday bulundu.`, `US high-alpha scan finished: ${res.count} candidates found.`));
    } catch (err) {
      setError(getParsedApiError(err));
    } finally {
      setLoading(false);
    }
  };

  const runForm4Live = async () => {
    setLoading(true);
    setError(null);
    setNotice(null);
    try {
      const res = await alphaApi.getForm4Live({
        count: 80,
        max_filings: 40,
        min_value: form4MinVal,
      });
      setForm4Items(res.items || []);
      setNotice(tl(`Canlı SEC EDGAR Form 4 taraması tamamlandı: ${res.count} alım kümesi.`, `Live SEC EDGAR Form 4 scan finished: ${res.count} purchase clusters.`));
    } catch (err) {
      setError(getParsedApiError(err));
    } finally {
      setLoading(false);
    }
  };

  const runPeadScreen = async () => {
    setLoading(true);
    setError(null);
    setNotice(null);
    try {
      const res = await alphaApi.getPeadCandidates({
        universe: peadUniverse,
        max_days: peadMaxDays,
        min_score: 40,
        top_n: 15,
      });
      setPeadItems(res.items || []);
      if (res.items.length > 0) {
        setStudySymbolsInput(res.items.slice(0, 8).map((x) => x.symbol).join(', '));
      }
      setNotice(tl(`PEAD 2.0 taraması tamamlandı: ${res.count} bilanço sürprizi.`, `PEAD 2.0 scan finished: ${res.count} earnings surprises.`));
    } catch (err) {
      setError(getParsedApiError(err));
    } finally {
      setLoading(false);
    }
  };

  const runPeadEventStudy = async () => {
    const syms = studySymbolsInput
      .split(',')
      .map((s) => s.trim().toUpperCase())
      .filter(Boolean);
    if (syms.length === 0) return;

    setStudyLoading(true);
    setError(null);
    try {
      const res = await alphaApi.runPeadStudy({
        symbols: syms,
        min_surprise_pct: 5.0,
        benchmark_symbol: 'SPY',
        estimated_slippage_pct: 0.25,
      });
      setStudyResult(res);
    } catch (err) {
      setError(getParsedApiError(err));
    } finally {
      setStudyLoading(false);
    }
  };

  const runBistAndKap = async () => {
    setLoading(true);
    setError(null);
    setNotice(null);
    try {
      const [bistRes, kapRes] = await Promise.all([
        alphaApi.runBistScreen({ top_n: 10, min_score: 25, include_kap: true }),
        alphaApi.getKapContracts({ days_back: 7, min_score: 30, top_n: 15 }),
      ]);
      setBistCandidates(bistRes.candidates || []);
      setBistScanned(bistRes.scanned_count || 0);
      setKapContracts(kapRes.items || []);
      setNotice(
        tl(`BIST taraması (${bistRes.scanned_count} hisse) ve KAP sözleşme akışı güncellendi.`, `BIST scan (${bistRes.scanned_count} stocks) and KAP contract feed updated.`)
      );
    } catch (err) {
      setError(getParsedApiError(err));
    } finally {
      setLoading(false);
    }
  };

  const executeBatchAnalyze = async () => {
    if (selectedSymbols.length === 0) return;
    setBatchRunning(true);
    setError(null);
    try {
      await analysisApi.analyzeAsync({
        stockCodes: selectedSymbols,
      });
      setBatchConfirmOpen(false);
      setNotice(tl(`${selectedSymbols.length} hisse için derin AI analizi kuyruğa alındı.`, `Deep AI analysis queued for ${selectedSymbols.length} stocks.`));
      navigate('/');
    } catch (err) {
      setError(getParsedApiError(err));
    } finally {
      setBatchRunning(false);
    }
  };

  const runCryptoTrend = async () => {
    setCryptoLoading(true);
    setError(null);
    try {
      const res = await alphaApi.getCryptoTrend(true);
      setCryptoData(res);
      setNotice(tl('Kripto Trend sinyali, geçmiş testi ve sanal defter güncellendi.', 'Crypto Trend signal, backtest and paper book updated.'));
    } catch (err) {
      setError(getParsedApiError(err));
    } finally {
      setCryptoLoading(false);
    }
  };

  const runForm4HistoricalStudy = async () => {
    setForm4StudyLoading(true);
    setError(null);
    setNotice(tl('SEC Form 4 geçmiş testi başlatıldı. İlk çalıştırmada fiyatlar indirildiği için birkaç dakika sürebilir...', 'SEC Form 4 backtest started. The first run downloads prices, so it may take a few minutes...'));
    try {
      const res = await alphaApi.runForm4Study({
        quarters: form4Quarters,
        min_value: form4StudyMinVal,
        limit: form4StudyLimit,
      });
      setForm4StudyRes(res);
      setNotice(tl(`SEC Form 4 geçmiş testi tamamlandı: ${res.evaluated_events} / ${res.total_events} olay ölçüldü.`, `SEC Form 4 backtest finished: ${res.evaluated_events} / ${res.total_events} events measured.`));
    } catch (err) {
      setError(getParsedApiError(err));
    } finally {
      setForm4StudyLoading(false);
    }
  };

  const runPeadUnbiasedHistoricalStudy = async () => {
    setPeadUnbiasedLoading(true);
    setError(null);
    setNotice(tl('PEAD (S&P 400/600) geçmiş testi başlatıldı. İlk çalıştırmada fiyatlar indirildiği için birkaç dakika sürebilir...', 'PEAD (S&P 400/600) backtest started. The first run downloads prices, so it may take a few minutes...'));
    try {
      const res = await alphaApi.runPeadUnbiasedStudy({
        universe: peadUnbiasedUniv,
        sample: peadUnbiasedSample,
      });
      setPeadUnbiasedRes(res);
      setNotice(tl(`PEAD geçmiş testi tamamlandı: ${res.evaluated_events} / ${res.total_events} bilanço olayı ölçüldü.`, `PEAD backtest finished: ${res.evaluated_events} / ${res.total_events} earnings events measured.`));
    } catch (err) {
      setError(getParsedApiError(err));
    } finally {
      setPeadUnbiasedLoading(false);
    }
  };

  const copyText = async (text: string, label: string) => {
    try {
      await navigator.clipboard.writeText(text);
      setNotice(tl(`${label} panoya kopyalandı! Doğrudan Claude'a yapıştırabilirsiniz.`, `${label} copied to the clipboard! You can paste it straight into Claude.`));
    } catch {
      setNotice(tl('Panoya kopyalanamadı, metin kutusundan seçip kopyalayabilirsiniz.', 'Could not copy to the clipboard; select the text in the box and copy it.'));
    }
  };

  const tabButton = (id: DiscoverTab, label: string, icon: React.ReactNode) => (
    <button
      key={id}
      type="button"
      onClick={() => {
        setActiveTab(id);
        setError(null);
      }}
      className={`inline-flex items-center gap-2 rounded-xl px-3.5 py-2 text-xs font-semibold transition-all ${
        activeTab === id
          ? 'bg-primary text-primary-foreground shadow-sm'
          : 'border border-border/60 bg-card/60 text-secondary-text hover:bg-hover hover:text-foreground'
      }`}
    >
      {icon}
      <span>{label}</span>
    </button>
  );

  return (
    <AppPage>
      <PageHeader
        title={tl('Fırsat Bulucu & Yüksek Alfa Tarama Merkezi', 'Opportunity finder & high-alpha scan center')}
        description={tl('Akademik temelli ABD kantitatif faktörler, canlı SEC Form 4 yönetici alımları, PEAD 2.0 bilanço sürprizleri ve BIST/KAP taramaları tek ekranda.', 'Research-based US quantitative factors, live SEC Form 4 insider purchases, PEAD 2.0 earnings surprises and BIST/KAP scans on one screen.')}
        actions={
          selectedSymbols.length > 0 && activeTab === 'us' ? (
            <Button
              variant="primary"
              size="sm"
              onClick={() => setBatchConfirmOpen(true)}
            >
              <Play className="mr-1.5 h-3.5 w-3.5" />
              {tl('Seçili', 'Selected')} {selectedSymbols.length} {tl('Hisseyi Analiz Et', 'Analyze stocks')}
            </Button>
          ) : null
        }
      />

      {/* Tabs */}
      <div className="mb-4 flex flex-wrap gap-2">
        {tabButton('tournament', tl('🏆 Strateji Turnuvası & PAA', '🏆 Strategy tournament & PAA'), <Trophy className="h-4 w-4" />)}
        {tabButton('claude', tl('🧪 Claude Doğrulama & Kripto Trend', '🧪 Claude validation & crypto trend'), <Sparkles className="h-4 w-4" />)}
        {tabButton('us', tl('ABD Yüksek Alfa (Quant)', 'US high alpha (quant)'), <Compass className="h-4 w-4" />)}
        {tabButton('form4', tl('Canlı SEC Form 4', 'Live SEC Form 4'), <UserCheck className="h-4 w-4" />)}
        {tabButton('pead', 'PEAD 2.0 & Event Study', <TrendingUp className="h-4 w-4" />)}
        {tabButton('bist', tl('BIST & KAP Sözleşmeleri', 'BIST & KAP contracts'), <FileText className="h-4 w-4" />)}
      </div>

      {error ? <ApiErrorAlert error={error} /> : null}
      {notice ? <InlineAlert variant="success" title={tl('Bilgi', 'Info')} message={notice} /> : null}

      {/* TAB: Strategy Tournament & PAA */}
      {activeTab === 'tournament' ? <TournamentTabPanel /> : null}

      {/* TAB 0: Claude Verification & Crypto Trend */}
      {activeTab === 'claude' ? (
        <div className="space-y-4">
          <SectionCard
            title={tl('1. Kripto Trend Stratejisi (BTC & ETH — 50/100/150/200/250 Günlük Ortalamalar)', '1. Crypto trend strategy (BTC & ETH — 50/100/150/200/250-day averages)')}
            subtitle={tl('Tahmin yapmadan büyük çöküşlerde nakitte kalmayı hedefleyen 5 hareketli ortalama topluluğu (Ensemble) ve sanal defter', 'An ensemble of 5 moving averages that aims to stay in cash during major crashes without forecasting, plus its paper book')}
            actions={
              <div className="flex items-center gap-2">
                {cryptoData?.report_text ? (
                  <Button
                    variant="secondary"
                    size="sm"
                    onClick={() => void copyText(cryptoData.report_text, tl('Kripto Trend raporu', 'The Crypto Trend report'))}
                  >
                    {tl('📋 Raporu Kopyala', '📋 Copy report')}
                  </Button>
                ) : null}
                <Button variant="primary" size="sm" onClick={() => void runCryptoTrend()} disabled={cryptoLoading}>
                  <RefreshCw className={`mr-1.5 h-3.5 w-3.5 ${cryptoLoading ? 'animate-spin' : ''}`} />
                  {cryptoLoading ? tl('Hesaplanıyor...', 'Calculating...') : tl('Güncel Sinyal & Backtest Çalıştır', 'Run current signal & backtest')}
                </Button>
              </div>
            }
          >
            {!cryptoData ? (
              <EmptyState
                title={tl('Kripto Trend Motoru Hazır', 'Crypto trend engine is ready')}
                description={tl('BTC ve ETH için bugünkü 50/100/150/200/250 günlük ortalama sinyallerini, 2018-bugün geçmiş testini ve sanal defteri görmek için sağ üstteki butona tıklayın.', "Click the button at the top right to see today's 50/100/150/200/250-day average signals for BTC and ETH, the backtest from 2018 to today and the paper book.")}
              />
            ) : (
              <div className="space-y-3">
                <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                  {Object.entries(cryptoData.signals).map(([asset, sig]) => (
                    <Card key={asset} variant="bordered" padding="sm">
                      <div className="flex items-center justify-between">
                        <span className="font-mono text-sm font-bold text-foreground">{asset}</span>
                        <Badge variant={(sig.weight ?? 0) > 0 ? 'success' : 'warning'} glow>
                          {tl('Hedef: %', 'Target: ')}{((sig.weight ?? 0) * 100).toFixed(0)}{tl('', '%')} Coin / {tl('%', '')}{(100 - (sig.weight ?? 0) * 100).toFixed(0)}{tl('', '%')} {tl('Nakit', 'Cash')}
                        </Badge>
                      </div>
                      <div className="mt-1.5 text-xs text-secondary-text">
                        {tl('Son Kapanış (', 'Last close (')}{sig.date || '--'}):{' '}
                        <strong className="text-foreground">
                          ${sig.close != null ? sig.close.toLocaleString('en-US', { maximumFractionDigits: 2 }) : '--'}
                        </strong>
                      </div>
                      {sig.averages ? (
                        <div className="mt-1 flex flex-wrap gap-1.5 text-[11px] text-secondary-text">
                          {Object.entries(sig.averages).map(([k, v]) => (
                            <span key={k} className="rounded bg-background/70 px-1.5 py-0.5 font-mono">
                              SMA{k}: ${Number(v).toLocaleString('en-US', { maximumFractionDigits: 0 })}
                            </span>
                          ))}
                        </div>
                      ) : null}
                    </Card>
                  ))}
                </div>
                <pre className="max-h-80 overflow-auto rounded-xl border border-border/60 bg-background/80 p-3 font-mono text-xs text-foreground whitespace-pre-wrap">
                  {cryptoData.report_text}
                </pre>
              </div>
            )}
          </SectionCard>

          <SectionCard
            title={tl('2. ABD Testi 1 — SEC Form 4 Yönetici Alımları Geçmiş Testi (sec_form4_study.py)', '2. US test 1 — SEC Form 4 insider purchase backtest (sec_form4_study.py)')}
            subtitle={tl('SEC EDGAR çeyreklik veri setleri · S&P 500 (SPY) ve Russell 2000 (IWM) kıyası · Aylık kümeleme & Holm çoklu test düzeltmesi', 'SEC EDGAR quarterly data sets · S&P 500 (SPY) and Russell 2000 (IWM) benchmarks · Monthly clustering & Holm multiple-testing correction')}
            actions={
              <div className="flex flex-wrap items-center gap-2">
                {form4StudyRes?.report_text ? (
                  <Button
                    variant="secondary"
                    size="sm"
                    onClick={() => void copyText(form4StudyRes.report_text, tl('SEC Form 4 test çıktısı', 'SEC Form 4 test output'))}
                  >
                    {tl('📋 Çıktıyı Kopyala (Claude İçin)', '📋 Copy output (for Claude)')}
                  </Button>
                ) : null}
                <Button
                  variant="primary"
                  size="sm"
                  onClick={() => void runForm4HistoricalStudy()}
                  disabled={form4StudyLoading}
                >
                  <Play className="mr-1.5 h-3.5 w-3.5" />
                  {form4StudyLoading ? tl('SEC & Fiyatlar İndiriliyor...', 'Downloading SEC data & prices...') : tl('Form 4 Testini Çalıştır', 'Run Form 4 test')}
                </Button>
              </div>
            }
          >
            <div className="mb-3 flex flex-wrap items-center gap-3 rounded-xl border border-border/60 bg-background/50 p-3 text-xs">
              <label className="flex items-center gap-1.5">
                <span className="text-secondary-text">{tl('Çeyrekler:', 'Quarters:')}</span>
                <input
                  type="text"
                  value={form4Quarters}
                  onChange={(e) => setForm4Quarters(e.target.value)}
                  className="w-40 rounded-lg border border-border/70 bg-card px-2 py-1 font-mono text-foreground"
                />
              </label>
              <label className="flex items-center gap-1.5">
                <span className="text-secondary-text">{tl('Min Alım ($):', 'Min purchase ($):')}</span>
                <select
                  value={form4StudyMinVal}
                  onChange={(e) => setForm4StudyMinVal(Number(e.target.value))}
                  className="rounded-lg border border-border/70 bg-card px-2 py-1 text-foreground"
                >
                  <option value={25000}>$25,000</option>
                  <option value={50000}>{tl('$50,000 (Claude Önerisi)', "$50,000 (Claude's suggestion)")}</option>
                  <option value={100000}>$100,000</option>
                </select>
              </label>
              <label className="flex items-center gap-1.5">
                <span className="text-secondary-text">{tl('Olay Sınırı:', 'Event limit:')}</span>
                <select
                  value={form4StudyLimit}
                  onChange={(e) => setForm4StudyLimit(Number(e.target.value))}
                  className="rounded-lg border border-border/70 bg-card px-2 py-1 text-foreground"
                >
                  <option value={0}>{tl('0 — Tüm Olaylar (Claude Önerisi, 10-30 dk)', "0 — all events (Claude's suggestion, 10-30 min)")}</option>
                  <option value={250}>{tl('250 Olay (Hızlı Önizleme, ~2-4 dk)', '250 events (quick preview, ~2-4 min)')}</option>
                  <option value={100}>{tl('100 Olay (Çok Hızlı Test, ~1 dk)', '100 events (very quick test, ~1 min)')}</option>
                </select>
              </label>
            </div>

            {form4StudyRes?.report_text ? (
              <pre className="max-h-96 overflow-auto rounded-xl border border-border/60 bg-background/80 p-3 font-mono text-xs text-foreground whitespace-pre-wrap">
                {form4StudyRes.report_text}
              </pre>
            ) : (
              <EmptyState
                title={tl('SEC Form 4 Geçmiş Testi Hazır', 'SEC Form 4 backtest is ready')}
                description={tl("'Form 4 Testini Çalıştır' butonuna basarak testi başlatabilir ve bitince 'Çıktıyı Kopyala' butonuyla Claude'a gönderebilirsiniz. SEC, .env dosyasında bir iletişim e-postası ister.", "Click 'Run Form 4 test' to start, then use 'Copy output' to send the result to Claude. SEC requires a contact email in the .env file.")}
              />
            )}
          </SectionCard>

          <SectionCard
            title={tl('3. ABD Testi 2 — PEAD Bilanço Sürüklenmesi Geçmiş Testi (pead_study.py)', '3. US test 2 — PEAD earnings drift backtest (pead_study.py)')}
            subtitle={tl('Seçim yanlılığını önlemek için S&P 400 (MidCap) ve S&P 600 (SmallCap) endeks bileşenleri üzerinde SPY & IWM kıyaslı test', 'Runs on S&P 400 (MidCap) and S&P 600 (SmallCap) members to avoid selection bias, benchmarked against SPY & IWM')}
            actions={
              <div className="flex flex-wrap items-center gap-2">
                {peadUnbiasedRes?.report_text ? (
                  <Button
                    variant="secondary"
                    size="sm"
                    onClick={() => void copyText(peadUnbiasedRes.report_text || '', tl('PEAD test çıktısı', 'PEAD test output'))}
                  >
                    {tl('📋 Çıktıyı Kopyala (Claude İçin)', '📋 Copy output (for Claude)')}
                  </Button>
                ) : null}
                <Button
                  variant="primary"
                  size="sm"
                  onClick={() => void runPeadUnbiasedHistoricalStudy()}
                  disabled={peadUnbiasedLoading}
                >
                  <Play className="mr-1.5 h-3.5 w-3.5" />
                  {peadUnbiasedLoading ? tl('Bilanço & Fiyatlar Ölçülüyor...', 'Measuring earnings & prices...') : tl('PEAD Testini Çalıştır', 'Run PEAD test')}
                </Button>
              </div>
            }
          >
            <div className="mb-3 flex flex-wrap items-center gap-3 rounded-xl border border-border/60 bg-background/50 p-3 text-xs">
              <label className="flex items-center gap-1.5">
                <span className="text-secondary-text">{tl('Evren:', 'Universe:')}</span>
                <select
                  value={peadUnbiasedUniv}
                  onChange={(e) => setPeadUnbiasedUniv(e.target.value as 'smid' | 'sp400' | 'sp600' | 'sp500')}
                  className="rounded-lg border border-border/70 bg-card px-2 py-1 text-foreground"
                >
                  <option value="smid">{tl('smid — S&P 400 + S&P 600 (Claude Önerisi)', "smid — S&P 400 + S&P 600 (Claude's suggestion)")}</option>
                  <option value="sp600">sp600 — S&P 600 SmallCap</option>
                  <option value="sp400">sp400 — S&P 400 MidCap</option>
                  <option value="sp500">sp500 — S&P 500 LargeCap</option>
                </select>
              </label>
              <label className="flex items-center gap-1.5">
                <span className="text-secondary-text">{tl('Hisse Örneklemi:', 'Stock sample:')}</span>
                <select
                  value={peadUnbiasedSample}
                  onChange={(e) => setPeadUnbiasedSample(Number(e.target.value))}
                  className="rounded-lg border border-border/70 bg-card px-2 py-1 text-foreground"
                >
                  <option value={400}>{tl('400 Hisse (Claude Önerisi, 10-25 dk)', "400 stocks (Claude's suggestion, 10-25 min)")}</option>
                  <option value={100}>{tl('100 Hisse (Hızlı Önizleme, ~3-5 dk)', '100 stocks (quick preview, ~3-5 min)')}</option>
                  <option value={40}>{tl('40 Hisse (Çok Hızlı Test, ~1 dk)', '40 stocks (very quick test, ~1 min)')}</option>
                </select>
              </label>
            </div>

            {peadUnbiasedRes?.report_text ? (
              <pre className="max-h-96 overflow-auto rounded-xl border border-border/60 bg-background/80 p-3 font-mono text-xs text-foreground whitespace-pre-wrap">
                {peadUnbiasedRes.report_text}
              </pre>
            ) : (
              <EmptyState
                title={tl('PEAD Tarafsız Evren Testi Hazır', 'PEAD unbiased universe test is ready')}
                description={tl("'PEAD Testini Çalıştır' butonuna basarak S&P 400 ve S&P 600 hisseleri üzerinde geçmiş bilanço sürprizi testini çalıştırabilir, sonucu tek tıkla kopyalayabilirsiniz.", "Click 'Run PEAD test' to backtest past earnings surprises on S&P 400 and S&P 600 stocks, then copy the result in one click.")}
              />
            )}
          </SectionCard>
        </div>
      ) : null}

      {/* TAB 1: US High Alpha */}
      {activeTab === 'us' ? (
        <SectionCard
          title={tl('ABD Çok Faktörlü Yüksek Alfa Taraması', 'US multi-factor high-alpha scan')}
          subtitle={tl('Residual Momentum (vs SPY) · 52W High · Frog-in-the-Pan · Nakit Kârlılık · PEAD + Form 4', 'Residual Momentum (vs SPY) · 52W High · Frog-in-the-Pan · Cash Profitability · PEAD + Form 4')}
          actions={
            <Button variant="primary" size="sm" onClick={() => void runUsScreen()} disabled={loading}>
              <RefreshCw className={`mr-1.5 h-3.5 w-3.5 ${loading ? 'animate-spin' : ''}`} />
              {loading ? tl('Taranıyor...', 'Screening...') : tl('ABD Taramasını Başlat', 'Start US scan')}
            </Button>
          }
        >
          <div className="mb-4 flex flex-wrap items-center gap-4 rounded-xl border border-border/60 bg-background/50 p-3 text-xs">
            <label className="flex items-center gap-2">
              <span className="text-secondary-text">{tl('Aday Sayısı:', 'Candidates:')}</span>
              <select
                value={usTopN}
                onChange={(e) => setUsTopN(Number(e.target.value))}
                className="rounded-lg border border-border/70 bg-card px-2 py-1 text-foreground"
              >
                <option value={8}>Top 8</option>
                <option value={12}>Top 12</option>
                <option value={20}>Top 20</option>
              </select>
            </label>
            <label className="flex cursor-pointer items-center gap-1.5">
              <input type="checkbox" checked={includePead} onChange={(e) => setIncludePead(e.target.checked)} />
              <span>{tl('PEAD 2.0 Bonusu', 'PEAD 2.0 bonus')}</span>
            </label>
            <label className="flex cursor-pointer items-center gap-1.5">
              <input type="checkbox" checked={includeForm4} onChange={(e) => setIncludeForm4(e.target.checked)} />
              <span>{tl('Canlı Form 4 Bonusu', 'Live Form 4 bonus')}</span>
            </label>
            <label className="flex cursor-pointer items-center gap-1.5">
              <input type="checkbox" checked={useSecXbrl} onChange={(e) => setUseSecXbrl(e.target.checked)} />
              <span>{tl('SEC XBRL Nakit Kârlılık', 'SEC XBRL cash profitability')}</span>
            </label>
          </div>

          {usItems.length === 0 ? (
            <EmptyState
              title={tl('ABD Yüksek Alfa Taraması Hazır', 'US high-alpha scan is ready')}
              description={tl('Likidite filtreli ABD evreninde Residual Momentum, 52 Hafta Zirve, FIP, Nakit Kârlılık, PEAD ve Form 4 kümelerini birleştirerek en iyi adayları çıkarmak için taramayı başlatın.', 'Start the scan to combine Residual Momentum, 52-week high, FIP, cash profitability, PEAD and Form 4 clusters across the liquidity-filtered US universe and find the best candidates.')}
              action={
                <Button variant="primary" size="sm" onClick={() => void runUsScreen()} disabled={loading}>
                  <Sparkles className="mr-1.5 h-4 w-4" />
                  {tl('Taramayı Başlat', 'Start scan')}
                </Button>
              }
            />
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead>
                  <tr className="border-b border-border/60 text-secondary-text">
                    <th className="pb-2 pr-2">{tl('Seç', 'Select')}</th>
                    <th className="pb-2 px-2">{tl('Hisse', 'Stock')}</th>
                    <th className="pb-2 px-2 text-right">{tl('Skor', 'Score')}</th>
                    <th className="pb-2 px-2 text-right">ResidMom z</th>
                    <th className="pb-2 px-2 text-right">{tl('52W Zirve', '52W high')}</th>
                    <th className="pb-2 px-2 text-right">FIP (ID)</th>
                    <th className="pb-2 px-2 text-right">{tl('Nakit Kâr.', 'Cash prof.')}</th>
                    <th className="pb-2 px-2 text-right">{tl('Vol Ölçek', 'Vol scale')}</th>
                    <th className="pb-2 px-2">{tl('Sinyal Nedenleri', 'Signal reasons')}</th>
                    <th className="pb-2 pl-2 text-right">{tl('İşlem', 'Action')}</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border/40">
                  {usItems.map((item) => {
                    const checked = selectedSymbols.includes(item.symbol);
                    return (
                      <tr key={item.symbol} className="hover:bg-hover/40">
                        <td className="py-2.5 pr-2">
                          <input
                            type="checkbox"
                            checked={checked}
                            onChange={() => toggleSelect(item.symbol)}
                            aria-label={tl(`Seç ${item.symbol}`, `Select ${item.symbol}`)}
                          />
                        </td>
                        <td className="py-2.5 px-2">
                          <span className="font-mono text-sm font-bold text-foreground">{item.symbol}</span>
                          {item.last_close != null ? (
                            <span className="ml-1.5 text-[11px] text-secondary-text">${item.last_close.toFixed(2)}</span>
                          ) : null}
                        </td>
                        <td className="py-2.5 px-2 text-right">
                          <Badge variant={item.score >= 60 ? 'success' : 'info'} glow>
                            {item.score.toFixed(1)}
                          </Badge>
                        </td>
                        <td className="py-2.5 px-2 text-right font-mono text-foreground">
                          {item.residual_momentum_z != null ? item.residual_momentum_z.toFixed(2) : '--'}
                        </td>
                        <td className="py-2.5 px-2 text-right font-mono text-foreground">
                          {item.near_52w_high != null ? tl(`%${(item.near_52w_high * 100).toFixed(1)}`, `${(item.near_52w_high * 100).toFixed(1)}%`) : '--'}
                        </td>
                        <td className="py-2.5 px-2 text-right font-mono">
                          <span className={(item.fip_id ?? 0) < 0 ? 'text-emerald-400' : 'text-secondary-text'}>
                            {item.fip_id != null ? item.fip_id.toFixed(3) : '--'}
                          </span>
                        </td>
                        <td className="py-2.5 px-2 text-right font-mono text-foreground">
                          {item.cash_op_profitability != null ? tl(`%${(item.cash_op_profitability * 100).toFixed(1)}`, `${(item.cash_op_profitability * 100).toFixed(1)}%`) : '--'}
                        </td>
                        <td className="py-2.5 px-2 text-right font-mono text-secondary-text">
                          {item.vol_scale_weight != null ? `${item.vol_scale_weight.toFixed(2)}x` : '--'}
                        </td>
                        <td className="py-2.5 px-2 text-secondary-text">
                          <div className="flex flex-wrap gap-1">
                            {item.reasons.slice(0, 3).map((r) => (
                              <Badge key={r} variant="default">{r}</Badge>
                            ))}
                          </div>
                        </td>
                        <td className="py-2.5 pl-2 text-right">
                          <Button variant="secondary" size="sm" onClick={() => goAnalyze(item.symbol)}>
                            {tl('Analiz Et', 'Analyze')}
                          </Button>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </SectionCard>
      ) : null}

      {/* TAB 2: Live Form 4 */}
      {activeTab === 'form4' ? (
        <SectionCard
          title={tl('Canlı SEC EDGAR Form 4 Açık Piyasa Alımları', 'Live SEC EDGAR Form 4 open-market purchases')}
          subtitle={tl('Gerçek zamanlı XML ayrıştırma · Çoklu yönetici kümelenmesi · C-Suite ve rutin dışı (CMP) filtresi', 'Real-time XML parsing · Multi-insider clusters · C-Suite and non-routine (CMP) filter')}
          actions={
            <div className="flex items-center gap-2">
              <select
                value={form4MinVal}
                onChange={(e) => setForm4MinVal(Number(e.target.value))}
                className="rounded-xl border border-border/70 bg-card px-2.5 py-1.5 text-xs text-foreground"
              >
                <option value={10000}>Min $10k</option>
                <option value={50000}>Min $50k</option>
                <option value={100000}>Min $100k</option>
              </select>
              <Button variant="primary" size="sm" onClick={() => void runForm4Live()} disabled={loading}>
                <RefreshCw className={`mr-1.5 h-3.5 w-3.5 ${loading ? 'animate-spin' : ''}`} />
                {loading ? tl('SEC Taranıyor...', 'Scanning SEC...') : tl('Canlı Form 4 Tara', 'Scan live Form 4')}
              </Button>
            </div>
          }
        >
          {form4Items.length === 0 ? (
            <EmptyState
              title={tl('Canlı SEC Form 4 Verisi Çekilmedi', 'No live SEC Form 4 data yet')}
              description={tl('SEC EDGAR üzerinden son bildirilen yönetici açık piyasa alımlarını çekip küme ve C-Suite puanlaması yapmak için butona tıklayın.', 'Click the button to fetch the latest reported open-market insider purchases from SEC EDGAR and score them for clusters and C-Suite buying.')}
            />
          ) : (
            <div className="space-y-2.5">
              {form4Items.map((item) => (
                <Card key={`${item.symbol}-${item.filing_date}`} variant="bordered" padding="sm">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-mono text-sm font-bold text-primary">{item.symbol}</span>
                      <span className="text-xs font-medium text-foreground">{item.company_name}</span>
                      {item.is_cluster ? <Badge variant="success" glow>{tl('Küme (', 'Cluster (')}{item.insider_count} {tl('Yönetici)', 'insiders)')}</Badge> : null}
                      {item.has_c_level ? <Badge variant="info">C-Suite</Badge> : null}
                      {item.has_10b51 ? <Badge variant="warning">{tl('10b5-1 Plan', '10b5-1 plan')}</Badge> : null}
                    </div>
                    <div className="flex items-center gap-2">
                      <Badge variant="success">{tl('Skor:', 'Score:')} {item.score.toFixed(0)}</Badge>
                      <Button variant="secondary" size="sm" onClick={() => goAnalyze(item.symbol, item.company_name)}>
                        {tl('Analiz Et', 'Analyze')}
                      </Button>
                    </div>
                  </div>
                  <div className="mt-2 flex flex-wrap items-center justify-between gap-2 text-xs text-secondary-text">
                    <span>
                      {tl('Toplam Alım:', 'Total purchases:')} <strong className="text-foreground">{fmtUsd(item.total_value)}</strong> {tl('· Ort. Fiyat: $', '· Avg. price: $')}{item.avg_price.toFixed(2)} {tl('· Ünvanlar:', '· Titles:')} {item.primary_titles.join(', ') || '--'}
                    </span>
                    {item.sec_url ? (
                      <a href={item.sec_url} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 text-primary hover:underline">
                        {tl('SEC Dosyası', 'SEC filing')} <ExternalLink className="h-3 w-3" />
                      </a>
                    ) : null}
                  </div>
                </Card>
              ))}
            </div>
          )}
        </SectionCard>
      ) : null}

      {/* TAB 3: PEAD 2.0 + Event Study */}
      {activeTab === 'pead' ? (
        <div className="space-y-4">
          <SectionCard
            title={tl('PEAD 2.0 — Bilanço Sürprizi Sonrası Sürüklenme Tarayıcısı', 'PEAD 2.0 — post-earnings drift scanner')}
            subtitle={tl('BMO/AMC seans hizalaması · SUE & gelir büyümesi · Hacim patlaması', 'BMO/AMC session alignment · SUE & revenue growth · Volume surge')}
            actions={
              <div className="flex flex-wrap items-center gap-2">
                <select
                  value={peadUniverse}
                  onChange={(e) => setPeadUniverse(e.target.value as 'all' | 'midcap' | 'megacap')}
                  className="rounded-xl border border-border/70 bg-card px-2.5 py-1.5 text-xs text-foreground"
                >
                  <option value="all">{tl('Tümü (Midcap + Megacap)', 'All (midcap + megacap)')}</option>
                  <option value="midcap">{tl('Mid/Small-Cap (Güçlü PEAD)', 'Mid/small-cap (strong PEAD)')}</option>
                  <option value="megacap">Mega-Cap</option>
                </select>
                <select
                  value={peadMaxDays}
                  onChange={(e) => setPeadMaxDays(Number(e.target.value))}
                  className="rounded-xl border border-border/70 bg-card px-2.5 py-1.5 text-xs text-foreground"
                >
                  <option value={14}>{tl('Son 14 Gün', 'Last 14 days')}</option>
                  <option value={21}>{tl('Son 21 Gün', 'Last 21 days')}</option>
                  <option value={45}>{tl('Son 45 Gün', 'Last 45 days')}</option>
                </select>
                <Button variant="primary" size="sm" onClick={() => void runPeadScreen()} disabled={loading}>
                  <RefreshCw className={`mr-1.5 h-3.5 w-3.5 ${loading ? 'animate-spin' : ''}`} />
                  {loading ? tl('Taranıyor...', 'Screening...') : tl('PEAD Tara', 'Scan PEAD')}
                </Button>
              </div>
            }
          >
            {peadItems.length === 0 ? (
              <EmptyState
                title={tl('PEAD 2.0 Taraması Bekliyor', 'PEAD 2.0 scan not run yet')}
                description={tl('Son bilançosunda güçlü EPS/SUE sürprizi yapıp 52 haftalık zirvesine yakın seyreden ABD hisselerini tarayın.', 'Find US stocks with a strong EPS/SUE surprise in their latest earnings that trade near their 52-week high.')}
              />
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead>
                    <tr className="border-b border-border/60 text-secondary-text">
                      <th className="pb-2 pr-2">{tl('Hisse', 'Stock')}</th>
                      <th className="pb-2 px-2">{tl('Bilanço', 'Earnings')}</th>
                      <th className="pb-2 px-2 text-right">{tl('EPS Sürpriz', 'EPS surprise')}</th>
                      <th className="pb-2 px-2 text-right">SUE</th>
                      <th className="pb-2 px-2 text-right">{tl('Gün-1 %', 'Day-1 %')}</th>
                      <th className="pb-2 px-2 text-right">{tl('Sürüklenme %', 'Drift %')}</th>
                      <th className="pb-2 px-2 text-right">{tl('Hacim', 'Volume')}</th>
                      <th className="pb-2 px-2 text-right">{tl('Skor', 'Score')}</th>
                      <th className="pb-2 pl-2 text-right">{tl('İşlem', 'Action')}</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-border/40">
                    {peadItems.map((item) => (
                      <tr key={item.symbol} className="hover:bg-hover/40">
                        <td className="py-2.5 pr-2">
                          <div className="font-mono font-bold text-foreground">{item.symbol}</div>
                          <div className="text-[11px] text-secondary-text">{item.company_name}</div>
                        </td>
                        <td className="py-2.5 px-2 text-secondary-text">
                          {item.earnings_date || '--'}{' '}
                          <Badge variant="default">{item.announcement_session}</Badge>
                        </td>
                        <td className="py-2.5 px-2 text-right font-mono font-semibold text-emerald-400">
                          {fmtPct(item.eps_surprise_pct)}
                        </td>
                        <td className="py-2.5 px-2 text-right font-mono">
                          {item.sue_score != null ? item.sue_score.toFixed(2) : '--'}
                        </td>
                        <td className="py-2.5 px-2 text-right font-mono">{fmtPct(item.day1_return_pct)}</td>
                        <td className="py-2.5 px-2 text-right font-mono">{fmtPct(item.total_drift_pct)}</td>
                        <td className="py-2.5 px-2 text-right font-mono">
                          {item.volume_surge_ratio != null ? `${item.volume_surge_ratio.toFixed(1)}x` : '--'}
                        </td>
                        <td className="py-2.5 px-2 text-right">
                          <Badge variant={item.score >= 70 ? 'success' : 'info'}>{item.score.toFixed(0)}</Badge>
                        </td>
                        <td className="py-2.5 pl-2 text-right">
                          <Button variant="secondary" size="sm" onClick={() => goAnalyze(item.symbol, item.company_name)}>
                            {tl('Analiz Et', 'Analyze')}
                          </Button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </SectionCard>

          <SectionCard
            title={tl('Tarihsel PEAD Event Study Doğrulayıcısı (vs SPY, Kayma Düşülmüş)', 'Historical PEAD event study validator (vs SPY, net of slippage)')}
            subtitle={tl("Bilanço günü kapanışından sonra 1, 5, 20 ve 40 işlem gününde SPY'a göre net fazla getiri ve t-istatistiği", 'Net excess return vs SPY and t-statistic 1, 5, 20 and 40 trading days after the earnings-day close')}
          >
            <div className="flex flex-wrap items-center gap-2">
              <input
                type="text"
                value={studySymbolsInput}
                onChange={(e) => setStudySymbolsInput(e.target.value)}
                placeholder="NVDA, META, AMZN, AVGO, AXON"
                className="min-w-[260px] flex-1 rounded-xl border border-border/70 bg-background/60 px-3 py-2 text-xs text-foreground focus:outline-none"
              />
              <Button variant="secondary" size="sm" onClick={() => void runPeadEventStudy()} disabled={studyLoading}>
                <BarChart3 className="mr-1.5 h-3.5 w-3.5" />
                {studyLoading ? tl('Ölçülüyor...', 'Measuring...') : tl('Event Study Çalıştır', 'Run event study')}
              </Button>
            </div>

            {studyResult ? (
              <div className="mt-4 space-y-3">
                <div className="text-xs text-secondary-text">
                  {tl('Değerlendirilen Olay:', 'Events evaluated:')} <strong className="text-foreground">{studyResult.evaluated_events}</strong> / {studyResult.total_events} {tl('· Kıyas:', '· Benchmark:')} <strong className="text-foreground">{studyResult.benchmark_symbol}</strong> {tl('· Kayma Maliyeti: %', '· Slippage cost: ')}{studyResult.estimated_slippage_pct}{tl('', '%')}
                </div>
                <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
                  {Object.entries(studyResult.horizons).map(([hKey, stat]) => (
                    <StatCard
                      key={hKey}
                      label={tl(`${hKey} Net Fazla Getiri (vs SPY)`, `${hKey} net excess return (vs SPY)`)}
                      value={fmtPct(stat.net_excess_return_pct, 2)}
                      hint={tl(`n=${stat.count} · Kazanma: %${stat.win_rate_pct ?? '--'} · t=${stat.net_t_stat?.toFixed(2) ?? '--'}${stat.is_significant ? tl(' ✓ Anlamlı', ' ✓ Significant') : ''}`, `n=${stat.count} · Win rate: ${stat.win_rate_pct ?? '--'}% · t=${stat.net_t_stat?.toFixed(2) ?? '--'}${stat.is_significant ? tl(' ✓ Anlamlı', ' ✓ Significant') : ''}`)}
                    />
                  ))}
                </div>
              </div>
            ) : null}
          </SectionCard>
        </div>
      ) : null}

      {/* TAB 4: BIST & KAP Contracts */}
      {activeTab === 'bist' ? (
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
          <SectionCard
            title={tl('BIST Teknik + KAP Taraması', 'BIST technical + KAP scan')}
            subtitle={bistScanned > 0 ? tl(`${bistScanned} BIST hissesi tarandı`, `${bistScanned} BIST stocks scanned`) : tl('~800 BIST hissesi içinde hacim ve kırılım taraması', 'Volume and breakout scan across ~800 BIST stocks')}
            actions={
              <Button variant="primary" size="sm" onClick={() => void runBistAndKap()} disabled={loading}>
                <RefreshCw className={`mr-1.5 h-3.5 w-3.5 ${loading ? 'animate-spin' : ''}`} />
                {loading ? tl('Taranıyor...', 'Screening...') : tl('BIST + KAP Tara', 'Scan BIST + KAP')}
              </Button>
            }
          >
            {bistCandidates.length === 0 ? (
              <EmptyState
                title={tl('BIST Taraması Bekliyor', 'BIST scan not run yet')}
                description={tl('Borsa İstanbul genelinde teknik kurulum, hacim artışı ve yeni KAP olaylarını taramak için butona basın.', 'Click the button to scan Borsa Istanbul for technical setups, rising volume and new KAP events.')}
              />
            ) : (
              <div className="space-y-2">
                {bistCandidates.map((c) => (
                  <Card key={c.code} variant="bordered" padding="sm">
                    <div className="flex items-center justify-between gap-2">
                      <div>
                        <span className="font-mono text-sm font-bold text-foreground">{c.code}</span>
                        {c.name ? <span className="ml-2 text-xs text-secondary-text">{c.name}</span> : null}
                      </div>
                      <div className="flex items-center gap-2">
                        {c.score != null ? <Badge variant="success">{tl('Skor:', 'Score:')} {c.score}</Badge> : null}
                        <Button variant="secondary" size="sm" onClick={() => goAnalyze(c.code, c.name)}>
                          {tl('Analiz Et', 'Analyze')}
                        </Button>
                      </div>
                    </div>
                    {Array.isArray(c.reasons) && c.reasons.length > 0 ? (
                      <div className="mt-1.5 flex flex-wrap gap-1">
                        {c.reasons.slice(0, 4).map((r) => (
                          <Badge key={r} variant="default">{r}</Badge>
                        ))}
                      </div>
                    ) : null}
                  </Card>
                ))}
              </div>
            )}
          </SectionCard>

          <SectionCard
            title={tl('KAP Yeni İş İlişkisi & Sözleşme Katalizörleri', 'KAP new business & contract catalysts')}
            subtitle={tl('Yıllık ciroya oranlı yüksek tutarlı ihale / sözleşme bildirimleri', 'Tender / contract filings that are large relative to annual revenue')}
          >
            {kapContracts.length === 0 ? (
              <EmptyState
                title={tl('Henüz Sözleşme Listelenmedi', 'No contracts listed yet')}
                description={tl("'BIST + KAP Tara' butonuna basarak son 7 günün önemli yeni iş ilişkisi bildirimlerini puanlayın.", "Click 'Scan BIST + KAP' to score important new-business filings from the last 7 days.")}
              />
            ) : (
              <div className="space-y-2">
                {kapContracts.map((k) => (
                  <Card key={`${k.symbol}-${k.disclosure_index}`} variant="bordered" padding="sm">
                    <div className="flex items-center justify-between gap-2">
                      <div className="flex items-center gap-2">
                        <span className="font-mono text-sm font-bold text-primary">{k.symbol}</span>
                        <Badge variant={k.conviction_tier === 'MEGA' || k.conviction_tier === 'STRONG' ? 'success' : 'info'}>
                          {k.conviction_tier} ({k.score})
                        </Badge>
                      </div>
                      <Button variant="secondary" size="sm" onClick={() => goAnalyze(k.symbol, k.company_name)}>
                        {tl('Analiz Et', 'Analyze')}
                      </Button>
                    </div>
                    <p className="mt-1 text-xs font-medium text-foreground">{k.title}</p>
                    <div className="mt-1.5 flex flex-wrap items-center justify-between gap-2 text-[11px] text-secondary-text">
                      <span>
                        {k.published_date}
                        {k.contract_to_revenue_pct != null ? tl(` · Ciro Oranı: %${k.contract_to_revenue_pct.toFixed(1)}`, ` · Revenue ratio: ${k.contract_to_revenue_pct.toFixed(1)}%`) : ''}
                      </span>
                      {k.url ? (
                        <a href={k.url} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 text-primary hover:underline">
                          KAP <ExternalLink className="h-3 w-3" />
                        </a>
                      ) : null}
                    </div>
                  </Card>
                ))}
              </div>
            )}
          </SectionCard>
        </div>
      ) : null}

      {/* Safety Guardrail Confirmation Modal */}
      <ConfirmDialog
        isOpen={batchConfirmOpen}
        title={tl('Toplu AI Analiz Onayı (Güvenli İşlem)', 'Confirm bulk AI analysis (safe action)')}
        message={tl(`${selectedSymbols.length} hisse (${selectedSymbols.join(', ')}) için derin AI + Boğa/Ayı analizi başlatılacak. Bu işlem LLM/API kotanızdan ${selectedSymbols.length} çağrı tüketir. Onaylıyor musunuz?`, `A deep AI + Bull/Bear analysis will start for ${selectedSymbols.length} stocks (${selectedSymbols.join(', ')}). It uses ${selectedSymbols.length} calls of your LLM/API quota. Do you confirm?`)}
        confirmText={batchRunning ? tl('Gönderiliyor...', 'Submitting...') : tl('Analizi Başlat', 'Start analysis')}
        cancelText={tl('Vazgeç', 'Cancel')}
        confirmDisabled={batchRunning}
        cancelDisabled={batchRunning}
        onConfirm={() => void executeBatchAnalyze()}
        onCancel={() => setBatchConfirmOpen(false)}
      />
    </AppPage>
  );
};

export default AlphaDiscoveryPage;
