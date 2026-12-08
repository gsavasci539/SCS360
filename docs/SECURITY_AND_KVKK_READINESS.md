# Güvenlik ve KVKK canlıya geçiş kontrolü

Bu belge, uygulamadaki güvenlik kontrollerini işletim ve KVKK sorumluluklarından ayırır. Kodda güvenlik iyileştirmesi bulunması tek başına KVKK uyumu, sızma testi veya canlı ortamın güvenli olduğu anlamına gelmez. İnceleme tarihi: 26 Kasım 2026.

## Bu kaynak değişikliğinde uygulananlar

- `production` ve `staging`, tam HTTPS CORS origin listesi ve HTTPS parola sıfırlama adresi olmadan başlamaz. Ödeme akışı etkinse ilgili callback adresinin de HTTPS olması gerekir.
- Bilinmeyen `APP_ENV` değerleri reddedilir. `production` ve `staging` ortamlarında Swagger, ReDoc ve OpenAPI JSON uçları sunulmaz.
- API yanıtları merkezi `no-store`/`no-cache` başlıkları, MIME sniffing koruması, çerçeve engeli, referrer ve tarayıcı özellik politikaları alır.
- Nginx kaynak yapılandırmalarında `server_tokens off`, CSP, `X-Frame-Options: DENY`, Referrer-Policy ve Permissions-Policy bulunuyor. Frontend vhost’unda HSTS `max-age=31536000; includeSubDomains` olarak ayarlı ve `/assets/` alt konumunda güvenlik başlıkları ayrıca yineleniyor; dağıtım öncesi bütün tarayıcıya açık alt alan adlarının HTTPS durumu doğrulanmalı. CSP iki Nginx katmanında hizalı, `object-src 'none'` içeriyor; proxy yanıtlarında upstream `Server` ve `X-Powered-By` gizleniyor.
- Genel dosya uçları kurum/şube klasörüne bağlandı. Okuma `files.upload`, silme `files.delete` izni ve oturumun kurum/şube kapsamını gerektiriyor. Dosya yolu kanonik kök altında doğrulanıyor, dosyalar rastgele adla yazılıyor, yükleme boyutu/içeriği sınırlı ve indirme `attachment`/`no-store`. Eski kurumsuz/genel yollar güvenli sahiplik doğrulaması olmadığı için 404 verir; otomatik dosya taşıma yapılmadı.
- Okul ödeme oturumunun `request_digest` alanı, TCKN/pasaport numarasını da kapsayan fatura gövdesinden düz SHA-256 yerine JWT anahtarından amaç ayrımlı HMAC-SHA-256 üretir. Böylece yalnız veritabanı özeti ele geçirilmesi çevrimdışı TCKN tahminini doğrulamak için yeterli olmaz. Yetkili kullanıcının aynı işlem gövdesiyle eski açık oturumu yeniden göndermesi hâlinde eski SHA özeti doğrulanıp yeni HMAC ile değiştirilir. Bu düzeltme mevcut eski veritabanı/yedek kopyalarındaki SHA özetlerini silmez; onların saklama ve imha süreci ayrıca işletilmelidir. HMAC anahtarının rotasyonu açık ödeme oturumlarıyla koordine edilmelidir. Kaynak commit `670e6e6c39cfab39e973a213d68030d21ad62b60` normal push ve `ls-remote` ile doğrulandı.
- Ödeme formu TCKN/pasaport değerini sağlayıcı isteğinde kullanır; kaynakta okul ödeme `sessionStorage` kaydı yalnızca sürüm, işlem/borç kimlikleri, tutar ve durum alanlarını whitelist eder. Form değeri React belleğinde geçicidir. Sağlayıcının bu alanı isteme gereği, veri sorumlusunun hukuki işleme şartı, sağlayıcı sözleşmesi/alt işleyen ve aktarım koşulları uygulama kodundan kanıtlanmış sayılmaz; satın alma akışında gereklilik ve daha az müdahaleci seçenekler ayrıca doğrulanmalıdır.
- Kurum `tax_number` alanı gerçek kişi işletmesinde TCKN içerebilir. Veritabanında şifreli ciphertext ve keyed fingerprint tutulur. Kurum genel liste/detay/create/update yanıtları artık değeri açmaz; ayrı reveal POST'u owner/platform-admin yetkisi, sabit amaç kodu, 5/dk sınırı ve değersiz audit kaydı kullanır. Web formu açık kullanıcı onayıyla gösterir, 30 saniyede gizler ve route değişiminde isteği iptal eder. Bu maskeleme eski yedekleri/logları silmez. Makbuz context'i şu an `tax_number` içermiyor; resmi e-belge gerekliliği karar verilmeden sonradan eklenmemelidir. Kaynak SHA'ları `46df3c323295fcea86e68ec80bf9431094e0197d`, `e92660627976c10f063e1cae7d956a75aefef270` olarak doğrulandı; ilgili testler backend 2 PASS/2 PG SKIP, frontend 5 PASS.
- Öğrenci ödeme geçmişinin yazdırma ekranındaki sabit örnek vergi numarası, adres, telefon ve personel adı kaldırıldı; kurum/şube adı yalnız öğrenci API yanıtındaki değerlerden gelir, kurum vergi numarası API sağlamadıkça yazdırılmaz. Bu ödeme ekranını resmi e-belge/fatura üreticisi yapmaz ve sağlayıcı/finans kaydındaki gerçek verileri değiştirmez. Kaynak commit `e7992ff77d1893b1a4073dc862e2a23c325f802d` normal push ve `ls-remote` ile doğrulandı.
- Web login/refresh/logout ayrı cookie oturum uçlarını kullanıyor. Access ve refresh token JSON gövdesine dönmüyor, `localStorage`/`sessionStorage` içinde tutulmuyor; access/refresh cookie `HttpOnly`, production/staging’de `Secure`, `SameSite=Lax`. Web’de yazma istekleri CSRF çift gönderim doğrulaması ve izinli `Origin` kontrolü alıyor. Android’in bearer `/auth/login`, `/auth/refresh`, `/auth/logout` sözleşmesi değişmedi.

## Canlıya çıkış öncesi zorunlu teknik kontroller

- İnternete yalnız TLS sonlandıran güvenilir ingress/WAF açılmalı. Genel erişimde 443 dışında yönetim, SSH, Docker API, PostgreSQL 5432, uygulama 5006, statik servis ve varsa Redis portları kapalı olmalı. 80 yalnız HTTPS yönlendirmesi için kullanılmalı.
- `docker-compose.yml` bu kaynakta yalnız `80:80` portunu yayınlıyor ve Nginx TLS sertifikası sonlandırmıyor. Harici TLS ingress, güvenlik duvarı, WAF, HSTS ve origin erişim kısıtları bu depodan doğrulanmış değildir; bu nedenle bu Compose ayarı tek başına canlı internet yayını için güvenli sayılmaz.
- API ve veritabanı yalnız özel servis ağlarında kalmalı. Yönetim erişimi VPN/allowlist ve MFA arkasında olmalı. Proxy güven başlıklarını yalnız güvenilen ingress üzerinden kabul etmeli.
- Rate limit endpoint bazında ortak Redis/Valkey deposuna taşınıyor (WIP). Compose örneği parola korumalı, dış porta açılmayan ve backend/worker dışındaki servislerden ayrılmış iç Redis ağı kullanır. Production/staging bellek tabanlı veya parolasız sayaç deposunu reddeder. Çoklu API worker/instance aynı Redis adresini paylaşmalıdır. Bu URI/Compose yapılandırması henüz gerçek Redis ile çalıştırılmadı; Docker servisi, kesinti davranışı, kapasite, TLS ve çoklu instance kabulü açık. WAF/ingress oran sınırı ayrıca gereklidir.

Rate-limit kaynak checkpoint'i normal push ve `ls-remote` ile SCS360 `codex/source-sync-20261111` SHA `436938cc9e2ea71ff36802885aa3bc3232738306` olarak doğrulandı. Canlıya dağıtım veya güvenlik kabulü değildir.

25 Kasım 2026 dependency taraması ilk backend-dev kontrolünde Black 26.3.1 için CVE-2026-114134 buldu; `requirements-dev.txt` Black 26.10.1'e yükseltildi. Sonraki backend-dev `pip-audit` ve frontend tam `npm audit --package-lock-only` bilinen zafiyet bulmadı. Bu sonuç Compose imajlarını, canlı image digestlerini veya gelecekteki advisory’leri kapsamaz.
- Black geliştirici bağımlılık güncellemesi SCS360 `codex/source-sync-20261111` SHA `81195e5722cc42cc38d5567dd2888ea0896cde9a` olarak push ve `ls-remote` ile doğrulandı. Bu kaynak checkpoint'i canlıya dağıtım veya uygulama güvenlik kabulü değildir.
- Frontend Nginx’te `/assets/` için ayrı cache başlığı diğer `add_header` yönergelerinin kalıtımını kesebildiğinden güvenlik başlıkları bu konuma da eklendi. Kaynakta `server_tokens off`, `Server` ve `X-Powered-By` upstream gizleme ve `includeSubDomains` HSTS var. Hedefli backend statik kontrolü 18/18 ve Ruff geçti; `nginx -t`, container ve canlı alan adı doğrulanmadı. `includeSubDomains` dağıtılmadan önce tüm tarayıcıya açık alt alan adlarının HTTPS envanteri doğrulanmalı. SCS360 `codex/source-sync-20261111` SHA `d4864250ea4de148c0bbe1b0090543f6d3624246` push ve `ls-remote` ile doğrulandı; bu canlıya hazır kabulü değildir.
- Devam kaydı güncellemesi SCS360 `codex/source-sync-20261111` SHA `48596b7bed2a67b4b3b0361c1ef15e9f848b8ce3` olarak push/`ls-remote` ile doğrulandı.
- Web access/refresh tokenları `localStorage`/`sessionStorage` içine yazılmıyor; access/refresh `HttpOnly`, production/staging `Secure`, `SameSite=Lax` cookie kullanılıyor ve mutasyonlarda CSRF tokenı+izinli Origin denetleniyor. XSS yine açık kullanıcının oturumu adına işlem yaptırabilir; cookie geçişi XSS’i çözmez. CSP/XSS incelemesi, bağımsız tarayıcı testi ve gerçek HTTPS üzerinde SameSite/CORS/proxy doğrulaması hâlâ gerekli. Cookie oturumu HTTPS ve aynı site üzerinden frontend/API yayın varsayımına dayanır.
- Veritabanı, özel dosya deposu ve yedekler için aktarımda ve saklamada şifreleme, anahtar kasası, anahtar döndürme, erişim ayrımı, değiştirilemez denetim izi, yedek geri yükleme provası ve silme/yaşam döngüsü doğrulanmalı.
- Sürüm adayı üzerinde bağımlılık/SBOM taraması, statik ve dinamik güvenlik testi, tenant/rol/şube izolasyonu regresyonu ve bağımsız sızma testi tamamlanmalı. Bulgular kapatılmadan “sızmaya kapalı” veya “canlıya hazır” denmemeli.
- Android canlı sürümünde HTTPS zorunlu olmalı; debug HTTP, test endpointi, imza anahtarı ve üretim API adresi birbirinden ayrılıp mağaza öncesi incelenmeli.

## KVKK için kurum ve işletme işlemleri

- Veri sorumlusu/veri işleyen rollerini, okul ile SaaS sağlayıcısı arasındaki talimat ve sözleşmeleri; veri kategorisi, ilgili kişi, amaç, hukuki sebep, alıcı, aktarım ve saklama süresi envanterini işletme bazında belirleyin.
- Öğrenci/çocuk verileri ile sağlık ve benzeri özel nitelikli veri akışlarını ayrı haritalandırın. Gereksiz alanı toplamayı, erişimi ve saklama süresini azaltın; görev temelli erişim ve düzenli yetki gözden geçirmesi yapın.
- Aydınlatma, ilgili kişi başvuruları, düzeltme/silme ve saklama-imha süreçleri, saklama politikası, veri işleyen sözleşmeleri, personel gizlilik/güvenlik eğitimi ve ihlal müdahale sorumlularını kurum adına tamamlayın.
- Yurt dışı bulut, e-posta, mesaj, analiz, yedek veya yapay zekâ sağlayıcısına aktarım olup olmadığını uçtan uca belirleyin. Aktarım varsa güncel KVKK Kanunu 9. madde mekanizması ve gerekli Kurul bildirimlerini hukuk/uyum sorumlusuyla doğrulayın.
- İhlal tatbikatı ve iletişim planı oluşturun. Kurulun kararlarına göre Kurula bildirim için en geç 72 saat kuralı ve etkilenen kişilere makul en kısa sürede bildirim süreci işletilebilir olmalı.

## 26 Kasım kaynak incelemesi — hassas debug çıktısı (WIP)

Borç listeleme öğrenci UUID’lerini; sınıf liste/detay ve repository kodu sınıf/öğretmen adlarını ve kimliklerini `print()` ile stdout’a yazıyordu. Bu çağrılar kaldırıldı; API yanıt sözleşmesi değiştirilmedi. Kod SHA `c8c3c33c9623e712a39d0355fec82382fc60351f` olarak normal push ve `ls-remote` ile doğrulandı. Hedefli test çalıştırılmadı; bu değişiklik canlı loglardan eski kayıtları silmez, bütün uygulamadaki logları kapsamaz ve güvenlik/KVKK veya canlıya hazır kabulü değildir. Kalan iş: backend genelinde hassas log taraması ve çalışan Nginx/ingress/container konfigürasyonu ile runtime doğrulama.

## Durum

25 Kasım 2026'da yapılan salt-okunur GET isteğinde `scs360.com.tr` yanıtı `nginx/1.18.0 (Ubuntu)` gösterdi; `X-Content-Type-Options` dışındaki incelenen başlıklar yoktu. `/iletisim` ve `/.well-known/security.txt` de gerçek iletişim/bildirim içeriği yerine SPA `index.html` döndürdü. Tarama bulguları canlı için doğrulandı. Repo Nginx kaynakları güçlendirildi; sonradan frontend statik `/assets/` konumu için üst vhost başlıkları yinelendi ve HSTS `includeSubDomains` olarak ayarlandı. Bu kaynak değişiklikleri üretime dağıtılmadı; aktif TLS terminatörü ve vhost yapılandırması repo ile eşleşmeyebilir. Alt alan adlarının HTTPS envanteri canlıya çıkmadan doğrulanmalı.

