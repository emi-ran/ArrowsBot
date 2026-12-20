# ArrowsBot

Android’deki Arrows bulmacalarını ekran görüntülerinden çözen bir Python projesi. OpenCV ile okları bulur, ekran dışındaki engelleri hesaba katar ve hamleleri ADB üzerinden gönderir.

**Eğitim amaçlıdır.** Görüntü işleme, görüntü hizalama ve bağımlılık grafikleri üzerine bağımsız bir çalışmadır. Oyunun geliştiricisiyle bağlantısı yoktur. Yalnızca izinli cihazlarda ve oyunun kullanım koşullarına uygun şekilde kullanın. Otomasyon hatalı hamleye ve can kaybına yol açabilir.

![Bir okun ekranın dışında kalan engeli](example.png)

Mavi çizgi ilk görüntünün sınırını gösteriyor. Soldaki ok görünürde serbest. Sarı hattı sağa doğru izlediğimizde diğer görüntüdeki engel ortaya çıkıyor.

## Uyumluluk

20 Aralık 2026 tarihinde **Arrows 0.26.0** (`versionCode 2600`) ile Android 16 (API 36) üzerinde tek bölüm ve otomatik bölüm geçişi gözlendi. Diğer oyun sürümlerinde ve ekran düzenlerinde uyumluluk doğrulanmadı. Dört köşe taramasının canlı performansı henüz ölçülmedi.

Kurulu sürümü ve ekran boyutunu PowerShell üzerinden kontrol edebilirsiniz.

```powershell
adb shell dumpsys package com.ecffri.arrows | Select-String 'versionName=|versionCode='
adb shell wm size
```

Güncellemeden sonra önce `python bot.py` ile haritayı çıkarın. Bu komut uzaklaştırma ve kaydırma yapabilir. Okların eksik algılanması veya arayüzün değişmesi durumunda otomatik modu başlatmadan önce ekran sınırlarını ve PNG şablonlarını kontrol edin.

| Bileşen | Gereksinim |
| --- | --- |
| Oyun | `com.ecffri.arrows`, Türkçe arayüz, koyu tema, üç dolu kalp |
| Ekran | Dikey 1280 × 2772, en uzak ölçekte yaklaşık 46 piksel hücre aralığı |
| Bilgisayar | Python 3.10+, NumPy, OpenCV, PATH üzerinde Android Platform Tools (ADB) |

Windows ve tek bir fiziksel telefonla geliştirildi. Farklı ekran boyutları, arayüzler ve Android sürümleri için koordinatların, şablonların veya iki parmak hareketinin uyarlanması gerekebilir.

## Kurulum

PowerShell'de şu komutları çalıştırın.

```powershell
git clone https://github.com/emi-ran/ArrowsBot.git
cd ArrowsBot
python -m pip install -r requirements.txt
adb devices
```

Telefonda USB hata ayıklamayı açın ve bilgisayar bağlantısını onaylayın. Tek çevrimiçi cihaz otomatik seçilir. Birden fazla cihaz varsa hedef seri numarasını `device.local` dosyasına tek satır olarak yazın veya geçerli oturumda `$env:ANDROID_SERIAL = 'CIHAZ_SERI_NUMARASI'` ayarlayın. Ortam değişkeni önceliklidir.

## Kullanım

Önce bir bölümü açın ve ekranın sabitlenmesini bekleyin. Aynı anda tek bot çalıştırın ve çalışırken telefona dokunmayın.

| Amaç | Komut | Windows |
| --- | --- | --- |
| Haritayı çıkar, ok seçme | `python bot.py` | |
| İlk altı hamleyi dene | `python bot.py --play --limit 6` | |
| Açık bölümü oyna | `python bot.py --play` | [Oyna.cmd](Oyna.cmd) |
| Ana menüden veya açık bölümden başlayıp devam et | `python bot.py --auto` | [Otomatik.cmd](Otomatik.cmd) |
| Otomatik modu durdur | `Ctrl+C` veya `dur.flag` oluştur | [Durdur.cmd](Durdur.cmd) |

