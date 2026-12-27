import type { UiLanguage } from './uiText';

/**
 * The server writes run diagnostics and run-flow texts in Chinese (src/services/run_diagnostics.py,
 * src/services/run_flow.py) and rebuilds them on every read, so old records pass through here too.
 * serverText.test.ts fails when those files gain a text that is missing below.
 */
type Phrase = readonly [chinese: string, turkish: string, english: string];

// Context block names: the server sends them in Chinese or English, depending on the report language.
const BLOCKS: readonly Phrase[] = [
  ['行情', 'fiyat', 'quote'],
  ['日线', 'günlük barlar', 'daily bars'],
  ['技术', 'teknik', 'technical'],
  ['新闻', 'haber', 'news'],
  ['基本面', 'temel veriler', 'fundamentals'],
  ['筹码', 'maliyet dağılımı', 'chip'],
];

const PHRASES: readonly Phrase[] = [
  ...BLOCKS,
  // Lanes, nodes and edges
  ['入口', 'giriş', 'entry'],
  ['数据来源', 'veri kaynakları', 'data sources'],
  ['分析引擎', 'analiz', 'analysis'],
  ['产物', 'çıktı', 'output'],
  ['实时行情', 'anlık fiyat', 'live quote'],
  ['日线K线', 'günlük fiyatlar', 'daily bars'],
  ['日线数据', 'günlük veri', 'daily data'],
  ['技术指标', 'teknik göstergeler', 'technical indicators'],
  ['新闻舆情', 'haberler', 'news'],
  ['所属板块', 'sektörler', 'sectors'],
  ['筹码结构', 'maliyet dağılımı', 'chip distribution'],
  ['用户请求', 'kullanıcı isteği', 'user request'],
  ['任务队列', 'görev sırası', 'task queue'],
  ['分析流程', 'analiz süreci', 'analysis pipeline'],
  ['LLM 生成', 'LLM yanıtı', 'LLM output'],
  ['保存报告', 'raporu kaydet', 'save report'],
  ['推送通知', 'bildirim', 'notification'],
  ['提交', 'gönder', 'submit'],
  ['调度', 'başlat', 'schedule'],
  ['输入', 'girdi', 'input'],
  ['生成', 'üret', 'generate'],
  ['保存', 'kaydet', 'save'],
  ['通知', 'bildirim', 'notification'],
  ['调用', 'çağır', 'invoke'],
  ['降级', 'yedek', 'fallback'],
  ['重试', 'tekrar', 'retry'],
  ['组装', 'birleştir', 'assemble'],
  // Task
  ['任务请求已创建', 'görev isteği oluşturuldu', 'task request created'],
  ['任务已创建', 'görev oluşturuldu', 'task created'],
  ['任务已加入队列', 'görev sıraya alındı', 'task queued'],
  ['任务开始执行', 'görev başladı', 'task started'],
  ['任务执行中', 'görev çalışıyor', 'task running'],
  ['任务已完成', 'görev tamamlandı', 'task completed'],
  ['任务完成', 'görev tamamlandı', 'task completed'],
  ['任务已完成并进入历史记录', 'görev tamamlandı ve geçmişe eklendi', 'task completed and added to history'],
  ['任务失败', 'görev başarısız', 'task failed'],
  ['任务请求取消', 'görev için iptal istendi', 'task cancellation requested'],
  ['任务取消', 'görev iptal edildi', 'task cancelled'],
  ['任务已取消', 'görev iptal edildi', 'task cancelled'],
  ['任务状态未知', 'görev durumu bilinmiyor', 'task status unknown'],
  ['分析完成', 'analiz tamamlandı', 'analysis completed'],
  ['运行事件', 'çalışma olayı', 'run event'],
  // Results
  ['成功', ' başarılı', ' succeeded'],
  ['失败', ' başarısız', ' failed'],
  ['开始', ' başladı', ' started'],
  ['调用中', ' çalışıyor', ' running'],
  ['正常', 'normal', 'normal'],
  ['部分降级', 'kısmen aksadı', 'degraded'],
  ['未知', 'bilinmiyor', 'unknown'],
  ['未知错误', 'bilinmeyen hata', 'unknown error'],
  ['未记录诊断信息', ': tanı bilgisi kaydedilmemiş', ': no diagnostics recorded'],
  ['成功，前置数据源失败后已继续', ' başarılı; önceki kaynak başarısız olunca buna geçildi', ' succeeded after an earlier source failed'],
  ['成功，期间发生过失败或模型切换', ' başarılı; arada hata veya model değişikliği oldu', ' succeeded after a failure or model switch'],
  ['成功，期间发生模型切换', ' başarılı; arada model değişti', ' succeeded after a model switch'],
  ['成功，模型未记录', ' başarılı; model kaydedilmemiş', ' succeeded; model not recorded'],
  ['所有数据源尝试失败', 'tüm veri kaynakları başarısız oldu', 'all data sources failed'],
  ['旧报告或诊断证据不足，无法判断本次运行状态', 'eski rapor veya yetersiz tanı kaydı: bu çalışmanın durumu belirlenemiyor', 'old report or too little diagnostic data to tell how this run went'],
  // Analysis input
  ['，但', ', ancak ', ', but '],
  ['已进入本次分析输入', 'bu analize girdi', 'included in this analysis'],
  ['未进入本次分析输入', 'bu analize girmedi', 'not included in this analysis'],
  ['本次分析输入仅部分可用', 'bu analize yalnızca kısmen girdi', 'only partly included in this analysis'],
  ['本次分析输入使用降级数据', 'bu analizde yedek veri kullanıldı', 'fallback data used in this analysis'],
  ['本次分析输入使用过期数据', 'bu analizde güncel olmayan veri kullanıldı', 'outdated data used in this analysis'],
  ['本次分析输入使用估算数据', 'bu analizde tahmini veri kullanıldı', 'estimated data used in this analysis'],
  ['输入块显示抓取失败', 'girdi verisi alınamadı', 'input data could not be fetched'],
  ['输入块抓取失败', 'girdi verisi alınamadı', 'input data could not be fetched'],
  ['输入块标记为不支持', 'bu girdi desteklenmiyor', 'this input is not supported'],
  ['当前市场或链路不支持该输入块', 'bu piyasa veya akış bu girdiyi desteklemiyor', 'this market or flow does not support this input'],
  ['输入块状态为', 'girdi durumu:', 'input status:'],
  ['输入状态', ' girdi durumu', ' input status'],
  ['未记录 AnalysisContextPack overview', 'analiz girdi özeti kaydedilmemiş', 'no analysis input summary recorded'],
  ['输入上下文已组装，可用块', 'analiz girdisi hazır, kullanılabilir veri bloğu:', 'analysis input ready, available blocks:'],
  ['输入上下文已组装', 'analiz girdisi hazır', 'analysis input ready'],
  ['尚未记录输入上下文诊断', 'analiz girdisi için henüz tanı kaydı yok', 'no analysis input diagnostics yet'],
  ['尚未记录 LLM 诊断', 'LLM için henüz tanı kaydı yok', 'no LLM diagnostics yet'],
  // News
  ['新闻搜索', 'haber araması', 'news search'],
  ['新闻检索', 'haber araması', 'news search'],
  ['新闻搜索无结果', 'haber araması sonuç vermedi', 'news search found nothing'],
  ['新闻检索未记录原始证据，可能未尝试或未启用', 'haber aramasının kaydı yok; hiç çalışmamış veya kapalı olabilir', 'no record of a news search; it may not have run or may be turned off'],
  ['报告页相关资讯可能来自后续检索或历史持久化', 'rapor sayfasındaki haberler sonraki bir aramadan veya geçmiş kayıttan gelmiş olabilir', 'news on the report page may come from a later search or saved history'],
  // History
  ['历史分析记录', 'geçmiş analiz kaydı', 'past analysis record'],
  ['历史记录已生成', 'geçmiş kaydı oluşturuldu', 'history record created'],
  ['历史记录已存在', 'geçmiş kaydı var', 'history record exists'],
  ['历史保存', 'geçmişe kaydetme', 'saving to history'],
  ['历史保存成功', 'geçmişe kaydedildi', 'saved to history'],
  ['历史保存失败', 'geçmişe kaydedilemedi', 'could not save to history'],
  ['报告历史已保存', 'rapor geçmişe kaydedildi', 'report saved to history'],
  ['报告历史保存失败', 'rapor geçmişe kaydedilemedi', 'could not save the report to history'],
  ['尚未记录历史保存结果', 'geçmişe kaydetme sonucu henüz yok', 'no history save result yet'],
  // Notification
  ['通知发送成功', 'bildirim gönderildi', 'notification sent'],
  ['通知跳过', 'bildirim atlandı', 'notification skipped'],
  ['通知失败', 'bildirim gönderilemedi', 'notification failed'],
  ['通知结果未知', 'bildirim sonucu bilinmiyor', 'notification result unknown'],
  ['通知结果未记录', 'bildirim sonucu kaydedilmemiş', 'notification result not recorded'],
  ['尚未记录通知结果', 'bildirim sonucu henüz yok', 'no notification result yet'],
  ['通知未配置或本次跳过', 'bildirim ayarlanmamış veya bu kez atlandı', 'notifications not set up or skipped this time'],
  ['部分通知渠道失败，其余渠道已发送', 'bazı bildirim kanalları başarısız oldu, diğerlerine gönderildi', 'some notification channels failed, the rest were sent'],
  // Common data source and search errors, stored inside the records
  ['请求超时', 'istek zaman aşımına uğradı', 'request timed out'],
  ['网络请求失败', 'ağ isteği başarısız', 'network request failed'],
  ['响应JSON解析失败', 'yanıt çözümlenemedi', 'could not parse the response'],
  ['响应 JSON 解析失败', 'yanıt çözümlenemedi', 'could not parse the response'],
  ['响应格式无效', 'yanıt biçimi geçersiz', 'invalid response format'],
  ['请求频率达到限制', 'istek sınırına ulaşıldı', 'rate limit reached'],
  ['请求参数错误', 'istek parametreleri hatalı', 'invalid request parameters'],
  ['配额已用尽', 'kotası doldu', 'quota used up'],
  ['余额不足', 'bakiye yetersiz', 'insufficient balance'],
  ['余额不足或权限不足', 'bakiye veya yetki yetersiz', 'insufficient balance or permissions'],
  ['无效', 'geçersiz', 'invalid'],
  ['未配置 API Key', 'için API anahtarı ayarlanmamış', 'has no API key set'],
  ['未配置搜索能力', 'haber araması ayarlanmamış', 'news search is not set up'],
  ['未配置搜索能力或题材为空', 'haber araması ayarlanmamış veya konu boş', 'news search is not set up or the topic is empty'],
  ['所有搜索引擎都不可用或搜索失败', 'hiçbir arama kaynağı kullanılamadı', 'no search provider was available'],
  ['获取数据失败', 'veri alınamadı', 'could not fetch data'],
  ['过滤后无有效新闻', 'filtreden sonra uygun haber kalmadı', 'no valid news left after filtering'],
  ['未安装，请运行', 'kurulu değil, şunu çalıştırın', 'is not installed, run'],
  ['库未安装', 'kütüphanesi kurulu değil', 'library is not installed'],
  ['实例可能未启用 JSON 输出', 'sunucusunda JSON çıktısı kapalı olabilir', 'instance may have JSON output turned off'],
  ['实例可能未启用', 'sunucusunda kapalı olabilir:', 'instance may have turned off'],
  ['请检查', 'kontrol edin:', 'check'],
  ['，或实例/代理拒绝了本次访问', ' veya sunucu ya da vekil sunucu isteği reddetti', ' or the instance or proxy refused the request'],
  ['可能被限流', 'istek sınırına takılmış olabilir', 'may be rate limited'],
  // Errors raised in data_provider/
  ['历史K线接口失败', 'geçmiş fiyat isteği başarısız', 'price history request failed'],
  ['所有渠道获取失败', 'hiçbir kaynaktan veri alınamadı', 'could not get data from any source'],
  ['查询失败', 'sorgusu başarısız', 'query failed'],
  ['登录失败', 'oturumu açılamadı', 'login failed'],
  ['配额超限', 'kota aşıldı', 'quota exceeded'],
  ['调用进程未返回结果', 'sonuç döndürmedi', 'returned no result'],
  ['获取 ETF 数据失败', 'ETF verisi alınamadı', 'could not fetch ETF data'],
  ['获取美股数据失败', 'ABD hisse verisi alınamadı', 'could not fetch US stock data'],
  ['获取港股数据失败', 'Hong Kong hisse verisi alınamadı', 'could not fetch Hong Kong stock data'],
  ['不支持美股', 'ABD hisselerini desteklemiyor:', 'does not support US stocks:'],
  ['不支持港股', 'Hong Kong hisselerini desteklemiyor:', 'does not support Hong Kong stocks:'],
  ['不支持港股日线', 'Hong Kong günlük fiyatlarını desteklemiyor:', 'does not support Hong Kong daily bars:'],
  ['请使用', 'şunu kullanın:', 'use'],
  ['或其他港股数据源', 'veya başka bir Hong Kong kaynağı', 'or another Hong Kong source'],
  ['或', 'veya', 'or'],
  ['无法识别 ETF 代码', 'ETF kodu tanınmadı:', 'unknown ETF code:'],
  ['无法识别港股代码', 'Hong Kong hisse kodu tanınmadı:', 'unknown Hong Kong stock code:'],
  ['无法连接任何服务器', 'hiçbir sunucuya bağlanamadı', 'could not connect to any server'],
  ['未初始化', 'hazır değil', 'is not initialized'],
  ['配置', 'ayarı', 'setting'],
];