Kaynak değişikliği SCS360 `codex/source-sync-20261111` dalına normal push ile gönderildi ve `ls-remote` SHA `7892eb31aad20e3847cc40f89fa877cf158aa402` ile doğrulandı. Bu yalnız kaynak checkpoint'idir.

`/.well-known/security.txt` için kuruluş adına izlenen, doğrulanmış bir güvenlik bildirim adresi/kanalı bulunamadı. Eski dokümandaki örnek e-posta kullanılmadı; gerçek iletişim kanalı tanımlanıp izleme sorumlusu atanıncaya kadar bu tarama bulgusu açık kalır.

Uygulama katmanındaki bu kontrol ve düzeltmeler sınırlı bir güvenlik checkpoint'idir. Canlı sunucu/edge firewall, TLS, yedek şifreleme/geri yükleme, WAF, dağıtık rate limit, bağımsız penetrasyon testi ve kurumların KVKK süreçleri bu kod değişikliğiyle doğrulanmış değildir. Bunlar tamamlanana kadar canlı güvenlik veya KVKK uyumu için kabul verilmez.

26 Kasım 2026 API hata yanıtı checkpoint'i: cookie oturumunda CSRF reddinin özel 403 yanıtına da `Permissions-Policy` eklendi. Hedefli testler 19/19, Ruff geçti. SCS360 `codex/source-sync-20261111` SHA `9db5bbd0107f6bea7d93a98b449175d61ecc065b` push ve `ls-remote` ile doğrulandı; Nginx runtime ve canlı edge doğrulaması değildir.

26 Kasım 2026 dokümantasyon tutarlılık düzeltmesi: Web cookie oturumunun storage durumunu ve HSTS `includeSubDomains` ön koşulunu son kaynakla hizaladım. SCS360 `codex/source-sync-20261111` SHA `88fb67803249d62aa5c55a750504306dc5c53127` normal push/`ls-remote` ile doğrulandı. Canlı site/edge doğrulaması değildir.

26 Kasım 2026 Public Nginx header tekilleştirmesi: edge config artık upstream API/frontend kopyalarını gizleyip security header setini tek noktadan yayıyor; hedefli test 20/20, Ruff geçti. SCS360 `codex/source-sync-20261111` SHA `63bd0120db199cf041b0125a07a9740a0cecf798` normal push/`ls-remote` ile doğrulandı. Container, TLS ingress veya canlı yanıt doğrulaması değildir.

26 Kasım 2026 rate-limit taşıma güvenliği: Production/staging remote Redis bağlantısı `rediss://` olmak zorunda; düz `redis://` yalnız private Compose `rate-limit-store` hostname’i için kabul edilir. Hedefli test 22/22, Ruff geçti. SCS360 `codex/source-sync-20261111` SHA `d249c2976ca645fa329ff3bbc8e92e05ac85d51f` normal push/`ls-remote` ile doğrulandı. Redis TLS ve container runtime test edilmedi.

26 Kasım 2026 host routing: public Nginx unknown `Host` değerlerini 444 ile reddediyor; hedefli test 23/23, Ruff geçti. SCS360 `codex/source-sync-20261111` SHA `1d5221973d86d4b8f9538c5b0020a70824e1d632` normal push/`ls-remote` ile doğrulandı. Nginx runtime ve canlı edge doğrulanmadı.

26 Kasım 2026 veli analizi WIP: `/api/ai/parent-analysis/{id}` stdout/traceback’inden veli adı, öğrenci sayısı, finans/yoklama metrikleri ve hata ayrıntıları kaldırıldı. Beklenmeyen hata sahte sıfır analiz yerine genel 503 döndürür; server loguna yalnız exception sınıfı yazılır. SHA `6e8c21ee` normal push/`ls-remote` ile doğrulandı. Hedefli test çalıştırılmadı. Aynı router’daki diğer debug/exception yolları, mevcut logların yaşam döngüsü ve canlı/KVKK kabulü açık kalır.

26 Kasım 2026 AI analiz hata yolları WIP: parent-engagement, class-analysis, classes-overview, executive-summary, comparative-analysis, resource-utilization, staff-productivity, risk-management ve operational-metrics hataları artık boş/sıfır metriklerle başarı dönmüyor; genel 503 verir. Exception sınıfı dışında ayrıntı loglanmaz; kasıtlı `AppException` 4xx/iş hataları korunur. SCS360 `codex/source-sync-20261111` SHA `4d9fcfea50e35f4f1a0b66ebdb1dd16c1279e1fa` normal push ve `ls-remote` ile doğrulandı. Test/build çalıştırılmadı. Yalnız bu analiz router’ındaki listelenen catch blokları incelendi; başka router logları, canlıdaki eski logların temizliği, runtime ve KVKK operasyonları açık.

26 Kasım 2026 chatbot log mahremiyeti WIP: chatbot router/handler, konuşma geçmişi ve context servisleri ile OpenAI/Ollama adaptörlerinde hata mesajı, traceback ve kullanıcı kimliği loglaması kaldırıldı; hata türü ve sabit işlem etiketi kullanılıyor, API hata yanıtları genel kalıyor. SCS360 `codex/source-sync-20261111` SHA `f9107087bf303fac105df0f5c27c178bfbe01b99` normal push/`ls-remote` ile doğrulandı. Test/build çalıştırılmadı. Tüm backend logları, dış LLM sağlayıcısına gönderilen veri kapsamı, mevcut logların saklama/silme politikası ve canlı/KVKK kabulü ayrıca doğrulanmalı.

26 Kasım 2026 chatbot prompt logları WIP: intent tespiti sorgu metni, bilinmeyen dönem içeriği ve LLM'nin geçersiz JSON yanıt gövdesi logdan çıkarıldı; sabit olay adları kullanılıyor. SCS360 SHA `f4a635a9dbe494ff27591b26bfb00d56e673c260` normal push/`ls-remote` ile doğrulandı. Test/build yok. Bu kontrol chatbot akışıyla sınırlı; LLM aktarım envanteri/izin-hukuki mekanizma ve diğer uygulama logları açık.

Web analiz hata logu WIP: ayrıntı ekranındaki Axios hata nesnesi yazdırılmıyor; mevcut `reportClientError` production’da kapalı, DEV’de alanları whitelist ediyor. SCS360 SHA `fe88e0eb`. Hedefli frontend doğrulaması yapılmadı; kalan istemci logları, backend genel taraması ve canlı kabulü açık.

26 Kasım 2026 ödev analizi WIP: `/api/ai/ai-homework-analysis` hatasında exception/traceback loglaması ve kullanıcıya iç hata metni verme kaldırıldı; hata türüyle genel 503. SHA `6ab1a930`; test çalıştırılmadı. Diğer analiz uçları ve canlı log/infra doğrulaması açık.

Veli memnuniyeti ve iletişim analizi WIP: iç exception/traceback ifşası kaldırıldı; sorgu hataları sahte/kısmi başarı üretmek yerine genel 503’e gider, hata türü dışında bilgi loglanmaz. SHA `494cd631`; hedefli test yok. Analiz router’ındaki kalan uçlar ve canlı log/infra kabulü açık.

Personel analiz hatası WIP: exception ayrıntısı artık kullanıcıya/loga yazılmaz. Gerçek DB verisi kullanmayan kütüphane ve kart analizleri placeholder üretmek yerine 503 verir; card number response’ta echo edilmez. SCS360 SHA `39b92001`; test yok. Gerçek analiz sözleşmeleri ve canlı doğrulama açık.

26 Kasım 2026 chatbot dış LLM veri minimizasyonu (WIP): önceki beş serbest metin mesajı provider prompt'undan çıkarıldı; yalnız bilinen intent etiketleri gönderilir. Mevcut sorgu, rol/tarih ve kişi sayıları hâlâ gönderilir. Dış hedefler `CHATBOT_EXTERNAL_DATA_TRANSFER_ALLOWED=true`, HTTPS/443 ve `CHATBOT_EXTERNAL_DATA_TRANSFER_HOSTS` içindeki tam host eşleşmesini gerektirir. SCS360 SHA `4b7faf049fd1cb083aa0a96fb2e393d3f361f3df`; test/build yok. KVKK dayanağı, sağlayıcı sözleşmesi/bölgesi, saklama, audit erişimi ve canlı egress ayrıca doğrulanmalı.
Kaynakta egress allowlist tam hostname eşleşmesidir; dış provider için opt-in + allowlist + HTTPS/443 gerekir. SCS360 SHA `1f69701d2d656a1374d7ba67b10bb1dd8843f639` push/`ls-remote` ile doğrulandı. Test/build veya canlı DNS/firewall egress doğrulaması yok.
26 Kasım 2026 chatbot request logu WIP: request query ile user/student/teacher/organization UUID'leri kaldırıldı; intent/kısa olay etiketi kalıyor. SCS360 `codex/source-sync-20261111` SHA `dd386dd1c4e12778ce7ddfb1ac467e9d899116b7`; hedefli test/build yok. Önceki canlı loglar ve tenant audit metinlerinin yetki/retention süresi doğrulanmadı.

26 Kasım 2026 chatbot audit/export WIP: ham audit okuma ve geri bildirim yazma `CHATBOT_AUDIT_TEXT_ACCESS_ALLOWED=true`, dataset dışa aktarımı ayrıca `CHATBOT_DATASET_EXPORT_ALLOWED=true` olmadan 503 ile kapalıdır; seçili kurum çalışma alanı zorunludur. Bu operasyonel kilit KVKK hukuki dayanağı, şeffaflık/izin, minimizasyon, saklama veya güvenli eğitim ortamını kanıtlamaz. Statik `git diff --check` geçti; test/build çalıştırılmadı.
Kaynak SCS360 SHA `245301330cc4dfc7d0d8f0783be543bc2a804c24` normal push/`ls-remote` ile doğrulandı. Sonraki inceleme: tenant audit yanıtında tam soru/yanıt verisinin gerekliliği, operatör erişim izi ve saklama/silme.
Ham audit okuma ve feedback güncelleme `CHATBOT_AUDIT_TEXT_ACCESS_ALLOWED=true` olmadan kapalı; dataset indirme ayrıca `CHATBOT_DATASET_EXPORT_ALLOWED=true` ister. SCS360 `codex/source-sync-20261111` SHA `d0d37a234eefbca57c7f989f1c7b1ac8d1a99ea8` push/`ls-remote` ile doğrulandı. Test/build çalıştırılmadı; erişim/audit/retention politika kanıtı hâlâ eksik.
Yeni chatbot audit satırlarının ham prompt/yanıt ve kimlik metadatasıyla kaydı `CHATBOT_AUDIT_STORAGE_ALLOWED=true` olmadan yapılmaz; storage kapalıyken audit metrikleri ve kullanıcı geçmişi de 503 verir. Önceden kaydedilmiş veriyi silmez ve log/DB saklama politikasını kurmaz. Test/build yok; yalnız statik diff kontrolü.
SCS360 `codex/source-sync-20261111` SHA `e309e80f87bd3e67d05a1d07cca7325f41d2c13c` push/`ls-remote` ile doğrulandı. Önceden depolanmış audit kayıtları, yedekler ve loglar için retention/silme ve erişim kanıtı hâlâ gereklidir.
Yeni audit metadata'sından öğrenci/öğretmen UUID alanları çıkarıldı. Mevcut DB satırları, yedekler veya loglar temizlenmedi.
Audit listesi API/UI gönderen adını, kullanıcı/kurum kimliğini, session ID'yi ve dahili metadata'yı dışarı vermez; ham soru ve yanıt için varsayılan kapalı audit-text ve tenant-scope kapıları sürer. SCS360 SHA `42312556bb7fc68d9bd9c0cfff6060cca35c051b` push/`ls-remote` doğrulandı. Test/build yok; geçmiş verinin saklama/silme kabulü açık.
Audit listesi API’si ve Web ekranı ad/UUID/session/dahili metadata göndermez; ham soru ve yanıt için varsayılan kapalı audit-text ve tenant-scope kapıları sürer. Statik diff kontrolü; test/build yok.
SCS360 kaynak SHA `867c48278b74ce2f0e68250890fc80bf728123bb` push/`ls-remote` ile doğrulandı. Sonraki adımda eski kayıt silme/retention süresi belirlenmeli; şu an gerçek politika yok.
Parola yenileme tokenı paint öncesi component state'e alınıp query/history'den çıkarılır; POST gövdesiyle gönderilir. Eski browser history, mail click tracking ve ilk HTTP access logları temizlenmez. SCS360 SHA `798d7f1521f8b4e150e70f4c9fbcf9948141335a` push/`ls-remote` doğrulandı; test/build yok.

### 26 Kasım 2026 — Dataset export yalnız incelenmiş kayıtları alır (WIP)

Backend export servisi tenant kimliğini zorunlu alır ve kendi sorgusunda yalnız `VERIFIED` + `is_fine_tuning_ready=true` satırlarını seçer; endpoint tenant yoksa 403 döndürür. İstemci kayıt durumuna göre bu sınırı gevşetemez. Üç kaynak dosyası için statik `git diff --check` geçmiştir; test/build çalıştırılmadı. SCS360 normal push/`ls-remote`: `670122f94b9c2b46576b2802e5c4adb50b20aecc`.

Bu, mevcut ayrı varsayılan-kapalı export ve audit-text ayarlarına ek kaynak filtresidir. Eğitim amacı/hukuki dayanak, bilgilendirme/izin, sağlayıcı sözleşmeleri ve aktarım, gerçek operatör audit izi, saklama/silme, log/veritabanı/yedek, canlı konfigürasyon ve bağımsız güvenlik incelemesi açık kalır. KVKK veya canlı güvenlik kabulü değildir.

