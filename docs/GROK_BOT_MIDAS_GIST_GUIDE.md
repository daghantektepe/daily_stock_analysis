# Midas Atlas → Özel GitHub Gist → Azure Portföy Senkronizasyon Rehberi

Bu yapı sayesinde Midas şifreni veya SMS onayını hiçbir yere yazmadan, Azure sunucusunda dış port açmadan:
1. **Grok Bot** tarayıcısında Midas Atlas oturumu açıkken **salt-okunur** olarak `Portföyüm` ekranını okur ve yalnızca sana ait **Gizli (Secret) GitHub Gist**'i günceller.
2. Azure sunucumuz **hafta içi 09:00–23:00 TSİ arası her saat rastgele küsuratlı bir dakikada** (ör. `09:42`, `10:27`, `11:49`) Gist'i çeker, canlı borsa fiyatlarıyla K/Z ve iz süren stopları hesaplayıp Telegram'a özet gönderir.

---

## 1. Tek Seferlik 2 Dakikalık Kurulum

1. **Gizli Gist Oluştur (`gist.github.com`):**
   - Dosya adı: **`midas_portfolio.json`**
   - Başlangıç içeriği:
     ```json
     {
       "updated_at": "2026-12-25T13:30:00+03:00",
       "source": "midas_atlas_grok",
       "replace_missing": true,
       "scope": "present_markets",
       "cash": {"TRY": 0, "USD": 0},
       "positions": []
     }
     ```
   - **Create secret gist** seç (public yapma!) ve URL sonundaki 32 karakterli ID'yi kopyala (`MIDAS_GIST_ID`).
2. **Sadece Gist Yetkili Token Oluştur (`github.com/settings/tokens` → Fine-grained tokens):**
   - Permission: yalnızca **Account permissions → Gists → Read and write** (repoya erişim verme).
   - Oluşan token'ı kopyala (`MIDAS_GIST_TOKEN`).
3. **Azure `.env` Ayarı (veya Telegram'a `/portfoy gist` Testi):**
   ```ini
   MIDAS_GIST_ID=<32_karakter_gist_id>
   MIDAS_GIST_TOKEN=<github_pat_token>
   MIDAS_GIST_FILENAME=midas_portfolio.json
   MIDAS_WATCH_HOURS=09:00-23:00
   MIDAS_WATCH_WEEKDAYS_ONLY=true
   ```

---

## 2. Grok Bot İçin Hazır Salt-Okunur Talimat (Kopyala-Yapıştır)

> Güvenlik gereği Grok Bot içine **şifre yazma**; ilk girişte SMS/2FA ekranı gelirse oturumu senin onaylamanı beklemesini söyle. Grok Bot'a kendi gizli `GIST_ID` ve `GIST_TOKEN` bilgisini güvenli gizli değişken (*Secret / 1Password*) olarak tanımla.

```text
Görevin: Midas Atlas web portföyünü SALT-OKUNUR okuyup özel GitHub Gist dosyama JSON olarak aktarmak.

KESİN GÜVENLİK KURALLARI:
1. Sadece "Portföyüm / Varlıklarım" sayfalarını oku. AL / SAT / Emir / Para Çekme butonlarına ASLA tıklama.
2. Midas giriş ekranı veya SMS 2FA / Mobil Onay isterse şifre tahmin etme veya otomatik geçmeye çalışma; hemen durup benden oturumu tarayıcıda onaylamamı iste.

ADIMLAR:
1. Midas Atlas'ta aktif oturumda "Portföyüm" (BIST, ABD ve varsa Kripto) ekranını aç.
2. Açık tüm pozisyonlar için sembol (BIST ise sonuna .IS ekle, ABD ise THYAO değil NVDA gibi ham kod), net adet (quantity) ve ortalama maliyet (avg_cost) değerlerini, ayrıca mümkünse TRY/USD nakit bakiyesini oku.
3. Okuduğun listeyi şu geçerli JSON şemasına dönüştür (sayıları nokta ondalıklı sayı olarak yaz):
{
  "updated_at": "<ISO-8601 +03:00 zaman damgası>",
  "source": "midas_atlas_grok",
  "replace_missing": true,
  "scope": "present_markets",
  "cash": {"TRY": 0.0, "USD": 0.0},
  "positions": [
    {"symbol": "THYAO.IS", "market": "BIST", "quantity": 100, "avg_cost": 295.50},
    {"symbol": "NVDA", "market": "ABD", "quantity": 5, "avg_cost": 135.20}
  ]
}
4. Pozisyon okuması başarısız olursa veya liste beklenmedik şekilde boş görünürse Gist'i BOŞ LİSTE ile EZME; beni uyar.
5. Geçerli JSON hazır olduğunda şu GitHub Gist API isteğiyle güncelleyip sonucu bildir:
   PATCH https://api.github.com/gists/<MIDAS_GIST_ID>
   Header: Authorization: Bearer <MIDAS_GIST_TOKEN>
   Header: Accept: application/vnd.github+json
   Body: {"files": {"midas_portfolio.json": {"content": "<JSON metni>"}}}
```

---

## 3. Telegram Komutları
- `/portfoy` — Güncel pozisyonlar, K/Z ve `TUT / EKLE / AZALT / SAT` önerileri
- `/portfoy gist` — Grok Bot Gist'i güncellediği anda beklemeden hemen eşitler
- `/portfoy saatler` — Bugün için üretilmiş rastgele küsuratlı bildirim dakikalarını (`09:42, 10:27, ...`) gösterir
- `/tut` — Yalnızca `🔵 TUT` bandındaki pozisyonlar ve iz süren stoplar
