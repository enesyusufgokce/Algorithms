# MAVİ - Muğla Anlık Vision Intergration

**MAVİ**, belediye araçlarından alınan kamera görüntülerini yapay zeka ile analiz ederek sahadaki yol ve kaldırım problemlerini hızlıca tespit eden bir karar destek panelidir.

Projenin odak noktası, geniş bir coğrafyada manuel saha kontrolü yapmadan belediye ekiplerine görsel kanıta dayalı, konumlandırılmış ve raporlanabilir tespitler üretmektir.

## Proje Özeti

Muğla gibi geniş ve dağınık yerleşim yapısına sahip şehirlerde yol, kaldırım ve yol kenarı güvenlik problemlerini sürekli takip etmek maliyetli ve zaman alıcıdır. MAVİ, bu süreci araç kamerası görüntülerinden otomatik tespit üreten bir iş akışına dönüştürür.

Sistem, yüklenen videodan belirli aralıklarla kareler çıkarır, bu kareleri Vision API ile analiz eder ve sadece hedeflenen saha problemlerini dashboard üzerinde gösterir. Mevcut sürümde analiz odağı özellikle false positive oranını azaltmak için daraltılmıştır:

- Yol yüzeyindeki çukurlar
- Kaldırım bozukluğu, kaldırım engeli ve erişilebilirlik problemi
- Yol kenarı engeli ve güvenlik riski

Her bulgu, ilgili video karesiyle birlikte gösterilir. Böylece karar verici yalnızca metin çıktısına değil, tespitin üretildiği gerçek görüntüye de bakabilir.

## Proje Açıklaması

MAVİ, belediyelerin mevcut saha araçlarını mobil gözlem noktasına dönüştürmeyi amaçlar. Çöp toplama araçları, zabıta araçları, otobüsler veya saha denetim araçları tarafından kaydedilen kamera görüntüleri sisteme yüklenir. Sistem bu videoyu karelere ayırır, her 10 saniyede bir analiz karesi seçer ve AI Vision API üzerinden değerlendirir.

Analiz sonucunda her tespit için kategori, bulgu tipi, öncelik seviyesi, güven skoru, önerilen işlem, konum ve görüntü referansı üretilir. GPS verisi bulunmadığında demo ve MVP kullanımı için Menteşe merkez çevresinde referans rota kullanılır. Sonraki aşamada gerçek GeoJSON/GPX rota yükleme ile konum doğruluğu artırılabilir.

## Proje İçeriği

### Dashboard

`app.py` Dash tabanlı ana uygulamadır. Video yükleme, analiz başlatma, harita, grafikler, filtreler, tespit listesi ve rapor indirme akışı burada yönetilir.

### Video İşleme

`video/video_frames.py` yüklenen videodan analiz kareleri çıkarır. Mevcut ayarda video her 10 saniyede bir kareye örneklenir.

`video/video_pipeline.py` tüm analiz hattını yürütür: video doğrulama, kare çıkarma, referans/GPS konum eşleme, Vision API çağrısı, GeoJSON üretimi ve cache yönetimi.

### Yapay Zeka Analizi

`video/vision_assess.py` video karelerini AI Vision API’ye gönderir. Sistem OpenRouter üzerinden `openrouter/free` modeliyle çalışacak şekilde ayarlanmıştır.

AI çıktısı kod tarafında ayrıca filtrelenir. Model hedef dışı bir bulgu üretse bile yalnızca çukur, kaldırım problemi ve yol kenarı engeli sonuçlara alınır.

### Harita ve Görsel Kanıt

`video/video_map.py` AI tespitlerini GeoJSON noktalara dönüştürür. Her bulguya temsilci video karesi, kare zamanı, dosya adı ve açıklama eklenir.

Dashboard’daki tespit listesi her bulguyu görüntü referansıyla birlikte gösterir. Bu sayede kullanıcı “AI bunu hangi kareden çıkardı?” sorusunun cevabını doğrudan görebilir.