Dataset export endpoint’i istek/IP başına 2 dakika sınırına alındı; mevcut ortak rate-limit deposu ayarını kullanır. Statik `git diff --check` dışında test/build/Redis runtime yapılmadı. Kaynak SHA `31b346722baebd049590ef02d714999c2e9c96ea`; 429 davranışı, çoklu worker sayacı ve Redis kesinti politikası canlı/runtime olarak açık.

### 26 Kasım 2026 — Parola sıfırlama tokenı fragment taşıma (WIP)

Yeni üretilen sıfırlama bağlantısı tokenı URL fragment’ine yerleştirir; browser fragment’i ilk HTTP isteğinde sunucuya göndermez. React tokenı ilk renderda belleğe alıp adres/geçmişten temizler; eski query formatı uyumluluk için okunur ve istemcide silinir. `git diff --check` geçti; test/build yok. SCS360 `codex/source-sync-20261111` SHA `0b9e091a0ed09a863f08899d315c4753ff4ab564` normal push/`ls-remote` ile doğrulandı.

Önceden üretilmiş query URL’leri, ingress/e-posta tracking logları veya eski tarayıcı geçmişi bu değişiklikle temizlenmez. E-posta sağlayıcısı davranışı, canlı ingress log formatı/saklama, reset akışının test kabulü ve tokenın erişim izi hâlâ açık. Bu WIP; canlı veya KVKK kabulü değildir.

### 26 Kasım 2026 — Chatbot dış hedeflerinde özel ağ reddi (WIP)

Harici LLM transfer politikası, allowlist + açık opt-in + HTTPS/443 şartları korunarak non-public IP literal’lerini, scoped IPv6 ve yaygın private/reserved DNS suffix’lerini (`.local`, `.internal`, `.test`, `.home`, `.lan`, `.invalid`, `.example`) reddeder. `git diff --check` geçti; test/build/DNS/runtime yok. SCS360 `codex/source-sync-20261111` SHA `08e14a7948d3bdcb7b0249b6ee8219a554925829` normal push/`ls-remote` ile doğrulandı.

Bu DNS rebinding/özel IP’ye çözümleme riskini tek başına kapatmaz. Egress firewall, resolver ve canlı ağ yolunun bağımsız doğrulaması; harici LLM veri işleme koşulları ve KVKK incelemesi açık kalır. WIP, canlı kabulü değildir.

Rate-limit export commitinde router seviyesinde `Request` ve `limiter` importları atlanmıştı; takip commitinde eklendi. `git diff --check` geçti, fakat Python import smoke, API testleri ve build çalıştırılmadı. SCS360 SHA `8611f0226c00f17858f2ace1daa5c6fd0ca82bdd` normal push/`ls-remote` ile doğrulandı. Endpoint WIP; izole import/API testinden geçmeden kabul edilmez.

### 26 Kasım 2026 — Chatbot audit metni erişim olayları (WIP)

Ham audit listesi okuma, geri bildirim güncelleme ve dataset dışa aktarımında ortak `audit_logs` tablosuna metin içermeyen olay kaydı eklenir. Kayıt aktörü, seçili kurumu, olay türünü, sayım/format bilgisini ve istemci IP’sini içerir; ham soru/yanıt veya düzeltme metni kopyalanmaz. GET liste 20/dk, geri bildirim PUT 10/dk rate-limit alır. `git diff --check` geçti; test/build çalıştırılmadı. SCS360 `codex/source-sync-20261111` SHA `8d908baa04f58da9378491ba309b4ba17490e4c9` normal push/`ls-remote` ile doğrulandı.

Bu olaylar aynı uygulama DB’sinde tutulur; değiştirilemez log, bağımsız SIEM veya retention politikası değildir. IP kişisel veridir. Erişim izinleri, saklama/silme süresi, yedeklerden silme ve fail-closed davranışı onaylı süreç ve geçici DB testleriyle doğrulanmadı; WIP, KVKK/canlı kabulü değildir.

### 26 Kasım 2026 — Parola reset token endpoint rate-limit (WIP)

`POST /auth/reset-password` artık ortak rate-limit deposu ile IP başına 5 istek/dakika sınırında. Auth router’da önceden var olan staged olmayan oturum WIP’si bu commit’e alınmadı. `git diff --check` geçti; test/build/Redis runtime yok. SCS360 SHA `ee930a857a335b530ef5ebe046bc752a59ba0427` normal push/`ls-remote` ile doğrulandı.

Rate-limit dağıtık runtime, proxy’nin istemci IP’sini güvenilir biçimde iletmesi, 429 başlıkları, token expiry/tek kullanımlılık, eski reset logları ve retention politikası doğrulanmadı. WIP; canlı veya KVKK kabulü değildir.

### 26 Kasım 2026 — Reset link proxy access-log azaltımı (WIP)

Public Nginx ve frontend Nginx exact `/reset-password` SPA rotasında access logu kapatır; public vhost `Referrer-Policy: no-referrer` ile URL sızıntı yüzeyini daraltır. Yeni tokenlar fragment’tedir; legacy query-tokenlar geçici uyumlulukta kalır. `git diff --check` geçti; `nginx -t`, container veya TLS edge testi yapılmadı. SCS360 SHA `78ffa647f4347fff43cb1f0bf509971be48a02fb` normal push/`ls-remote` ile doğrulandı.

Nginx error logları, e-posta link tracking/redirectleri, önceden yazılmış loglar ve üretim ingress davranışı bu değişiklikle doğrulanmış ya da temizlenmiş değildir. WIP; canlı ve KVKK kabulü değildir.

### 26 Kasım 2026 — Bildirim sağlayıcısı yanıt ve hata verisini daraltma (WIP)

Outbox katmanı sağlayıcının serbest `response` nesnesini doğrudan kalıcılaştırmaz; yalnız HTTP status, kısa kod, izin verilen teslim durumu ve biçim kontrollü opaque provider/message ID alanları tutulur. Başarısız gönderimde sağlayıcı hata gövdesi yerine sabit genel hata mesajı saklanır. Sağlayıcı ve worker hata yolları traceback, iş kimliği veya exception metni yazmaz; yalnız sabit olay etiketi ile exception sınıfı kalır. Bu, yeni log/yanıt üretimini daraltır; eski DB/yedek/log kayıtlarını silmez ve API yetkisini/retention politikasını değiştirmez.

Yalnız `git diff --check` yapıldı; test/build/provider/runtime doğrulaması yok. SCS360 `codex/source-sync-20261111` SHA `f8947cf9bb0061394d25d5cbb3858c8d8cd265e8` normal push ve `ls-remote` ile doğrulandı. İzole testte hata/yanıt sızıntısı ve retry/durum kurtarma, bildirim API alıcı kapsamı, retention/silme, üretim logları, sağlayıcı sözleşmesi ve KVKK süreçleri açık kalır. WIP; canlıya hazır, sızdırmaz veya KVKK uyumlu kabulü değildir.

### 26 Kasım 2026 — Teslim raporu alıcılarının şube kapsamı (WIP)

`GET /api/communications/delivery-reports` önce sadece kurumdaki yayınları seçiyordu; genel ORM tenant guard’ı `branch_id=NULL` kayıtlarına izin verdiğinden, şube atanmış personel kurum geneli yayınların telefon/ad listesini görebilirdi. Kaynak düzeltmesi şube listesi bulunan aktörlerde `NotificationJob.branch_id` değerini atanmış şubelerle ayrıca sınırlar; kurum geneli (`NULL`) yayınların alıcıları bu rapor sorgusundan çıkar. Kurum sahibi/platform yönetici akışı korunur.

Yalnız `git diff --check` yapıldı; izole tenant testleri, başka recipient endpoint incelemesi ve canlı konfigürasyon doğrulanmadı. SCS360 `codex/source-sync-20261111` SHA `ae2e4f54d49a21ea9a0b6dcca1c8dd4090c660f7` push/`ls-remote` ile doğrulandı. WIP; tenant scope, üretim güvenliği veya KVKK kabulü değildir.

### 26 Kasım 2026 — Outbox geçmişi şube kapsamı (WIP)

`outbox_service.scoped()` ortak repository filtresine ek olarak, şube listesi bulunan aktörlerde `NotificationJob.branch_id IN (atanmış şubeler)` koşulu uygular. Önceki generic filtre `branch_id=NULL` satırlarını kabul ediyordu; bu satırlar kurum geneli bildirim alıcılarını ve mesaj içeriğini içerebildiğinden branch-scoped outbox list/detail/retry/delete işlemlerinde dışarıda bırakılır. Kurum sahibi ve platform kapsamı değişmez.

Yalnız `git diff --check` yapıldı; geçici DB/rol/portal senaryoları, üretim ayarları ve eski log/DB retention-silme doğrulanmadı. SCS360 `codex/source-sync-20261111` SHA `b020cb2c8f18e4f9ebbf552adc6333aa955588fc` push/`ls-remote` ile doğrulandı. WIP; canlıya hazır veya KVKK uyumlu kabulü değildir.

### 26 Kasım 2026 — Bildirim liste/detay/yönetim şube kontrolü (WIP)

Dashboard bildirim uçlarında generic repository filtresi `branch_id=NULL` kayıtlarını okunabilir sayıyordu. `/api/notifications` listesi branch-scoped aktörlerde yalnız atanmış şubeleri seçer; detail, delete ve retry yolları da job branch’ini kontrol edip branchless/foreign işleri 404 ile gizler. Böylece bu uçların alıcı adresi okuma ve job değiştirme işlemleri kurum geneli bildirimlere uygulanmaz.

Yalnız `git diff --check` yapıldı; izole DB rol/şube testleri ve canlı runtime yok. SCS360 `codex/source-sync-20261111` SHA `201e5af4088fc27f90642981d55e904a35d0044c` push/`ls-remote` doğrulandı. Çoklu şube aktörünün kendi branchless işi için erişim modeli, geçici DB kabulü, diğer broadcast API’leri ve KVKK süreçleri açık; WIP.

### 26 Kasım 2026 — Broadcast listeleme ve değişiklikte branch scope (WIP)

`broadcast_service` liste/`get` yolları aktörün atanmış şubelerindeki hedef-şube veya hedef-sınıf kayıtlarını seçer. Null branch + null class olan kurum-geneli işler şube-scoped kullanıcıya görünmez; tenant filtresi get üzerinden update/send/cancel ve delivery report job lookup’larına da uygulanır. Kurum sahibi/platform kapsamı korunur.

Yalnız `git diff --check` yapıldı; geçici DB testleri, çok şubeli generic notification UX’i ve canlı runtime yok. SCS360 `codex/source-sync-20261111` SHA `8af46648f30ba7af404f8e8119d26ddf2ea180e8` normal push/`ls-remote` ile doğrulandı. WIP; canlı veya KVKK kabulü değildir.

### 26 Kasım 2026 — Bildirim provider ve hata verisinin API'den azaltılması (WIP)

Ortak notification helper, sağlayıcı JSON yanıtından yalnız sınırlandırılmış HTTP durum/kısa kod, onaylı teslim durumları ve karakter/uzunluk kontrolünden geçen opak kimlikleri tutar. Başarısız gönderimde sağlayıcı gövdesi yerine sabit genel hata mesajı kullanılır. Worker yazma yolu ile outbox, iletişim teslim raporu, duyuru sonuçları ve bildirim detayının okuma yanıtları aynı filtreyi kullanır; eski DB satırlarından ham gövde/hata metni API'den tekrar sunulmaz.

Bu işlem eski DB/yedek/log içeriğini silmez. Yalnız `git diff --check` yapıldı; test/build/DB/provider/runtime doğrulanmadı. SCS360 `codex/source-sync-20261111` SHA `16fd01b035551cc7be856b16a8c40cd5a442d2e0` normal push/`ls-remote` ile doğrulandı. Güvenli izin-listesi davranışı, retry ve tenant regresyonları, eski kayıtların retention/silmesi, sağlayıcı sözleşmeleri ve KVKK süreçleri açık; WIP.

### 26 Kasım 2026 — Manuel bildirim gönderim endpointi (WIP)

Legacy `POST /api/notifications/send` artık IP bazında `5/minute` rate-limit uygular. Şube ataması olan aktör `branch_id` olarak sadece atanmış şubeyi verebilir; başlık (255), ileti (10.000), alıcı adedi (1–100), adres (255) ve ad (200) sınırlandırılır; subject/address CR/LF içeriği reddedilir. SCS360 `codex/source-sync-20261111` SHA `3f6cf3da93273f22f9ff207af309966d282e6713` normal push/`ls-remote` ile doğrulandı. Sadece statik diff kontrolü; test/build/provider/runtime yok.

Önemli açık risk: endpoint, adreslerin aynı tenant/branch içindeki kayıtlı veli/personel iletişim adresleri olduğunu kontrol etmiyor; `notification.write` yetkilisi hâlâ dış adrese serbest bildirim oluşturabilir. Canlı öncesi alıcıları veritabanı kaydı ve onay tercihleriyle eşleştir ya da bu legacy ucu kapat. Rate-limit, hukuki dayanak/izin veya KVKK kabulü değildir.

### 26 Kasım 2026 — Manuel bildirim dış alıcı engeli (WIP)

Legacy manuel gönderim endpointi, dışarıdan girilen e-posta/telefon adreslerinin kurum/şube içindeki kayıtlı iletişimlerle eşleşmesini zorunlu kılar. Veli tarafında `receive_notifications` kontrol edilir; personel kayıtlı şube scope'unda aranır. Kayıtlı iletişim adı esas alınır, normalizasyondan sonra tekrar adresler kaldırılır; açık şubedeki personel listesi kurum geneline genişlemez. Kod SHA `56d4dba1ce50eff716e7a8f68e7c593259717e69` push/`ls-remote` ile doğrulandı.

Yalnız statik `git diff --check`; test/build veya sağlayıcı gönderimi yapılmadı. Diğer iletişim/broadcast/ödeme uyumluluk uçları, kanal bazlı hukuki dayanak/rıza, veri retention ve silme, canlı HTTPS/proxy ayarı ve KVKK uyum değerlendirmesi kabul edilmedi. WIP; canlıya hazır veya KVKK uyumlu ilan edilemez. Sonraki somut iş diğer bildirim alıcı uçlarını denetlemek ve izole geçici DB regresyonlarıdır.

