import { tl } from './inline';

export interface GlossaryEntry {
  key: string;
  term: string;
  shortTitle: string;
  plainDefinition: string;
  everydayExample: string;
  category: 'temel' | 'kalkan' | 'turkiye' | 'risk';
}

export interface GuideLessonCard {
  id: string;
  emoji: string;
  readTime: string;
  title: string;
  summary: string;
  bullets: string[];
}

export const INVESTOR_GLOSSARY: Record<string, GlossaryEntry> = {
  etf: {
    key: 'etf',
    term: tl('ETF (Borsa Yatırım Fonu)', 'ETF (exchange-traded fund)'),
    shortTitle: tl('Hazır Sepet Fonu', 'Ready-made basket fund'),
    plainDefinition:
      tl('Tek bir şirket yerine onlarca veya yüzlerce şirketi tek işlemle almanı sağlayan hazır yatırım sepetidir.', 'A ready-made investment basket that lets you buy tens or hundreds of companies in one trade instead of a single company.'),
    everydayExample:
      tl('Manavdan tek bir elma yerine mevsim meyveleri kasası almak gibidir; biri çürük çıksa bile diğerleri seni korur. Örnek: SPY (ABD’nin en büyük 500 şirketi).', 'Like buying a crate of seasonal fruit instead of one apple: even if one is bad, the others protect you. Example: SPY (the 500 largest US companies).'),
    category: 'temel',
  },
  bil_ppf: {
    key: 'bil_ppf',
    term: tl('BIL / Para Piyasası Fonu (PPF)', 'BIL / money market fund (PPF)'),
    shortTitle: tl('Güvenli Nakit Park Yeri', 'A safe place to park cash'),
    plainDefinition:
      tl('Piyasalar fırtınalıyken paranın değer kaybetmeden kısa vadeli faiz/getiri üretip beklediği en güvenli araçtır.', 'The safest place for money to wait while markets are stormy, earning short-term interest without losing value.'),
    everydayExample:
      tl('ABD borsasında BIL (1–3 aylık ABD devlet bonosu), Türkiye’de ise bankaların ve Midas’ın sunduğu TEFAS Para Piyasası Fonu (PPF) aynı görevi görür.', 'On the US market BIL (1–3 month US Treasury bills) does this job; in Turkey it is the TEFAS money market fund (PPF) offered by banks and Midas.'),
    category: 'turkiye',
  },
  tefas: {
    key: 'tefas',
    term: tl('TEFAS (Türkiye Fon Platformu)', "TEFAS (Turkey's fund platform)"),
    shortTitle: tl('Bankadan Alınabilen Hazır Fonlar', 'Ready-made funds you can buy at a bank'),
    plainDefinition:
      tl('Türkiye’deki tüm bankaların ve aracı kurumların yatırım fonlarını (Para Piyasası, Altın, Hisse, Döviz) tek ekrandan karşılaştırıp alabilmeni sağlayan resmi devlet platformudur.', 'The official state platform where you can compare and buy the funds of all Turkish banks and brokers (money market, gold, stocks, currency) on one screen.'),
    everydayExample:
      tl('Yurt dışı borsa hesabı açmadan bile Ziraat, Garanti, İş Bankası veya Midas üzerinden 30 saniyede TEFAS Altın Fonu veya Para Piyasası Fonu alabilirsin.', 'Without opening a foreign brokerage account, you can buy a TEFAS gold fund or money market fund in 30 seconds through Ziraat, Garanti, İş Bankası or Midas.'),
    category: 'turkiye',
  },
  trend_kalkan: {
    key: 'trend_kalkan',
    term: tl('Trend & 200 Günlük Ortalama', 'Trend & 200-day average'),
    shortTitle: tl('Piyasa Hava Durumu Ölçeri', 'Market weather gauge'),
    plainDefinition:
      tl('Bir yatırım aracının bugünkü fiyatını son ~1 yıllık (200 iş günü) ortalama fiyatıyla kıyaslar. Fiyat ortalamanın altındaysa rüzgâr terse dönmüş demektir.', "Compares today's price of an investment with its average price over the last ~1 year (200 trading days). A price below the average means the wind has turned."),
    everydayExample:
      tl('Dışarı çıkmadan önce termometreye bakıp mont giymek gibidir; fırtına başlamadan koruma kalkanını açmamızı sağlar.', 'Like checking the thermometer and putting on a coat before going out: it lets us raise the protection shield before the storm starts.'),
    category: 'kalkan',
  },
  risk_off: {
    key: 'risk_off',
    term: tl('Koruma Modu (Risk-Off)', 'Protection mode (risk-off)'),
    shortTitle: tl('Fırtınada Limana Sığınma', 'Taking shelter in the harbor'),
    plainDefinition:
      tl('Borsaların geniş bölümü düşüşe geçtiğinde hisse ve kriptodan çıkıp güvenli nakit/bono araçlarına geçme kuralıdır.', 'The rule for leaving stocks and crypto for safe cash/bond instruments when most markets start falling.'),
    everydayExample:
      tl('Dalgalar yükseldiğinde tekneyi açık denizde bırakmak yerine limana çekip fırtınanın dinmesini beklemek gibidir.', 'Like bringing the boat into the harbor when the waves rise and waiting for the storm to pass, instead of leaving it at sea.'),
    category: 'kalkan',
  },
  rebalance: {
    key: 'rebalance',
    term: tl('Aylık Dengeleme (Rebalance)', 'Monthly rebalancing'),
    shortTitle: tl('Ayda 1 Kez Sepeti Düzenleme', 'Tidying the basket once a month'),
    plainDefinition:
      tl('Her gün al-sat yapmak yerine ayda sadece 1 kez (genelde ay başında) sepet oranlarını güncel hedefe göre düzenlemektir.', 'Instead of trading every day, adjusting the basket to its current targets only once a month (usually at the start).'),
    everydayExample:
      tl('Her gün ekran başında stres olmak ve yüksek komisyon ödemek yerine ayda 5 dakika ayırıp sepeti yenilemek çok daha kazançlı ve sakindir.', 'Spending 5 minutes a month to refresh the basket is calmer and more profitable than stressing at the screen every day and paying high commissions.'),
    category: 'temel',
  },
  max_dd: {
    key: 'max_dd',
    term: tl('En Büyük Düşüş (Max Drawdown)', 'Largest drop (max drawdown)'),
    shortTitle: tl('En Kötü Gün Senaryosu', 'Worst-day scenario'),
    plainDefinition:
      tl('Bir stratejinin geçmişte zirve noktasından en dip noktasına kadar geçici olarak en fazla yüzde kaç değer kaybettiğini gösterir.', 'Shows the largest temporary percentage a strategy lost in the past, from its peak to its lowest point.'),
    everydayExample:
      tl('100.000 TL’lik sepet en kötü krizde 93.000 TL’ye gerilediyse en büyük düşüş -%7’dir. S&P 500 borsası 2008 krizinde -%52 düşmüştü.', 'If a 100,000 TL basket fell to 93,000 TL in the worst crisis, its largest drop is -7%. The S&P 500 fell -52% in the 2008 crisis.'),
    category: 'risk',
  },
  ex_bil_sharpe: {
    key: 'ex_bil_sharpe',
    term: tl('BIL Üstü Sharpe (Risk Başına Gerçek Kazanç)', 'Sharpe over BIL (real gain per unit of risk)'),
    shortTitle: tl('Aldığın Riske Değdi mi?', 'Was it worth the risk?'),
    plainDefinition:
      tl('Bir stratejinin risksiz devlet bonosu/faiz (BIL) üzerinde ne kadar ek kazanç ürettiğini, yaşattığı dalgalanmaya bölerek ölçer.', 'Measures how much extra a strategy earned over risk-free Treasury bills/interest (BIL), divided by the ups and downs it went through.'),
    everydayExample:
      tl('0,50 ve üzeri iyi, 0,70 ve üzeri çok güçlüdür. 0’ın altındaysa boşuna risk alınmış, parayı faizde bırakmak daha iyi olmuş demektir.', '0.50 and above is good, 0.70 and above is very strong. Below 0 means the risk was taken for nothing and leaving the money in interest would have been better.'),
    category: 'risk',
  },
  slippage: {
    key: 'slippage',
    term: tl('Kayma & İşlem Maliyeti (bps)', 'Slippage & trading cost (bps)'),
    shortTitle: tl('Alım-Satım Komisyon ve Makas Payı', 'Commission and spread when trading'),
    plainDefinition:
      tl('Ekranda gördüğün fiyat ile emrinin gerçekleştiği fiyat arasındaki küçük fark ve aracı kurum komisyonudur. 10 bps = %0,10 demektir.', "The small difference between the price on screen and the price your order gets, plus the broker's commission. 10 bps = 0.10%."),
    everydayExample:
      tl('100.000 TL’lik işlemde %0,05 (5 bps) maliyet yaklaşık 50 TL tutar. Çok sık al-sat yapan robotlar bu masraflarla kârını eritir.', 'On a 100,000 TL trade, a 0.05% (5 bps) cost is about 50 TL. Robots that trade very often lose their profit to these costs.'),
    category: 'risk',
  },
  forward_gate: {
    key: 'forward_gate',
    term: tl('120 Günlük Canlı Sınav (İleri Doğrulama)', '120-day live test (forward validation)'),
    shortTitle: tl('Gerçek Para Öncesi 6 Aylık Test', 'A 6-month test before real money'),
    plainDefinition:
      tl('Strateji kurallarını kilitleyip (parmak izi alarak) 120 iş günü (~6 ay) boyunca gerçek piyasa fiyatlarıyla sanal kasada takip etme sürecidir.', "Locking the strategy's rules (with a fingerprint) and following it in a paper account at real market prices for 120 trading days (~6 months)."),
    everydayExample:
      tl('Geçmiş sınav sorularına çalışıp yüksek not almak kolaydır; asıl kanıt yeni gelecek gerçek sınavda (bugünden sonraki 6 ayda) geçmektir.', 'Studying old exam questions and scoring high is easy; the real proof is passing the exam still to come (the 6 months from today).'),
    category: 'kalkan',
  },
  uup_dollar: {
    key: 'uup_dollar',
    term: tl('UUP (ABD Dolar Endeksi)', 'UUP (US dollar index)'),
    shortTitle: tl('Küresel Dolar Gücü Kalkanı', 'Global dollar strength shield'),
    plainDefinition:
      tl('ABD Dolarının Euro, Yen ve Sterlin gibi büyük para birimlerine karşı değerini takip eden fondur.', 'A fund that tracks the value of the US dollar against major currencies such as the euro, yen and pound.'),
    everydayExample:
      tl('2022 yılında hem borsalar hem tahviller birlikte düşerken dolar güçlenmişti; v3 stratejimiz bu sayede 2022 krizinde bile artıda kaldı.', 'In 2022 stocks and bonds fell together while the dollar rose; that kept our v3 strategy positive even in the 2022 crisis.'),
    category: 'kalkan',
  },
  paper_trading: {
    key: 'paper_trading',
    term: tl('Sanal İşlem (Paper Trading)', 'Paper trading'),
    shortTitle: tl('Gerçek Para Harcamadan Deneme', 'Trying it without spending real money'),
    plainDefinition:
      tl('Gerçek piyasa fiyatlarını kullanarak ama sıfır gerçek para riske atarak sanal bir bütçeyle stratejiyi canlı takip etmektir.', 'Following a strategy live with a virtual budget at real market prices, risking no real money.'),
    everydayExample:
      tl('Uçak pilotlarının gerçek yolcu taşımadan önce simülatörde uçması gibidir; bu programda otomatik gerçek emir kilidi daima kapalıdır.', 'Like pilots flying a simulator before carrying passengers; automatic real orders always stay off in this program.'),
    category: 'temel',
  },
  bist_usd: {
    key: 'bist_usd',
    term: tl('BIST Dolar Bazlı Getiri', 'BIST return in dollars'),
    shortTitle: tl('Enflasyondan Arındırılmış Gerçek Kazanç', 'Real gain without inflation'),
    plainDefinition:
      tl('Borsa İstanbul’da TL bazında %50 kazanmak, dolar aynı yıl %35 arttıysa gerçekte çok daha düşük dolar getirisi demektir.', 'Earning 50% in TL on Borsa Istanbul means a much lower dollar return if the dollar rose 35% that same year.'),
    everydayExample:
      tl('Bu yüzden program BIST hisselerini ve stratejilerini mutlaka Dolar bazlı gerçek alım gücüne çevirerek gösterir.', 'That is why the program always shows BIST stocks and strategies converted to real purchasing power in dollars.'),
    category: 'turkiye',
  },
  vix: {
    key: 'vix',
    term: tl('VIX (Korku Endeksi)', 'VIX (fear index)'),
    shortTitle: tl('Piyasa Panik Termometresi', 'Market panic thermometer'),
    plainDefinition:
      tl('ABD borsasındaki yatırımcıların önümüzdeki 30 gün için beklediği dalgalanmayı ölçer. 20 altı sakin, 30 üstü fırtınalı piyasa işaretidir.', 'Measures the ups and downs US investors expect over the next 30 days. Below 20 means calm, above 30 a stormy market.'),
    everydayExample:
      tl('VIX 35 civarındaysa piyasada korku çok yüksektir; kalkanımızın koruma modunda kalması tamamen normal ve koruyucudur.', 'When VIX is around 35, fear in the market is very high; it is completely normal and protective for our shield to stay in protection mode.'),
    category: 'kalkan',
  },
};

