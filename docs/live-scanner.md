# Canlı Kural Tarayıcı (Kripto)

Programın kendi kendine işlem yapan kısmının ilk aşaması. Binance'in canlı fiyatlarını izler. Doğrulanmış bir kurala göre **sanal** alım-satım yapar ve her kararı gerekçesiyle kaydeder. Gerçek emir göndermez.

## Ne yapar?

Her turda (varsayılan 60 saniye) şu adımlar çalışır:

1. **TARA:** İzleme listesindeki her coin için canlı alış/satış fiyatı alınır. Fiyatlar WebSocket'ten gelir; bağlantı yoksa REST kullanılır. Ayrıca 24 saatlik hacim, tamamlanmış günlük kapanışlar ve saatlik mumlar okunur.
2. **FİLTRELE:** İşlemi engelleyen her durum yazılı bir gerekçe olarak kaydedilir:
   - fiyat yok ya da 3 dakikadan eski;
   - alış-satış farkı 20 bps'den geniş (`LIVE_SCANNER_MAX_SPREAD_BPS`);
   - 24 saatlik hacim 50 milyon USDT'nin altında;
   - kural bu coin için doğrulanmamış (yalnızca izlenir);
   - trend verisi yok.
3. **BOYUTLA:** Yalnızca doğrulanmış kural kullanılır (aşağıda). Pozisyon yalnızca trend ağırlığı değiştiğinde ve değişen kısım kadar ayarlanır. Fiyat oynaması tek başına işlem yaptırmaz.
4. **İŞLE (sanal):** Alım canlı satış fiyatından (ask), satım canlı alış fiyatından (bid) yapılır. %0,1 Binance komisyonu düşülür (`LIVE_SCANNER_FEE_BPS`). Gerçekleşen fiyat farkı her işlemde ölçülür.
5. **KAYDET:** İşlemler, karar değişiklikleri, gözlemler ve uyarılar `data/live_scanner/events.jsonl` dosyasına yazılır.
6. **ÖZSERMAYE:** 15 dakikada bir bir nokta kaydedilir ve BTC al-tut ile kıyaslanır.

### Risk kilitleri

- **Kayıp sigortası:** Özsermaye zirvesinden %25 düşerse yeni alım durur. Çıkışlar her zaman serbesttir.
- **Bekleme süresi:** Aynı coin'de bir işlemden sonra 6 saat boyunca yeni alım yapılmaz.
- **Çıkış önceliği:** Trend biterse pozisyon, fark geniş olsa bile kapatılır; sistem kötü bir pozisyonda takılı kalmaz.
- **Çakışma kilidi:** Komut satırı döngüsü ve web'deki "Şimdi tara" aynı anda çalışamaz. Bu sayede aynı işlem iki kez yapılmaz.

## Hangi kural işlem yapar?

| Kural | Durum | Kanıt |
| :--- | :--- | :--- |
| **Trend topluluğu** (`crypto_trend_strategy.current_targets`): Bir coin'deki pay, son tamamlanmış günlük kapanışın 50/100/150/200/250 günlük ortalamalardan kaçının üstünde olduğuna eşittir. | **Doğrulanmış, işlem yapar.** Yalnızca `CRYPTO_TREND_ASSETS` (varsayılan BTC, ETH). | Turnuva, örneklem dışı 2022+: `CRYPTO_5SMA_ENSEMBLE` CAGR %+17,8, BIL üstü Sharpe 0,31, en büyük düşüş −%30,6. `CRYPTO_BTC_200SMA` %+24,8, 0,46, −%32,2. |
| **Saatlik kırılım + hacim:** Son saatlik mum önceki 24 mumun zirvesini, 2 katı hacimle aşar. | **Gözlem, işlem yapmaz.** | Kanıt yok. Her sinyal kaydedilir ve 24 saat sonraki getirisi ölçülür. 30 sonuç birikmeden işlem kuralı olarak değerlendirilmez. |

Turnuvadaki %+17,8, günlük yeniden dengelenen hedef ağırlık modelinden gelir. Tarayıcı ve sanal defter dengeleme yapmayan dilim modelini kullanır; aynı dönemde bu model CAGR %+16,7, Sharpe 0,65, en büyük düşüş −%30,5 verir (aşağıdaki motor sağlaması).

Sanal defter, günlük kripto trend defteriyle (`scripts/crypto_trend.py`) aynı kural fonksiyonunu kullanır. Tarayıcının farkı uygulama tarafındadır: canlı fiyat, gerçek alış-satış farkı, komisyon ve kayıt.