### 26 Kasım 2026 — Kuyruklanan manuel bildirim scope koruması (WIP)

`POST /api/notifications` recipient çözümlemesi tenant'a bağlandı. İstemciden kurum fallback'i kaldırıldı; explicit seçili kurum gerekli. Belirli şube, hem veli-öğrenci ilişki sorgusuna hem branch-aware staff scope'una uygulanır; çoklu şubeye atanmış aktör şubesiz kurum-geneli iş açamaz. Veli tercihi korunur, adresler tekilleştirilir ve iş boyutu 500 alıcı/10.000 karakter/5 istek-dk ile sınırlandırılır. Kaynak `2e82c25dd1f8db7f437aaddc50d5e4872897ac01` normal push/`ls-remote` ile doğrulandı.

Yalnız `git diff --check`; test, build, DB veya sağlayıcı runtime yapılmadı. Oluşan kuyruk işlerinde tenant/branch regressions ve planlanmış dispatch, ayrıca alternatif bildirim uçları ve kanal rızası incelemesi yapılmalı. Hukuki dayanak, aydınlatma, retention/silme, canlı altyapı ve KVKK uyumu kabul edilmedi; WIP, canlıya hazır ilan edilemez.

### 26 Kasım 2026 — Borç hatırlatma API'si abuse sınırı (WIP)

Gecikmiş borç hatırlatma POST'u IP başına 5/dk; body yalnız en çok 100 öğeli bir `debt_ids` listesi kabul eder. Duplicate UUID'ler tekilleştirilir, geçersiz ID 4xx validation hatasına çevrilir. Tenant/şube ve kayıtlı veli bildirimi kontrolleri değişmedi. SCS360 SHA `614323aee46b347a1725974f42c8634fc433837c` normal push/`ls-remote` doğrulandı.

Sadece `git diff --check`; test/build/send/provider runtime yok. İzole DB regresyonları, gerçek distributed rate-limit deposu, reverse-proxy IP güven zinciri, kanal rızası/hukuki dayanak, retention/silme ve canlı KVKK/siber güvenlik kabulü açık. WIP; canlıya hazır ilan edilemez.

### 26 Kasım 2026 — Notification branch picker/API kapsamı (WIP)

Web composer için yeni `GET /api/notifications/branch-options` yalnız aktif şube kimlik/adlarını seçili kurum ve kullanıcının atanmış şube kimlikleriyle sınırlar; permission `notification.write`. Frontend modal gerekli durumda branch seçimini zorunlu tutup seçimi `POST /api/notifications` payload'ına ekler; backend scope kontrolü ayrıca kalır. SCS360 SHA `8a0a6991aa5ac2862c32bb59763594c090a008b7` normal push/`ls-remote` doğrulandı. Yalnız `git diff --check`; React/API contract testleri ve canlı doğrulama yok. Sıradaki somut iş geçici DB ve frontend DTO regresyonları; KVKK/canlı kabul değildir.

### 26 Kasım 2026 — Bildirim branch payload null uyumu (WIP)

Frontend, opsiyonel branch seçiminin boş stringini API POST öncesi `null`'a çevirerek `UUID | null` backend DTO'suna uyar. SCS360 SHA `0dcfa5f23a42d6dd3c6d5f894abedbf6977dc799` normal push/`ls-remote` doğrulandı. Statik diff dışında test/build/API runtime yapılmadı; WIP.

### 26 Kasım 2026 — Makbuz ileti kuyruğu opt-in/rate-limit (WIP)

Makbuz paylaşım e-posta/SMS/WhatsApp API uçlarında mevcut generic bildirim tercihi kapalıysa veli recipient çözümlemesi reddeder; endpoint başına IP limit 10/dk. Kaynak `e69cccc95780cff11c15a599f2ba5c3da358ecf6` normal push/`ls-remote` ile doğrulandı.

Yalnız `git diff --check`; test, build, gerçek ileti veya provider çağrısı yok. `receive_notifications` tercihinin makbuz/finansal ileti için hukuki yeterliliği ayrıca veri sorumlusu tarafından değerlendirilmelidir; kanal bazlı izin/amaç, retention, provider sözleşmesi ve KVKK/canlı kabul açık. WIP.

### 26 Kasım 2026 — Finansal hatırlatma suistimal sınırı (WIP)

`POST /api/payments/finances/reminders/send` endpointi IP bazında 5/dk; body'deki borç kimlikleri 1–100 aralığına sınırlandı. `finance_compat_service` kayıtlı veli, seçili tenant/şube ve `receive_notifications` koşullarını korur. SCS360 SHA `0491db2dfbc472befc902d5e6bda530e45d7e3bb` normal push/`ls-remote` ile doğrulandı.

Sadece `git diff --check`; test/build/gerçek sağlayıcı gönderimi yok. Dağıtık rate limit, reverse-proxy IP güven zinciri, finansal bildirimler için kanal/amaç hukuki dayanağı, eski verilerin saklama/silme ve canlı KVKK/güvenlik kabulü açık. WIP.

### 26 Kasım 2026 — Broadcast send abuse azaltımı (WIP)

`POST /api/communications/broadcast-jobs` ve `.../{job_id}/send` endpointleri IP başına 5/dk ile sınırlandı; send service mevcut tenant/branch hedef, kayıtlı adres ve veli tercih kontrollerini sürdürür. Kod `ed27badba35691b58d8d4c2cf6f13ef80934f9af` normal push/`ls-remote` ile doğrulandı.

Yalnız `git diff --check`; test/build/gerçek provider yok. Paylaşılan limiter deposu, reverse proxy IP zinciri, yüksek alıcı sayısı davranışı, kanal rızası ve retention/silme kabulü açık. WIP, KVKK veya canlı hazırlık kararı değildir.

### 26 Kasım 2026 — Dış uç güvenlik yanıtı gözlemi (WIP)

Read-only HTTPS HEAD on `/` returned 200 with `Server: nginx/1.18.0 (Ubuntu)` and `X-Content-Type-Options: nosniff`; no HSTS, CSP, X-Frame-Options, Referrer-Policy, or Permissions-Policy appeared in this response. GET `/.well-known/security.txt` returned the SPA HTML rather than a security contact document. This is a single-path observation, not full TLS/runtime/KVKK acceptance. No credentials, messages, or state-changing requests were sent. Source branch SHA remained `b42384bfbf3d05bc7dd7669ef8ecc3906a711cc3`; no deploy occurred.

The publisher working tree still has uncommitted Nginx/rate-limit WIP that removes HSTS/upstream Server hiding and forces an in-memory limiter; it was not staged or pushed. Next: resolve that WIP and identify an approved security contact before preparing deployable headers/security.txt. WIP; live protection/KVKK not accepted.

Correction, later 26 November 2026: review found the local auth WIP also removed the Web HttpOnly cookie/CSRF endpoints and persisted bearer access/refresh tokens in local/session storage. Those local auth, dependency/middleware, Nginx, Redis config/example, and limiter source diffs were restored to the existing secure HEAD in the isolated checkout; nothing was deployed. Targeted isolated regressions then passed: backend `test_security_hardening.py` + `test_web_session_security.py` **27 PASS**; frontend auth-store/API-refresh/app **18 PASS**. The first backend run exposed stale test fixture setup because production now requires a dedicated organization-tax encryption key; synthetic test-only key fields were supplied and the same group passed. The first frontend app test seeded bearer state while the accepted web path is cookie-based; fixture was updated to the HttpOnly-cookie state and the three-file group passed. The current public site still lacks observed headers and valid `security.txt`; deployment and approved monitored contact remain external blockers. Authenticated shared Redis service, secret-manager/key rotation/backup, live origin checks, provider retention/legal-basis decisions and full KVKK operational acceptance remain open. This is WIP only.
Correction, later 26 November 2026: review found the local auth WIP also removed the Web HttpOnly cookie/CSRF endpoints and persisted bearer access/refresh tokens in local/session storage. Those local auth, dependency/middleware, Nginx, Redis config/example, and limiter source diffs were restored to the existing secure HEAD in the isolated checkout; nothing was deployed. Targeted isolated regressions then passed: backend `test_security_hardening.py` + `test_web_session_security.py` **27 PASS**; frontend auth-store/API-refresh/app **18 PASS**. The first backend run exposed stale test fixture setup because production now requires a dedicated organization-tax encryption key; synthetic test-only key fields were supplied and the same group passed. The first frontend app test seeded bearer state while the accepted web path is cookie-based; fixture was updated to the HttpOnly-cookie state and the three-file group passed. The current public site still lacks observed headers and valid `security.txt`; deployment and approved monitored contact remain external blockers. Authenticated shared Redis service, secret-manager/key rotation/backup, live origin checks, provider retention/legal-basis decisions and full KVKK operational acceptance remain open. Test checkpoint SHA `84c8db9788a3f262fb2b57e3df12c578a71d29a9` was pushed and verified. This is WIP only.

### 26 Nov 2026 — Spreadsheet import/export error and tenant bounds (WIP)

The legacy student spreadsheet import now reads only up to the configured upload limit plus one byte, caps rows at 5,000, and binds active class/branch records to the selected organization and the actor's assigned branches when present. Each row uses a savepoint. Parse and processing errors no longer expose raw exception text or student numbers in failure responses. The shared import parser and chatbot dataset export also return generic errors. Source checkpoint `5ff948a3c02f01fd94cd8166132cc41fc62c4e4b` was pushed normally and verified with `ls-remote`.

Only `git diff --check` was run; no tests/build/database runtime. Temporary-DB tenant/branch/savepoint regressions, malicious workbook testing, special-category health data purpose/access/retention review, and live/KVKK acceptance remain open.

The `.xlsx` path also checks ZIP metadata before pandas parsing: no more than 1,024 members and no more than 64 MiB total uncompressed content. Oversized archives are rejected; malformed archives receive a generic client error. Source checkpoint `041dad12cb04e67514bdc8bc3f2cc925f79977a8` was pushed normally and verified with `ls-remote`. This is an application bound, not proof against every parser/resource-exhaustion case; malicious-file and concurrent-upload tests remain open.

### 26 Nov 2026 — Safe external meeting links (WIP)

Frontend only renders an appointment meeting link when it parses as an absolute HTTPS URL without embedded user information. The new-tab link sets `noopener noreferrer` and `no-referrer`; invalid or non-HTTPS values are not rendered as links. Source checkpoint `31afdcc12754efd94a945c691bd512ea7e926205` was pushed normally and verified with `ls-remote`. No tests/build/API runtime were run; WIP.

Static review also found the appointment create form is not aligned with the backend DTO and contains fixed example identity fields; the status action uses `PATCH` while the backend route is `PUT /{id}/status`. This was not changed in this checkpoint. Align the UI with tenant-scoped student/teacher/time-slot options before accepting the workflow; do not treat it as verified security or feature behavior.

Correction: the mounted route already used the DTO-aligned communications appointment page; the fixed example/payload mismatch was in an unmounted duplicate under operations. That duplicate now re-exports the mounted page, and its status action uses the backend's `PUT` method. Source checkpoint `6723edbf14bce088ba1ca800c6c8a7e4051bb6f7` was pushed normally. Existing status assertions were aligned but not run. Review remains open for non-parent create semantics (`parent_id` is derived from the acting user), role behavior, and isolated verification.
# TCKN/VKN at-rest koruması — 26 Kasım 2026 WIP

Kurum vergi kimlik numarası ORM'de açık metin kolon yerine Fernet ciphertext olarak saklanır; arama/tekrar kontrolü yalnız dedicated encryption key'den domain-separated HMAC ile yapılır. HMAC fingerprint takma kimliktir, anonimleştirme değildir ve gizli anahtarla korunmalıdır. `ORGANIZATION_TAX_NUMBER_ENCRYPTION_KEY` production/staging başlangıcında zorunludur ve JWT, kurum ödeme veya SaaS ödeme anahtarıyla aynı olamaz. Migration `041` anahtar gerektirdiği için online çalıştırılmalıdır; duplicate fingerprint varsa işlem durur. Migration downgrade'ı bilerek reddeder. Kod commit `3113ded0067087676b8ce3b4a1d8e2935e1ddcd6` `codex/source-sync-20261111` dalında; migration ve runtime kabulü açık.

Bu koruma eski dump/yedekleri, logları, PDF/receipt kayıtlarını veya ödeme sağlayıcısına hukuki dayanağa göre yapılan aktarımı geriye dönük temizlemez. Canlı geçiş için secret manager/erişim ve anahtar kurtarma-rotasyon prosedürü, şifreli yedek/geri dönüş planı, eski plaintext yedeklerin retention kararı, makbuz/finans çıktılarının kapsamı ve veri sorumlusu onayı gerekir. Test, build veya migration çalıştırılmadı; WIP ve KVKK/hukuki uygunluk kanıtı değildir.

## Checkout kimlik alanı maskesi — 26 Kasım 2026 WIP

Web okul ödeme formu TCKN/pasaport değerini varsayılan maskeler, göster/gizle düğmesini sunar ve `autocomplete="off"` kullanır. Değer işlem hazırlanana kadar form/React belleğindedir ve gerekli ödeme isteğiyle sunucuya/provider'a gider; bu maske şifreleme veya aktarımın hukuki dayanak/onay kanıtı değildir. Yalnız `git diff --check`, UI/API testi ve provider runtime yok. Kaynak SHA `da315d1e336bac6f4d05269ea842600b56379e1b` normal push/`ls-remote` ile doğrulandı. Canlı kabul açık.

## Kurum vergi numarasına erişim izi — 26 Kasım 2026 WIP

