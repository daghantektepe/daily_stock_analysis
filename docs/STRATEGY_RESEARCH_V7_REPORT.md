# Strateji Araştırması v7 — Kripto Sinyal Yöntemleri, Coin Evreni ve TUT Bölgesi

> **Oluşturulma:** 2026-12-19T18:26:23+00:00 · **Veri:** 2017-08-17 → 2026-12-18 · **Değerlendirme:** 2019-01-01+ · **Kümülatif deneme sayısı (DSR N):** 47

Binance spot USDT çiftleri, kaldırılmış çiftler dahil: 721 çift tarandı (bugün 198 tanesi işlem görmüyor). Aylık hacimde en az bir kez ilk 60'a girmiş 490 coin'in günlük verisi yüklendi (499 seri). Yatırılmayan nakit BIL (ABD hazine bonosu) getirisi alır; bu dönemde BIL yıllık %2.69 getirdi. Hipotezler, parametreler ve kapılar `src/quant/crypto_research_v7.py` başındaki ön kayıtta sabittir. Yatırım tavsiyesi değildir.

## 0. Özet (ön kayıtlı hipotezler)

- **H1 — Donchian-9 + vol hedefi (BTC+ETH):** `REJECTED` (3/5 kapı)
- **H3 — Donchian-9 + vol hedefi (Top-10):** `REJECTED` (3/5 kapı)
- **H3 — Donchian-9 + vol hedefi (Top-20):** `REJECTED` (3/5 kapı)
- **H3 — Donchian-9 + vol hedefi + BTC kapısı (Top-20):** `REJECTED` (4/5 kapı)
- **H5b — Canlı 5 sütunlu motor, TUT'lu (Top-20):** `REJECTED` (1/5 kapı)
- **H2 — TUT bölgesi:** `KANITLANMADI` (3/6 çift)
- **H5a — Canlı motorun AL etiketi:** `ZAYIF` (t = +2.82)

## 1. Ana tablo (2019+, işlem başı 10 bps maliyetle)

