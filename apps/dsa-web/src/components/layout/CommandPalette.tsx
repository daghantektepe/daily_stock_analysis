import type React from 'react';
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  Activity,
  BarChart3,
  Bot,
  Bell,
  BriefcaseBusiness,
  Compass,
  Gauge,
  Home,
  MessageSquareQuote,
  Radar,
  Search,
  Settings2,
  Sparkles,
  TrendingUp,
  X,
} from 'lucide-react';
import { createPortal } from 'react-dom';
import { useNavigate } from 'react-router-dom';
import { useStockIndex } from '../../hooks/useStockIndex';
import type { Market, StockSuggestion } from '../../types/stockIndex';
import { searchStocks } from '../../utils/searchStocks';
import { cn } from '../../utils/cn';
import { OPEN_COMMAND_PALETTE_EVENT } from './commandPaletteEvents';
import { tl } from '../../i18n/inline';

type MarketFilter = 'ALL' | 'US' | 'TR' | 'HK' | 'CN';

type QuickActionItem = {
  id: string;
  label: string;
  description: string;
  to: string;
  keywords: string;
  icon: React.ComponentType<{ className?: string }>;
};

const QUICK_ROUTES: QuickActionItem[] = [
  {
    id: 'route-automation',
    label: tl('Otomasyon Merkezi', 'Automation center'),
    description: tl('Tarayıcı, günlük sanal defter adımı ve motor sağlamasını tek yerden aç/kapat ve çalıştır', 'Turn the scanner, the daily paper book step and the engine check on/off and run them from one place'),
    to: '/automation',
    keywords: 'otomasyon automation görev job zamanlayıcı scheduler log başlat',
    icon: Bot,
  },
  {
    id: 'route-scanner',
    label: tl('Canlı Kural Tarayıcı (Kripto, sanal)', 'Live rule scanner (crypto, paper)'),
    description: tl('Canlı Binance fiyatıyla doğrulanmış trend kuralı, elenme gerekçeleri ve kanıt kapıları', 'Validated trend rule at live Binance prices, filter reasons and evidence gates'),
    to: '/scanner',
    keywords: 'scanner terminal tarayıcı canlı websocket kripto binance filter kanıt',
    icon: Radar,
  },
  {
    id: 'route-discover',
    label: tl('Fırsat Bulucu (ABD Yüksek Alfa + PEAD + Form 4 + BIST)', 'Opportunity finder (US high alpha + PEAD + Form 4 + BIST)'),
    description: tl('Çok faktörlü taramalar, canlı Form 4 küme alımları ve bilanço sürprizleri', 'Multi-factor scans, live Form 4 cluster purchases and earnings surprises'),
    to: '/discover',
    keywords: 'discover tarama abd us bist form4 pead quant kap',
    icon: Compass,
  },
  {
    id: 'route-home',
    label: tl('Ana Kokpit ve Hisse Analizi', 'Main cockpit and stock analysis'),
    description: tl('Tekil hisse analizi başlat ve son AI karar raporlarını incele', 'Start a stock analysis and review the latest AI decision reports'),
    to: '/',
    keywords: 'home ana sayfa analiz kokpit',
    icon: Home,
  },
  {
    id: 'route-paper',
    label: tl('Sanal İşlem, BIST/SPY Kıyasları ve KAP Akışı', 'Paper trading, BIST/SPY benchmarks and KAP feed'),
    description: tl('ATR zarar kes/kâr al takibi, sanal P&L ve çok kaynaklı haber uyarıları', 'ATR stop-loss/take-profit tracking, paper P&L and multi-source news alerts'),
    to: '/paper-trading',
    keywords: 'paper trading sanal işlem kap kıyas benchmark',
    icon: TrendingUp,
  },
  {
    id: 'route-signals',
    label: tl('AI Karar Sinyalleri', 'AI decision signals'),
    description: tl('Üretilen AL/SAT sinyalleri ve sonuç kalibrasyonu', 'Generated BUY/SELL signals and outcome calibration'),
    to: '/decision-signals',
    keywords: 'signals sinyaller karar ai',
    icon: Activity,
  },
  {
    id: 'route-portfolio',
    label: tl('Portföy ve Risk Analizi', 'Portfolio and risk analysis'),
    description: tl('Gerçek portföy dağılımı, sektör yoğunluğu ve nakit defteri', 'Real portfolio allocation, sector concentration and cash ledger'),
    to: '/portfolio',
    keywords: 'portfolio portföy risk sektör',
    icon: BriefcaseBusiness,
  },
  {
    id: 'route-backtest',
    label: tl('Strateji Geriye Dönük Testi (Backtest)', 'Strategy backtest'),
    description: tl('Geçmiş AI tahminlerinin doğruluk ve getiri doğrulaması', 'Accuracy and return checks of past AI predictions'),
    to: '/backtest',
    keywords: 'backtest doğrulama geçmiş test',
    icon: BarChart3,
  },
  {
    id: 'route-alerts',
    label: tl('Fiyat ve Teknik Uyarı Kuralları', 'Price and technical alert rules'),
    description: tl('Fiyat, RSI, MACD ve portföy alarm kuralları', 'Price, RSI, MACD and portfolio alert rules'),
    to: '/alerts',
    keywords: 'alerts uyarı alarm bildirim',
    icon: Bell,
  },
  {
    id: 'route-chat',
    label: tl('AI Hisse Sohbet Asistanı', 'AI stock chat assistant'),
    description: tl('Doğal dilde hisse ve strateji soruları sor', 'Ask questions about stocks and strategies in plain language'),
    to: '/chat',
    keywords: 'chat sohbet ask ai',
    icon: MessageSquareQuote,
  },
  {
    id: 'route-usage',
    label: tl('API ve Token Kullanımı', 'API and token usage'),
    description: tl('LLM model çağrıları ve kota takibi', 'LLM model calls and quota tracking'),
    to: '/usage',
    keywords: 'usage token kota api',
    icon: Gauge,
  },
  {
    id: 'route-settings',
    label: tl('Sistem Ayarları ve Güvenlik', 'System settings and security'),
    description: tl('API anahtarları, Telegram bildirimleri, yetki koruması ve tarayıcılar', 'API keys, Telegram notifications, access protection and scanners'),
    to: '/settings',
    keywords: 'settings ayarlar config güvenlik auth telegram',
    icon: Settings2,
  },
];