Organization list response'ları TCKN/VKN içermez. Tekil detayda yalnız platform yönetimi/aktif owner rolü tam değeri alır; gerçek okuma, değeri içermeyen `ORGANIZATION_TAX_IDENTIFIER_READ` audit olayı yazar. Genel `org.write` tek başına mevcut değeri göstermez; boş form alanı update payload'ından çıkarılarak değer silinmeden korunur. API, rol ve UI regresyonları çalıştırılmadı; audit retention/erişim ilkesi ve canlı kabul açık. Kod commit `af0671007f4106e7b11dee5a23522e07813febcd` normal push/`ls-remote` ile doğrulandı.

## SaaS üyelik checkout kimlik alanı — 26 Kasım 2026 WIP

SaaS abonelik ödeme formundaki kimlik/vergi numarası artık varsayılan maskelenir; kullanıcı erişilebilir düğmeyle geçici olarak gösterebilir. `autocomplete`, `autocapitalize` ve `spellCheck` kapalıdır. Bu sunum önlemidir; verinin React/DOM belleğinde bulunmasını, backend'e/ödeme sağlayıcısına aktarılmasını veya sağlayıcıdaki saklamayı engellemez. Kodda yeni bir kalıcı kopya oluşturulmadı. Yalnız `git diff --check`; UI/API/provider/build doğrulaması yok. Değişiklik commit/push SHA'sı çalışma kaydında tutulur. KVKK amacı/dayanak, TCKN'siz alternatif, sağlayıcı sözleşmesi/retention ve canlı kabul açık.

## Beklenmeyen backend hatalarında log minimizasyonu — 26 Kasım 2026 WIP

Global 500 hata yolunda traceback ve exception metni yerine yalnız hata sınıfı, path ve request ID loglanır. SQL/provider exception metinleri hassas alan veya sağlayıcı payload parçaları içerebileceğinden bu log minimizasyonu riski azaltır; log platformu erişimi/retention'ı, APM ve diğer logger'lar ayrıca incelenmelidir. Test çalıştırılmadı; WIP.

### 26 Kasım 2026 — İzole güvenlik regresyonları ve canlı gözlem (WIP)

Geçici/izole test sonuçları: backend error/log + tax identifier unit **7 PASS**; organization/branch/subscription regression **20 PASS, 17 SKIP**; tax identifier list/detail role+audit test **1 PASS, 1 SKIP**; frontend SaaS checkout **4 PASS**. No production database, provider, message, payment, or device was used. The SlowAPI payment reminder endpoint now declares its `Request` argument, and the subscription test checks for the `no-store` directive without assuming a single Cache-Control serialization.

Read-only public check remains HTTP 200 with an exposed `nginx/1.18.0 (Ubuntu)` Server header and only `X-Content-Type-Options: nosniff` among the checked security headers; HSTS/CSP/frame/referrer/permissions were not observed. `/.well-known/security.txt` still serves SPA HTML, not a security contact record. No deploy was made. The approved monitored security contact is unknown, so no contact was fabricated. Unstaged auth/CSRF, Nginx, and limiter WIP remains excluded; specifically the auth WIP's local/session storage token path needs security review before acceptance. Remote starting SHA `802401cbc02f0e16fec314c44dbb971d169d1282`; test checkpoint `93fff979ef5cad2864ffc0ad9f77a5055601fffd` was pushed and verified. This is WIP only, not a live-readiness or KVKK-compliance determination.

### 26 Kasım 2026 — Yapılandırılmış HTTP hata ayrıntılarında veri minimizasyonu (WIP)

Özel/FastAPI HTTP hata ayrıntısı string değilse API artık nesne/sağlayıcı gövdesini yanıt içinde serileştirmez; genel hata metni döndürür. Sabit, metinsel HTTP hata mesajları mevcut istemci uyumluluğu için korunur. TCKN sentineli içeren yapılandırılmış hata testi ve metin uyumluluk testi dahil backend/tests/unit/test_response_errors.py 6 PASS. Kaynak SHA fc454354fcba46a2e1ace7008be7579ae27abe5a normal push/ls-remote ile doğrulandı. Bu sınırlı filtre serbest metin hatalarının PII içermediğini kanıtlamaz; sağlayıcı/hata işleme incelemesi ve tüm log/telemetri retention kontrolü açık kalır.

### 26 Kasım 2026 — Hata metinlerinde TCKN deseni maskeleme (WIP)

API hata işleyicileri string mesajların içindeki kesintisiz 11 haneli sayı dizilerini ve yapılandırılmış AppException error alanlarındaki aynı dizileri [gizlendi] biçiminde maskeler; nesne biçimli HTTPException detail zaten genel mesaja indirgenir. test_response_errors.py 7 PASS. Code SHA 260ef123963351300b1d5eb123604c08643ce3b7 normal push/ls-remote ile doğrulandı. Bu yalnız biçimsel bir hata-yanıtı filtresidir; aralıklı/formatlı kimlikler, diğer kişisel veri, serbest metin log/telemetri ve sağlayıcı payload'ları ayrıca denetlenmelidir.

### Frontend geliştirme tanısında TCKN azaltımı (WIP)

Development-only reportClientError artık console.error öncesi context ve message içindeki kesintisiz 11 haneli dizileri maskeler; Axios header/response gövdesi yazılmama davranışı korunur. diagnostics.test.ts 2 PASS. Code SHA 57bb398cc0be970e2f8afd3ab09e351987b628ee normal push/ls-remote doğrulandı. Bu yalnız frontend geliştirme konsolunu kapsar; production telemetry SDK, sunucu logları ve formatlı TCKN ayrıca denetlenmelidir.

### 26 Kasım 2026 — Hata tanısında biçimli TCKN maskeleme (WIP)

Backend hata yanıtı filtresi ve frontend geliştirme tanısı artık kesintisiz, boşluk veya tire ile ayrılmış 11 haneli sayı desenlerini `[gizlendi]` olarak maskeler. Hedefli geçici regresyonlar: `test_response_errors.py` 7 PASS; `diagnostics.test.ts` 2 PASS. Kod `f2cb5d4d55c1b5636ed63e01116ca8b72e02532f` normal push ve `ls-remote` ile doğrulandı. Bu desen filtresi diğer kişisel veriyi, farklı biçimleri, production telemetry/APM'yi, diğer logları veya provider payload'larını kapsamaz; genel PII güvenliği ya da KVKK/live kabulü değildir. Gerçek TCKN/veritabanı/sağlayıcı kullanılmadı.

### 26 Kasım 2026 — SQL debug parametrelerini gizleme (WIP)

SQLAlchemy motoru `hide_parameters=True` kullanıyor; development ortamında statement echo açık kalsa da bağlı değerler loga yazılmaz. `backend/tests/unit/test_security_hardening.py`: **24 PASS**. Kod SHA `525667eef329d5d5ede988d5b818ab51d064acb7` normal push/`ls-remote` ile doğrulandı. Bu koruma uygulama/APM/provider loglarını veya başka veri çıkışlarını kapsamaz; production/KVKK kabulü değildir.

### 26 Kasım 2026 — Noktalı TCKN hata metni filtresi (WIP)

Backend hata yanıtı ve frontend development diagnostic filtresi, boşluk/tire biçimlerine ek olarak nokta ile gruplandırılmış 11 haneli dizileri de maskeler. Hedefli regresyonlar: backend `test_response_errors.py` 7 PASS; frontend `diagnostics.test.ts` 2 PASS. Kod SHA `65ca3da993e76c7840245b4724541fb885d9049a` normal push/`ls-remote` ile doğrulandı. Farklı kimlik yazımları, genel PII, production telemetry/APM, diğer loglar ve provider payload'ları kapsam dışıdır; WIP, KVKK veya canlı kabulü değildir.

### 26 Kasım 2026 — Güvenli kurum yanıt DTO'su (WIP)

OrganizationResponse artık create/input şemasından türemiyor ve TCKN/VKN alanı içermez; genel response DTO'suyla yanlışlıkla açık kimlik serileştirme yolu daraltıldı. test_security_hardening.py: **25 PASS**. Kod SHA `d6b39237963b8ff80e3f3bd87502ca169f9a6440` normal push/`ls-remote` ile doğrulandı. Canlı API'nin tüm response'ları, diğer PII alanları, retention ve KVKK/hukuki kabulü kapsam dışıdır.

### 26 Kasım 2026 — Tekrar salt okunur canlı başlık kontrolü (WIP)

HTTPS HEAD `https://scs360.com.tr/` 200 yanıtladı; gözlenen başlıklarda `Server: nginx/1.18.0 (Ubuntu)` ve `X-Content-Type-Options: nosniff` vardı. Bu yanıt gözleminde HSTS, CSP, X-Frame-Options, Referrer-Policy veya Permissions-Policy görünmedi. GET `/.well-known/security.txt` yine SPA HTML döndürdü; onaylı izlenen güvenlik iletişim adresi mevcut değil/sağlanmadı. Salt okunur kontrol, yapılandırma/deploy yapılmadı. Bu tek uç nokta gözlemi tam TLS/site kabulü değildir. Uygulanan kaynak başlıklarını production'da doğrulama ve gerçek security.txt yayınlama dış dağıtım/iletişim sahibi bekliyor; canlı ve KVKK kabulü açık.

### 26 Kasım 2026 — Public readiness yanıtı veri minimizasyonu (WIP)

`/api/ready` yanıtı artık `database: connected` bileşen bilgisini döndürmez; readiness sonucu genel kalır. `test_security_hardening.py`: **26 PASS**; yeni test sahte DB oturumu kullanır. Kod SHA `f4d9946443221e34e2f039aab6d8f43e62b8474a` remote dalda doğrulandı. Bu kod production'a deploy edilmedi; dış Nginx/HTTPS ve security.txt canlı açığı sürüyor. WIP/KVKK kabulü değildir.

### 26 Kasım 2026 — Kurum oluştururken TCKN çözümlemesini atlama (WIP)

Audit olayında kimlik numarasının yalnız var olup olmadığını belirtmek için yeni yazılmış şifreli değeri tekrar çözme kaldırıldı; istek DTO'sundaki presence kontrolü yeterli. Regresyon, kurum oluşturma sırasında Organization.tax_number getter'ını bilerek hata verecek şekilde monkeypatch edip endpoint'in buna başvurmadığını doğruluyor. Geçici test: **1 PASS, 1 PostgreSQL varyantı SKIP**. Kod `7a68b6feaeb142990a70d2a841d429d0263f3a8c`, test `d8e219da4827f78ec3e6497fb27fd994621fb92b` normal push/`ls-remote` ile doğrulandı. Bu, diğer TCKN okuma yolları, migration/yedek/anahtar ve KVKK kabulünü kapsamaz.

### 26 Kasım 2026 — Boş şube atamalarında kapalı varsayılan (WIP)

- Şube ataması olmayan sıradan hesaplarda boş `branch_ids` artık tüm şubeleri açmıyor. ORM tenant guard, repository kapsamı ve doğrudan dal kontrolü aynı ilkeyi uyguluyor. Root için kurum çalışma alanı seçimi ve `owner` açıkça kurum geneli kalıyor; veli/öğretmen bağlamı yalnız erişilebilir öğrenci ilişkilerinin şubelerine daraltılıyor.
- Hedefli `test_branch_isolation.py` + `test_permission_contract.py`: **9 PASS**, gerçek DB/sağlayıcı yok. SCS360 `codex/source-sync-20261111` kod SHA `22a45fa759ac498f769f59b426fc6b4b80ec5ef4` normal push ve `ls-remote` ile doğrulandı. Sonraki somut iş: Core SQL kullanan eski uçlarda boş atama dal kapsamını ayrıca tarayıp ilgili regresyonları eklemek; bu checkpoint tüm rotaların kabulü değildir.
- WIP: Nginx/Docker/TLS/Redis runtime, üretim logları, yedek/retention ve bağımsız KVKK/hukuk/operasyon kabulü halen açık. Canlıya hazır veya KVKK uyumlu ilan edilmez.

### 26 Kasım 2026 — Şubesiz Core rapor erişimi kapatıldı (WIP)

- `org_admin`, `owner` ve Root'un açık kurum workspace'i kurum geneli şube kapsamını koruyor; `branch_manager` boş atamada tüm şubeye açılmıyor. Şubesiz normal kullanıcının branchless toplu ileti alıcı raporu boş dönüyor; kullanıcı-şube Core sorgusu da yetkili dal kümesini uyguluyor. Veli/öğretmen ilişki kapsamı önceki checkpoint'teki erişilebilir öğrenci dallarına bağlı.
- İzole SQLite hedefli küme `test_branch_isolation.py`, `test_permission_contract.py`, `test_broadcast_outbox.py`: **15 PASS, 5 PostgreSQL varyantı SKIP**; gerçek sağlayıcı/üretim ortamı yok. Kod SHA `90a689e028032f7beba87b7f5ff7e8577e1a0d6f` normal push/`ls-remote` ile doğrulandı.
- Sıradaki somut iş: Core SQL kullanan diğer API yollarını şube kapsamı açısından taramak; tüm uygulama/kabul kapsamı tamamlanmadı. WIP, KVKK veya canlı kabulü değildir.

### 26 Kasım 2026 — Şubesiz kart/cihaz/içe aktarma uçları reddediliyor (WIP)

- Kart numarası, RFID kartı, cihaz ve veri içe aktarma router'larına ortak `require_assigned_branch` dependency eklendi. `owner`, `org_admin`, açık Root workspace ve süper yönetici korunuyor; şubesi olmayan sıradan hesaplar bu dal-bağımlı API'lere giremiyor.
- Geçici SQLite: `test_branchless_staff_cannot_open_device_configuration` **1 PASS**; `test_branch_isolation.py` + branch lifecycle + student-number import hedef kümesi **12 PASS, 5 PostgreSQL varyantı SKIP**. Canlı DB/cihaz/provider kullanılmadı. Kod SHA `c2787481d8bd4968a02785d0980f6b4f04775bcf` normal push/`ls-remote` ile doğrulandı.
- Sonraki somut iş: diğer özel Core sorgularında aynı boş-scope varsayımını uçtan uca taramak ve branch-bound read/write kabulünü genişletmek. Bu WIP, tüm uçların kabulü veya KVKK/canlı hazır beyanı değildir.

### 26 Kasım 2026 — Duyuru/bildirim alıcı kapsamı daraltıldı (WIP)