| Strateji | Karar | CAGR | CAGR (nakit USDT'de, faizsiz) | BIL üstü Sharpe 10 / 25 / 50 bps | MaxDD | 2022 | Yıllık devir | Ort. pozisyon | DSR |
| :--- | :---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| **Al-tut BTC+ETH (50/50)** | `BENCHMARK` | +38.8% | +38.8% | +0.79 / +0.79 / +0.79 | -76.8% | -66.1% | 0.3x | %100 | %78 |
| **Al-tut Top-20 (eşit ağırlık, aylık)** | `BENCHMARK` | +6.7% | +6.6% | +0.45 / +0.44 / +0.43 | -91.1% | -82.1% | 5.9x | %97 | %44 |
| **Canlı kural: 5-SMA (BTC+ETH)** | `KONTROL` | +50.5% | +48.8% | +1.07 / +1.03 / +0.97 | -52.4% | -20.7% | 10.7x | %57 | %94 |
| **Donchian-9 + vol hedefi (BTC+ETH)** | `REJECTED` (3/5) | +17.9% | +15.4% | +1.13 / +1.06 / +0.95 | -12.6% | -5.2% | 5.8x | %17 | %96 |
| **Donchian-9 TUT'suz ikiz (BTC+ETH)** | `REJECTED` (3/5) | +20.5% | +18.2% | +1.11 / +1.00 / +0.82 | -17.7% | -9.1% | 11.0x | %22 | %96 |
| **SMA200 bant %0 (TUT'suz)** | `REJECTED` (2/5) | +44.3% | +42.7% | +0.95 / +0.93 / +0.89 | -63.8% | -6.9% | 7.0x | %57 | %89 |
| **SMA200 bant %1** | `REJECTED` (2/5) | +43.1% | +41.5% | +0.93 / +0.91 / +0.89 | -64.3% | -5.2% | 4.9x | %57 | %88 |
| **SMA200 bant %2,5** | `REJECTED` (2/5) | +43.0% | +41.4% | +0.93 / +0.92 / +0.90 | -65.8% | -5.8% | 3.7x | %57 | %88 |
| **SMA200 bant %5** | `REJECTED` (2/5) | +39.9% | +38.4% | +0.88 / +0.87 / +0.86 | -67.1% | -8.8% | 3.0x | %57 | %85 |
| **RSI(2) ortalamaya dönüş (BTC+ETH)** | `REJECTED` (4/5) | +10.0% | +7.4% | +0.43 / +0.31 / +0.10 | -33.5% | -1.9% | 17.1x | %9 | %42 |
| **Donchian-9 + vol hedefi (Top-10)** | `REJECTED` (3/5) | +12.8% | +10.2% | +1.12 / +1.04 / +0.91 | -10.7% | -5.5% | 4.5x | %10 | %96 |
| **Donchian-9 + vol hedefi (Top-20)** | `REJECTED` (3/5) | +10.7% | +8.1% | +0.98 / +0.91 / +0.78 | -9.2% | -4.6% | 4.1x | %9 | %91 |
| **Donchian-9 TUT'suz ikiz (Top-20)** | `REJECTED` (3/5) | +12.7% | +10.2% | +0.95 / +0.83 / +0.63 | -12.7% | -7.7% | 8.4x | %13 | %89 |
| **Donchian-9 + vol hedefi + BTC kapısı (Top-20)** | `REJECTED` (4/5) | +10.4% | +7.7% | +1.04 / +0.97 / +0.85 | -6.0% | +0.6% | 3.4x | %6 | %93 |
| **Canlı 5 sütunlu motor, TUT'lu (Top-20)** | `REJECTED` (1/5) | +19.2% | +16.9% | +0.62 / +0.59 / +0.55 | -54.9% | -12.7% | 6.2x | %25 | %62 |
| **Canlı motor TUT'suz ikiz: yalnız AL iken (Top-20)** | `REJECTED` (2/5) | +11.7% | +9.0% | +0.52 / +0.40 / +0.19 | -36.2% | +0.3% | 16.3x | %11 | %51 |

## 2. TUT (işlem yapmama bölgesi) gerekli mi?

**Karar: `KANITLANMADI`** (3/6 çiftte 25 bps'de ≥ +0,05 üstünlük). Ön kayıt: 6 çiftin en az 4'ünde 25 bps'de +0,05 Sharpe üstünlüğü ve 10 bps'de hiçbir çiftte −0,05'ten kötü olmamak.

| TUT bölgeli kural | TUT'suz ikizi | Sharpe farkı 10 / 25 / 50 bps | Yıllık devir (TUT'lu / TUT'suz) | ≤7 gün süren zararlı işlem payı (TUT'lu / TUT'suz) |
| :--- | :--- | ---: | ---: | ---: |
| Donchian-9 + vol hedefi (BTC+ETH) | Donchian-9 TUT'suz ikiz (BTC+ETH) | +0.02 / +0.06 / +0.13 | 5.8x / 11.0x | %47.3 / %61.9 |
| Donchian-9 + vol hedefi (Top-20) | Donchian-9 TUT'suz ikiz (Top-20) | +0.03 / +0.08 / +0.15 | 4.1x / 8.4x | %47.4 / %62.5 |
| SMA200 bant %1 | SMA200 bant %0 (TUT'suz) | -0.02 / -0.02 / +0.00 | 4.9x / 7.0x | %36.8 / %58.2 |
| SMA200 bant %2,5 | SMA200 bant %0 (TUT'suz) | -0.02 / -0.01 / +0.01 | 3.7x / 7.0x | %17.2 / %58.2 |
| SMA200 bant %5 | SMA200 bant %0 (TUT'suz) | -0.07 / -0.06 / -0.03 | 3.0x / 7.0x | %4.3 / %58.2 |
| Canlı 5 sütunlu motor, TUT'lu (Top-20) | Canlı motor TUT'suz ikiz: yalnız AL iken (Top-20) | +0.10 / +0.19 / +0.36 | 6.2x / 16.3x | %3.5 / %60.8 |

## 3. İsabet oranı kâr demek değil (işlem başına, 10 bps)

Topluluk üyelerinin tek tek alım-satımları; vol ölçeklemesi ve BTC kapısından önce.

| Strateji | İşlem | İsabet | Ort. kazanç | Ort. kayıp | Kazanç/kayıp oranı | İşlem başı beklenti | Medyan süre |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Canlı kural: 5-SMA (BTC+ETH) | 441 | %24 | +88.0% | -4.4% | 20.01 | +18.22% | 5 gün |
| Donchian-9 + vol hedefi (BTC+ETH) | 1045 | %39 | +26.5% | -5.3% | 5.04 | +7.13% | 7 gün |
| Donchian-9 TUT'suz ikiz (BTC+ETH) | 2019 | %29 | +26.1% | -3.9% | 6.77 | +4.77% | 4 gün |
| SMA200 bant %0 (TUT'suz) | 55 | %27 | +108.8% | -4.7% | 23.40 | +26.30% | 6 gün |
| SMA200 bant %1 | 38 | %32 | +132.8% | -7.0% | 18.91 | +37.14% | 21 gün |
| SMA200 bant %2,5 | 29 | %41 | +130.1% | -9.1% | 14.23 | +48.48% | 85 gün |
| SMA200 bant %5 | 23 | %52 | +132.4% | -15.4% | 8.61 | +61.73% | 128 gün |
| RSI(2) ortalamaya dönüş (BTC+ETH) | 136 | %71 | +3.4% | -4.9% | 0.68 | +0.93% | 4 gün |
| Donchian-9 + vol hedefi (Top-10) | 5296 | %35 | +31.0% | -7.8% | 3.96 | +5.84% | 6 gün |
| Donchian-9 + vol hedefi (Top-20) | 10156 | %34 | +27.9% | -8.6% | 3.26 | +4.00% | 6 gün |
| Donchian-9 TUT'suz ikiz (Top-20) | 21197 | %27 | +25.7% | -5.9% | 4.37 | +2.51% | 4 gün |
| Donchian-9 + vol hedefi + BTC kapısı (Top-20) | 10156 | %34 | +27.9% | -8.6% | 3.26 | +4.00% | 6 gün |
| Canlı 5 sütunlu motor, TUT'lu (Top-20) | 340 | %31 | +82.1% | -18.5% | 4.44 | +12.56% | 33 gün |
| Canlı motor TUT'suz ikiz: yalnız AL iken (Top-20) | 1146 | %33 | +16.1% | -5.9% | 2.71 | +1.38% | 2 gün |

## 4. Coin evreni: daha geniş evren değer katıyor mu?

- **Donchian-9 + vol hedefi (Top-10):** BTC+ETH Donchian'a göre 25 bps Sharpe farkı -0.02, karar `REJECTED`
- **Donchian-9 + vol hedefi (Top-20):** BTC+ETH Donchian'a göre 25 bps Sharpe farkı -0.15, karar `REJECTED`
- **Donchian-9 + vol hedefi + BTC kapısı (Top-20):** BTC+ETH Donchian'a göre 25 bps Sharpe farkı -0.09, karar `REJECTED`

2019'dan bu yana Top-20'ye 127 farklı coin girdi (96 ay; ay başına en az 5, medyan 20, en çok 20 uygun coin; 20 coin'e ilk ulaşılan ay 2020-04-01). Bugün işlem görmeyen ya da yeniden listelenenler: MATIC, EOS, FTM, RNDR, LUNA#1, XMR, WAVES, OMG, BTT, ICX, DENT, BLZ, MKR, TON, OM, BOND, STORJ, STRAX#1, UNFI, FTT#1, SXP, FLM, ERD, LINA, REN, BNX, LRC.

En uzun süre evrende kalanlar (ay): ETH 96, BNB 96, BTC 96, XRP 91, ADA 88, LTC 79, TRX 77, LINK 72, DOGE 71, SOL 64, AVAX 59, NEAR 42, MATIC 40, EOS 31, PEPE 30

### Bugünkü Top-20 (2026-12-18; kural: Binance'te ≥365 gün, 30 günlük medyan hacim ≥ 2 milyon $, en likit 20)

| Coin | 30g medyan hacim (milyon $) | Donchian-9 pozisyonu | Vol ölçeği | Hedef ağırlık | Önerilen etiket | Canlı motorun ham sinyali |
| :--- | ---: | ---: | ---: | ---: | :---: | :---: |
| BTC | 1,323.8 | %0 | %43 | %0.00 | İZLE | SAT |
| ETH | 566.4 | %22 | %41 | %0.46 | AL | SAT |
| SOL | 186.9 | %11 | %38 | %0.21 | AL | SAT |
| ZEC | 150.9 | %0 | %22 | %0.00 | İZLE | SAT |
| XRP | 92.6 | %0 | %40 | %0.00 | İZLE | SAT |
| NEAR | 69.3 | %0 | %21 | %0.00 | İZLE | SAT |
| BNB | 61.8 | %0 | %42 | %0.00 | İZLE | SAT |
| PEPE | 30.0 | %44 | %24 | %0.53 | EKLE | IZLE |
| DOGE | 25.7 | %11 | %33 | %0.19 | AL | SAT |
| TRX | 25.2 | %22 | %72 | %0.80 | TUT | SAT |
| ENA | 22.2 | %44 | %20 | %0.45 | EKLE | UZAK_DUR |
| UNI | 21.2 | %22 | %24 | %0.27 | TUT | SAT |
| LTC | 17.3 | %22 | %34 | %0.37 | TUT | SAT |
| SUI | 17.1 | %11 | %27 | %0.15 | AL | SAT |
| LINK | 14.4 | %22 | %34 | %0.38 | EKLE | SAT |
| ADA | 14.2 | %22 | %34 | %0.38 | EKLE | SAT |
| TAO | 13.1 | %22 | %27 | %0.30 | TUT | SAT |
| WLD | 9.9 | %22 | %21 | %0.24 | TUT | SAT |
| AAVE | 9.5 | %22 | %29 | %0.32 | EKLE | SAT |
| AVAX | 8.4 | %22 | %32 | %0.35 | TUT | SAT |

> Etiketler araştırma çıktısıdır; ileri sınavdan geçmemiş bir kuraldan gelir ve yatırım tavsiyesi değildir.

## 5. Canlı 5 sütunlu motorun etiketleri bir şey söylüyor mu? (H5a)

95 ay başı × Top-20 = 1751 gözlem. Türev, on-chain ve duygu girdilerinin geçmişi ücretsiz bulunmadığı için motorun bu sütunları nötr değerde bırakıldı; fiyat ve hacim sütunları gerçek. Günlük ham sinyal dağılımı: SAT %42.3, IZLE %33.2, UZAK_DUR %13.7, AL %10.8. Elde tutulsaydı verilecek karar dağılımı: SAT %34.5, AZALT %27.5, TUT %27.2, EKLE %10.8.

| Etiket | Gözlem | Ay | 30 günlük getiri (evren ortalamasına göre) | t | Yükselen payı |
| :--- | ---: | ---: | ---: | ---: | ---: |
| AL | 223 | 45 | +7.49% | +2.49 | %41.7 |
| IZLE | 602 | 88 | -0.48% | -0.28 | %40.0 |
| UZAK_DUR | 229 | 70 | -2.18% | -1.14 | %45.4 |
| SAT | 697 | 74 | -0.79% | -0.98 | %47.1 |

- **AL − (SAT + UZAK DUR):** +11.96% / 30 gün, t = +2.82 (33 ay) → `ZAYIF`
- **Kıyas, Donchian-9 (pozisyon ≥ %50 − < %50):** +0.07% / 30 gün, t = +0.02 (70 ay) → `KANITLANMADI`

## 6. Dönemler (10 bps, BIL üstü CAGR)

| Strateji | 2019–2021 | 2022 | 2023–2024 | 2025–2026 |
| :--- | ---: | ---: | ---: | ---: |
| Al-tut BTC+ETH (50/50) | +168.5% | -68.5% | +95.8% | -33.5% |
| Al-tut Top-20 (eşit ağırlık, aylık) | +114.1% | -84.4% | +54.3% | -45.1% |
| Canlı kural: 5-SMA (BTC+ETH) | +115.0% | -22.5% | +63.1% | +3.2% |
| Donchian-9 + vol hedefi (BTC+ETH) | +33.5% | -6.7% | +20.4% | -2.5% |
| Donchian-9 TUT'suz ikiz (BTC+ETH) | +39.4% | -10.6% | +26.8% | -3.2% |
| SMA200 bant %0 (TUT'suz) | +90.1% | -9.5% | +67.3% | -6.1% |
| SMA200 bant %1 | +90.6% | -7.8% | +58.5% | -5.5% |
| SMA200 bant %2,5 | +96.2% | -8.5% | +51.8% | -5.6% |
| SMA200 bant %5 | +93.2% | -12.8% | +50.9% | -9.7% |
| RSI(2) ortalamaya dönüş (BTC+ETH) | +8.6% | -4.4% | +9.5% | +8.8% |
| Donchian-9 + vol hedefi (Top-10) | +20.6% | -7.1% | +16.8% | -2.1% |
| Donchian-9 + vol hedefi (Top-20) | +17.0% | -6.2% | +11.9% | -1.4% |
| Donchian-9 TUT'suz ikiz (Top-20) | +22.6% | -9.4% | +15.9% | -2.9% |
| Donchian-9 + vol hedefi + BTC kapısı (Top-20) | +12.9% | -0.8% | +10.6% | +1.5% |
| Canlı 5 sütunlu motor, TUT'lu (Top-20) | +59.3% | -14.9% | +8.2% | -10.5% |
| Canlı motor TUT'suz ikiz: yalnız AL iken (Top-20) | +20.9% | -1.1% | +10.8% | -4.2% |

## 7. Kapı ayrıntıları

- **Donchian-9 + vol hedefi (BTC+ETH)** (`REJECTED`, 3/5):
  - ✗ G1_eras: 2/4 dönemde BIL üstü
  - ✓ G2_costs: 10 bps +1.13 (≥0.35), 25 bps +1.06 (≥0.2)
  - ✓ G3_crisis: MaxDD -12.6% (≥-40%), 2022 -5.2% vs al-tut -66.06%
  - ✓ G4_plateau: 9/9 komşu ≥0.35
  - ✗ G5_value: 25 bps +1.06 vs canlı 5-SMA +1.03 (+0.05 gerekli)
- **Donchian-9 TUT'suz ikiz (BTC+ETH)** (`REJECTED`, 3/5):
  - ✗ G1_eras: 2/4 dönemde BIL üstü
  - ✓ G2_costs: 10 bps +1.11 (≥0.35), 25 bps +1.00 (≥0.2)
  - ✓ G3_crisis: MaxDD -17.7% (≥-40%), 2022 -9.06% vs al-tut -66.06%
  - ✓ G4_plateau: 9/9 komşu ≥0.35
  - ✗ G5_value: 25 bps +1.00 vs canlı 5-SMA +1.03 (+0.05 gerekli)
- **SMA200 bant %0 (TUT'suz)** (`REJECTED`, 2/5):
  - ✗ G1_eras: 2/4 dönemde BIL üstü
  - ✓ G2_costs: 10 bps +0.95 (≥0.35), 25 bps +0.93 (≥0.2)
  - ✗ G3_crisis: MaxDD -63.8% (≥-40%), 2022 -6.91% vs al-tut -66.06%
  - ✓ G4_plateau: 3/3 komşu ≥0.35
  - ✗ G5_value: 25 bps +0.93 vs canlı 5-SMA +1.03 (+0.05 gerekli)
- **SMA200 bant %1** (`REJECTED`, 2/5):
  - ✗ G1_eras: 2/4 dönemde BIL üstü
  - ✓ G2_costs: 10 bps +0.93 (≥0.35), 25 bps +0.91 (≥0.2)
  - ✗ G3_crisis: MaxDD -64.3% (≥-40%), 2022 -5.24% vs al-tut -66.06%
  - ✓ G4_plateau: 9/9 komşu ≥0.35
  - ✗ G5_value: 25 bps +0.91 vs canlı 5-SMA +1.03 (+0.05 gerekli)
- **SMA200 bant %2,5** (`REJECTED`, 2/5):
  - ✗ G1_eras: 2/4 dönemde BIL üstü
  - ✓ G2_costs: 10 bps +0.93 (≥0.35), 25 bps +0.92 (≥0.2)
  - ✗ G3_crisis: MaxDD -65.8% (≥-40%), 2022 -5.85% vs al-tut -66.06%
  - ✓ G4_plateau: 9/9 komşu ≥0.35
  - ✗ G5_value: 25 bps +0.92 vs canlı 5-SMA +1.03 (+0.05 gerekli)
- **SMA200 bant %5** (`REJECTED`, 2/5):
  - ✗ G1_eras: 2/4 dönemde BIL üstü
  - ✓ G2_costs: 10 bps +0.88 (≥0.35), 25 bps +0.87 (≥0.2)
  - ✗ G3_crisis: MaxDD -67.1% (≥-40%), 2022 -8.84% vs al-tut -66.06%
  - ✓ G4_plateau: 9/9 komşu ≥0.35
  - ✗ G5_value: 25 bps +0.87 vs canlı 5-SMA +1.03 (+0.05 gerekli)
- **RSI(2) ortalamaya dönüş (BTC+ETH)** (`REJECTED`, 4/5):
  - ✓ G1_eras: 3/4 dönemde BIL üstü
  - ✓ G2_costs: 10 bps +0.43 (≥0.35), 25 bps +0.31 (≥0.2)
  - ✓ G3_crisis: MaxDD -33.5% (≥-40%), 2022 -1.88% vs al-tut -66.06%
  - ✓ G4_plateau: 8/9 komşu ≥0.35
  - ✗ G5_value: 25 bps +0.31 vs canlı 5-SMA +1.03 (+0.05 gerekli)
- **Donchian-9 + vol hedefi (Top-10)** (`REJECTED`, 3/5):
  - ✗ G1_eras: 2/4 dönemde BIL üstü
  - ✓ G2_costs: 10 bps +1.12 (≥0.35), 25 bps +1.04 (≥0.2)
  - ✓ G3_crisis: MaxDD -10.7% (≥-40%), 2022 -5.53% vs al-tut -82.12%
  - ✓ G4_plateau: 9/9 komşu ≥0.35
  - ✗ G5_value: 25 bps +1.04 vs canlı 5-SMA +1.03 (+0.05 gerekli)
- **Donchian-9 + vol hedefi (Top-20)** (`REJECTED`, 3/5):
  - ✗ G1_eras: 2/4 dönemde BIL üstü
  - ✓ G2_costs: 10 bps +0.98 (≥0.35), 25 bps +0.91 (≥0.2)
  - ✓ G3_crisis: MaxDD -9.2% (≥-40%), 2022 -4.61% vs al-tut -82.12%
  - ✓ G4_plateau: 9/9 komşu ≥0.35
  - ✗ G5_value: 25 bps +0.91 vs canlı 5-SMA +1.03 (+0.05 gerekli)
- **Donchian-9 TUT'suz ikiz (Top-20)** (`REJECTED`, 3/5):
  - ✗ G1_eras: 2/4 dönemde BIL üstü
  - ✓ G2_costs: 10 bps +0.95 (≥0.35), 25 bps +0.83 (≥0.2)
  - ✓ G3_crisis: MaxDD -12.7% (≥-40%), 2022 -7.66% vs al-tut -82.12%
  - ✓ G4_plateau: 9/9 komşu ≥0.35
  - ✗ G5_value: 25 bps +0.83 vs canlı 5-SMA +1.03 (+0.05 gerekli)
- **Donchian-9 + vol hedefi + BTC kapısı (Top-20)** (`REJECTED`, 4/5):
  - ✓ G1_eras: 3/4 dönemde BIL üstü
  - ✓ G2_costs: 10 bps +1.04 (≥0.35), 25 bps +0.97 (≥0.2)
  - ✓ G3_crisis: MaxDD -6.0% (≥-40%), 2022 0.6% vs al-tut -82.12%
  - ✓ G4_plateau: 9/9 komşu ≥0.35
  - ✗ G5_value: 25 bps +0.97 vs canlı 5-SMA +1.03 (+0.05 gerekli)
- **Canlı 5 sütunlu motor, TUT'lu (Top-20)** (`REJECTED`, 1/5):
  - ✗ G1_eras: 2/4 dönemde BIL üstü
  - ✓ G2_costs: 10 bps +0.62 (≥0.35), 25 bps +0.59 (≥0.2)
  - ✗ G3_crisis: MaxDD -54.9% (≥-40%), 2022 -12.71% vs al-tut -82.12%
  - ✗ G4_plateau: test edilemez (elle seçilmiş ağırlıklar, komşu parametre yok)
  - ✗ G5_value: 25 bps +0.59 vs canlı 5-SMA +1.03 (+0.05 gerekli)
- **Canlı motor TUT'suz ikiz: yalnız AL iken (Top-20)** (`REJECTED`, 2/5):
  - ✗ G1_eras: 2/4 dönemde BIL üstü
  - ✓ G2_costs: 10 bps +0.52 (≥0.35), 25 bps +0.40 (≥0.2)
  - ✓ G3_crisis: MaxDD -36.2% (≥-40%), 2022 0.32% vs al-tut -82.12%
  - ✗ G4_plateau: test edilemez (elle seçilmiş ağırlıklar, komşu parametre yok)
  - ✗ G5_value: 25 bps +0.40 vs canlı 5-SMA +1.03 (+0.05 gerekli)

## 8. Bir gün geç işlem duyarlılığı (10 bps, BIL üstü Sharpe)

- Canlı kural: 5-SMA (BTC+ETH): aynı gün +1.07 → bir gün geç +1.05
- Donchian-9 + vol hedefi (BTC+ETH): aynı gün +1.13 → bir gün geç +1.10
- Donchian-9 + vol hedefi (Top-20): aynı gün +0.98 → bir gün geç +0.93
- Canlı 5 sütunlu motor, TUT'lu (Top-20): aynı gün +0.62 → bir gün geç +0.71

## 9. İncelenen kaynak ve projeler: hangisi sağlam, hangisi abartı?

| Kaynak | İddia | Kanıtın niteliği | Karar | Bizim için |
| :--- | :--- | :--- | :---: | :--- |
| Liu & Tsyvinski 2021, *Review of Financial Studies* 34(6) | Kripto getirilerinde zaman serisi momentumu var | Hakemli, üst dergi | SAĞLAM | Trend takibinin temeli |
| Liu, Tsyvinski & Wu 2022, *Journal of Finance* 77(2) | Piyasa, büyüklük ve momentum faktörleri; momentum yalnız büyük coin'lerde anlamlı | Hakemli, üst dergi | SAĞLAM | Evreni büyük ve likit coin'lerle sınırla |
| Grobys & Sapkota 2019, *Economics Letters* 180 | 143 coin'de kesitsel momentum (en çok yükseleni al) yok | Hakemli | SAĞLAM (uyarı) | "En çok yükselen coin" sıralamasına güvenme |
| Hudson & Urquhart 2021, *Annals of Operations Research* 297 | ~15.000 teknik kural veri madenciliği düzeltmesinden sonra da anlamlı | Hakemli | SAĞLAM | Basit trend kuralları meşru |
| Detzel, Liu, Strauss, Zhou & Zhu 2021, *Financial Management* 50(1) | Fiyat/hareketli ortalama oranları BTC getirisini örneklem dışında da tahmin ediyor | Hakemli | SAĞLAM | MA tabanlı kurallar meşru |
| Moskowitz, Ooi & Pedersen 2012, *Journal of Financial Economics* 104(2) | 58 vadeli kontratta zaman serisi momentumu | Hakemli | SAĞLAM | Kripto dışı genel kanıt |
| Zarattini, Pagani & Barbon 2025, "Catching Crypto Trends" (SSRN 5209907) | Donchian topluluğu + %25 vol hedefi, Sharpe > 1,5 | Hakemsiz çalışma makalesi; kod yok; aynı gün kapanışta işlem; kaldıraç maliyeti yok | UMUT VERİCİ, abartılı olabilir | Bu çalışmada yeniden test edildi |
| Brock, Lakonishok & LeBaron 1992, *Journal of Finance* 47(5) | Hareketli ortalama kurallarına %1 bant eklemek sahte sinyali azaltır | Hakemli | SAĞLAM | SMA bant testi buradan |
| Moreira & Muir 2017, *Journal of Finance* 72(4) | Volatiliteye göre pozisyon küçültmek Sharpe'ı artırır | Hakemli; Cederburg vd. 2020 (JFE) ve DeMiguel vd. 2024 (JF) gerçek zamanlı uygulamada kazancı sorguluyor | KARIŞIK | Vol hedefi risk kontrolü olarak; getiri vaadi olarak değil |
| Schmeling, Schrimpf & Todorov, "Crypto Carry" (BIS WP 1087) | Yüksek vadeli baz/fonlama çöküş riskini öngörüyor | Merkez bankası çalışma makalesi | SAĞLAM (risk göstergesi) | Aşırı fonlama → pozisyon küçült; AL sinyali değil |
| Cong, Li, Tang & Yang 2023, *Management Science* 69(11) | Düzenlenmemiş borsalarda hacmin %70'ten fazlası sahte | Hakemli | SAĞLAM (uyarı) | Hacim filtresini büyük borsa verisiyle yap |
| Glasserman & Lin 2023 (arXiv 2309.17322) | GPT ile duygu backtest'lerinde ileriye bakma yanlılığı | Çalışma makalesi | SAĞLAM (uyarı) | LLM karar vermesin, yalnız açıklasın |
| Odean 1998 (JF 53(5)); Shefrin & Statman 1985 (JF) | Yatırımcı kârdakini erken satar, zarardakini tutar | Hakemli | SAĞLAM | TUT alış fiyatına veya kâra bağlı olmamalı |
| Davis & Norman 1990; Gârleanu & Pedersen 2013 (JF) | İşlem maliyeti varsa en iyi politikada işlem yapmama bölgesi bulunur | Hakemli (teori) | SAĞLAM | TUT bölgesinin teorik dayanağı |
| Korku & Açgözlülük endeksi | Aşırı korku alım fırsatıdır | Küçük örneklemli, karışık sonuçlu çalışmalar | ZAYIF | Bağlam; karar girdisi değil |
| MVRV / NVT gibi on-chain oranlar | Döngü dibini ve tepesini gösterir | Hakemli örneklem dışı kanıt yok; satıcı araştırması | KANITSIZ | Kullanma |
| FinRL (derin pekiştirmeli öğrenme) | RL ajanları piyasayı yener | Yazarları aşırı uyum sorununu kendileri yazıyor (arXiv 2209.05559) | ŞÜPHELİ | Alma |
| TradingAgents (LLM çoklu ajan, arXiv 2412.20138) | LLM ajanları yüksek getiri sağlar | Kısa test penceresi, ileriye bakma riski | ŞÜPHELİ | Alma |
| Freqtrade (açık kaynak bot) | Strateji değil, altyapı | Araç | FAYDALI ARAÇ | Yaş/hacim/spread evren filtreleri ve ileriye bakma testi fikri |
| Bailey & López de Prado 2014 (DSR); Harvey, Liu & Zhu 2016 (RFS) | Çok deneme yapınca şans eseri başarı çoğalır; t ≥ 3 iste | Hakemli | SAĞLAM | Kümülatif deneme sayısı ve t eşikleri |

## 10. Sınırlar

- Kaldırılmış çiftler Binance'in sakladığı kadarıyla dahil; Binance'e hiç gelmemiş coin'ler yok. Kaldırılan bir coin'den son kapanış fiyatından çıkılmış sayılır.
- Ad değiştiren coin'ler (MATIC→POL gibi) ayrı listeleme sayılır; yeni ad 365 gün dolmadan evrene giremez.
- Geçmiş fon oranı, açık pozisyon, balina oranları ve on-chain verisi ücretsiz bulunmadığından canlı motorun bu sütunları test edilemedi.
- Sonuçlar geçmiş simülasyondur. Aynı veriye bakılarak kural değiştirilirse deneme sayısı artırılmalıdır.