const MARKET_PILLS: Array<{ id: MarketFilter; label: string }> = [
  { id: 'ALL', label: tl('Tümü', 'All') },
  { id: 'US', label: tl('ABD (US)', 'US') },
  { id: 'TR', label: 'BIST (TR)' },
  { id: 'HK', label: 'HK' },
  { id: 'CN', label: 'CN' },
];

export const CommandPalette: React.FC = () => {
  const navigate = useNavigate();
  const [isOpen, setIsOpen] = useState(false);
  const [query, setQuery] = useState('');
  const [market, setMarket] = useState<MarketFilter>('ALL');
  const [activeIndex, setActiveIndex] = useState(0);
  const inputRef = useRef<HTMLInputElement>(null);

  // Lazy load stock index only after user opens the command palette
  const { index, loading } = useStockIndex(isOpen);

  const openPalette = useCallback(() => {
    setActiveIndex(0);
    setIsOpen(true);
  }, []);

  const closePalette = useCallback(() => {
    setIsOpen(false);
    setQuery('');
    setActiveIndex(0);
  }, []);

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 'k') {
        event.preventDefault();
        setIsOpen((prev) => {
          if (prev) {
            setQuery('');
          }
          setActiveIndex(0);
          return !prev;
        });
      } else if (event.key === 'Escape' && isOpen) {
        event.preventDefault();
        closePalette();
      }
    };

    window.addEventListener('keydown', onKeyDown);
    window.addEventListener(OPEN_COMMAND_PALETTE_EVENT, openPalette);
    return () => {
      window.removeEventListener('keydown', onKeyDown);
      window.removeEventListener(OPEN_COMMAND_PALETTE_EVENT, openPalette);
    };
  }, [closePalette, isOpen, openPalette]);

  useEffect(() => {
    if (!isOpen) return;
    const timer = window.setTimeout(() => inputRef.current?.focus(), 20);
    return () => window.clearTimeout(timer);
  }, [isOpen]);

  const filteredRoutes = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return QUICK_ROUTES.slice(0, 6);
    return QUICK_ROUTES.filter(
      (item) =>
        item.label.toLowerCase().includes(q)
        || item.description.toLowerCase().includes(q)
        || item.keywords.toLowerCase().includes(q)
    );
  }, [query]);

  const stockMatches: StockSuggestion[] = useMemo(() => {
    const q = query.trim();
    if (!q || index.length === 0) return [];
    const pool = market === 'ALL' ? index : index.filter((item) => item.market === (market as Market));
    return searchStocks(q, pool, { limit: 8 });
  }, [index, market, query]);

  const manualSymbol = useMemo(() => {
    const q = query.trim().toUpperCase();
    if (!q || q.includes(' ') || q.length > 16) return '';
    if (!/^[A-Z0-9._-]+$/.test(q)) return '';
    if (market === 'TR' && !q.endsWith('.IS')) return `${q}.IS`;
    return q;
  }, [market, query]);

  type PaletteEntry =
    | { kind: 'stock'; key: string; code: string; title: string; subtitle: string; market: string }
    | { kind: 'manual'; key: string; code: string; title: string; subtitle: string }
    | { kind: 'route'; key: string; route: QuickActionItem };

  const entries: PaletteEntry[] = useMemo(() => {
    const list: PaletteEntry[] = [];
    for (const s of stockMatches) {
      list.push({
        kind: 'stock',
        key: `stock-${s.canonicalCode}`,
        code: s.canonicalCode,
        title: s.canonicalCode,
        subtitle: s.nameZh && s.nameZh !== s.canonicalCode ? s.nameZh : tl(`${s.market} hissesi`, `${s.market} stock`),
        market: s.market,
      });
    }
    if (manualSymbol && !stockMatches.some((s) => s.canonicalCode.toUpperCase() === manualSymbol)) {
      list.push({
        kind: 'manual',
        key: `manual-${manualSymbol}`,
        code: manualSymbol,
        title: tl(`${manualSymbol} kodunu doğrudan analiz et`, `Analyze ${manualSymbol} directly`),
        subtitle: tl('Kokpite git ve AI analizini başlat', 'Go to the cockpit and start the AI analysis'),
      });
    }
    for (const r of filteredRoutes) {
      list.push({
        kind: 'route',
        key: r.id,
        route: r,
      });
    }
    return list;
  }, [filteredRoutes, manualSymbol, stockMatches]);

  const safeActiveIndex = entries.length > 0 ? Math.min(activeIndex, entries.length - 1) : 0;

  const executeEntry = useCallback(
    (entry: PaletteEntry) => {
      closePalette();
      if (entry.kind === 'stock' || entry.kind === 'manual') {
        navigate('/', {
          state: {
            stockCode: entry.code,
            stockName: entry.kind === 'stock' ? entry.subtitle : '',
            autoAnalyze: true,
            selectionSource: 'autocomplete',
          },
        });
      } else {
        navigate(entry.route.to);
      }
    },
    [closePalette, navigate]
  );

  const handleInputKeyDown = (e: React.KeyboardEvent<HTMLInputElement>) => {
    if (entries.length === 0) return;
    if (e.key === 'ArrowDown') {
      e.preventDefault();
      setActiveIndex((prev) => (prev + 1) % entries.length);
    } else if (e.key === 'ArrowUp') {
      e.preventDefault();
      setActiveIndex((prev) => (prev - 1 + entries.length) % entries.length);
    } else if (e.key === 'Enter') {
      e.preventDefault();
      const target = entries[safeActiveIndex] ?? entries[0];
      if (target) executeEntry(target);
    }
  };

  if (!isOpen) return null;

  const modal = (
    <div
      className="fixed inset-0 z-[100] flex items-start justify-center bg-black/60 px-3 pt-[10vh] backdrop-blur-sm"
      onClick={closePalette}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-label={tl('Hızlı Arama ve Komut Paleti', 'Quick search and command palette')}
        className="w-full max-w-2xl overflow-hidden rounded-2xl border border-border/80 bg-card shadow-2xl"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-center gap-3 border-b border-border/60 px-4 py-3">
          <Search className="h-5 w-5 shrink-0 text-primary" />
          <input
            ref={inputRef}
            type="text"
            value={query}
            onChange={(e) => {
              setQuery(e.target.value);
              setActiveIndex(0);
            }}
            onKeyDown={handleInputKeyDown}
            placeholder={tl('Hisse kodu / şirket adı yazın (örn. NVDA, AAPL, THYAO) veya sayfa arayın...', 'Type a stock code / company name (e.g. NVDA, AAPL, THYAO) or search for a page...')}
            className="w-full bg-transparent text-sm text-foreground placeholder:text-muted-text focus:outline-none"
          />
          <button
            type="button"
            onClick={closePalette}
            className="rounded-lg p-1 text-secondary-text hover:bg-hover hover:text-foreground"
            aria-label={tl('Kapat', 'Close')}
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border/50 bg-background/40 px-4 py-2 text-xs">
          <div className="flex flex-wrap items-center gap-1.5">
            {MARKET_PILLS.map((pill) => (
              <button
                key={pill.id}
                type="button"
                onClick={() => {
                  setMarket(pill.id);
                  setActiveIndex(0);
                }}
                className={cn(
                  'rounded-lg px-2.5 py-1 font-medium transition-colors',
                  market === pill.id
                    ? 'bg-primary text-primary-foreground'
                    : 'bg-card/80 text-secondary-text hover:bg-hover hover:text-foreground'
                )}
              >
                {pill.label}
              </button>
            ))}
          </div>
          {loading ? <span className="text-[11px] text-secondary-text">{tl('Hisse indeksi yükleniyor...', 'Loading the stock index...')}</span> : null}
        </div>

        <div className="max-h-[55vh] overflow-y-auto p-2">
          {entries.length === 0 ? (
            <div className="px-4 py-8 text-center text-xs text-secondary-text">
              {tl('Eşleşen hisse veya komut bulunamadı.', 'No matching stock or command found.')}
            </div>
          ) : (
            <div className="space-y-1">
              {entries.map((entry, idx) => {
                const active = idx === safeActiveIndex;
                if (entry.kind === 'stock' || entry.kind === 'manual') {
                  return (
                    <button
                      key={entry.key}
                      type="button"
                      onMouseEnter={() => setActiveIndex(idx)}
                      onClick={() => executeEntry(entry)}
                      className={cn(
                        'flex w-full items-center justify-between gap-3 rounded-xl px-3 py-2.5 text-left transition-colors',
                        active ? 'bg-primary/15 text-foreground' : 'hover:bg-hover/60'
                      )}
                    >
                      <div className="flex min-w-0 items-center gap-3">
                        <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-primary/15 text-primary">
                          <Sparkles className="h-4 w-4" />
                        </div>
                        <div className="min-w-0">
                          <div className="truncate text-sm font-semibold text-foreground">{entry.title}</div>
                          <div className="truncate text-xs text-secondary-text">{entry.subtitle}</div>
                        </div>
                      </div>
                      <span className="shrink-0 rounded-md border border-border/60 bg-background/70 px-2 py-0.5 text-[11px] font-medium text-primary">
                        {entry.kind === 'stock' ? tl(`${entry.market} · Analiz Et`, `${entry.market} · Analyze`) : tl('Analiz Et', 'Analyze')}
                      </span>
                    </button>
                  );
                }

                const Icon = entry.route.icon;
                return (
                  <button
                    key={entry.key}
                    type="button"
                    onMouseEnter={() => setActiveIndex(idx)}
                    onClick={() => executeEntry(entry)}
                    className={cn(
                      'flex w-full items-center justify-between gap-3 rounded-xl px-3 py-2.5 text-left transition-colors',
                      active ? 'bg-primary/15 text-foreground' : 'hover:bg-hover/60'
                    )}
                  >
                    <div className="flex min-w-0 items-center gap-3">
                      <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg border border-border/60 bg-background/60 text-secondary-text">
                        <Icon className="h-4 w-4" />
                      </div>
                      <div className="min-w-0">
                        <div className="truncate text-sm font-medium text-foreground">{entry.route.label}</div>
                        <div className="truncate text-xs text-secondary-text">{entry.route.description}</div>
                      </div>
                    </div>
                    <span className="shrink-0 text-[11px] text-secondary-text">{tl('Git →', 'Go →')}</span>
                  </button>
                );
              })}
            </div>
          )}
        </div>

        <div className="flex items-center justify-between border-t border-border/50 bg-background/40 px-4 py-2 text-[11px] text-secondary-text">
          <span>{tl('↑↓ Gezin · Enter Seç · Esc Kapat', '↑↓ Navigate · Enter Select · Esc Close')}</span>
          <span>{tl('ABD · BIST · HK · CN', 'US · BIST · HK · CN')}</span>
        </div>
      </div>
    </div>
  );

  return typeof document !== 'undefined' ? createPortal(modal, document.body) : modal;
};