Atanmamış sıradan personel, kurum geneli duyuru/bildirim oluşturamaz veya legacy branchless kuyruk ve alıcı adreslerini okuyamaz; detay, sonuç, tekrar deneme ve silme uçları da dal kapsamına bağlıdır. Kurum yöneticisi, kurum sahibi ve açık Root workspace kurum-geneli erişimi korur. SQLite test sonucu 3 PASS, 3 PostgreSQL varyantı SKIP; provider gönderimi kapalıydı. Kod SHA cc4bb12f03c2b79f11b6ed63ca6df1d165678c8f. Diğer özel SQL yolları, production, TCKN veri yaşam döngüsü ve KVKK/hukuk kabulü halen açık.


### 26 Kasım 2026 — Outbox alıcı geçmişinin dal kapsamı (WIP)

Sıradan personel ve dal/ilişki kapsamındaki kullanıcılar artık kurum geneli branchless outbox job kayıtlarının alıcı adreslerini göremez, tekrar kuyruğa alamaz veya silemez. Kurum-geneli yetki korunur. İzole SQLite sonucu: 2 PASS, 2 PostgreSQL varyantı SKIP. Kod SHA 7004fe20c2fbe118e8d60348221d56c6e4bf5777. Canlı bildirim/provider ve KVKK/hukuk/işletim kabulü yapılmadı.

### 26 Kasım 2026 — Rapor verisi tenant dalına sınırlandı (WIP)

Dashboard ve rapor endpointlerinde sıradan/ilişki kapsamlı hesapların boş branch ataması artık kurum geneli öğrenci, finans ve şube metriklerine eriştirmiyor. Rota tarafından belirlenmiş private,no-store indirme başlıkları merkezi middleware'de korunuyor. Hedefli geçici SQLite testleri 42 PASS, 16 PostgreSQL varyantı SKIP. Kod SHA 5ae0136c758a7b9652addc68114e08c7ee20fee8. İç SQL taraması ve canlı/bağımsız KVKK kabulü devam ediyor.


## 26 Kasım 2026 — API yanıt CSP kapsamı (WIP)

FastAPI `SecurityHeadersMiddleware` şimdi `/api/` yanıtlarına ve CSRF reddi yanıtlarına `default-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'none'; object-src 'none'` gönderir. Bu, JSON/API yüzeyinde tarayıcı içeriği çalıştırmayı kapatan savunma katmanıdır; frontend CSP ve public edge Nginx yapılandırmasının yerini almaz. Bu değişiklik için test/build çalıştırılmadı ve canlı alan adı tekrar ölçülmedi. Daha önce kaydedilen canlı gözlemde güvenlik başlıkları görünmüyordu ve `security.txt` SPA HTML dönüyordu. Onaylı güvenlik iletişim adresi olmadan `security.txt` uydurulmayacak; edge sunucu başlıklarının gerçek dağıtımı ayrıca doğrulanmalı. Bu WIP, güvenlik garantisi veya KVKK uyum beyanı değildir.


## 26 Kasım 2026 — TCKN reveal için parola yeniden doğrulaması (WIP)

`/api/organizations/{id}/tax-identifier/reveal` owner/platform yetkisi ve hız sınırına ek olarak isteği yapan kullanıcının güncel parolasını doğrular. Pydantic şeması ek alanları reddeder. Web parolayı type=password alanında alır, bu işlemin body’siyle gönderir, istek tamamlanınca alanı temizler; pencere kapatılınca bekleyen fetch'i iptal eder. Audit kaydı yalnız görüntüleme olayı/amaç/değer varlığı tutar, parola ve numarayı içermez. Hedefli geçici SQLite backend entegrasyon testi **1 PASS, 1 PostgreSQL varyantı SKIP**; frontend Vitest **1 PASS, 4 hedef dışı SKIP**. Build ve canlı kontrol yapılmadı; değişiklik WIP'tir ve eski istemcilerin request body uyumluluğu doğrulanmadı. Parola yeniden doğrulaması çalınmış/aktif oturum riskini azaltır, XSS veya istemci belleği riskini tamamen kaldırmaz.


## 27 Kasım 2026 — API CSP regresyon testleri (WIP)

`test_security_hardening.py` içindeki başarı yanıtı ve cookie-CSRF ret kontrolleri artık CSP header değerini doğrular; hedefli çalıştırma **2 PASS**. Test istemcisi geçici/in-process olup frontend Nginx, public ingress, TLS veya canlı alan adını doğrulamaz. Canlı tarayıcı başlıkları, security.txt iletişim kaydı, KVKK/operasyon ve bağımsız güvenlik kabulü açık.


## 27 Kasım 2026 — Legacy invoice PDF TCKN varsayılanı (WIP)

`PDFService.generate_invoice` içinde genel kurum sözlüğünden TCKN/VKN yazan satır kaldırıldı; sahte/denetimsiz bağlamla belgeye eklenmez. Hedefli bellek içi sentetik PDF testi **1 PASS**. Kaynak taramasında bu helper için kayıtlı API çağrısı bulunmadı. Gerçek e-belge/fiş gerekliliği, ilgili hukuki amaç ve onaylı audited akış belirlenmeden kimlik numarası tekrar eklenmemelidir. Canlı belge/provider/KVKK kabulü yapılmadı.

## 29 Kasım 2026 — Excel kayıt verisi ve Nginx (WIP)

Öğrenci Excel export yalnız roster alanlarını sorgular. Sağlık notu ve eski sağlık sütunları Excel çıktısına alınmaz. Kurum, şube ve erişilebilir öğrenci sınırı uygulanır. İçe aktarma, bilinen sağlık sütunlarını yazmadan reddeder. Geçici SQLite üzerinde iki hedefli API testi geçti. PostgreSQL ve eski XLS biçimi açık.

Web ve giriş Nginx yapılandırmaları API için ayrı CSP üretir. `/.well-known/security.txt` özel konumu, dosya yoksa 404 döndürür ve varsa düz metin sunar. Altı kaynak kontrolü ve Nginx 1.30.8 ile yerel loopback HTTP kontrolleri geçti. Linux container, canlı TLS ve onaylı güvenlik iletişimi açık.

