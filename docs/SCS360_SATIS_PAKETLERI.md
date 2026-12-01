# SCS360 satış paketleri

1 Aralık 2026 fiyatlandırma çalışması. Kapasite kurum toplamına uygulanır. Kullanıcı sınırına kurum sahibi, personel ve giriş hesabı açılan veliler ile öğrenciler dahildir.

| Paket | Şube | Öğrenci | Kullanıcı hesabı | Aylık toplam | Yıllık toplam | Yıllık paketin aylık karşılığı |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Başlangıç | 1 | 100 | 225 | 1.990 TL | 19.900 TL | 1.658,33 TL |
| Kampüs | 3 | 350 | 800 | 3.990 TL | 39.900 TL | 3.325,00 TL |
| Kurumsal | 8 | 1.000 | 2.300 | 7.990 TL | 79.900 TL | 6.658,33 TL |

Yıllık toplam, ilgili aylık paketin 10 katıdır. On iki ayrı aylık ödemeye göre %16,67 tasarruf sağlar. Yıllık tutar 12 aylık tek üyelik faturasıdır. Web sayfası aylık karşılığı bilgi olarak gösterir. Satın alma işlemi DB’deki paket kimliğini ve dönem tutarını kullanır.

Paketler uygulamada kapasiteyle ayrılır. Rol ve şube yetkileri her pakette uygulanır. Müşteriye gösterilen rakamlar toplam tahsilat tutarı olarak modellendi. Satıcının uygulanacak vergi oranı ve fatura gösterimi yayına geçmeden önce doğrulanmalıdır.

## Piyasa karşılaştırması

| Ürün | Yayımlanan yıllık tutar ve kapsam |
| --- | --- |
| Okul Yolu | 14.500 / 29.000 / 59.000 TL, KDV hariç. İlk iki pakette 150 ve 600 öğrenci, 1 ve 3 şube. Hesap kotası personel içindir. |
| VAYOS | 150 öğrenciye kadar Start 19.900 TL. 151–1.000 öğrenci bandında Start 29.900 TL, Pro 49.900 TL. KDV hariç. |
| Okulza | 150 öğrenciye kadar Başlangıç 23.500 TL, Profesyonel 39.000 TL. Sayfa bunları ödenecek toplam olarak gösteriyor. 301–600 bandında Başlangıç 72.000 TL. |
| KidyApp | 1–200, 201–399 ve 400+ öğrenci kademelerinde öğrenci başına sırasıyla 200, 180 ve 160 TL/yıl, KDV hariç. |