**Dürüst beklenti:** Ağırlık %20'lik adımlarla değişir. 2018–2025 geçmişinde BTC ve ETH'de toplam yılda 70–131 kez küçük ayarlama yapılmış; 60 günlük bir dönemde ortanca 14 işlem. Uzun düşüşlerde nakitte bekler, yalnızca güçlü kripto yükselişlerinde kazandırır; yatay piyasada ortalamaların etrafında gidip gelerek maliyet öder. 28 Kasım 2026 itibarıyla BTC ve ETH tüm ortalamaların altında; kural %100 nakitte.

## Motor sağlaması (bağımsız kütüphane ile)

Yukarıdaki sonuçlar projenin kendi yazdığı iki motordan gelir. Motorda bir hata (geleceğe bakma, eksik maliyet) her iki sonucu da sessizce şişirebilir. Bu yüzden aynı kural bağımsız bir kütüphanede (vectorbt) yeniden kurulup karşılaştırılır:

```powershell
.venv\Scripts\python.exe -m pip install -r requirements-research.txt
```
```powershell
.venv\Scripts\python.exe scripts\crosscheck_engines.py --only crypto
```

Komut `data/quant_cache/engine_crosscheck_crypto.md` ve `.json` yazar. `--only` verilmezse dondurulmuş hisse stratejileri de kontrol edilir (`docs/turkey-personal-setup.md` §7.3). Karşılaştırmalardan biri sınırı aşarsa çıkış kodu 1 olur. `--start` ve `--end` ile dönem seçilir. `requirements-research.txt` yalnızca araştırma içindir; uygulama, Docker ve CI bu paketleri kurmaz.

**29 Kasım 2026 sonucu** (maliyet %0,15/yön):

| Motor | 2022-01 → 2026-11 CAGR | Sharpe | En büyük düşüş | 2018–2021 CAGR |
| :--- | ---: | ---: | ---: | ---: |
| Dilim motoru (tarayıcı / sanal defter) | %16,74 | 0,651 | −%30,5 | %84,5 |
| vectorbt, aynı dilimler | %16,74 | 0,651 | −%30,5 | %84,5 |
| Turnuva motoru | %17,71 | 0,67 | −%30,6 | %65,0 |
| vectorbt, günlük dengeleme (kayma maliyeti dahil) | %17,57 | 0,67 | −%30,6 | %65,0 |
| vectorbt, dilimler, işlem 1 gün gecikmeli | %10,79 | 0,484 | −%33,2 | %98,4 |

- **Dilim motoru doğru:** vectorbt ile birebir aynı (aynı 554 işlem).
- **Turnuva motoru yaklaşık doğru:** Yalnızca sinyal değişiminde maliyet keser; günlük dengelemenin maliyetini saymaz. Etkisi küçük: yılda 0,14 puan iyimserlik.
- **Gecikme duyarlılığı:** Bir gün geç işlem 2022 sonrasında CAGR'ı 6 puan düşürmüş, 2018–2021'de 14 puan artırmış. Yön dönemden döneme değişiyor; bu bir kural değil, zamanlama gürültüsü. Yine de sonuçların işlem zamanlamasına bu kadar duyarlı olması, tek dönemlik sonuçlara temkinli bakmak için bir neden.

## Çalıştırma (Windows)

En kolayı: web'de **Otomasyon** (`/automation`) sayfasında "Canlı kripto tarayıcı" düğmesini **Otomatik: AÇIK** yapın. Tarayıcı, sunucu açık olduğu sürece arka planda çalışır; ayrı pencere gerekmez (`docs/turkey-personal-setup.md` §6.9).

Elle çalıştırmak için komutlar ayrı satırlarda ve `.venv` ile çalıştırılır.

```powershell
.venv\Scripts\python.exe scripts\live_scanner.py run
```

- `run`: Sürekli tarar; Ctrl+C ile durur.
- `once`: Tek tur yapar ve karar tablosunu yazar.
- `status`: Defteri ve son olayları gösterir; yalnızca okur.
- `reset --yes`: Defteri arşivleyip sıfırdan başlatır.

**Web:** Menüde **Canlı Tarayıcı** (`/scanner`). Sayfa 10 saniyede bir yenilenir. "Şimdi tara" düğmesi REST ile tek bir tur çalıştırır.

Sayfanın altındaki **Gerçek paraya giden kapılar** bölümü üç kapının ilerlemesini gösterir:
- tarayıcının Aşama 1 kapısı: çalışılan gün sayısı, dolum sayısı ve gerçekleşen maliyet (fiyat farkı + komisyon);
- hisse tarafında dondurulmuş stratejilerin 120 günlük ileri sınav ilerlemesi;
- yapay zekâ sinyallerinin walk-forward sonuçları.