TCKN için işlem başına veri ihtiyacını ve daha az veri kullanan seçenekleri belirleme referansı [KVKK Kurumu T.C. kimlik numaraları rehberi](https://www.kvkk.gov.tr/Icerik/7798/Turkiye-Cumhuriyeti-Kimlik-Numaralarinin-Islenmesi-Hakkinda-Rehber). TCKN kullanım amaçları, hukuki dayanaklar, saklama ve silme, sağlayıcıyla aktarım ve şifreli yedek geri yükleme kabulü açık.

## 29 Kasım 2026 — Ortak CSV/XLSX ayrıştırma ve Web sonuçları (WIP)

Ortak içe aktarma yolu uzantıya göre okuyucu seçer, satır ve arşiv sınırlarını uygular. Öğrenci kayıtlarında bilinen sağlık sütunları kayıt öncesinde reddedilir. Web bileşeni ham satır hata içeriği yerine kayıt ve hata sayılarını gösterir. Öğrenci şablonu API'nin işlediği alanlarla sınırlıdır. Hedefli kontroller iki geçici SQLite API testi ve üç Vitest testi olarak geçti. PostgreSQL, eski XLS ve tam TypeScript kabulü açık.

## 29 Kasım 2026 — Makbuz ve erişim kayıtlarında veri minimizasyonu (WIP)

Genel Web makbuzları kurum TCKN/VKN alanını işleme ve görüntüleme kapsamından çıkarır. Makbuz DTO'su öğrenci önizlemesi için yeterli olduğundan profil isteği kaldırıldı. API uygulama kayıtlarında rota şablonu tutulur. Uygulama başlangıcında Uvicorn ham erişim kaydı kapalıdır. İki Nginx erişim logu URL, sorgu ve referrer yerine yöntem, durum, süre, istek kimliği ve bağlantı IP'sini yazar. Geçici ve sentetik kontroller geçti. Üretim Nginx hata logu, dış proxy/WAF, APM ve erişim kayıtlarının saklama süresi ile erişim yetkisi doğrulanmadı.

## 29 Kasım 2026 — TCKN/VKN yaşam döngüsü ve KVKK kabulü (WIP)

Kurum kaydında TCKN/VKN kaldırıldığında iki depolama alanı temizlenir. Denetim olayında değer, şifreli kopya ve parmak izi bulunmaz. Aktör, kapsam ve zaman izlenebilir. İşlem uygulama kaydıyla sınırlıdır. Yedek, replika, dosya, log veya sağlayıcı kopyaları ayrı doğrulanır.

| Kontrol | Üretim kabulünde gereken kanıt |
| --- | --- |
| KVKK md. 4–6, veri ihtiyacı ve işleme şartı | Kurum kimlik numarası, SaaS ödeme formundaki alıcı numarası, öğrenci ve sağlık alanları için ayrı amaç, işleme şartı ve minimum alan listesi. TCKN yerine kullanılabilen yöntemler, veri sorumlusu ve veri işleyenin rolü ve onay kaydı. |
| KVKK md. 7 ve İmha Yönetmeliği | TCKN tutma gerekçesi ve süresi, ilgili kayıt ortamları, işleme şartları sona erince işlem kararı, yedek ve sağlayıcı kopyaları ile geri yükleme sonrası kontrol. İmha işlemi kayıtlarına en az üç yıllık saklama uygulanır. Bu süre TCKN alanının saklama süresini belirlemez. |
| KVKK md. 8–9, aktarım | Gerçek alıcı sağlayıcı, gönderilen alanlar, aktarım amacı ve dayanak, saklama ve silme sözleşmesi, alıcı yurt dışındaysa ilgili aktarım koşulları. |
| KVKK md. 10–13, aydınlatma, haklar ve güvenlik | Onaylı aydınlatma metni ve doğrulanmış başvuru kanalı. İlgili kişi talebinde kimlik ve yetki kontrolü. APM ve güvenlik kayıtlarına erişim, süre ve silme kanıtı. İhlal planı kapsamında öğrenme zamanı ve Kurula bildirim tatbikatı. |

İşleme dayanakları, süreler ve iletişim kanalı veri sorumlusu tarafından süreç bazında onaylanır. Canlı KVKK kabulü açık. [6698 sayılı Kanun](https://www.kvkk.gov.tr/Icerik/6649/Personal-Data-Protection-Law), [İmha Yönetmeliği](https://www.kvkk.gov.tr/Icerik/5441/KISISEL-VERILERIN-SILINMESI-YOK-EDILMESI-VEYA-ANONIM-HALE-GETIRILMESI-HAKKINDA-YONETMELIK), [T.C. Kimlik Numarası Rehberi](https://www.kvkk.gov.tr/Icerik/7798/Turkiye-Cumhuriyeti-Kimlik-Numaralarinin-Islenmesi-Hakkinda-Rehber) ve [İhlal Bildirimi Kararı](https://www.kvkk.gov.tr/Icerik/5362/Veri-Ihlali-Bildirimi).

### 29 Kasım 2026 — Uvicorn ve parola sıfırlama gizliliği (WIP)

- Uvicorn, uygulamanın güvenli 500 yanıtından sonra yeniden yükselen ASGI hatasının ayrıntılarını loglamaz. Başlatma ve kapatma kayıtları korunur. Kod `7bf7cdf90cf395598254fc711a8e470accdf4281`. Hedefli birim 1 PASS. Ayrı yerel Uvicorn HTTP 500 ve log kontrolü PASS.
- Parola sıfırlama bağlantısı iş başarıyla tamamlandığında gönderim gövdesinden temizlenir. Başarısız deneme geçerli yeniden deneme gövdesini korur. Kod `5dbfa1e5e8a3c11d5cc2e9d7d19adfc4b7c19b14`. Sahte sağlayıcı ve geçici SQLite/PostgreSQL 18: 2 PASS. Önceden gönderilmiş kayıtlar, bekleyen veya süresi dolmuş işler ve yedekler ayrı kabul gerektirir.
- Sıradaki iş parola sıfırlama kuyruğunda süresi dolmuş bağlantılar için güvenli temizlik ve tekrar deneme kurallarını doğrulamak. Dış proxy, Nginx hata kayıtları, APM ve canlı KVKK kabulü açık.

### 29 Kasım 2026 — Mobil bildirim ve tanı gizliliği (WIP)

- Native Android `02b2a1f31adbafd930813f97faeb122584c77971`. FCM cihaz jetonu ve mesaj gövdesi uygulama loglarına yazılmaz. Yerel bildirim, kilit ekranı için genel önizleme kullanır. Uygulama içi ayrıntı ve tıklama yönü korunur. Oturum profili ve FCM ayarları bulut yedeği ve cihaz aktarımı dışında tutulur.
- Kotlin app/test derlemesi ve hedefli Robolectric 1 PASS. Altı kanalın gizlilik ayarı, genel önizleme ve hedef ekrana giden PendingIntent doğrulandı. Fiziksel cihazda mevcut kanal ve kullanıcı ayarlarıyla, canlı FCM gönderimiyle ve APK kabulüyle doğrulama açık.
- Expo `27f997fae50fd29b62c5d59c5f5ba90f33ae0c53`. Öğrenci/sınıf yanıt ve ham oturum hatası logları kaldırıldı. Tanı kaydı yöntem, durum, saat ve bilinen sabit uç adıyla sınırlı. İzole Node testi 2 PASS. Expo tam build ve cihaz doğrulaması açık.
- SCS360Mobile `codex/source-sync-20261111` uzak SHA `02b2a1f31adbafd930813f97faeb122584c77971` doğrulandı. Sıradaki iç iş süresi dolmuş parola sıfırlama işinin gövdesini temizleme ve tekrar kuyruğa alınmasını güvenli biçimde engelleme. Canlı ingress ve KVKK kabulü açık.

### 29 Kasım 2026 — Süresi geçmiş parola sıfırlama bağlantıları (WIP)

`946d9b212873a87e5fce4b031cb0bfb2072a5034` yeni jeton ve kuyruk işinde aynı oluşturulma anını kullanır. Bekleyen parola sıfırlama işi bir saat dolduğunda yeniden deneme zamanı ötelenmiş olsa bile gönderilmeden iptal edilir, bağlantı gövdesi temizlenir ve kuyruk kilidi bırakılır. İki elle yeniden deneme ucu da süresi geçmiş veya temizlenmiş bağlantıyı reddeder. Geçerli bağlantının gönderimi ve geçici hatada yeniden denenmesi korunur. Sahte sağlayıcı ve ayrı geçici SQLite/PostgreSQL 18 ile 4 PASS. Canlı veri veya e-posta kullanılmadı.

Sıradaki iç iş eski FAILED/SENT kayıtlarında kalmış parola sıfırlama gövdeleri için sınırlı, kilit güvenli temizlik tasarımı ve geçici DB testi. Yedek, sağlayıcı saklama politikası ve canlı kabul açık.

### 6 Aralık 2026 — ImmuniWeb web taraması bulguları (WIP)

Ekli ImmuniWeb raporundaki React sürüm uyarısı için frontend `react` ve `react-dom` bağımlılıkları 19.3.1 sürümüne sabitlendi. CSP her iki Nginx katmanında aynı-kaynak font/stil ve çerçeve kaynaklarına daraltıldı. Uygulama fontları yerel paketlerden sunuluyor; iyzico ödeme sayfası bağlantı olarak yeni sekmede açılıyor, uygulama içine üçüncü taraf iframe yüklenmiyor. Bu nedenle dış font ve ödeme iframe izinleri kaldırıldı. Nginx yapılandırmalarında HSTS, CSP, çerçeve engeli, Referrer-Policy, Permissions-Policy, `server_tokens off`, `nosniff` ve upstream sürüm başlıklarını gizleme zaten kaynakta bulunuyor.

Güncel npm advisory verisi, `cross-spawn` 7.1.0 override'ını yüksek önem dereceli Windows komut enjeksiyonu aralığında gösterdi; override 7.1.1'e yükseltildi. Değişiklikten sonra frontend dependency graph için `npm audit` **0 bilinen zafiyet** bildirdi. Bu sonuç yalnız denetim anındaki npm advisory verisi ve frontend bağımlılık ağacını kapsar; build/uygulama testinin veya başka bileşenlerin güvenlik kabulü değildir. CORS için raporda listelenen isteğe bağlı `Access-Control-Allow-Origin` başlığı wildcard olarak eklenmedi; API'nin mevcut izinli-origin allowlist'i korunuyor.

Bu kaynak düzeltmeleri raporun canlı alan adı ölçümünü değiştirdiğini kanıtlamaz: Compose Nginx yalnız HTTP/80 dinler ve TLS sonlandırma bu depoda tanımlı değildir. Compose edge imajı da aynı repoda kullanılan Nginx 1.30.8 Alpine digest'ine sabitlendi; raporun canlıda gözlediği nginx/1.18.0, eksik başlıklar ve HTTP/1.1 gerçek HTTPS ingress/TLS proxy üzerinden ayrıca yeniden kontrol edilmelidir. WAF/PCI DSS 6.4 kontrolü ve DNSSEC DNS sağlayıcısı/zone üzerinde yapılır; kaynak kodda WAF veya DNS imzası varmış gibi işaretlenmedi. `robots.txt` bot tercihidir, erişim kontrolü değildir ve bu nedenle güvenlik çözümü sayılmadı.

`/.well-known/security.txt` için doğrulanmış ve halka açık güvenlik iletişim kanalı yok; uydurma e-posta veya erişilemeyen özel-repo adresi yayınlanmadı. Rapordaki gizlilik/KVKK bildirimi bulgusu da doğrulanmış veri sorumlusu unvanı, başvuru kanalı, amaç/hukuki sebep, alıcı/aktarımı ve saklama süreleri olmadan “uyumlu” bir sayfa metniyle kapatılamaz. Bu bilgiler ve hukuk/işletme onayı dış bağımlılıktır. Canlı HTTPS, WAF, DNSSEC, güvenlik iletişim kanalı ve KVKK bildirimi kabulü açık kalır.

Bu checkpoint'te uygulama testi, build, canlı tarama veya dağıtım çalıştırılmadı. Yalnız npm advisory denetimi yapıldı. Kaynak değişikliği WIP'tir; ImmuniWeb yeniden taraması ve dış işletim kabulleri yapılmış sayılmaz.

### 6 Aralık 2026 — Canlı web için salt-okunur rapor takibi (WIP)

Canlıya değişiklik göndermeden yapılan sınırlı `HEAD` kontrollerinde HTTP ana sayfa HTTPS'e 301 yönlendi. HTTPS ana sayfa HTTP/1.1 ve `Server: nginx/1.18.0 (Ubuntu)` döndürdü; `X-Content-Type-Options: nosniff` vardı, HSTS/CSP/X-Frame-Options/Referrer-Policy/Permissions-Policy görünmedi. `/.well-known/security.txt`, `/gizlilik`, `/kvkk` ve `/iletisim` yolları da 200 `text/html` SPA kabuğu döndürdü; gerçek security.txt veya gizlilik/iletişim içeriği sunmadı. Bu gözlem giriş yapmadan yapılan HTTP başlık/yönlendirme kontrolüdür; TLS protokol/sifre takımı, WAF, yetkili kullanıcı akışları ve zafiyet taraması kabulü değildir.

Güncel kaynak yapılandırması bu canlı cevapla eşleşmiyor; TLS'yi sonlandıran ön Nginx/ingress ile statik site imajı güncel adaydan geride veya farklı yönetiliyor. Güvenlik başlıklarının oradaki yapılandırmaya uygulanması ve kontrollü yayın sahibi tarafından dağıtım sonrası yeniden ölçüm gerekiyor. Bu oturumda dağıtım yapılmadı. Doğrulanmış güvenlik iletişim adresi ve veri sorumlusu/KVKK metni sağlanmadan iki özel yol için içerik uydurulmayacak; WAF sağlayıcı/konfigürasyonu ve DNSSEC de alan adı işletim hesabında doğrulanmalı.

Salt-okunur DNS teyidinde Cloudflare DNS-over-HTTPS `DS` sorgusu `Status=0`, `AD=true`, boş `Answer` döndürdü; alan için üst bölge doğrulanmış DS yok. `A` sorgusu `79.76.60.69` döndürdü fakat `AD=false`. NS yanıtı `eu.guzelhosting.com`, `tr.guzelhosting.com`, `us.guzelhosting.com`, `sg.guzelhosting.com` ad sunucularını gösterdi. Bu DNSSEC yapılandırma kabulü değildir; DNS sağlayıcısında imzalama ve kayıt operatöründe DS yayınlama gerekir. Aynı salt-okunur HTTPS HEAD turunda `.well-known/security.txt`, `/gizlilik`, `/kvkk`, `/privacy-policy` yolları 200 `text/html` olarak kaldı; iletişim/KVKK içeriği yayımlanmamış.

Yayın betiğinin salt-okunur Oracle `--preflight` ve deploy yolları artık migration/yayın öncesinde sunucunun kendi IPv4 TLS ön ucuna bağlanıp en az bir yıllık HSTS, CSP `default-src` ve `frame-ancestors 'none'`, `nosniff`, frame/referrer/permissions başlıkları ile sürüm başlığı gizlemesini doğrular. Eksik kontrol varsa başlık adlarıyla hata verip durur; içerik, cookie veya sırları yazdırmaz. Mevcut canlı vhost bu kontrolü geçemediğinden Oracle'da bu betiğin `--preflight` sonucu artık bilinçli olarak başarısız olmalıdır; önce ingress yöneticisi eksikleri gidermelidir. Bu kaynak değişikliği canlı sunucu üzerinde çalıştırılmadı.

Kontrol, aynı güvenlik başlığının yinelenmesi durumunda tek bir değeri seçip diğerini göz ardı etmez; belirsiz/çakışan değerleri başarısız sayar. Sunucu sürüm denetimi artık Nginx/Apache ile sınırlı olmayıp `ürün/sürüm` veya `ürün sürüm` biçimindeki genel sürüm bildirimlerini de reddeder. Bash sözdizimi ve diff boşluk kontrolleri geçti; Oracle çalışma zamanı veya güvenli/eksik HTTP başlık fixture'larıyla davranış testi bu checkpoint'te çalıştırılmadı.

## 6 Aralık 2026 — KVKK teknik kabul incelemesi: KABUL EDİLMEDİ

Bu inceleme kaynak ağacı ve önceki salt-okunur canlı gözlemle sınırlıdır; hukuk görüşü, veri sorumlusu beyanı veya üretim kabulü değildir. Sonuç **KABUL EDİLMEDİ**: kanıtlanması gereken yükümlülükler ve düzeltilmesi gereken yayımlama/yaşam döngüsü konuları bulunmaktadır.

| Alan | Kaynakta görülen durum | Kabul |
| --- | --- | --- |
| Veri sorumlusu/işleyen rolleri, işleme envanteri ve işleme şartları | Okul müşterilerinin amaçları ile SCS360'ın SaaS hesap/faturalama, destek, güvenlik ve alt işleyen faaliyetlerini ayıran imzalı rol/envanter/amaç-dayanak kayıtları depoda yok. Her öğrenci/veli/çalışan verisi için işlem bazlı hukuki dayanağı kod belirleyemez. | **Açık — işletme/hukuk kanıtı** |
| Aydınlatma ve ayrı rıza | `frontend/src/App.tsx` ve `frontend/src/features/marketing` içinde KVKK/gizlilik sayfası veya rıza yönetimi route'u yok. Önceki salt-okunur canlı kontrolünde `/kvkk`, `/gizlilik` gerçek metin yerine SPA HTML döndürdü. 18.02.2026 tarihli Kurul 2026/347 ilke kararı aydınlatma ve açık rıza metinlerinin ayrı düzenlenmesini gerektirir; rıza, aydınlatma metnine gömülmemeli ve gerekli olmayan işlemlerde hizmet şartı yapılmamalı. | **Başarısız — yayımlanabilir, doğru metin yok** |
| Özel nitelikli sağlık verisi | `backend/app/domain/entities/health.py` sağlık/ilaç/revir alanlarını; öğrenci modeli `health_notes` alanını uygulama kolonlarında açık tiplerle tanımlıyor. Kaynakta bu alanlar için alan-seviyesi şifreleme gösterilmedi; disk/DB sağlayıcı şifrelemesi ve anahtar yönetimi de doğrulanmadı. Rol bazlı kontroller bazı uçlarda mevcut olsa da amaç, md. 6 işleme şartı, alan başına en az yetki, erişim izi ve yaşam döngüsü kabulü yok. | **Açık — yüksek risk** |
| TCKN | Kurum kimlik numarası modelde şifreli ciphertext ve keyed fingerprint kullanıyor; liste DTO'su numarayı döndürmüyor; gösterme ucu parola yeniden doğrulaması, rol, hız sınırı ve değer içermeyen audit uyguluyor. SaaS üyelik akışı doğrulanmış kimlik/vergi numarasını ödeme gateway payload'ına iletiyor. Bunun işleme amacı/dayanağı, alternatif alan, gateway'in alıcı/alt işleyen rolü, saklama/silme ve aktarım sözleşmesi koddan kanıtlanmıyor. | **Kısmi teknik kontrol; hukuki/sağlayıcı kabulü yok** |
| İlgili kişi hakları ve silme | Kaynak taramasında md. 11/13 başvurularını alan, kimlik/veli yetkisini doğrulayan, yasal sürede cevap/SLA ve karar kaydı üreten ayrı başvuru akışı bulunamadı. Öğrenci silme uçları soft-delete kullanıyor; bu, canlı, ek, yedek, log ve alt işleyen kopyalarında imha kanıtı değildir. | **Açık — süreç ve teknik imha** |
| Saklama, yedek ve geri yükleme sonrası imha | Şifreli yedek ve ayrı PostgreSQL'e restore/ACL doğrulaması önceki notlarda kullanıcı kanıtı olarak kayıtlı. Bu, onaylı veri-kategori saklama sürelerini, yedek ömrünü, provider kopyalarını veya silinmiş kayıtların geri yükleme sonrası yeniden imhasını kanıtlamaz. | **Açık — politika ve operasyon testi** |
| Yurt dışına aktarım/alt işleyenler | Önceki altyapı kaydı Stockholm bölgesini gösteriyor; ödeme, e-posta, push ve opsiyonel LLM dahil alıcı/bölge/veri alanları ve sözleşme envanteri kabul dosyasında yok. 01.06.2024'ten beri yürürlükteki md. 9 aktarım mekanizmaları (yeterlilik veya uygun güvence/standart sözleşme vb.) ve gerektiğinde Kuruma beş iş günü içinde bildirim kanıtı sunulmadı. | **Açık — aktarım haritası ve sözleşme** |
| İhlal müdahalesi, VERBİS ve idari kanıtlar | Öğrenme zamanını kaydeden olay müdahalesi/tatbikat, Kurul ve etkilenen kişiye bildirim iş akışı, VERBİS uygulanabilirlik değerlendirmesi ve onaylı kişisel veri işleme envanteri sunulmadı. Kurulun 2019/10 kararı ihlali öğrendikten sonra gecikmeksizin ve en geç 72 saatte Kurula bildirim yorumunu getirir. VERBİS kaydı işletme verileriyle yükümlülük değerlendirmesi gerektirir; varsayımla kapatılamaz. | **Açık — işletme/hukuk kabulü** |

### Kabulü yeniden açma ölçütleri

1. Veri sorumlusu tüzel kişi/unvanı, veri sorumlusu–veri işleyen rol haritası, işlem envanteri; çocuk/veli/personel/sağlık/TCKN/kamera/iletişim/ödeme için amaç, md. 5/6 şartı, gerekli alan ve saklama süresi hukuk/işletme sahibi tarafından onaylanır. VERBİS yükümlülüğü ve aydınlatma metinleri bu envantere göre belgelenir.
2. Her toplama noktasında ilgili kişiye amaca özgü aydınlatma gösterilir. Aydınlatma “kabul/rıza”ya dönüştürülmez; gerekiyorsa her rıza amacı ayrı, seçimlik ve geri alınabilir olur. 2026/347 ilke kararıyla uyumlu ayrı kayıt/kanıt akışı kurulur.
3. Veri sahibi başvuru kanalı ve operasyon sahibi belirlenir; erişim/düzeltme/silme/itiraz başvuruları, çocuk adına yetki doğrulaması, cevap süresi, yasal saklama istisnası, karar ve denetim izi geçici DB'de uçtan uca doğrulanır.
4. Özel nitelikli veri ve TCKN için minimize edilmiş alanlar, uygulama/DB/volume/backup şifreleme sınırı, KMS anahtar sahipliği/rotasyonu, yetki ve erişim logu, saklama/imha/backup purge ve restore sonrası purge kontrolü kanıtlanır.
5. Tüm alt işleyenler ve veri bölgeleri listelenir; aktarım dayanağı, standart sözleşme imzası/bildirimi (gerekiyorsa), sözleşme sonu iade/imha ve provider retention belgelenir. LLM ve diğer opsiyonel aktarım kapıları varsayılan kapalı kalır.
6. Olay müdahale sorumluları, mesai dışı eskalasyon, ilk fark edilme zamanı, 72 saatlik Kurul bildirimi hedefi, etkilenen kişi iletişimi ve masa başı tatbikatı kayıt altına alınır.
7. Tüm uygulama uçlarında rol/kurum/şube izolasyonu ve özel veri sızıntısı testleri geçer; canlı TLS ingress, yedek/restore ve alt işleyen konfigürasyonu operasyon sahiplerince kanıtlanır. Hukuk ve veri sorumlusu imzalı onay alınmadan “KVKK uyumlu” beyanı yayımlanmaz.

### Resmî dayanaklar

- [6698 sayılı Kanun — aydınlatma yükümlülüğü](https://www.kvkk.gov.tr/Icerik/2033/Aydinlatma-Yukumlulugu-)
- [Özel Nitelikli Kişisel Verilerin İşlenmesine İlişkin Rehber](https://www.kvkk.gov.tr/Icerik/8184/Ozel-Nitelikli-Kisisel-Verilerin-Islenmesine-Iliskin-Rehber) (7499 sayılı Kanun değişiklikleri 01.06.2024'te yürürlükte)
- [Kurul 2026/347 — aydınlatma ve açık rıza metinlerini ayrı düzenleme ilke kararı](https://www.kvkk.gov.tr/Icerik/8710/veri-sorumlulari-tarafindan-acik-riza-ve-aydinlatma-metinlerinin-ayri-ayri-duzenlenmesi-gerektigi-hakkinda-kisisel-verileri-koruma-kurulunun-18-02-2026-tarihli-ve-2026-347-sayili-ilke-kararina-iliskin-kamuoyu-duyurusu)
- [Yurt dışına aktarım — 2024 md. 9 mekanizmaları](https://www.kvkk.gov.tr/Icerik/2053/Yurtdisina-Aktarim) ve [standart sözleşme bildirimi](https://www.kvkk.gov.tr/Icerik/8170/Yurt-Disina-Aktariminda-Kullanilacak-Standart-Sozlesmelerde-Dikkat-Edilmesi-Gereken-Hususlara-Iliskin-Kamuoyu-Duyurusu)
- [İhlal bildirim usulü — Kurulun 2019/10 kararı](https://www.kvkk.gov.tr/Icerik/5362/Veri-Ihlali-Bildirimi)
- [VERBİS bilgilendirmesi](https://www.kvkk.gov.tr/Icerik/4117/Veri-Sorumlulari-Sicili-Hakkinda-Bilgilendirme) ve [silme/yok etme/anonimleştirme Yönetmeliği](https://www.kvkk.gov.tr/Icerik/5441/KISISEL-VERILERIN-SILINMESI-YOK-EDILMESI-VEYA-ANONIM-HALE-GETIRILMESI-HAKKINDA-YONETMELIK)

### 7 Aralık 2026 — Genel öğrenci profilinden sağlık notu çıkarıldı (WIP)

- `/api/students` için etkin olan genel öğrenci serializer'ı, `health.read` iznine sahip kullanıcıya legacy serbest metin `health_notes` alanını da döndürüyordu. Sağlık bilgisi yalnız ayrı `/api/health-records` uçlarından okunmalı; genel öğrenci listesi/profili bu alanı artık hiçbir rolde döndürmüyor. Yazma işlemi `health.write` denetimini koruyor; adres ve kayıt notları da `students.write` ile sınırlı.
- `backend/tests/integration/test_student_address.py`: geçici SQLite fixture'ında sağlık izni olan öğretmen oturumu ile sızıntı regresyonu eklendi. Son koşu **2 geçti, 2 PostgreSQL varyantı atlandı** (test DB bağlantısı yok). İlk koşudaki test-fixture izni eksikliği düzeltildi; üretim veya gerçek PostgreSQL kullanılmadı.
- Kaynak kontrolü yalnız `student_dict` genel serializer'ına odaklandı. Diğer sağlık uçlarının izin/kapsam denetimleri, sağlık alanlarının DB/volume şifrelemesi ve saklama/imha kanıtları bu değişiklikle kabul edilmiş sayılmaz. KVKK genel kabul kararı **KABUL EDİLMEDİ** olarak kalır. Canlı, Oracle ve kurulu APK'ya dokunulmadı.
- Kod commit'i `00f7c21ff2186bb519e8ba268a641b2b3fd6635f` SCS360 `codex/source-sync-20261111` dalına normal push edildi; uzak ref aynı SHA ile doğrulandı.

### 7 Aralık 2026 — Sağlık kaydı liste kapsamı regresyonu (WIP)

- `/api/infirmary/health-records` için geçici DB regresyonu eklendi: sağlık yetkili bir kullanıcının filtresiz listesinde yalnız kendi erişim kapsamındaki sentetik kayıt dönüyor; başka kurumun öğrenci ID'siyle doğrudan filtre de boş dönüyor. Koruma, ORM oturumundaki tenant/branch kriterlerinin `student_id` ilişkisine uygulanmasını doğruluyor.
- Hedefli koşu `test_health_record_list_does_not_disclose_other_organization_records`: **1 passed, 1 PostgreSQL varyantı skipped** (yerel test PostgreSQL'i yok). Gerçek kişi/üretim verisi kullanılmadı.
- Bu yalnız kayıt listeleme kapsam regresyonudur; diğer sağlık uçlarının tam testi, alan şifrelemesi ve KVKK/işletme kabulü değildir. Canlı, Oracle ve kurulu APK kullanılmadı. Test ve kayıt checkpoint'i `062bcfc2aa6ae828d46161068cace3d9d4e6fb87` SCS360 `codex/source-sync-20261111` dalına normal push edildi; uzak SHA doğrulandı.

### 7 Aralık 2026 — SaaS ödeme idempotency özeti anahtar ayrımı (WIP)

- SaaS checkout tekrar-deneme özeti, TCKN/kimlik ve fatura alanlarından HMAC üretirken JWT imzalama anahtarını kullanıyordu. HMAC artık yalnız dedicated `SAAS_CHECKOUT_ENCRYPTION_KEY` üzerinden `scs360/saas-checkout/request-fingerprint/v1` alan ayrımlı türetiliyor; ham kimlik audit/checkout kayıtlarına yazılmıyor. Yeni ortam değişkeni veya ödeme sağlayıcısı bağımlılığı eklenmedi.
- `test_subscription_checkout.py`: **16 passed, 15 PostgreSQL varyantı skipped** (yerel test PostgreSQL'i yok). İzole gateway sahte sağlayıcıdır; ödeme/üyelik/sağlayıcı işlemi gerçek değildir. İlk test turundaki 503, test gateway anahtarının global ayardan farklı olmasından kaynaklandı; anahtarı açıkça enjekte eden test/fonksiyon düzeltmesinden sonra tüm SQLite senaryoları geçti.
- TCKN ek regresyonları (`test_tax_identifier.py` ve üç endpoint testi): **6 passed, 3 PostgreSQL varyantı skipped**. TCKN ciphertext, listede gizleme, owner/parola/purpose kontrollü gösterim, değer içermeyen audit ve silme kontrolleri test edildi.
- Ruff import düzeni kontrolü ve `git diff --check` geçti. Tam Ruff taraması değişiklik dışı mevcut lint bulguları nedeniyle temiz değil; bu checkpoint kapsamı dışında. Canlı, Oracle, gerçek ödeme veya kurulu APK kullanılmadı. KVKK kabulü **KABUL EDİLMEDİ** olarak kalır. Remote SHA bu commit sonrasında kaydedilecek.
- Kod/test commit'i `74a9c2fd636d0bafbe2ff3a0ea6f264367dc2537` SCS360 `codex/source-sync-20261111` dalına normal push edildi ve `git ls-remote` ile aynı SHA doğrulandı.
### 7 Aralık 2026 — Sağlık verisi saklama ve güvenlik taraması (WIP)

- İzole backend sağlık kontrolleri: test_infirmary_workflow.py, test_student_file_privacy.py, test_student_address.py **13 geçti, 13 PostgreSQL varyantı atlandı** (ayrı PostgreSQL test servisi yok); geçici SQLite kullanıldı.
- Frontend npm audit --ignore-scripts: **0 bilinen açık**. Backend pip-audit bu checkout ortamında kurulu değil (No module named pip_audit); backend bağımlılık CVE taraması bu turda tamamlanmadı.
- Model incelemesinde klinik alanların (öğrenci sağlık notu, sağlık dosyası, ilaç ve revir açıklama/doz/vital alanları) ORM tarafından açık metin değerler olarak saklandığı görüldü. API testleri rol/tenant sınırlarını doğrular; DB/volume düzeyinde şifreleme kanıtı vermez.
- Üretim veritabanında kayıplı/uyumsuz geçiş riski nedeniyle bu turda kısmi alan şifrelemesi veya migration eklenmedi. Güvenli uygulama için ayrı yönetilen anahtar, eski verinin çevrimiçi/atomik şifreli dönüşümü, eski-yeni backend sürümleri için uyum planı, API sözleşme regresyonu ve geri yükleme testi birlikte hazırlanmalıdır. Üretim anahtarı uydurulmadı; canlı/Oracle/kurulu APK'ya dokunulmadı.
- KVKK sonucu **KABUL EDİLMEDİ** olarak kalır. Sonraki iç adım: sağlık alanı envanterini ve şifreleme kapsamını netleştirip yalnız geçici DB'de migration/rotation/restore testleri hazırlamak; sonrasında operasyon sahibiyle anahtar ve kesintisiz dağıtım planı belirlenmesi gerekir.
### 8 Aralık 2026 — SMTP gönderim testi (WIP)

- SMTP sağlayıcısı, gerçek SMTP ağına bağlanmadan CapturingSMTP test çiftine gönderildi. TLS başlangıcı, zarf/başlık/gövde, yalnız .invalid alıcı, yapılandırma kapalıyken bağlantı kurmama ve taşıma hatasında gizli bilgi içermeyen yanıt doğrulandı: **3 passed**.
- Bu, SMTP sağlayıcı kodunun yerel testidir; gerçek posta kutusuna teslimat, DNS/TLS sertifikası, sağlayıcı kimlik bilgisi veya uçtan uca sıfırlama/ makbuz akışı kabulü değildir. Bildirim outbox dispatcher'ı SMTP sağlayıcısını kullanır. Eski NotificationService sınıfında TODO metotları bulunuyor; uygulama çağrı noktası aramasında kullanımı doğrulanmadı.
- Gerçek e-posta gönderilmedi. Test commit'i 25103b9f7aacd9bfaf81382493307a85197e7e88 uzak güvenlik dalında doğrulandı. Canlı/Oracle/kurulu APK kullanılmadı.

### 8 Aralık 2026 — Güzel Hosting SMTP 465 izole test ve teslimat denemesi (WIP)

- Sağlayıcının verdiği 465 portu için uygulama SMTP_SSL ve sertifika doğrulaması kullanacak şekilde genişletildi; 587 STARTTLS davranışı korunuyor. SMTP kullanıcı adı varken parola eksikse gönderim denemesi reddediliyor.
- Sahte taşıyıcılı testler: **4 passed**; 465 implicit TLS, 587 STARTTLS, mesaj/kimlik doğrulama, kapalı gönderimde ağ çağrısı olmaması ve gizli hata yanıtı kapsandı. Gerçek SMTP sunucusuna tek bağlantı denemesi zaman aşımına uğradı; ileti gönderilmedi ve teslim OTP'si üretilmedi.
- Yerel .env anahtar/değerleri rapora yazılmadı. E-posta uçtan uca kabul edilmedi; ağ erişim engeli veya bağlantı yolu sorunu çözülmeli.
- Canlı/Oracle/kurulu APK kullanılmadı; gerçek posta yok.

### 8 Aralık 2026 — Responsive HTML e-posta tasarımı ve SMTP denemesi (WIP)

- E-posta sağlayıcısı artık plain-text alternatif yanında SCS360 markalı, dar ekran uyumlu HTML ileti oluşturuyor. Şablon dış görsel/izleyici yüklemiyor; konu ve gövde HTML'e yazılırken escape ediliyor.
- İzole SMTP şablon/regresyon testleri: **5 passed** (465 implicit TLS, 587 STARTTLS, gönderim kapalı, taşıma hatası ve HTML enjeksiyon kaçışı).
- Kullanıcının verdiği tam Güzel Hosting SMTP endpoint'i `mt-odin-win.guzelhosting.com:465` ile bir test iletisi SMTP tarafından kabul edildi. Gmail gelen kutusu/Spam teslimi ayrıca doğrulanmadı. Gönderilen kısa test kodu bu dokümana kaydedilmedi ve uygulama oturum/şifre sıfırlama kodu değildir.
- HTML tasarım ve test commit'i 64ef02e8191fda33260f15c83e63902ef94e3961 uzak dalda doğrulandı. Canlı uygulama/Oracle/kurulu APK deploy edilmedi.