Başlangıç paketi düşük maliyetli Okul Yolu tarifesinin üzerinde, Okulza’nın 150 öğrenci bandındaki toplamının altında konumlandı. Kampüs ve Kurumsal fiyatlarında şube ile toplam kullanıcı hesabı kapasitesi birlikte dikkate alındı. Ürünlerin modül kapsamı ve hesap tanımları farklıdır. [Okul Yolu](https://www.okulyolu.com.tr/fiyatlar.php) · [VAYOS](https://vayos.com.tr/fiyatlandirma) · [Okulza](https://okulza.com/fiyatlandirma) · [KidyApp](https://kidyapp.com/fiyatlandirma/)

## Başlangıç altyapısı ve kârlılık modeli

İstanbul lokasyonu için kullanılan sağlayıcı liste fiyatları 1 Aralık 2026 tarihli ve KDV dahildir. Sağlayıcı faturada güncel kuru kullanır. [Bulut fiyat listesi](https://sunucu.com.tr/fiyatlar)

| Paylaşımlı gider | TL/ay |
| --- | ---: |
| Web, API, worker ve Redis için 4 vCPU, 8 GB VM | 1.829 |
| Özel ağda kendimiz yöneteceğimiz PostgreSQL için 4 vCPU, 4 GB VM | 1.372 |
| İki VM’nin günlük imaj yedekleri | 610 |
| 100 GB nesne depolama ve 200 GB/ay dışa trafik | 426 |
| İki sunucunun temel izlemesi | 488 |
| Aylık 10.000 işlem e-postası için SMTP listesi | 732 |
| Liste toplamı | 5.457 |
| Kur ve kapasite artışı için ayrılan pay | 1.043 |
| **Planlanan paylaşımlı gider** | **6.500** |

5, 10 ve 25 kurum için altyapı payı sırasıyla 1.300, 650 ve 260 TL/kurum-aydır. Bunlar giderin dağıtım örnekleridir. Sunucu kapasitesi yük testi ve gerçek dosya/mesaj hacmiyle ayrıca ölçülmelidir.

Aşağıdaki model toplam tahsilatın içinden örnek %20 KDV, tahsilat üzerinden %4,29 + 0,25 TL işlem masrafı ve kurum başına aylık 250 TL destek rezervi düşer. Yıllık tahsilat 12 aya yayılır. iyzico’nun yayımladığı örnek oran aylık 20.000 TL üzeri satış koşuluna bağlıdır. Gerçek sözleşme, düşük ciro ve taksit oranları sonucu değiştirebilir. [iyzico POS](https://www.iyzico.com/isim-icin/sanal-pos) · [GİB](https://gib.gov.tr/mevzuat/kanun/436/bkk/1505)

| Paket | Aylık ödemede kurum-ay katkısı | Yıllık ödemede kurum-ay katkısı |
| --- | ---: | ---: |
| Başlangıç | 1.323 TL | 1.061 TL |
| Kampüs | 2.904 TL | 2.378 TL |
| Kurumsal | 6.065 TL | 5.013 TL |

Bu varsayımlarda yalnız Başlangıç müşterileriyle 6.500 TL paylaşımlı gideri karşılamak için 5 aylık ödeme yapan veya 7 yıllık ödeme yapan kurum gerekir. Genel personel, satış, muhasebe, ek güvenlik hizmetleri, SMS/WhatsApp ve tahmin üstü kullanım bu eşiğe eklenir. Bu tablo kârlılık garantisi vermez.

## Kataloğu hazırlama

`python backend/scripts/install_sales_catalog.py` beklenen altı kaydı DB bağlantısı açmadan gösterir. Şeması hazır ve hedefi doğrulanmış ortamda, süreç için açıkça verilen `DATABASE_URL` ile `python backend/scripts/install_sales_catalog.py --apply` bu altı kodu ekler. Kodlar aynı değerlerle mevcutsa tekrar eklenmez. Farklı değerle çakışan bir kod varsa işlem geri alınır. Diğer paketler, üyelikler ve ödeme geçmişi korunur. Uygulama başlangıcında kendiliğinden fiyat yüklenmez.

Satış sayfası yalnız API’nin döndürdüğü etkin katalog kayıtlarını kullanır. Altı paket, geçici SQLite ve PostgreSQL kabulünden sonra yerel geliştirme veritabanına eklendi. Yerel veritabanındaki önceki paket kayıtları korundu. Yayın ortamı için fiyat ve fatura onayı verildiğinde platformun kendi paket yönetimi veya hedefi doğrulanmış katalog yükleyicisi kullanılabilir.

## Görseller

Satış sayfasındaki okul ofisi fotoğrafı temsili olarak yerleşik ImageGen aracıyla üretildi. Kurumlar, Öğretmen Portalı ve Borçlar görüntüleri izole çalışan ürün ekranlarından alındı. Bu alanda öğrenci, sağlık, akademik veya finansal kayıt yoktu.

ImageGen istemi

> Use case: photorealistic-natural. Generate one horizontal 3:2 editorial photograph for the right side of a Turkish school management software home page. A candid scene in a contemporary, believable school administrative office in Türkiye. Two adult education professionals, a female school administrator aged about 40 with dark shoulder-length natural hair and a male teacher aged about 33 with a simple navy cardigan, quietly review the day’s notes next to a slim open laptop. They are naturally looking at the laptop and each other; laptop screen faces away, no fake UI. Background softly shows a real classroom through a glazed door, simple timber shelves, diffused warm late-morning light. Real skin and hand detail, natural textures, 35mm documentary photography, eye-level, calm inviting warm cream, muted sage and slate accents, refined natural exposure, candid rather than stock-photo poses. Crop waist-up, people contained within central 80% to survive responsive crop, keep room above heads. No children, visible personal information, school name, logo, watermark, text, typography, graphics, illustrated elements, or fabricated testimonial. Do not split the scene into panels.