// Texts with a value in the middle of the sentence.
const PATTERNS: ReadonlyArray<readonly [RegExp, turkish: string, english: string]> = [
  [/，返回 (\d+) 条/g, ', $1 kayıt', ', $1 records'],
  [/返回 (\d+) 条结果/g, ' $1 sonuç döndürdü', ' returned $1 results'],
  [/(?:未查询到|未获取到) (\S+) 的数据/g, '$1 için veri bulunamadı', 'no data found for $1'],
  [/股票代码应为(\d+)位，请检查。格式示例[：:] ?/g, 'hisse kodu $1 karakter olmalı, örnek: ', 'the stock code must have $1 characters, example: '],
  [/无法确定 ETF (\S+) 的 Eastmoney 市场前缀/g, '$1 ETF kodunun Eastmoney piyasa öneki bulunamadı', 'no Eastmoney market prefix found for ETF $1'],
  [/调用超过 (\S+)，已放弃等待/g, '$1 içinde yanıt vermedi, beklenmedi', 'gave no answer within $1, stopped waiting'],
  [/新闻(?=未进入|本次分析|输入块)/g, 'haber: ', 'news: '],
  [/(\S) (?=通知(?:发送成功|跳过|失败|结果未知))/g, '$1: ', '$1: '],
];

const CJK = /[\u3400-\u9fff]/;
const PUNCTUATION: Record<string, string> = { '：': ': ', '，': ', ', '；': '; ', '。': '. ', '（': ' (', '）': ') ' };
const BY_CHINESE = new Map(PHRASES.map((phrase) => [phrase[0], phrase]));
// Longest first, so a sentence wins over the words inside it.
const PHRASE_PATTERN = new RegExp([...BY_CHINESE.keys()].sort((a, b) => b.length - a.length).join('|'), 'g');

