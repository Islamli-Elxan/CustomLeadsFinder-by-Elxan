# Custom Leads Finder

Azərbaycan və ya digər ölkələrdəki kiçik və orta biznesləri (SME) avtomatik tapmaq və onlar haqqında həm Google Maps, həm də Instagram/Vebsayt vasitəsilə ətraflı məlumat (lead) toplamaq üçün hazırlanmış alətdir.

Bu layihə Google Maps API istifadə edərək biznesləri çıxarır, onların vebsaytlarını və Instagram hesablarını analiz edərək kontakt məlumatlarını əldə edir və yekun nəticəni hesablama (lead scoring) edərək cədvəl kimi Excel faylına çıxarır.

## 🚀 Xüsusiyyətləri

- **Google Maps Scraper:** Google Places API vasitəsilə axtarış edərək restoran, mağaza, klinika kimi biznesləri toplayır.
- **Instagram Bio Extractor:** Tapılan bizneslərin Instagram səhifələrindən bio və link məlumatlarını çıxarır (hesaba giriş etmədən - Playwright istifadə edərək).
- **Vebsayt Analizi və Email axtarışı:** Müəssisənin saytını oxuyaraq ordan məlumatları və əlaqə e-poçtlarını avtomatik tapır.
- **Lead Scoring (Qiymətləndirmə):** Biznesin əlaqə məlumatının tamlığına görə xallar verir və lazımsız/eksik məlumatı olanları kənara ayıraraq ən yaxşı "lead"ləri excel-ə yazır.

## 🛠 Qurulum (Setup)

Proqramı öz kompüterinizdə işə salmaq üçün aşağıdakı addımları izləyin:

### 1. Tələblərin yüklənməsi

Əvvəlcə Python mühitinizdə kitabxanaları yükləyin:

```bash
pip install -r requirements.txt
```

### 2. Playwright Qurulumu

Instagram hesablarından məlumat çıxarmaq (bio vebsayt) üçün Playwright brauzeri tələb olunur:

```bash
playwright install
```
*(Yalnız Chromium yükləmək üçün `playwright install chromium` yaza bilərsiniz)*

Əgər Instagram axtarışını istifadədən çıxarmaq istəyirsinizsə (sürətli işləməsi üçün), bu addımı ötürə bilərsiniz və proyekti çalışdırarkən `--no-instagram-bio-website` parametrindən istifadə edə bilərsiniz.

### 3. API Keçidinin (Key) Hazırlanması

Proqram Google Places API məlumatı ilə işləyir. Layihə qovluğunda bir **`.env`** fayl yaradın (və ya sistem dəyişənlərinə əlavə edin) və aşağıdakı kimi təyin edin:

```env
GOOGLE_MAPS_API_KEY=sizin_api_kodunuz_bura_yazilacaq
```

*Qeyd: Bu güncəlləmədən sonra heç vaxt öz şəxsi API kodlarınızı və .env faylınızı github-a yükləməyin! `gitignore` faylı bunun qarşısını almaq üçün konfiqurasiya edilib.*

## 💻 Necə İstifade Edilməli?

Sadəcə əsas modulu işə salmaq lazımdır:

```bash
python -m leadfinder.main
```

**Əlavə parametrlər:**
Daha fərqli xüsusiyyətlər üçün parametr qoşa bilərsiniz, məsələn, Instagram analizini ləğv etmək üçün:
```bash
python -m leadfinder.main --no-instagram-bio-website
```

## 📊 Çıxış Faylı (Output)
Üstünlükləri və dəqiq məlumatları olan bizneslər `az_sme_leads.xlsx` və ya proqram vasitəsilə bəlirlənən `.xlsx` faylında qeyd ediləcəkdir. Bu cədvəldə Biznesin adı, Əlaqə nömrəsi, Ünvanı, Vebsaytı, Instagram adresi və Qiymətləndirilməsi qeyd olunur.
