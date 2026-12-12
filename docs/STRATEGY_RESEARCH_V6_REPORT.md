# Strateji Araştırması v6 — 3-Bölgeli Güvenli Çekirdek (ABD + Avrupa + Minimal USD-Kapılı BIST)

> **Oluşturulma:** 2026-12-10T11:42:24+00:00 · **Veri:** 2007-01-03 → 2026-12-09 · **Değerlendirme:** 2008-01-01+ · **Kümülatif deneme sayısı:** 34

Kullanıcının **ABD + Avrupa + çok minimal/güvenli BIST** hedefi için önceden kayıtlı tek değişkenli deney: ABD Güvenli Çekirdeğine (`SPY, USMV, IEF, SHY, GLD, UUP` + `BIL` nakit kalkanı) likit Avrupa ETF çekirdeği (`VGK, EZU`, toplam tavan `%25`) ve yalnızca `XU100` **dolar bazında** (`XU100.IS / TRY=X`) `SMA200` üstünde ve 12 aylık getirisi `BIL` üstündeyken açılan 4 BIST kale hissesi (`THYAO.IS, FROTO.IS, ASELS.IS, BIMAS.IS`, toplam tavan `%15`, tek hisse tavanı `%5`) eklendi. Tüm BIST fiyatları `TRY=X` ile gerçek USD bazına çevrildi.

## 1. Ana Karşılaştırma ve Kapı Kararı

- **5/5 anti-overfitting kapısından geçti mi?** `EVET`
- **ABD kontrol grubuna göre katı Sharpe üstünlüğü (+0.05) sağladı mı?** `EVET`
- **Güvenli bölgesel çeşitlendirici (5/5 kapı + Sharpe kaybı ≤ 0.03) kriterini sağladı mı?** `EVET`

| Metrik (USD Bazlı, 2008+) | v6 3-Bölgeli Güvenli Çekirdek | v6 Yalnızca-ABD Kontrol |
| :--- | ---: | ---: |
| 5 Kapı Kararı | `PROMOTE_TO_FORWARD_PAPER` | `PROMOTE_TO_FORWARD_PAPER` |
| CAGR (Yıllık Bileşik, USD) | +4.48% | +3.41% |
| BIL üstü Sharpe (5 bps) | +0.74 | +0.69 |
| BIL üstü Sharpe (25 bps) | +0.56 | +0.48 |
| En Büyük Düşüş (MaxDD) | -6.10% | -4.03% |
| 2008 Küresel Kriz Getirisi | +2.07% | +2.36% |
| 2022 Faiz/Enflasyon Şoku Getirisi | +4.18% | -1.74% |

## 2. Bölgesel Dağılım Tanıları ve Güncel Öneri

- **2008–2026 ortalama ağırlıklar:** ABD Çekirdek `%48.0` · Avrupa `%7.8` (aktif gün `%52.6`) · BIST Minimal `%3.4` (USD kapısı açık gün `%30.7`) · Nakit Kalkan (`BIL`) `%40.3`
- **Son kapanış (`2026-12-09`) hedef dağılımı:** `BIL` %75.0 · `UUP` %18.0 · `USMV` %7.0

## 3. Aracı Kurum Uygulama Haritası (Midas · IBKR UCITS · TEFAS)

| Rol / Dilim | Midas (ABD + BIST) | IBKR (Avrupa UCITS — Vergi Avantajlı) | TEFAS / Midas Fon (TL) |
| :--- | :--- | :--- | :--- |
| Nakit Kalkanı (ABD Hazine Bonosu) | `BIL` | `XEON.DE / CSH2.PA` | Para Piyasası Fonu (PPF) |
| Kısa / Orta Vadeli Güvenli Tahvil | `SHY · IEF` | `IBTS.L · IBGM.L` | Kısa Vadeli Borçlanma / Eurobond Fonu |
| Enflasyon & Kriz Kalkanı (Altın + Dolar) | `GLD · UUP` | `4GLD.DE / SGLD.L` | Altın Fonu |
| ABD Güvenli Hisse Çekirdeği | `SPY · USMV` | `SXR8.DE / CSPX.L · MVOL.L` | Yabancı / Amerika Hisse Senedi Fonu |
| Avrupa Güvenli Hisse Çekirdeği | `VGK · EZU` | `EXSA.DE / MEUD.PA · CS51.DE` | Avrupa Yabancı Hisse Fonu (AFA/AFV vb.) |
| BIST Minimal USD-Kapılı Kale Sepet (≤%15) | `THYAO.IS · FROTO.IS · ASELS.IS · BIMAS.IS` | `TUR (veya yerel BIST hesabı)` | BIST 30 Endeks Fonu (yalnızca XU100/USD pozitifken) |