function localizeLine(line: string, language: UiLanguage): string {
  if (!CJK.test(line)) return line;
  const english = language === 'en';
  let text = line;
  if (!english) {
    // "quote输入状态": an English block name in front of a Chinese title.
    text = text.replace(/^([a-z ]+)(?=输入状态)/, (name) => localizeBlockName(name, language));
  }
  for (const [pattern, turkish, englishText] of PATTERNS) {
    text = text.replace(pattern, english ? englishText : turkish);
  }
  text = text
    .replace(PHRASE_PATTERN, (match, offset: number, whole: string) => {
      const phrase = BY_CHINESE.get(match);
      const next = whole[offset + match.length] ?? '';
      // Chinese joins words without a space: "实时行情YfinanceFetcher".
      return `${phrase?.[english ? 2 : 1] ?? match}${/[\w\u3400-\u9fff]/.test(next) ? ' ' : ''}`;
    })
    .replace(/[：，；。（）]/g, (mark) => PUNCTUATION[mark])
    .replace(/ +/g, ' ')
    .replace(/ (?=[:;,.)])/g, '')
    .trim();
  return CJK.test(line[0]) ? text.charAt(0).toLocaleUpperCase(english ? 'en' : 'tr') + text.slice(1) : text;
}

function localizeBlockName(name: string, language: UiLanguage): string {
  const block = language === 'en' ? undefined : BLOCKS.find((item) => item[2] === name);
  return block ? block[1].charAt(0).toLocaleUpperCase('tr') + block[1].slice(1) : name;
}

/** Turns one server text into the UI language. Text without Chinese is returned unchanged. */
export function localizeServerText(text: string, language: UiLanguage): string {
  return CJK.test(text) ? text.split('\n').map((line) => localizeLine(line, language)).join('\n') : text;
}

/** Same as localizeServerText, for every text inside a server payload. */
export function localizeServerPayload<T>(value: T, language: UiLanguage): T {
  if (typeof value === 'string') return localizeServerText(value, language) as T;
  if (Array.isArray(value)) return value.map((item) => localizeServerPayload(item, language)) as T;
  if (value && typeof value === 'object') {
    return Object.fromEntries(Object.entries(value).map(([key, item]) => {
      const localized = localizeServerPayload(item, language);
      return [key, key === 'label' && typeof localized === 'string' ? localizeBlockName(localized, language) : localized];
    })) as T;
  }
  return value;
}