Bu bölüm yalnızca dosya okur. Strateji dondurmaz, sinyal puanlamaz ve internete bağlanmaz. Kapının geçildiğini göstermesi hiçbir şeyi kendiliğinden açmaz.

**Veri erişimi:** Binance ana adresi (`api.binance.com`, `stream.binance.com`) bazı bölgelerde engellidir (HTTP 451). Bu durumda Binance'in resmî herkese açık veri aynası (`data-api.binance.vision`, `data-stream.binance.vision`) kendiliğinden kullanılır. API anahtarı gerekmez.

## Ayarlar (`.env`)

| Ayar | Varsayılan | Açıklama |
| :--- | :--- | :--- |
| `CRYPTO_TREND_ASSETS` | `BTC-USD,ETH-USD` | İşlem yapılan coin'ler (doğrulanmış kuralın evreni; günlük kripto defteriyle ortak) |
| `LIVE_SCANNER_WATCH_ASSETS` | `BTC-USD,ETH-USD,SOL-USD,BNB-USD,XRP-USD` | Taranan coin'ler; işlem evreni dışındakiler yalnızca izlenir |
| `LIVE_SCANNER_CAPITAL` | `10000` | Sanal başlangıç sermayesi (USDT) |
| `LIVE_SCANNER_INTERVAL_SECONDS` | `60` | Tur aralığı (en az 10 saniye) |
| `LIVE_SCANNER_MAX_SPREAD_BPS` | `20` | Bundan geniş alış-satış farkında yeni giriş yapılmaz |
| `LIVE_SCANNER_FEE_BPS` | `10` | Sanal komisyon (Binance spot taker %0,1) |

## Gerçek paraya giden yol (kapılar)

Hedef, kendi kendine işlem yapan bir program. Bu hedefe ancak aşağıdaki kapılar sırayla geçilerek gidilir. Her kapı için kullanıcının açık kararı gerekir. Hiçbir kapı kod tarafından kendiliğinden açılmaz.

| Aşama | Durum | Geçiş koşulu |
| :--- | :--- | :--- |
| **1. Canlı fiyatla sanal işlem** (bu sürüm) | ✅ Hazır | En az 60 gün kesintisiz çalışma **ve** en az 10 sanal dolum (kural nakitte beklerse süre uzar; geçmişte 60 günlük dönemlerin %71'inde 10 dolum oluşmuş). Gerçek ortalama fiyat farkı + komisyon, geçmiş testin varsaydığı %0,15'i aşmamalı; maliyet kararı 10 dolum birikmeden verilmez. Sanal sonuç, geçmiş testin aynı süreli dağılımının %5 diliminin altına düşmemeli. |
| **2. Binance Testnet aynası** | ⏳ Yapılmadı | Aşama 1 geçilmeli. Aynı kararlar Binance Testnet'e gerçek emir olarak gönderilir (`BINANCE_TESTNET=true`). Testnet dolumları sanal dolumlarla karşılaştırılır. |
| **3. Küçük gerçek para** | ⏳ Yapılmadı | Aşama 2'de en az 30 testnet dolumu birikmeli. Gerekenler: para çekme izni kapalı, IP kısıtlı ayrı bir API anahtarı; sabit sermaye tavanı (ör. 500 USDT); günlük kayıp sınırı; `BINANCE_LIVE_TRADING_CONFIRMED=true`. Kararı kullanıcı verir. |
| **4. Ölçekleme** | — | En az 6 ay gerçek sonuç ve geçmiş testle tutarlılık. |

Hisse tarafında (Alpaca, BIST) aynı ilke geçerli: 120 günlük ileri sınav (14 Mayıs 2027) ve yapay zekâ sinyallerinin endeks üstü olduğunun kanıtlanması tamamlanmadan otomatik emir açılmaz.

## Ne yapmaz?

- Binance'e ya da başka bir aracı kuruma emir göndermez. İmzalı uçları ve emir fonksiyonlarını hiç çağırmaz; bu bir testle denetlenir.
- `BINANCE_AUTO_EXECUTE`, `ALPACA_AUTO_EXECUTE` ve `ALPACA_PAPER` ayarlarını okumaz ve değiştirmez. Web sayfası bunları yalnızca bilgi olarak gösterir.
- Yapay zekâ modelini fiyat döngüsüne koymaz. Kararlar deterministik kurallarla verilir.