Harita çıkarma sırasında ekran uzaklaştırılabilir ve kaydırılabilir. Otomatik modda tur sınırı yoktur. Bot menüdeki büyük **Oyna** düğmesini kullanır. Ardışık menülerde seviye numarasının görüntüsü değişmezse durur. Günlük seri ekranında **Devam Et** düğmesini arar. Reklam kapatmaz, satın alma yapmaz. Odak kaybı, belirsiz eşleşme veya geçiş zaman aşımı otomasyonu durdurabilir.

**Durdurma anlık olmayabilir.** Bot dur.flag dosyasını bir sonraki kontrolde okur. Telefona gönderilmiş dokunuş dizisi tamamlanabilir. Yeni otomatik oturum bayrağı temizler.

## Nasıl çözüyor?

1. Önce tek kareyi dener. Bir eksende taşarsa o yönde ilerler. İki eksende taşarsa başlangıç görüntüsünü dört köşe görünümüyle birleştirir (compact.png). Okların çevresinde en az 60 piksel gözlenmiş boşluk, örtüşen görüntülerde uyum, her çizgide tek ok ucu ve tüm oklar için çözüm sırası arar. Bu koşullar sağlanmazsa fiziksel sınırlara kadar zikzak tarar.
2. Tam taramada doğrulanmış kenara kadar önü açık, tamamı görünen normal okları seçebilir. Önceki karelerle çakışan okları ve uzaktaki okları silebilen parlak okları bekletir. Kaydırmadan önce yeni görüntüyü beklenen haritayla karşılaştırır.
3. Her ok ucundan çıkış yönüne doğru bir şerit tarar. Bu şeride giren çizgiler, okun önce hangi okların kalkmasını beklemesi gerektiğini belirler. Gövdeler çapraz olabilir. Uçlar dört ana yöne bakmalıdır.
4. Görünen sırayı oynar. Yeni konumları açılacak ok sayısına göre değerlendirir ve eşitlikte kısa kaydırmayı seçer. Parlak oku ayrı oynar ve fazladan silinen okları görünür oldukça doğrular.

Tek kare, tek eksen ve dört köşe yöntemleri boş kenarların ardında ayrı bir ok kümesi olmadığını varsayar. Kaydırmadan sonra bot iki ardışık görüntü sabitlenene kadar en fazla dokuz kare alır. Dört köşe denemesi başarısız olursa tam taramaya geçmeden önce en fazla dört ek kaydırma yapılır. Seyrek haritalarda konum eşleştirmesi başarısız olabilir.

## Ayarlar

| Seçenek | Etkisi |
| --- | --- |
| `--limit 500` | Tarama dahil bölüm başına dokunuş sınırı |
| `--batch 0` | Görünür sırayı tek komutta gönderir. Daha kısa diziler için 1–8 seçin. |
| `--delay 45` | Dokunuşlar arasındaki ek bekleme, 25–600 ms |
| `--independent` | Bir dizide yalnızca baştan önü açık olan okları seçer |
| `--no-scan-taps` | Harita tamamlanana kadar dokunmaz |

İlk kullanımda daha temkinli bir ayar için `python bot.py --play --batch 1 --no-scan-taps` deneyin. Varsayılan hızlı modda kaçan bir dokunuş sıradaki oku engele çarptırabilir.

## Dosyalar

[Pinch.java](Pinch.java) iki parmak hareketini üretir. Bot gerektiğinde derlenmiş `pinch.jar` dosyasını telefonda `/data/local/tmp/arrows_pinch.jar` konumuna kopyalar ve `app_process` ile çalıştırır. APK kurulmaz. Yeniden derlemek için Android SDK ile `javac --release 11 -cp android.jar Pinch.java` ve `d8 --output pinch.jar Pinch.class` kullanın.

Ok ve menü şablonları PNG dosyalarındadır. Çalışma sırasında oluşan haritalar ve ekran parçaları yerel klasöre yazılır. Cihaz ayarları ve çalışma görüntüleri Git dışında tutulur.