### Raporlama ve Çıktılar

`output/report.py`, `output/charts.py` ve `output/maps.py` rapor, grafik ve harita çıktılarının oluşturulmasından sorumludur. Sistem CSV ve PDF formatında çıktı üretebilir.

### Yapılandırma

`config/parameters.py` kategori etiketleri, öncelik seviyeleri, Muğla ilçe sınırları ve gösterim parametrelerini içerir.

API anahtarları `.env` dosyasında tutulur:

```env
OPENROUTER_API_KEY=...
OPENROUTER_MODEL=openrouter/free
```

## Use Case'ler

### 1. Yol Çukuru Tespiti

Belediye aracı gündelik rotasında ilerlerken kamera kaydı alınır. Video MAVİ’ye yüklendiğinde sistem her 10 saniyede bir kare seçer ve yol yüzeyinde çukur olup olmadığını kontrol eder. Bulgu varsa ilgili kare, konum, öncelik ve önerilen bakım işlemi dashboard’a düşer.

### 2. Kaldırım Durumu İzleme

Saha denetim aracı mahalle sokaklarından geçerken kaldırımlar görüntülenir. MAVİ, bozuk kaldırım, engellenmiş kaldırım veya eksik kaldırım rampası gibi erişilebilirlik sorunlarını tespit eder. Bu kullanım özellikle yaya güvenliği ve engelli erişimi için önceliklendirme sağlar.

### 3. Yol Kenarı Engeli Tespiti

Yol kenarında trafik güvenliğini etkileyen bariyer, büyük cisim, moloz, duba, park kaynaklı görüş engeli veya benzeri riskler kamera görüntüsünden tespit edilir. Sistem yalnızca açıkça görünen yol kenarı engellerini raporlayacak şekilde daraltılmıştır.

### 4. Müdahale Önceliklendirme

Dashboard, tespitleri kategori ve öncelik seviyesine göre listeler. Belediye ekipleri hangi bulgunun daha acil olduğunu, hangi kareden üretildiğini ve önerilen işlemi aynı ekranda görür. Bu yapı bakım ekiplerinin günlük iş emrine dönüştürülebilir.

### 5. Kanıta Dayalı Raporlama

Her bulgu video karesiyle desteklendiği için rapor çıktıları yalnızca metin tabanlı değildir. Karar verici, saha tespitinin görsel kanıtını ve önerilen aksiyonu birlikte inceleyebilir.

### 6. Düşük Maliyetli Mobil Saha Gözlemi

Yeni bir sensör ağı kurmadan, mevcut araçların kamera görüntüleriyle şehir genelinde periyodik saha gözlemi yapılabilir. Bu yaklaşım özellikle geniş yüzölçümüne sahip belediyelerde maliyet ve zaman avantajı sağlar.

## Hızlı Başlangıç

### Gereksinimler

- Python 3.11+
- OpenRouter API key
- Video analizi için OpenCV destekli ortam

### Kurulum

```bash
pip install -r requirements.txt
```

### Çalıştırma

```bash
python app.py
```

Ardından tarayıcıdan şu adres açılır:

```text
http://127.0.0.1:8050
```

## Teknoloji Yığını

- Python
- Dash
- Plotly
- dash-leaflet
- OpenCV
- OpenRouter Vision API
- GeoJSON
- FPDF2

## Proje Durumu

MAVİ mevcut haliyle MVP seviyesinde çalışan bir prototiptir. Video yükleme, AI tabanlı kare analizi, hedefli bulgu filtreleme, referans rota eşlemesi, dashboard gösterimi, görsel kanıtlı tespit listesi ve rapor çıktısı desteklenmektedir.

Bir sonraki geliştirme adımları:

- Gerçek GPX/GeoJSON rota yükleme
- Bulgu kutusu veya görüntü üzerinde işaretleme
- Çoklu video işleme
- Belediyenin iş emri sistemine entegrasyon
- Model doğruluk değerlendirmesi ve saha validasyonu
