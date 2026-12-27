import type {
  PortfolioCashDirection,
  PortfolioCorporateActionType,
  PortfolioFxRefreshResponse,
  PortfolioImportCommitResponse,
  PortfolioImportParseResponse,
  PortfolioPositionItem,
  PortfolioSide,
} from '../types/portfolio';
import { toDateInputValue } from './format';
import { tl } from '../i18n/inline';

export type FxRefreshFeedback = {
  tone: 'neutral' | 'success' | 'warning';
  text: string;
};

export type PortfolioAlertVariant = 'info' | 'success' | 'warning' | 'danger';

export function getTodayIso(): string {
  return toDateInputValue(new Date());
}

export function formatMoney(value: number | undefined | null, currency = 'CNY'): string {
  if (value == null || Number.isNaN(value)) return '--';
  return `${currency === 'TRY' ? 'TL' : currency} ${Number(value).toLocaleString('tr-TR', {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  })}`;
}

export function formatPct(value: number | undefined | null): string {
  if (value == null || Number.isNaN(value)) return '--';
  return `${value.toFixed(2)}%`;
}

export function formatSignedPct(value: number | undefined | null): string {
  if (value == null || Number.isNaN(value)) return '--';
  const sign = value > 0 ? '+' : '';
  return `${sign}${value.toFixed(2)}%`;
}

export function hasPositionPrice(row: PortfolioPositionItem): boolean {
  return row.priceAvailable !== false && row.priceSource !== 'missing';
}

export function formatPositionPrice(row: PortfolioPositionItem): string {
  if (!hasPositionPrice(row)) return '--';
  return row.lastPrice.toFixed(4);
}

export function formatPositionMoney(value: number, row: PortfolioPositionItem): string {
  if (!hasPositionPrice(row)) return '--';
  return formatMoney(value, row.valuationCurrency);
}

export function getPositionPriceLabel(row: PortfolioPositionItem): string {
  if (!hasPositionPrice(row)) return tl('Fiyat Yok', 'No price');
  if (row.priceSource === 'realtime_quote') {
    return row.priceProvider ? tl(`Anlık · ${row.priceProvider}`, `Live · ${row.priceProvider}`) : tl('Anlık Fiyat', 'Live price');
  }
  if (row.priceSource === 'history_close') {
    return row.priceStale && row.priceDate ? tl(`Kapanış · ${row.priceDate}`, `Close · ${row.priceDate}`) : tl('Kapanış Fiyatı', 'Closing price');
  }
  return row.priceSource || tl('Bilinmeyen Kaynak', 'Unknown source');
}

export function formatSideLabel(value: PortfolioSide): string {
  return value === 'buy' ? tl('Alış', 'Buy') : tl('Satış', 'Sell');
}

export function formatCashDirectionLabel(value: PortfolioCashDirection): string {
  return value === 'in' ? tl('Giriş', 'Deposit') : tl('Çıkış', 'Withdrawal');
}

export function formatCorporateActionLabel(value: PortfolioCorporateActionType): string {
  return value === 'cash_dividend' ? tl('Nakit Temettü', 'Cash dividend') : tl('Bölünme / Birleşme', 'Split / reverse split');
}

export function formatBrokerLabel(value: string, displayName?: string): string {
  if (value === 'midas_bist') return 'Midas BIST (.csv / .xlsx)';
  if (value === 'midas_us') return tl('Midas ABD / ETF', 'Midas US / ETF');
  if (value === 'binance_spot') return 'Binance Spot / TR';
  if (value === 'generic_tr') return tl('Genel TR (CSV / Excel)', 'Generic TR (CSV / Excel)');
  if (value === 'huatai') return 'Huatai';
  if (value === 'citic') return 'CITIC';
  if (value === 'cmb') return 'CMB';
  if (displayName?.trim()) return `${value} (${displayName.trim()})`;
  return value;
}

export function buildFxRefreshFeedback(data: PortfolioFxRefreshResponse): FxRefreshFeedback {
  if (data.refreshEnabled === false) {
    return {
      tone: 'neutral',
      text: tl('Çevrimiçi kur yenileme devre dışı.', 'Online exchange-rate refresh is off.'),
    };
  }

  if (data.pairCount === 0) {
    return {
      tone: 'neutral',
      text: tl('Mevcut kapsamda yenilenecek kur çifti yok.', 'There are no currency pairs to refresh in this scope.'),
    };
  }

  if (data.updatedCount > 0 && data.staleCount === 0 && data.errorCount === 0) {
    return {
      tone: 'success',
      text: tl(`Döviz kurları yenilendi (${data.updatedCount} çift güncellendi).`, `Exchange rates refreshed (${data.updatedCount} pairs updated).`),
    };
  }

  const summary = tl(`${data.updatedCount} güncellendi, ${data.staleCount} eski kaldı, ${data.errorCount} başarısız.`, `${data.updatedCount} updated, ${data.staleCount} still old, ${data.errorCount} failed.`);
  if (data.staleCount > 0) {
    return {
      tone: 'warning',
      text: tl(`Yenileme denendi ancak bazı çiftler hâlâ yedek/eski kur kullanıyor. ${summary}`, `The refresh ran, but some pairs still use a fallback/old rate. ${summary}`),
    };
  }

  return {
    tone: 'warning',
    text: tl(`Çevrimiçi yenileme tam olarak tamamlanamadı. ${summary}`, `The online refresh was not fully completed. ${summary}`),
  };
}

export function getFxRefreshFeedbackVariant(tone: FxRefreshFeedback['tone']): PortfolioAlertVariant {
  if (tone === 'success') return 'success';
  if (tone === 'warning') return 'warning';
  return 'info';
}

export function getCsvParseVariant(result: PortfolioImportParseResponse): PortfolioAlertVariant {
  return result.errorCount > 0 || result.skippedCount > 0 ? 'warning' : 'info';
}

export function getCsvCommitVariant(result: PortfolioImportCommitResponse, isDryRun: boolean): PortfolioAlertVariant {
  if (isDryRun) return 'info';
  return result.failedCount > 0 || result.duplicateCount > 0 ? 'warning' : 'success';
}