export const GUIDE_LESSONS: GuideLessonCard[] = [
  {
    id: 'lesson-1',
    emoji: '🌤️',
    readTime: tl('30 sn', '30 sec'),
    title: tl('1. Bu Program Ne Yapar, Ne Yapmaz?', "1. What does this program do, and what doesn't it do?"),
    summary: tl('Sihirli zengin olma makinesi değil; panik yapmanı engelleyen disiplinli bir koruma ve rehberlik sistemidir.', 'Not a magic get-rich machine; a disciplined protection and guidance system that keeps you from panicking.'),
    bullets: [
      tl('Her gün piyasaların hava durumuna bakar: Güneşliyse büyüme sepetini, fırtınalıysa güvenli nakit/bono kalkanını önerir.', 'Checks the market weather every day: it suggests the growth basket when it is sunny and the safe cash/bond shield when it is stormy.'),
      tl('Hiçbir banka veya aracı kurum hesabından senin onayın olmadan tek kuruşluk gerçek işlem yapmaz.', 'Never makes a real trade in any bank or broker account without your approval.'),
      tl('Hedefi bir gecede katlamak değil, büyük krizlerde (-%50 düşüşlerde) paranı koruyup yıllar içinde enflasyonun ve faizin üstünde büyütmektir.', 'It does not aim to double your money overnight, but to protect it in major crises (-50% drops) and grow it above inflation and interest over the years.'),
    ],
  },
  {
    id: 'lesson-2',
    emoji: '🛡️',
    readTime: tl('30 sn', '30 sec'),
    title: tl('2. Neden Büyük Kayıplardan Korunmak En Önemlisidir?', '2. Why does avoiding big losses matter most?'),
    summary: tl('Matematik basittir: %50 kaybedersen eski parana dönmek için %100 kazanman gerekir.', 'The math is simple: if you lose 50%, you need to gain 100% to get back to where you were.'),
    bullets: [
      tl('100.000 TL paran %50 düşerse 50.000 TL kalır; tekrar 100.000 TL olmak için tam 2 katına çıkması gerekir.', 'If 100,000 TL falls 50%, 50,000 TL is left; it has to double to reach 100,000 TL again.'),
      tl('Oysa kalkan sayesinde düşüşü -%7 civarında sınırlayabilirsen, piyasa normale döndüğünde çok hızlı artıya geçersin.', 'If the shield limits the drop to around -7%, you turn positive very quickly once the market recovers.'),
      tl('v3 Temkinli Kalkan stratejimiz 2008 küresel krizinde sadece -%3,8 düştü, 2022 ayı piyasasında ise +%3,6 artıda kapattı.', 'Our v3 Cautious Shield strategy fell only -3.8% in the 2008 global crisis and ended the 2022 bear market up +3.6%.'),
    ],
  },
  {
    id: 'lesson-3',
    emoji: '🏦',
    readTime: tl('45 sn', '45 sec'),
    title: tl('3. Midas veya Türk Bankasında Nasıl Uygulanır?', '3. How do I apply it at Midas or a Turkish bank?'),
    summary: tl('Yurt dışı hesabın olmasa bile Türkiye’deki her bankadan benzer güvenli sepet kurulabilir.', 'Even without a foreign account, you can build a similar safe basket at any bank in Turkey.'),
    bullets: [
      tl('Midas ABD hesabın varsa: Bütçe hesaplayıcıdaki BIL, SHY, UUP, GLD veya SPY kodlarını doğrudan Midas → ABD Borsaları’ndan görebilirsin.', 'If you have a Midas US account: find the BIL, SHY, UUP, GLD or SPY codes from the budget calculator under Midas → US markets.'),
      tl('Sadece Türk bankası (Ziraat, İş, Garanti vb.) veya Midas Fon kullanıyorsan: Her satırın yanında yazan TEFAS karşılığını (Para Piyasası Fonu, Altın Fonu, Yabancı Hisse Fonu) tercih edebilirsin.', 'If you only use a Turkish bank (Ziraat, İş, Garanti etc.) or Midas funds: use the TEFAS equivalent shown on each row (money market fund, gold fund, foreign stock fund).'),
      tl('Ayda 1 kez (ay başında) "Bugün Ne Yapayım?" ekranına bakıp oranlar ciddi değiştiyse güncellemen yeterlidir.', 'Checking the "What should I do today?" screen once a month (at the start) and updating if the weights changed a lot is enough.'),
    ],
  },
  {
    id: 'lesson-4',
    emoji: '📆',
    readTime: tl('30 sn', '30 sec'),
    title: tl('4. Neden Her Gün Al-Sat Yapmıyoruz?', "4. Why don't we trade every day?"),
    summary: tl('Çok sık al-sat yapan stratejiler komisyon, makas (kayma) ve duygusal hatalarla kârını eritir.', 'Strategies that trade very often lose their profit to commissions, spreads (slippage) and emotional mistakes.'),
    bullets: [
      tl('Geçmiş testlerimizde yılda 55 kez işlem yapan kısa vadeli stratejiler, işlem maliyeti eklendiğinde zarar etti.', 'In our backtests, short-term strategies trading 55 times a year lost money once trading costs were included.'),
      tl('Ayda 1 kez dengelenen disiplinli sepetlerimiz yılda yalnızca 3–4 kez küçük ayarlama yapar; yıllık masrafı binde 1’in altındadır.', 'Our disciplined baskets, rebalanced once a month, make only 3–4 small adjustments a year; the yearly cost is below 0.1%.'),
    ],
  },
  {
    id: 'lesson-5',
    emoji: '🧪',
    readTime: tl('30 sn', '30 sec'),
    title: tl('5. "120 Günlük Canlı Sınav" Neden Önemli?', '5. Why does the "120-day live test" matter?'),
    summary: tl('Geçmiş grafiklere bakıp hemen tüm parayla girmek yerine stratejiyi canlı piyasada sınamalıyız.', 'Instead of looking at past charts and going all in, we should test the strategy in the live market.'),
    bullets: [
      tl('Stratejilerimiz 20 Kasım 2026 itibarıyla donduruldu ve dijital parmak iziyle mühürlendi.', 'Our strategies were frozen as of 20 November 2026 and sealed with a digital fingerprint.'),
      tl('120 iş günü (~6 ay) boyunca gerçek fiyatlarla sanal kasada takip ediliyor; beklenmedik bir sapma olursa sistem uyarı veriyor.', 'They are followed at real prices in a paper account for 120 trading days (~6 months); the system warns you about any unexpected deviation.'),
      tl('Gerçek parayla denemeye geçsen bile asla acil durum paranı veya kısa vadede ihtiyacın olacak borç/kira paranı riske atma.', 'Even if you try real money, never risk your emergency fund or money you need soon for debt or rent.'),
    ],
  },
  {
    id: 'lesson-6',
    emoji: '💬',
    readTime: tl('30 sn', '30 sec'),
    title: tl('6. Sosyal Medya Duyumlarına Neden Güvenmiyoruz?', "6. Why don't we trust social media tips?"),
    summary: tl('X (Twitter) ve Telegram’daki "tüyo / kulis" paylaşımları çoğu zaman küçük yatırımcıyı tuzağa çeker.', '"Tips" and "inside talk" shared on X (Twitter) and Telegram often lure small investors into a trap.'),
    bullets: [
      tl('Ana yatırım sepetlerimiz (Meta-A v2, PAA v2, v3_trp) asla dedikodu veya sosyal medya tüyosuyla hareket etmez; sadece matematiksel fiyat ve risk kurallarına uyar.', 'Our main baskets (Meta-A v2, PAA v2, v3_trp) never act on gossip or social media tips; they only follow mathematical price and risk rules.'),
      tl('Program ayrıca BIST haberlerini tararken "iddia / kulis / duyum" içeren metinleri özel olarak SÖYLENTİ (RUMOR) etiketiyle ayırır.', 'When scanning BIST news, the program also labels texts containing claims, inside talk or hearsay as RUMOR.'),
    ],
  },
];

export const SIMPLE_CHAT_STARTERS: string[] = [
  tl('Finans terimi kullanmadan anlat: Bugün piyasa güvenli mi, elimdeki parayı nasıl bölmeliyim?', 'Explain without financial jargon: is the market safe today, and how should I split my money?'),
  tl('Midas veya Türk bankasından TEFAS fonlarıyla bugünkü koruma sepetini nasıl kurarım?', "How do I build today's protection basket with TEFAS funds at Midas or a Turkish bank?"),
  tl('100.000 TL ile en düşük riskli (Çok Temkinli) stratejiyi uygulasam en kötü senaryoda ne olur?', 'If I follow the lowest-risk (Very cautious) strategy with 100,000 TL, what happens in the worst case?'),
  tl('Altın, Dolar ve Para Piyasası Fonu arasında bugün sistem hangisini neden seçiyor?', 'Which of gold, the dollar and the money market fund does the system choose today, and why?'),
];
