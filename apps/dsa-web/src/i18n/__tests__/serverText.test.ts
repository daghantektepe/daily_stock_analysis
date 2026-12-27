import { describe, expect, it } from 'vitest';
import runDiagnostics from '../../../../../src/services/run_diagnostics.py?raw';
import runFlow from '../../../../../src/services/run_flow.py?raw';
import { localizeServerPayload, localizeServerText } from '../serverText';

const CHINESE = /[\u3400-\u9fff\uff00-\uffef]/;

const serverLines = [runDiagnostics, runFlow]
  .flatMap((source) => source.split(/\r?\n/))
  .filter((line) => CHINESE.test(line))
  // Put a value where the f-string has a plain placeholder: {news_result_count} -> 5.
  .map((line) => line.trim().replace(/\{[^{}'"]*\}/g, '5'));

const providers = import.meta.glob('../../../../../data_provider/*_fetcher.py', { query: '?raw', import: 'default', eager: true }) as Record<string, string>;
const providerErrors = Object.values(providers)
  .flatMap((source) => [...source.matchAll(/^\s*raise (?:DataFetchError|RateLimitError|TimeoutError|RuntimeError)\(f?"([^"]*)"/gm)])
  .map((match) => match[1].replace(/\{[^{}]*\}/g, 'X1'))
  .filter((text) => CHINESE.test(text));

describe('localizeServerText', () => {
  it.each(['tr', 'en'] as const)('covers the errors data providers raise (%s)', (language) => {
    expect(providerErrors.length).toBeGreaterThan(20);
    expect(providerErrors.map((text) => localizeServerText(text, language)).filter((text) => CHINESE.test(text))).toEqual([]);
  });

  it.each(['tr', 'en'] as const)('covers every Chinese text the server builds (%s)', (language) => {
    expect(serverLines.length).toBeGreaterThan(100);
    expect(serverLines.filter((line) => CHINESE.test(localizeServerText(line, language)))).toEqual([]);
  });

  it.each([
    ['实时行情YfinanceFetcher 成功，前置数据源失败后已继续', 'Anlık fiyat YfinanceFetcher başarılı; önceki kaynak başarısız olunca buna geçildi', 'Live quote YfinanceFetcher succeeded after an earlier source failed'],
    ['日线数据YfinanceFetcher 成功，但本次分析输入使用降级数据', 'Günlük veri YfinanceFetcher başarılı, ancak bu analizde yedek veri kullanıldı', 'Daily data YfinanceFetcher succeeded, but fallback data used in this analysis'],
    ['日线数据失败：所有数据源尝试失败', 'Günlük veri başarısız: tüm veri kaynakları başarısız oldu', 'Daily data failed: all data sources failed'],
    ['新闻检索返回 5 条结果，但新闻未进入本次分析输入；报告页相关资讯可能来自后续检索或历史持久化', 'Haber araması 5 sonuç döndürdü, ancak haber: bu analize girmedi; rapor sayfasındaki haberler sonraki bir aramadan veya geçmiş kayıttan gelmiş olabilir', 'News search returned 5 results, but news: not included in this analysis; news on the report page may come from a later search or saved history'],
    ['历史保存未记录诊断信息', 'Geçmişe kaydetme: tanı bilgisi kaydedilmemiş', 'Saving to history: no diagnostics recorded'],
    ['LLM deepseek/deepseek-flash 失败：未知错误', 'LLM deepseek/deepseek-flash başarısız: bilinmeyen hata', 'LLM deepseek/deepseek-flash failed: unknown error'],
    ['日线K线 YfinanceFetcher 成功，返回 250 条', 'Günlük fiyatlar YfinanceFetcher başarılı, 250 kayıt', 'Daily bars YfinanceFetcher succeeded, 250 records'],
    ['日线K线 YfinanceFetcher 失败：Yahoo Finance 未查询到 THYAO.IS 的数据', 'Günlük fiyatlar YfinanceFetcher başarısız: Yahoo Finance THYAO.IS için veri bulunamadı', 'Daily bars YfinanceFetcher failed: Yahoo Finance no data found for THYAO.IS'],
    ['日线K线 BaostockFetcher 失败：[BaostockFetcher] NOKIA.HE: Baostock 查询失败: 股票代码应为9位，请检查。格式示例：sh.600000。', 'Günlük fiyatlar BaostockFetcher başarısız: [BaostockFetcher] NOKIA.HE: Baostock sorgusu başarısız: hisse kodu 9 karakter olmalı, örnek: sh.600000.', 'Daily bars BaostockFetcher failed: [BaostockFetcher] NOKIA.HE: Baostock query failed: the stock code must have 9 characters, example: sh.600000.'],
    ['Akshare 所有渠道获取失败: ak.stock_zh_a_hist_tx 调用超过 30s，已放弃等待', 'Akshare hiçbir kaynaktan veri alınamadı: ak.stock_zh_a_hist_tx 30s içinde yanıt vermedi, beklenmedi', 'Akshare could not get data from any source: ak.stock_zh_a_hist_tx gave no answer within 30s, stopped waiting'],
    ['telegram 通知失败：请求超时', 'telegram: bildirim gönderilemedi: istek zaman aşımına uğradı', 'telegram: notification failed: request timed out'],
    ['未进入本次分析输入：daily_bars_missing', 'Bu analize girmedi: daily_bars_missing', 'Not included in this analysis: daily_bars_missing'],
    ['输入上下文已组装，可用块 4', 'Analiz girdisi hazır, kullanılabilir veri bloğu: 4', 'Analysis input ready, available blocks: 4'],
    ['quote输入状态', 'Fiyat girdi durumu', 'quote input status'],
    ['行情输入状态', 'Fiyat girdi durumu', 'Quote input status'],
  ])('%s', (chinese, turkish, english) => {
    expect(localizeServerText(chinese, 'tr')).toBe(turkish);
    expect(localizeServerText(chinese, 'en')).toBe(english);
  });

  it('keeps text without Chinese as it is', () => {
    const text = 'trace_id: a  b\nHTTP 500 , (timeout)';
    expect(localizeServerText(text, 'tr')).toBe(text);
  });

  it('localizes nested values and English block names', () => {
    const block = { id: 'context_block_quote', label: 'quote', metadata: { warnings: ['请求超时'], count: 2, empty: null } };
    expect(localizeServerPayload(block, 'tr')).toEqual({
      id: 'context_block_quote', label: 'Fiyat', metadata: { warnings: ['İstek zaman aşımına uğradı'], count: 2, empty: null },
    });
    expect(localizeServerPayload(block, 'en').label).toBe('quote');
  });
});
