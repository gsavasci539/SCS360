# Web ve Android eşitleme / responsive kabulü

## 9 Aralık 2026 — login 500 güvenli tanı izi (WIP)

- Çalışan container'da Passlib `1.9.6`, bcrypt `4.2.1`; web login yine `AttributeError` verdi. Güncel log kesitinde eski bcrypt sürüm uyarısı yok. Bu nedenle Passlib uyumsuzluğu doğrulanmış kök neden değildir.
- Backend generic hata logu artık exception mesajı/traceback içeriği/yerel değişkenler yerine son güvenli frame'leri (dosya basename'i, satır, fonksiyon) kaydediyor. Bu değişiklik üretime henüz alınmadı.
- **WIP — kabul değil:** yeni kod derlenmedi/test edilmedi/dağıtılmadı. Canlıya yalnız bir sonraki kontrollü gözlem betiği kullanıcı tarafından uygulandıktan sonra gerçek frame bulunduğunda düzeltme yapılacak.

## 9 Aralık 2026 — `/auth/web/login` AttributeError düzeltmesi (WIP)

- Güvenli frame `auth_service.py:142`'yi gösterdi: login, `_lock_account()` dönüşündeki SQLAlchemy `Row.email_verified` alanını okuyor; sorgu yalnız `email` ve `password_hash` seçiyordu. Sorgu seçimine `email_verified` eklendi.
- **Kabul değil:** hedefli DB/API regression ve backend image build çalıştırılmadı; canlı deploy yapılmadı. Yeni sürümde request başına login, owner OTP ve MFA dalları izole doğrulanmalı. Canlıdaki 500'ün düzeldiği henüz doğrulanmadı.

## 9 Aralık 2026 — web login Passlib/bcrypt uyumluluğu (WIP)

- Production logunda Alembic `044 (head)` ve `/api/auth/web/login` için `AttributeError` görüldü; Passlib 1.7.4'ün kaldırılan `bcrypt.__about__` alanına erişim uyarısı eşlik ediyor. Tam traceback güvenlik nedeniyle yok; bu nedenle teşhis güçlü adaydır, henüz testle doğrulanmış değildir.
- Kaynakta Passlib `1.9.6` sürümüne sabitleniyor; mevcut `bcrypt==4.2.1` ve hash ayarları korunuyor. **Kabul değil:** izole eski bcrypt/bcrypt_sha256 hash doğrulaması, login akışı ve imaj derlemesi çalıştırılmalı. Oracle env/canlı sunucu/kurulu APK değiştirilmedi.

## 9 Aralık 2026 — owner e-posta doğrulama ve süperadmin kurum silme (WIP)

- Yeni kurum sahibinin e-postası ilk girişten önce doğrulanacak; süresi geçen kod için doğrulama ekranından yeniden istek yapılabilecek. Backend JSON API, web oturum cookie+CSRF ve native token yanıtları ayrıdır; her istemci OTP challenge'ını oturum saymaz. Kod 8 dakika geçerli, tek kullanımlık, beş hatalı deneme sınırına ve rate limit/cooldown'a tabidir.
- Süperadmin listesinde kurum silme, kurum adı yazılarak çift onaylanır. Backend transaction'ı erişimi kapatır, kullanıcıları pasifleştirir ve refresh token ailelerini iptal eder; okul ve mali verileri hard-delete yapmaz. UI bu saklama sınırını açıkça belirtir.
- **WIP — kabul değil:** testler, web/mobile derlemeleri ve gerçek cihaz/provider kontrolleri bu değişiklik için çalıştırılmadı. Oracle veya kurulu APK değiştirilmedi. Sonraki somut kabul: izole DB/API üzerinde yanlış/expired/replay OTP, rate limit, deleted tenant token red, migration ve web/Kotlin/Expo UI akışları.
- Kod depoları normal push ile yayımlandı: SCS360 `0ec06c81af1543bfb9b8f899aaf6872294641a44`, SCS360Mobile `ff91e424b5941cb2f8b30fc43b3a8704c7dde13c` (`codex/source-sync-20261111`). Yayımlanmış kaynak, kabul kanıtı değildir.

<!-- native-library-20261113:start -->
**13 Kasım: native kütüphane çekirdek katalog/kitap oluşturma/gerçek öğrenciyle ödünç-iade checkpoint'i doğrulandı. Kütüphane ve diğer modüllerin tüm paritesi henüz bitmedi.**

- NativeLibraryClient/NativeLibraryScreen; iki navigation yolu aynı scoped Kotlin ekranı kullanır. Gerçek katalog/loan GET, canonical kitap oluşturma, tüm sayfalardan yetkili öğrenci UUID seçimi, borrow POST/return PUT + server loan readback. Stok/kimlikler sunucudan gelir; ACK kullanıcıya gösterilmeden başarı/kapanma yok. Bounded IME/LazyColumn ve48dp işlemler; uncertain write otomatik tekrar gönderilmez.
- Yanlış/unused Retrofit library model write yolları ve VM'deki std-1/yerel loan ID/stok değiştirme/örnek parent phone/gönderilmemiş SMS başarıları kaldırıldı. LibraryBook/BookLoanRecord örnek varsayılanları boş; süre etiketleri gerçek due_date'den hesaplanır. Kütüphanenin yerel AI kartı kaldırıldı; sahte tahmin yok. Personel izni taslağı hâlâ entegre edilmedi.
- **154 benzersiz normal native PASS,0fail/error/skip:**10 yeni hedef(6 contract+4UI) ve bu iki sınıf dışındaki144 diğer regresyon; ayrı/disjoint XML'lerden doğrulandı. target5m35s; regression:15m 29s. output/native-library-target/regression-20261113.log ve target/regression-xml arşivleri. Frozen213 Kotlin:output/native-library-frozen-20261113.json. Normal kaynak sabit; hedef sonrasında yalnız opt-in backendAcceptance dosyası eklendi, normal test/app build'ine dahil değildir.
- **Gerçek native CUSTOM writer/reader login→FastAPI/geçiciSQLite1PASS/1PGdeselected108.87s:** canonical create/list, gerçek öğrenci seçenekleri, server öğrenci adı, stok2→1→2, borrow/readback/PUT return, foreign student403/404, readonly403, duplicate return409; DB'de tekloan+iadetarihi, barcode/kopya doğrulandı.0 Payment/NotificationJob/gerçek delivery. output/native-library-real-api-20261113.json, pytest log/XML/native XML. UI E2E/fiziksel cihaz/sağlayıcı kabulü diye sunulmaz.
- Backend runtime/standart kaynak değişmedi:940PASS/2DBvaryantskip korunur; yeni Python/Kotlin yalnız opt-in API köprüsüdür. **Web stok düzeltmesi:** aktif LibraryPage tablo ve özetinde available_copies kullanır; eski available_count alanı yok.2 yeni render testi PASS (gerçek0 korunur/999 legacy sentinel kullanılmaz/yazma yok); bu kaynakta TypeScript/Vite PASS. Diğer352 frontend testi/63dosya kaynak etkisi dışında korundu, yeniden koştu denmez. İlk2 test fixture ToastProvider eksikliğiyle fail oldu; provider eklendi, assertionlar aynı, before-toast-fixture-fix log/JSON tarihçedir. frontenddelta output/native-library-frontend-frozen-20261113.json; target JSON/log ve build log. Main DB/root index baseline aynı; hesap/kullanıcı verileri ve açık uygulamalar korunur.
- Aynı kaynak debugAPK/imza/paket/min24/target36 doğrulandı:C:\Users\Merve\Downloads\SCS360-debug-20261113-b684de96.apk;SHA256 b684de969bb3dd0e24640203631a09ef85dab665206abd173c27efbae0d56348;37263452byte. Immutable:C:\Okul360\.codex-build\artifacts\SCS360-Android-debug-library-core-20261113-b684de96.apk. Debug/emülatör HTTP varsayılanlı test sürümü, gerçek HTTPS/release uydurulmadı. Önceki APK'lar korundu.
- Final normal push/ls-remote **Mobile 3bdbe2db6efd627ed2bc446e1113a93bc5c9ae89 / API-web d5062895546423f805fed4078dc981fe8bea6b65**, codex/source-sync-20261111. source helper/izole checkout,güvenli kapsam,sır taraması0. DB/hesap/env/keystore/upload/cache/APK/log push yok. WIP6b418e4/0d9da50 ve metadata correction c7176a8/f6dda0f önceki aşamalardı; final kanıt output/native-library-accepted-20261113.json/remotes-20261113.json. Gerçek ödeme/mesaj/iade/deploy/main merge yok.

**Düzeltilen çıkarım:** Book=LibraryBook ve BookLoan=LibraryLoan alias'ları aynı tablolardır (models.py964/965). Önceki 'farklı store' WIP tespiti yanlıştı; kullanıcıya ve iki repo kanıtlarına düzeltme yapıldı. Veri taşıma/migration gerekmez; Main hiç değiştirilmedi.

**Bu checkpoint'te etkin test/build/push kalmadı. Web stok maddesi kapandı. Sıradaki somut iç iş:** Native kitap detail/edit/delete ekranlarını gerçek mevcut library.py GET/PUT/DELETE DTO'larına bağla; stok güncellemesinde mevcut loan sayısı/total-available tutarlılığı ve orphan/historical loan korunmasını test et. operations.py remind endpointi hâlâ job/recipient oluşturmadan 'gönderildi' döndürüyor; gerçek scope/izin/idempotency/outbox ve durum kurtarma eklemeden native hatırlatma düğmesini açma veya teslim iddiası üretme. Sahte reminder sonucu ve eksik native CRUD nedeniyle kütüphane TAMAM denmez. Ardından staff izin/nöbet, randevu,kantin/POS/cüzdan,ödev/materyal,genel mesajlaşma,servis/teslim/günlük rapor,eski rol-yetki yönetimi. **Tüm modüller/satış kabulü tamamlandı denmez.** Otomasyon aktif; yalnız dış kabul aşamasına gelinmedi. Kullanıcı dış cihaz/sağlayıcı/mağaza/yayın kabullerini ayrı tutuyor; yapılmış kabul edilmez. Son APK öncesi guard ordinary=true86/weekly92; yeni geliştirme/test/build öncesi yeniden oku,100/ordinaryfalse ise başlatma/reset/kredi yok. Kaynak değişmeden biten testleri tekrarlama; kullanıcı uygulamalarını kapatma/tekrar isteme.
<!-- native-library-20261113:end -->

<!-- native-parent-branch-20261113:start -->
**13 Kasım ek checkpoint: şube/sınıf kapsamlı native veli oluşturma akışı doğrulandı ve push edildi. Diğer modüllerin iç paritesi sürüyor.**

- Atanmış veya açık seçili şube ile öğretmenin sınıf kapsamında gerçek öğrenci seçimi zorunlu. Öğrenci read/write yetkisi yoksa bağımsız/görünmez veli oluşturma düğmesi kapalıdır. NativeParentClient/ParentManagementScreen tek atomik POST students/{student_id}/parents kullanır; sonra gerçek contact GET ve öğrenci-veli bağı tekrar okunur. Kurum geneli yönetici isteğe bağlı öğrenciyle oluşturabilir. Eski contact update/student-account link davranışları korunur; kurum/UUID/scope/ACK denetimleri, belirsiz sonuçta otomatik tekrar yasağı devam eder.
- **21 benzersiz hedef native PASS,0fail/error/skip:**15 korunan affected client/UI +6 final contract/UI; eski6 son6 ile değişti, çifte sayım yok. Toplam6 yeni vaka (4 client/policy+2 büyük yazı UI) ve önceki15 değişen akış hedefi. Rol birleşimi backend uses_relationship_scope ile aynı: yalnız aktif ilişkisel parent/teacher kapsamı, gerçek root ve owner/admin vb. birleşimleriyle kısıt doğru hesaplanır. Student-parent POST yalnız kendi DTO alanlarını gönderir; organization_id yalnız standalone parents POST'a eklenir, kurum server öğrenci kaydından belirlenir. Bir ara4 testte3PASS/1FAIL fixture GET'in kurumu POST payload'ından türetmesi yüzündendi; fixture server tarafından verilen organization_id ile düzeltildi, assertion zayıflatılmadı. output/native-parent-branch-target-20261113.log/target-xml composite; policy-final log/XML6; before-role-union21 PASS ve before-org-fixture-fix3PASS/1FAIL tarihçedir. Önceki138 kabulünün123 diğer regresyonu kaynak etkisi dışındaki checkpoint kanıtıdır; bu delta için tekrar çalıştı veya21'e ek olarak138 daha yeni test koştu denmez. Güncel frozen208 Kotlin:output/native-parent-branch-frozen-20261113.json.
- **Gerçek Kotlin/FastAPI/geçiciSQLite1PASS/1PGdeselected:** branch-limited CUSTOM ve sınıf kapsamlı TEACHER gerçek girişleri, gerçek scoped öğrenci seçenekleri,101 unlinked veli kaydının gizli kalması, öğrenciyle iki atomik contact+StudentParent oluşturma, list/get/edit görünürlüğü, foreign organization/aynı kurum başka sınıf403/404 ve DB'de reddedilen kayıt0. Standalone POSTparents0; Payment/NotificationJob0; gerçek delivery/ödeme yok. output/native-parent-branch-real-api-20261113.json, pytest log/XML ve native XML. İlk sınıf kapsamı öncesi başarılar before-class-fix tarihçesidir; final toplamına eklenmez. Fiziksel cihaz veya bütün uygulama E2E iddiası değildir.
- Aynı kaynak debugAPK/imza/paket/min24/target36 doğrulandı:C:\Users\Merve\Downloads\SCS360-debug-20261113-86295cf3.apk;SHA256 86295cf397ff0b2f5d9f95e99382aa01c9c1a66edebed62306cd81b0456b84e8;37237296byte. Immutable:C:\Okul360\.codex-build\artifacts\SCS360-Android-debug-parent-branch-20261113-86295cf3.apk. Debug/emülatör HTTP varsayılanlı test sürümü, release/HTTPS uydurulmadı. Önceki59281e4c ve612b3bd2 APK'lar korundu.
- Final normal push/ls-remote Mobile **b707aeaaddab6fc4dbb32aeb5ec764cc0dcf33f4**, API-web **4c5c13ef2ec9ee59056b673a9fca5fde58170c0a**, codex/source-sync-20261111. Güvenli source/helper/izole checkout; sır taraması0; runtime DB/hesap/env/keystore/upload/cache/APK/log push edilmedi. Root index/MainDB baseline aynı, kullanıcı uygulamaları korunur. output/native-parent-branch-accepted-20261113.json ve remotes-20261113.json. Backend uygulaması/frontend değişmedi; önceki940/2DBskip ve352/63+TypeScript/Vite kaynak kabulleri korundu. Yeni backend dosyası yalnız opt-in test köprüsüdür.

**Bu checkpoint'te etkin test/build/push kalmadı. Sıradaki iç iş:** .codex-build/local/drafts/NativeOperationsClient.kt taslağını inceleyip LibraryScreen kitap zimmetindeki std-1/free-text kimliklerini gerçek öğrenci seçimiyle değiştir. Library books/loans/borrow/PUTreturn ve personel izin DTO'ları, server ACK sonra gerçek liste yenilemesi; eski local başarı/SMS iddialarını kaldır. Taslak app kaynaklarına entegre edilmedi/test edilmedi, kabul sayılmaz. Ardından randevu, kantin/POS/cüzdan, ödev/materyal, genel mesajlaşma, servis/teslim/günlük rapor ve eski rol-yetki yönetimi. Tüm modüller/satış kabulü tamamlandı denmez. Kullanıcı dış cihaz/sağlayıcı/mağaza/yayın kabullerini ayrı tutuyor; yapılmış diye işaretlenmez. Otomasyon aktif; yalnız dış kabul aşamasına gelinmedi. Kullanım100/ordinaryfalse olursa yeni geliştirme/test/build yok/reset/kredi yok; kaynak değişmeden biten kontrolleri tekrarlama. Gerçek ödeme/mesaj/iade/deploy/main merge yok.
<!-- native-parent-branch-20261113:end -->

<!-- mobile-parity-20261113:start -->
**13 Kasım: native veli yönetimi, özel rol giriş/izin portalı ve ödeme sonrası yenileme checkpoint'i doğrulandı. Diğer modüllerin tamamı bitmedi.**

- Native ekranlar korunarak canonical parent contact CRUD/skip-limit100 sayfalama, açık login hesabı ve öğrenci bağları eklendi. Delta update öncesi stale-record kontrolü, response ACK/UUID/kurum/çocuk kapsamı denetimi var. Özel rol gerçek server slug/izinleriyle CUSTOM portalda açılır; ADMIN taklidi yapılmaz. İlk yükleyiciler ve özel rol route/menüsü izin tabanlıdır.
- Hosted ödeme sonucu/kapanışı yalnız geçerli actor/kurum/şube scope'unda gerçek ledger reload eder; eski onPaymentSuccess manuel ödeme yolu çağrılmaz. Bounded LazyColumn ve fresh confirmation scroll büyük yazı/portre-yatay kontratları geçti.
- Veli yalnız parent/my-children ve kendi child financial-invoices DTO'larını okur. Ad/telefon tahmini, örnek4500TL/faturalar, uydurma yemek/uyku/gelişim/kan grubu/telefon/IBAN kaldırıldı. Today/timeline/grades/program/ödev/materyal/duyuru/iletişim kayıt panelleri gerçek child-specific endpointlerdendir. İlaç/mazeret talepleri önce server ACK alır; verilmiş ilaç/bildirim iddiası yok. PICKUP mevcut dismissal.write iznini ister. Chat gerçek öğretmen listesi/actor-recipient-content ACK ve yeniden server history okumayı kullanır. Belirsiz yazma/mesaj sonucu yeni local başarı veya otomatik tekrar üretmez.
- **138 benzersiz normal native PASS,0fail/error/skip:**15 hedef (6 final client kontratı +9 final UI), iki yeni sınıf dışındaki123 regresyon. UI9 log/XML mobile-parity-final-ui; accepted composite15 XML mobile-parity-final-target; kalan123 mobile-parity-final-regression. Son UI snapshot düzeltmesi teacher/contact/account/student listelerinin kompozisyonda okunmasını sağladı. Eski başarısız AlertDialog/font, CP1254/UTF8 test metni, chat-list snapshot ve orphan annotation koşuları tarihçedir; kabul toplamına katılmadı. frozen source SHA aynı; eski telefon literalinin compiled class'ta olmadığı doğrulandı.
- **Gerçek Kotlin/FastAPI/geçiciSQLite1PASS/1PGdeselected:** gerçek custom+parent login,101 contact paging/CRUD, account/student bağlama-kaldırma, own-child debt, olmayan daily report, pending medicine/excuse ve yalnız geçiciDB'de tek synthetic chat kaydı yeniden okundu. DB doğrudan kontrolleri var;0 Payment/NotificationJob/gerçek mesaj delivery. İlk .invalid EmailStr422 yalnız fixture hatasıydı; düzeltildi. output/mobile-parent-real-api-20261113.json/log, pytest log/XML ve native XML arşivi. Native istemci gerçek API kabulü+ayrı Compose/Robolectric UI kontratlarıdır; fiziksel cihaz/tüm uygulama UI E2E diye sunulmaz.
- Backend uygulaması/standart kaynak değişmedi:940PASS/2 DB varyantıskip; frontend352/63+TypeScript/Vite ve Expo8/export kaynak değişmediği için korundu. Yalnız yeni opt-in Python/Kotlin kabul köprüsü eklendi.
- Aynı kaynak debug APK/imza/paket/min24/target36 doğrulandı:C:\Users\Merve\Downloads\SCS360-debug-20261113-59281e4c.apk;SHA256 59281e4c86a62e630282df7f16b5f1863ec2a3baf868f45e2b799bb543124a76;37228931byte. Immutable:C:\Okul360\.codex-build\artifacts\SCS360-Android-debug-parent-parity-20261113-59281e4c.apk. Debug/emülatör HTTP varsayılanlıdır; gerçek HTTPS veya release uydurulmadı. Önceki APK'lar korundu.
- Final normal push/ls-remote Mobile **df45784a9b7800c487b6368d1be5490ba0df0bf8**, API-web **921fdbb57495a0890ff9481350d905a8c6ff4c31**, codex/source-sync-20261111. Güvenli kaynak+kanıtlar,sır taraması0; source helper/izole publisher kullanıldı. WIP e57f7cd.../1ed5df9... önceki aşamaydı. Root index ve Main DB baseline korunur; DB/hesap/env/keystore/upload/cache/APK/log push yok. output/mobile-parity-final-accepted-20261113.json ve final-remotes-20261113.json.

**Bu checkpoint'te etkin test/build/push işi kalmadı. Asıl tüm iç parite işi devam ediyor. Sıradaki somut paket:** Şube kapsamlı yöneticide yeni veliyi gerçek öğrenciyle atomik POST students/{student_id}/parents üzerinden oluşturup görünür kalmasını doğrula; mevcut gerçek API kabulü kurum geneli yöneticisiyledir, bu şube akışı henüz açık. Ardından LibraryScreen kitap zimmetinde std-1 yerine gerçek öğrenci seçimi; NativeOperationalClient canonical library books/loans/borrow/PUTreturn, gerçek API ACK sonra liste yenileme ve personel izin DTO'ları. Ardından randevu, kantin ürün/POS/cüzdan, ödev/materyal, genel mesajlaşma, servis/teslim/günlük rapor ve eski rol-yetki yönetiminin local-only işlemleri.102 mutation adayı envanteri output/mobile-parity-mutation-inventory-20261113.json; delegasyonlar otomatik hata sayılmaz. **Bütün modüller eşitlendi/satış kabulü tamamlandı denmez.** Kullanıcı cihaz/sağlayıcı/mağaza/yayın kabulünü bu iç parite işinden ayrı tutuyor; yapılmış diye işaretlenmez. Otomasyon aktif; yalnız dış adımlar aşamasına gelinmedi. Kullanım guard'ını yeni geliştirme/test/build öncesi oku;100/ordinaryfalse ise yeni iş yok/reset/kredi yok. Kullanıcı uygulamalarını kapatma/tekrar kapatmasını isteme. Gerçek mesaj/ödeme/deploy yapılmadı.
<!-- mobile-parity-20261113:end -->

<!-- native-expense-notes-20261113:start -->
**13 Kasım: yeni gider metin notu/salt okunur sunucu durumu ve iki finans onay ekranı düzeltmesi kabul edildi. Genel satış kabulü açık.**

- Native oluşturma notları mevcut operations endpointinin receipt_url adlı metin alias'ı üzerinden backend notes sütununa gider. Not yoksa eski altı alanlı gövde/UUID aynen korunur. Kayıp ACK, tekrar açma ve yeniden deneme aynı kalıcı işlem kimliğini kullanır; not ACK'si doğrulanmadan başarı yok. Durum yalnız gerçek sunucu verisidir, düzenlenmez; belge yükleme veya banka tahsilatı iddiası üretmez. Kullanılmayan sabit PAN callback kaldırıldı.
- **122 benzersiz native PASS,32 sınıf,0fail/error/skip:**14 hedef/4 sınıf4m38s + bu sınıflar dışlanarak108 regresyon/28 sınıf13m38s. frozen289 kaynak SHA'sı eşleşti. output/native-expense-notes-target-confirmation-20261113.log/target-confirmation-xml ve regression-20261113.log/regression-xml. Aynı kaynakta kontrolleri tekrar başlatma.
- İlk115 çalışmada114PASS/1FAIL nakit onayındaki cash_done; sonraki112 çalışmada111PASS/1FAIL gider silme ACK görünürlüğü hatası bulundu. Eski form kaydırması onay içeriğini gizliyordu. İki üretim diyaloğu onayı kompozisyonda yakalıyor; onay için yeni scroll state ve sabit anahtarlar kullanıyor. Orijinal test iddiaları korunarak final14+108 geçti. before-cash-fix/before-delete-fix log/XML arşivleri başarısız tarihçedir, kabul toplamına eklenmedi.
- **Gerçek Kotlin→FastAPI/tempSQLite1PASS/1PGdeselected110.55s:** oluşturma notu/statuspending web API'den görüldü; web110.02/native120.03 ve Native ref notu roundtrip, committed create/edit ACK kaybında aynı gövde/UUID kurtarma,101 giderin görünürlük/silinmesi,foreign404/veli403 geçti.0 yeni Payment/NotificationJob/Room yazımı. output/native-expense-notes-real-api-20261113.json/log/xml. Injected authenticated fixture kullanıldı; native giriş/gerçek cihaz/sağlayıcı kabulü değildir. Son onay UI düzeltmelerinde client/model/bridge SHA değişmedi, bu API testi tekrarlanmadı.
- Backend uygulaması ve standart test kaynakları değişmedi: **940PASS/2 DB varyantı skip** korundu. Frontend değişmedi: **352 test/63 dosya+TypeScript/Vite**, Expo8/web export önceki kabulden korundu. Eklenen API kaynağı yalnız opt-in native_expense_notes_bridge.py test köprüsüdür; standart test keşfine eklenmez.
- **Aynı kaynak debug APK PASS2m42s**; imza/paket/min24/target36/debugHTTP doğrulandı. Downloads:C:\Users\Merve\Downloads\SCS360-debug-20261113-612b3bd2.apk; SHA256 612b3bd23b3ccb926f706efe42fe9ac4fb9f30fd47f802696dd50717e416769a;37239082byte. Immutable:C:\Okul360\.codex-build\artifacts\SCS360-Android-debug-expense-notes-20261113-612b3bd2.apk. Debug/emülatör HTTP varsayılanlı test sürümü; yayın APK'sı/HTTPS/gerçek A26 kabulü değildir. Önceki APK'lar korundu.
- WIP kaynakları önce ayrı yayımlandı; final doğrulanmış normal push/ls-remote **Mobile fe7eb2d8e9e3eeae8622c63419f928cd7f2c2043 / API-web 5db96b43a544744e296f84034855e3749e50a926**, dal codex/source-sync-20261111.289 Mobile/817 API-web güvenli kaynak,sır taraması0; publisher checkoutları temiz. output/native-expense-notes-accepted-20261113.json ve remotes-20261113.json. Root index/dirty/Main verileri korunur; DB/hesap/env/keystore/upload/cache/APK/log push edilmedi. Gerçek ödeme/mesaj/iade/deploy/main merge yapılmadı.

**Bu checkpoint'in çalışan test/build/push işi kalmadı. Sıradaki somut iç iş:** HostedPaymentDialog kapanış/sonuç sonrası gerçek borç/tahsilat listesini yeniden okuma ve veli/kurum/şube kapsamı denetimi; aynı alan eşzamanlı gider düzenlemesinde revizyon politikası (mevcut web PUT son yazan davranışında, CAS garantisi yok); native veliCRUD/sayfalama/hesap-öğrenci bağı, özel rol giriş/izin portalı ve kalan modüller. Oluşturma notu/salt okunur durum maddesi kapandı. A26 klavye/scroll/büyük yazı/dönüş, iOS/Mac, gerçek HTTPS/sağlayıcı sandbox, mağaza SKU ve yayın imzası kabulü açık. **İç işler bitmedi; satışa hazır kabul edilmedi, otomasyon aktif.** Son kullanım ordinary=true5/haftalık63; pencere doğal yenilendi,reset/kredi kullanılmadı. Kullanıcı uygulamaları kapatılmadı.
<!-- native-expense-notes-20261113:end -->

<!-- native-expense-edit-20261113:start -->
**13 Kasım: native gider düzenleme/notlar ve yeniden okuma sonrası liste yenileme kabulü geçti. Genel satış kabulü açık.**

- İki native finans girişinde güncel canonical finance/expenses detail GET ile form açılır; açıklama/kategori/kuruşlu tutar/tarih/nullable metin notları delta PUT ile kaydedilir. Tarih değiştirilmezse orijinal saat korunur. notes gerçek DTO alanında taşınır; receipt_url diye sunulmaz. Model alanı eklemelidir; Room hesabı/verileri dönüştürülmedi. Genel FinanceScreen eski erken kapanan/toInt silme penceresi de aynı scoped delete/recheck diyaloğunu kullanır.
- Eksik/yanlış ACK taslağı ve aynı UUID'deki delta gövdesini korur; aynı PUT tekrarı yeni gider açmaz. HTTP422 düzeltmeye izin verir. Açık yeniden okuma güncel kaydı okuduktan sonra editörü kapatıp ana listeyi yeniler; ikinci PUT/sahte başarı üretmez. Rol/kurum/şube/oturum değişiminde eski pencere/yanıt kullanılamaz. Form bounded LazyColumn/IME padding/48dp; readonly yatay font2 aksiyon kontrolü geçti, gerçek A26 klavye/cihaz kabulü değil.
- **Güncel120 benzersiz native PASS,32 sınıf,0fail/error/skip:** final7 hedef/2 sınıf5m18s + bu iki sınıf dışındaki113 regresyon/30 sınıf13m57s. output/native-expense-edit-target-final-20261113.log/target-final-xml ve regression-20261113.log/regression-xml; frozen287 kaynak SHA'sı eşleşti. İlk6 hedef ve eski kaynaktaki partial regresyon yeni toplama eklenmedi; yenileme eksiği bulununca yalnız bu işin launcher/daemon/worker süreçleri durdurulup düzeltildi. Kullanıcı uygulamaları kapatılmadı. Final7+113 aynı kaynaktan ve disjoint'tir; tekrar başlatma.
- **Gerçek Kotlin→FastAPI/tempSQLite1PASS/1PGdeselected122.96s:**100seed+1 gider; web110.02 değişikliği native okunur; yeni edit client120.03 ve “Native ref” notunu yazar; committed edit ACK kaybında aynı delta tekrarı tek kaydı korur ve web API'den görülür.101 silme sonrası0 görünür,0yeni Payment/NotificationJob/Room yazımı,foreign404/veli403. output/native-expense-edit-real-api-20261113.json/log/xml ve real-api-xml; injected fixture oturumudur, native login/provider/cihaz kabulü değildir. UI yenileme düzeltmesinde client/model/bridge SHA'ları aynı kaldı; bu gerçek API testi tekrar edilmedi.
- Backend runtime ve standart940PASS/2 DB varyantı skip kabulü, frontend352/63 +TypeScript/Vite ve Expo8/web export değişmeyen kaynaklardan korunur. API'ye eklenen tek kaynak opt-in native_expense_edit_bridge.py testidir; standart test keşfine eklenmez. Uygulama backend/frontend kodu değişmedi.
- **Aynı kaynak debug APK PASS2m46s**, imza/aapt/paket/min24/target36/debugHTTP doğrulandı. Downloads: C:\Users\Merve\Downloads\SCS360-debug-20261113-3f2feef7.apk; SHA256 3f2feef7eedf70e03a42da86e8d64b74febebb71d84bcd9cc62d2120cee2fbd0;37238109byte. Immutable:C:\Okul360\.codex-build\artifacts\SCS360-Android-debug-expense-edit-20261113-3f2feef7.apk. Debug/emülatör HTTP varsayılanlı test sürümü; release/gerçek HTTPS/gerçek cihaz kabulü değildir.
- WIP6/API Mobile8f3a18c.../APIecb5b1f5..., UI düzeltmesi WIP7 Mobiled43ace3.../API915e4d76...; final normal push/ls-remote **Mobile 50bfbd60f2e7ae2185665d93515307ca020e6196 / API a6b57b96662ba8b799ac7ed57d3b251e08c28f15**, codex/source-sync-20261111. Mobile287/API-web816 güvenli kaynak,sır taraması0; publisher checkoutları temiz. output/native-expense-edit-accepted-20261113.json ve remotes-20261113.json. Root index/dirty/Main verileri korunur; DB/hesap/env/keystore/upload/cache/APK/log push yok; gerçek ödeme/mesaj/iade/deploy/main merge yok.

**Çalışan test/build/push işi kalmadı. Sıradaki somut iç iş:** native yeni gider formunun metin notu ve durum alanı web paritesi denetimi; aynı alan eşzamanlı gider düzenlemesinde revizyon/CAS politikasının kabulü (mevcut PUT web gibi son yazan davranışında, CAS garantisi verilmez); veli CRUD/sayfalama/hesap-öğrenci bağı, özel rol giriş/izin portalı ve kalan modüller. Genel finans eski online ödeme callback'leri de gerçek API paritesinde ayrıca denetlenecek. A26/iOS, gerçek HTTPS/sağlayıcı sandbox, mağaza SKU ve yayın imzası kabulü açık. İç işler bitmedi, otomasyon aktif. Son kullanım ordinary=true38/haftalık53; reset/kredi kullanılmadı.
<!-- native-expense-edit-20261113:end -->

<!-- native-expense-recheck-20261112:start -->
**13 Kasım: belirsiz gider silme sonrası açık liste yeniden okuma UX kabulü tamamlandı.**

- HTTP sonucu doğrulanamadığında “Listeyi yeniden oku” seçeneği mevcut kapsamda onRetry çağırıp diyaloğu kapatır; ikinci DELETE veya sahte silindi onayı üretmez. Kapsam değişirse eski callback listeyi yenileyemez. Normal seçili satır/onay/hata/readonly/yatay büyük yazı davranışları korundu.
- **113 benzersiz native PASS,30 sınıf,0fail/error/skip:**7 hedef/2 sınıf5m23s + bu iki sınıf dışlanarak106 regresyon/28 sınıf13m36s. İki XML arşivi disjoint; frozen282 kaynak SHA'sı final kontrolde de eşleşti. Aynı kaynak için testleri tekrar başlatma. output/native-expense-recheck-target-20261112.log/target-xml, regression-20261112.log/regression-xml, frozen ve accepted JSON. KSP AWT arka plan NPE'si hedef derleme logunda görüldü; derleme BUILD SUCCESSFUL ve7 testPASS tamamlandı; ürün hatası/kabul başarısızlığı diye sunulmaz.
- Backend940 PASS/2 DB varyantı skip, frontend352/63 +TypeScript/Vite ve Expo8/web export değişmeyen kaynak kabulünden korunur; tekrar yok. Yeni test izole HTTP +Robolectric/Compose UI sözleşmesidir. Önceki Kotlin/FastAPI/tempDB gider API kabulü değişmeyen istemci/backend için korunur; gerçek A26/iOS/sağlayıcı kabulü türetilmez.
- **Aynı kaynak debug APK assemblePASS1m; imza/aapt/paket/min24/target36/debugHTTP doğrulandı.** Downloads: C:\Users\Merve\Downloads\SCS360-debug-20261112-351de2e9.apk; SHA256 351de2e9a87f6981af11e754628d68377fab2e85cc531a8216964cb343a4f5ba; 37234884byte. Immutable: C:\Okul360\.codex-build\artifacts\SCS360-Android-debug-expense-recheck-20261112-351de2e9.apk. Debug/emülatör HTTP varsayılanlı test sürümü; üretim/release veya gerçek cihaz kabulü değildir. Önceki dca1cd57 APK önceki kaynağa aittir.
- Hedef WIP Mobile0d653add399f66abfa1d5db3aa5289f307644e96; final **Mobile d0f3121a28ad302cdd7352eca4cf47cfcf3bad65 / API 17280525254bbb44c0f0ec4c83f0030b694425c2**, codex/source-sync-20261111 normal push/ls-remote doğrulandı. Mobile282/API-web815 güvenli kaynak, sır taraması0. API runtime kodu değişmedi; yeni commit kabul belgesidir. output/native-expense-recheck-remotes-20261112.json. Kullanıcı root index/dirty/Main verileri korunur; DB/hesap/env/keystore/upload/cache/APK/log push yok; gerçek ödeme/mesaj/iade, deploy/main merge yok.

**Çalışan test/build/push işi kalmadı. Sıradaki somut iç iş:** native gider düzenleme/not referansı UI; ardından veli CRUD/sayfalama/hesap-öğrenci bağı, özel rol giriş/izin portalı ve diğer modüller. Belirsiz silme sonrası açık yeniden okuma maddesi kapandı. A26 klavye/scroll/font/dönüş, iOS/Mac, gerçek HTTPS/sağlayıcı sandbox, mağaza SKU ve yayın imzası kabulü açık; satış kabulü bitmedi, otomasyon aktif. Son kullanım ordinary=true0/haftalık47 (doğal pencere yenilenmesi; reset/kredi kullanılmadı). Önceki98 yeni işe başlamama notu bu tamamlanmış checkpoint içindi; sonraki iş öncesi güncel kullanım kontrol edilecek. Kullanıcı uygulamaları kapatılmadı.
<!-- native-expense-recheck-20261112:end -->

<!-- native-expense-delete-20261112:start -->
**12 Kasım: native finans portalında seçilen gideri silme onayı tamamlandı; genel satış kabulü açık.**

- Seçilen gerçek satırın açıklama, kategori, tarih, kuruşlu tutar ve UUID'si onayda gösterilir. Yalnız o UUID için canonical expenses DELETE çağrılır. Hatalı yanıt başarı/yerel silme/liste yenileme üretmez. Başarılı HTTP yanıtı sonrası Tamam ile yenileme; başka kurumun geç yanıtı kabul edilmez. Banka ödemesi/iade işlemi yok.
- Finans portalındaki silme düğmesi finance.write veya açık kurum seçmiş Root için görünür. Diyalog rol/kurum/şube/oturum kapsamına bağlı; kapsam değişince kapanır. LazyColumn, sınırlandırılmış yükseklik/genişlik ve 48dp kontroller kullanıldı. Salt okuma + uzun açıklama + yatay 780x360/font2 kabulü geçti; fiziksel A26/IME/iOS kabulü değildir.
- **112 benzersiz native PASS,30 sınıf,0fail/error/skip:** hedef6 test/2 sınıf 5m22s + bu iki sınıf dışlanarak kalan106/28 sınıf 12m46s. Aynı kaynakta geçmiş hedefler tekrar edilmedi; iki arşivde vaka çakışması yok. output/native-expense-delete-target-20261112.log/target-xml ve regression-20261112.log/regression-xml; frozen282 kaynak SHA'sı eşleşti. Yeni3 UI testi seçili ikinci satır/HTTP500→200, readonly büyük yazı ve geç workspace yanıtını doğruladı. Gerçek Kotlin/FastAPI/tempDB gider API sözleşmeleri önceki değişmeyen client/backend kabulünden korunur; bu yeni UI testleri izole loopback HTTP + Robolectric/Compose kullanır.
- Backend940 PASS/2 DB varyantı skip ve frontend352/63 +TypeScript/Vite kabulü kaynak SHA'ları aynı olduğu için korunur; yeniden test edilmedi. output/native-expense-delete-accepted-20261112.json. Expo/iOS gerçek cihaz kabulü türetilmez.
- **Aynı kaynak debug APK assemble PASS2m18s; imza/aapt/paket/min24/target36/debugHTTP doğrulandı.** Downloads: C:\Users\Merve\Downloads\SCS360-debug-20261112-dca1cd57.apk; SHA256 dca1cd57cd27b61c5ff268af77922415a3d19d546e45fe7667c153c2d6811a52; 37234568 byte. Immutable artifact: C:\Okul360\.codex-build\artifacts\SCS360-Android-debug-expense-delete-20261112-dca1cd57.apk. Debug/emülatör HTTP varsayılanlı test sürümü; üretim/release veya gerçek A26 kabulü değil. APK kaynak depolarına push edilmedi.
- WIP hedef checkpoint Mobile5d0b8d84277e71d13417b9c2d3d749c71f83ff46; ardından tam kabul **Mobile 8e1bb9baf82d84353fae9a7c77c40d635a76b945 / API 9176478aff0f41b6a6087e52ffa94cda77ae62d9**, codex/source-sync-20261111 normal push +ls-remote doğrulandı. Mobile282/API-web815 güvenli kaynak, sır taraması0; yayın checkoutları temiz. API'deki yeni commit kabul belgesi; backend/frontend runtime kodu değişmedi. output/native-expense-delete-remotes-20261112.json. Kullanıcı root index/dirty/Main verileri korunur; DB/hesap/env/keystore/upload/cache/log/APK push yok; deploy/main merge/gerçek ödeme/mesaj yok.

**Sıradaki somut iç iş:** native gider düzenleme/not referansı UI; silme yanıtı kaybında açık liste yeniden okuma UX; sonra veli CRUD/sayfalama/hesap-öğrenci bağı, özel rol giriş/izin portalı ve diğer modüller. Finans rolü portalındaki silme onayı maddesi kapandı. A26 klavye/scroll/font/dönüş, iOS/Mac, gerçek HTTPS/sağlayıcı sandbox, mağaza SKU ve yayın imzası kabulü açık. İç işler bitmedi; otomasyon aktif. Bu checkpoint'in çalışan test/build/push görevi kalmadı. APK öncesi ordinary=true80/haftalık44; limit/reset/credits aşımı yok. Açık kullanıcı uygulamaları kapatılmadı.
<!-- native-expense-delete-20261112:end -->

<!-- web-expense-create-20261112:start -->
**12 Kasım 22:11: web gider oluşturma tekrar güvenliği tamamlandı; genel satış kabulü açık.**

- Web formu POST öncesi gerçek işlem UUID'sini ve tam whitelist gövdesini hesap/kurum/şube kapsamlı sessionStorage'a yazar. Aynı sekmede yenileme/kapatıp açma ve kayıp ACK tekrarında aynı UUID/gövde kullanılır. Açık kapsam seçilir; gerçek minimal şube listesi tüm sayfalardan yüklenmeden yeni kayıt gönderilmez. İstanbul iş günü açık offset, kuruşlu tutar ve notlar korunur.
- UUID/actor/kurum/şube/açıklama/kategori/tutar/tarih/notlar sunucu yanıtında eşleşmeden başarı yok. Yanlış ACK, depolama hatası/bozulması, eksik şube sayfası, çift tıklama ve geç yanıt/yetki değişimi kapsandı. Onaylı sonuç Tamam ile bitirilir; eski editör yeni isteği ezemez/silemez. Gider listesi hata sonrası başarılı yeniden okumada eski hatayı temizler; kurum/oturum/yetki değişiminde eski modal kapanır.
- **Frontend352/352 PASS,63 dosya,0fail/skip,242.51s; TypeScript/Vite PASS.** Hedef8 test bu352 ile örtüşür. output/web-expense-create-target-20261112.log, full-20261112.log/json, build-20261112.log; frozen ve accepted JSON. İlk build testin config.params TypeScript unknown tipinden durdu; yalnız tip açıklaması düzeltildi, final build geçti. React/Vitest testleri izole mock transport kullanır; yeni gerçek tarayıcı→sunucu veya A26/provider kabulü iddiası yok.
- Backend ve native kaynak SHA'ları önceki kabul ile aynı: **940 backend PASS/2 DB varyant skip,109 native PASS** korunur; tekrar test/build yapılmadı. APK değişmedi: Downloads/SCS360-debug-20261112-ade581fd.apk hâlâ debug/emülatör API adresli test sürümü. Otomatik cihaz kurulumu veya production dağıtımı yok.
- **SCS360 normal push/ls-remote SHA f2f1bf7d7e4d1c7c4146c9608cecd85d61fe2092**, dal codex/source-sync-20261111. SCS360Mobile kaynak değişmedi, uzak SHA **f18ae47a2c14ddc2dbbf3dec8cf5f909e60ce233** doğrulandı; boş commit yapılmadı. Güvenli helper815 API-web/280mobile kaynak, sır taraması0, yayın checkoutları temiz. output/web-expense-create-remotes-20261112.json; kullanıcı index/dirty/Main verileri korunur; DB/env/hesap/keystore/APK/upload/log push yok.

**Sıradaki somut iç iş:** native gider düzenleme/not referansı UI ve finans rolü portalında silme kontrolü; sonra veli CRUD/sayfalama/hesap-öğrenci bağı, özel rol giriş/izin portalı ve kalan modüller. Web yeni gider formunun nonce/ACK maddesi kapandı; nonce göndermeyen diğer legacy istemciler için garanti türetilmez. Kurtarma sessionStorage ile aynı tarayıcı sekmesindedir; depolamayı temizlemek kurtarma yöntemi değildir. A26 klavye/scroll/büyük yazı/dönüş, iOS/Mac, gerçek HTTPS/sağlayıcı sandbox/mağaza ürünleri ve imzalı release kabulü açık. İç işler bitmedi; otomasyon aktif. Kullanım ordinary=true55/haftalık40 kontrol edildi; limit/reset/credits aşımı yok. Bu checkpoint'in çalışan test/build işi kalmadı.
<!-- web-expense-create-20261112:end -->

<!-- native-expense-20261112:start -->
**12 Kasım son checkpoint: gider oluşturma/listeleme/silme API'leri ve web değişikliklerinin native okunması iç kabulü geçti. Tam özellik/rol/satış paritesi bitmedi.**

- **Native109/109PASS**,29sınıf,0fail/error/skip,26m41s; output/native-expense-full-20261112.log ve full-xml. Dondurulmuş Kotlin/test/Gradle/manifest kaynağı aynı. Client2 + UI3 hedefleri bu109ile örtüşür; ekbenzersiz toplam sayılmaz. UIilk1fail iki 'Yeni gider' label eşleşmesiydi, dialogtag matcher düzeltildi, finalUI3PASS6m14s.
- **Backend940 benzersizPASS/yalnız2 DB varyantıskip:** tamSQLite535PASS/407skip25m58s + disposablePG407PASS/2skip/533deselected29m29s. output/backend-expense-merged-20261112.json. Invalidenum yalnızSQLite/kurum rowlock yarışı yalnızPG; karşıvaryantgeçer. Yeni Expense9case×2DB ve mevcut3case hedef21PASS74.47s bufullile örtüşür. İlk6FAIL/2PASS giderbugkontratı artık geçer; eski922full yeni giderkaynağına kabul diye kullanılmaz.
- **GerçekKotlin/FastAPI/tempSQLite1PASS/1PGdeselected204.71s:**100seed+1kalıcıUUIDexpense=101tümsayfa,kayıpcommittedACK→tekcreate;web110.02/category/calendar-dateedit→native;web/native101delete→0visible;0payment/notification/Roomyazımı;foreign404/veli403. output/native-expense-real-api-20261112.json/log/real-api-xml. NativeAuthentication/customrolelogin veya gerçekprovider/cihaz kabulü değildir.
- Shared expense_service ikiendpointi(/expenses ve/finance/expenses) aynıscope/row/persist'e bağlar. Decimal12/2,numeric/stringamount,gerçekbranch/actor,şubefiltre/deterministiksayfalama,softdeletefilter,optionalrequestUUID/orglock/replay409 ve schoolcalendar kullanılır. WebDateTime midnightoffset doğru güne yansır. Nonce vermeyen legacy/webcreate çağrıları idempotent diye sunulmaz.
- NativeExpenseClient/CreateSession scope+nonce/body prefs+ACK ile bağlı;localExpenses fallback/cache velegacyfakeexpid/branch-1/başarıtoasti kaldırıldı. FinancePortal örnek210000/45000/...giderleri kaldırıldı; gerçekstate,loading/error/knownempty,48dp/LazyColumn/IME/boundedform,permissionguard veScopechange kullanılır. GenelFinance gideri unknown durumda 'yok' demez, parasalkolonlar kuruş gösterir. Expense varsayılan sahteid/kategori/tarih/Muhasebe temizlendi. Bu gider kaydıdır, banka para çıkışı/fiş doğrulaması iddiası yok.
- Aynı kaynak **debugAPK PASS2m43s**,apksigner/aapt/appidcom.aistudio.okul360.hdtcca/min24/target36/debugHTTP doğrulandı. Downloads **C:\Users\Merve\Downloads\SCS360-debug-20261112-ade581fd.apk**,37231523byte,SHA256**ade581fd1a5d4c188159c36f9ba804086988a5eafd06afed4636a89178f0d954**. Immutable C:\Okul360\.codex-build\artifacts\SCS360-Android-debug-expense-20261112-ade581fd.apk. Debug/emülatör adresli test sürümü; production/A26 kurulum/gerçekcihaz kabulü yapılmadı. output/native-expense-accepted-20261112.json.
- **Normalpush/ls-remote:** Mobile **f18ae47a2c14ddc2dbbf3dec8cf5f909e60ce233**; API **22d93206dd95ddfe6c1c753792873a8750cf922b**; codex/source-sync-20261111.280mobile/812API kaynak,sır taraması0,yayıncheckoutlarıtemiz. output/native-expense-accepted-remotes-20261112.json. APK/DB/env/keystore/upload/log push edilmedi;Rootindex/dirty/hesaplar veMainverileri korunur. Deploy/mainmerge/gerçekmesaj/ödeme yok. Frontend344+TypeScript/Vite veExpo8+webexport değişmeyen kaynaktan korunur; tekrar yok.

**Bu checkpoint'in test/build işleri bitti, çalışan görev yok. Sıradaki iç iş:** native gider düzenleme ve not/belge referansı UI, finans rolünün portalındaki silme kontrolü ve webcreate durable nonce/ACK; sonra native veliCRUD/sayfalama/hesap-öğrenci bağı, özelrolelogin+izinportal (ADMIN taklidi yapma), diğer modüller. Mevcut nativeUIözellikleri korunarak tektekgerçekAPI/DTO/rol/kurum/şube kabulü gerekir. 'Giderler tüm özellikleriyle bitti' denmez. A26 klavye/scroll/font/dönüş,iOS/Mac,realHTTPS/provider sandbox,storeSKU/yayınimzası kabulü açık; önceden sorulan kullanıcıgirdileri bekliyor. İçişlerbitmedi, **otomasyonaktif**; yalnızdışkabul aşamasına gelinmedi. Sonusageordinary=true45/weekly38; yeniişöncesikontrol,100/ordinaryfalseise yeni geliştirme/test/build yok/reset/credits yok. Kullanıcıuygulamalarını kapatma/tekraristememe tercihi sürer.
<!-- native-expense-20261112:end -->


<!-- current-sales-gates-20261112 -->
| Satış kabul alanı | Güncel kanıt / açık iş |
|---|---|
| Native yeni tahakkuk | Gerçek API/tempDB + kalıcı UUID/kayıp yanıt/tek borç kabulü geçti; önceki tam100 ve APK6c206eb5 bu kaynaktı. |
| Native tahakkuk liste/düzenleme/iptal | İki kontrat/gerçekAPI/güncel104+aynıAPK kabulü geçti; editUI kuruş/ACK/taslak/scope düzeltmesi de104 içinde doğrulandı. |
| Backend güncel tam paket | Güncel940 benzersizPASS/2 DB varyantıskip; MainDB kullanılmadı, kaynak hashleri aynı. |
| Frontend | Kaynak tree09b428a7293452c4f2ee43fec293efc9ee4756c9 değişmedi;344/62 ve TypeScript/Vite kabulü korunur. |
| Giderler | Create/list/delete+webedit görünürlüğü109/native ve940/backend kabulünde; sahte giderler/localfallback kaldırıldı. Web create nonce/ACK352 frontend testinde, financeportal seçili silme/onaysız sonuç yeniden okuma113 native kabulünde geçti; native edit/notlar ve oluşturma metin notu/salt okunur sunucu durumu122 native +1 gerçek API kabulünde geçti; eşzamanlı düzenleme politikası ve kalan modüller açık. |
| Veli işlemleri | Backend parents API vardır; native bağımsız CRUD/sayfalama/hesap bağı ve öğrenci ilişkisi akışları tamamlanmadı. WorkspacePrincipal kurum seçimini doğru taşır; current_user.organization_id tek başına Root bug'ı sayılmaz. |
| Özel roller | SessionRolePolicy.primary bilinmeyen etkin slug'ı null döndürür; NativeAuthentication özel rolü reddeder. ADMIN taklidi olmadan izin tabanlı native portal ve her modül erişimi gerekli. API bridge tokenlı bileşen kabulü bu login açığını kapatmaz. |
| Diğer native modüller | Her yazma işlemi canonical DTO/rol/kurum/şube ve webde kalıcılık üzerinden ayrı kabul bekler; test sayısı tüm modüllerin eşitlendiği anlamına gelmez. |
| A26 / iOS | adb cihaz yok; gerçek klavye/scroll/font/dönüş/erişilebilirlik ve iPhone/Mac kabulü yapılmadı. |
| Ödeme sağlayıcıları | SaaS ve kurum merchant hesapları ayrıdır; gerçek sandbox hesapları/HTTPS callback ve seçili banka bilgisi olmadığı için gerçek sağlayıcı kabulü açık. Test adaptörü gerçek entegrasyon değildir. |
| Mağaza / release | Abonelik ürünleri yok; gerçek yayın imzası/versiyon/mağaza kabulü açık. Release ön kontrolü eksik API/HTTP adresini reddeder; debug APK yayın sürümü değildir. |

**Otomatik geliştirme durumu:** İç işler açık; yalnız dış kabul aşamasına gelinmedi, otomasyon durdurulmaz. Kaynaklar dondurulmuşken çalışan testleri tamamla; aynı kaynakta bitmiş testleri tekrar başlatma. A26/host/API/mağaza soruları zaten kullanıcıya soruldu; uygulamalarını kapatma veya tekrar kapatma isteği sorma.

<!-- native-debt-ledger-20261112:start -->
**12 Kasım son kabul checkpoint'i: tahakkuk create/list/edit/iptal iç kabulü geçti; bütün uygulama satış kabulü tamamlanmadı.**

- Güncel native **104/104 PASS**,27 sınıf,0fail/error/skip,12m53s. output/native-debt-edit-full-20261112.log ve native-debt-edit-full-xml-20261112. Kaynak Kotlin/test/Gradle/manifest SHA'ları frozen map ile birebir. Önceki100/102 ve hedef2'ler örtüşür; ayrı benzersiz toplam diye eklenmez.
- Backend tamSQLite526PASS/398skip25m48s + disposablePG398PASS/2skip/524deselected27m36s → **922 benzersiz PASS, yalnız2 belgelenmiş DB varyantı skip**. output/backend-ledger-merged-20261112.json. Invalidenum yalnızSQLite, bağımsız kurum rowlock yarışı yalnızPG; karşı DB varyantı geçer. Kaynak değişmedi; aynı testleri tekrar başlatma.
- Frontend tree09b428a7293452c4f2ee43fec293efc9ee4756c9 değişmedi:344/62+TypeScript/Vite korunur; Expo44 kaynak değişmedi:8test+webexport korunur. output/frontend-ledger-retained-20261112.json / expo-ledger-retained-20261112.json. iOS/cihaz kabulü değildir.
- NativeDebtCreateSession kalıcı UUID/body/kayıp ACK replay→tek borç; NativeDebtLedgerClient tam sayfa/scope/DTO/whitelist edit/ACK sonrası GET/gerçek iptal kullanır. Gerçek Kotlin→FastAPI/tempSQLite create ve ledger bridge'leri geçti; ledger102satır,110.02edit,paid edit/iptal422,iptal sonrası101,0yeni ödeme/bildirim,Room değişmez,foreign404/veli403. API core hash sonraki UI düzeltmesinde değişmedi.
- **Edit UI bug'ı düzeltildi:**100.01→100 truncation ve API öncesi kapanma kaldırıldı. FinanceDebtEditDialog kuruşu/taslağı korur; invalid0HTTP, HTTP422draft, pendingACK, Tamam sonrası reload,readonly/landscape/font2/48dp/scopechange iki UI testinde ve güncel104 içinde geçti. GenelFinanceScreen modalları scope-keyed; eski dialog kaldırıldı. Bu bir resmi fatura/makbuz değildir.
- Aynı kaynak **assembleDebug PASS2m33s**,apksigner/aapt/Paket/min24/target36/debugHTTP doğrulandı. Downloads **C:\Users\Merve\Downloads\SCS360-debug-20261112-08640430.apk**;37228515byte,SHA256**086404309caee39499ea308b91df988f7cfea0c1c8895e0ed6c39b3019ff437c**. İmmutable C:\Okul360\.codex-build\artifacts\SCS360-Android-debug-ledger-20261112-08640430.apk. Debug/emülatörAPI varsayılanı; fizikselA26/release kabulü değildir. output/native-debt-ledger-accepted-20261112.json.
- **Normalpush/ls-remote doğrulandı:** Mobile **4a7e6a4e9ff67634c00c6141f4345cbe42706ba1**; API **9160e707d8c8eeb1902908eae98bea777a213700**; codex/source-sync-20261111.275mobile/809API kaynak,sır taraması0; yayın checkoutları temiz. output/native-debt-ledger-accepted-remotes-20261112.json. Rootindex/dirty/Main kullanıcıverileri korunur; APK/log/DB/env/keystore/useruploads push edilmez. Mainmerge/deploy/gerçek mesaj/ödeme yok.

**Çalışan görev kalmadı; bu checkpoint'in test/build işlemleri tamamlandı. Sıradaki somut iç iş:** native gider listesinin Expense DTO/date/title/category ve boş API yanıtında localExpenses fallback'ini gerçek API ile düzelt; sonra native veli CRUD/sayfalama/hesap-öğrenci bağı, özel rol login/izin tabanlı native portal ve kalan modülleri ayrı web paritesiyle tamamla. Özel rol şu an SessionRolePolicy.primary null nedeniyle NativeAuthentication'da reddedilir; API bridge token kabulü login kabulü değildir. Root parent create current_user.organization_id, WorkspacePrincipal sayesinde seçilen kurumu taşır; doğrulamadan bug sayma.

A26 gerçek klavye/scroll/font/dönüş, iOS/Mac, gerçekHTTPS/provider sandbox, mağaza ürünleri ve yayın imzası dış kabulü açık; önce sorulan iki kullanıcı bilgisi bekliyor. Kullanıcının açık uygulamalarına dokunma/tekrar kapatma isteği sorma. İç işler bitmedi; **otomasyon aktif**, yalnız dış kabul aşamasına gelinmedi. Son usageordinary=true95/weekly30; yeni işten önce kontrol, herhangi100/ordinaryfalse ise geliştirme/test/build başlatma,reset/credits aşımı yok.
<!-- native-debt-ledger-20261112:end -->

<!-- native-debt-create-20261112:start -->
**12 Kasım — tahakkuk oluşturma gerçek API kabulü geçti; satış kabulü tamamlanmadı.** NativeDebtCreateSession gerçek öğrenci seçeneklerini tüm sayfalarıyla yükler, whitelist DTO ve kalıcı UUID/body kullanır. Kayıp yanıtta aynı işlem tekrar doğrulanır; tek borç oluşur. API öncesi Room/local borç yazımı ve sahte fatura kimliği kaldırıldı. FinancePortal ve genel FinanceScreen aynı native formu kullanır. Eski dialogun yeni bekleyen işlemi silmesi engellenir.

- Gerçek Kotlin → FastAPI / geçici SQLite: **1 PASS**, 1 PG varyantı seçilmedi, 305.19s. 102 seçenek, kayıp committed ACK sonrası tek 100.01 borç; 0 ödeme/0 bildirim işi ve Room ledger değişmez. output/native-debt-create-real-api-20261112.json ve ilgili log/XML. Client son kontrat testi 1 PASS/5m58s; ilk UI hedefleri 7 PASS/3m50s, farklı checkpoint olduğu için toplam diye eklenmez.
- Güncel tam Android **100/100 PASS**, 25 test sınıfı, hata/skip0,18m53s; output/native-debt-create-full-20261112.log ve full-xml. Dondurulmuş Kotlin/test/Gradle/manifest SHA birebir. Aynı kaynak debug APK assembleDebug PASS3m; imza/aapt/debug cleartext/paket/min24/target36 doğrulandı. Downloads C:/Users/Merve/Downloads/SCS360-debug-20261112-6c206eb5.apk;37228648byte,SHA2566c206eb55d0381e3a625f49340eeb6178e4788aa54f80096aa3ac5d242beae31. Emulator HTTP adresli debug sürüm; A26/release kabulü değildir. output/native-debt-create-accepted-20261112.json.
- Release ön kontrolü açık gerçek HTTPS API ve yayın imzası ister; eksik API ve HTTP emülatör adresini reddetmesi, release görevinden önce çalışması doğrulandı. Debug HTTP izni ayrı; release cleartext kapalı. Gerçek release/imza/mağaza kabulü değildir.
- Sonraki finans liste sözleşmesi backend'de hazır: branch_id erişimi, deterministik sayfalama, gerçek öğrenci/sınıf/ad/tarih/açıklama ve kuruşlu ledger alanları; liste ve detay aynı DTO. SQLite+PG 4 PASS/14.58s; 102 kayıt iki sayfa, aynı kurumda yetkisiz şube/başka kurum404, veli403, bozuk yabancı öğrenci bağlantısı görünmez. İlk test beklentilerinin 200/403 yerine mevcut güvenlik filtresinin404 verdiği düzeltildi; önceki başarısız koşular kabul sayılmaz. Aynı kaynakta debt create identity 12 PASS; önceki sayılarla örtüşür. Native liste/update/delete bağlantısı henüz açık.

Son yayın doğrulandı: SCS360Mobile 2b234e89462414870fbc6602f5a9dfd44865e666; SCS360 992ba5410e006196700bcc9155c6d930393ca2ce; codex/source-sync-20261111.270mobile/808API güvenli kaynak,sır taraması0; yayın checkoutları temiz. output/native-debt-create-accepted-remotes-20261112.json. Root index/dirty/Main DB/hesaplar ve açık kullanıcı uygulamaları korunuyor; gerçek ödeme/mesaj/deploy yok.

**Sıradaki:** native finans liste sayfalama/DTO/update/delete; ardından gider/veli/özel rol ve kalan modüller. Tahakkuk create bu checkpoint ile iç kabulden geçti; bütün satış kabulü tamamlanmadı. A26 adb bağlı değil; iPhone/Mac, gerçek HTTPS/provider ve mağaza ürünleri/yayın imzası dış kabulü açık. Kullanıcıya iki bilgi sorusu bekliyor; tekrar uygulama kapatma isteği veya sohbetten gizli anahtar isteme yok. İç işler bitmedi; otomasyon aktif. Son kullanım ordinary=true, primary48/weekly23; limit/reset/credits aşımı yok.
<!-- native-debt-create-20261112:end -->


**12 Kasım tahakkuk request_id backend checkpoint:** DebtCreate optionalrequest_id UUID eklendi. create_debt kurum kilidiyle aynı actor/org/student/branch/type/amount/due/description eşleşmesini kontrol eder; aynıUUID/body tekrarında mevcutid/replayedtrue döner. Değişmiş içerik/softdeleted/yabancınonce çakışması409; uniquepk yarışında IntegrityError sanitized409. Üye/öğrenci erişimi her denemede yeniden kontrol edilir; bildirim/ödeme yaratılmaz. Eski clientlar için optionalnonce geriye uyumludur; nonce vermeyen çağrı duplicate korumalı sayılmaz. Concurrentcreate yarışı bu serialretry testlerinde ayrıca kabul edilmedi.
SQLite+ayrıdisposablePG testleri: **30PASS87.34s** (3yeniidentitycase×2DB + mevcutmanuelödeme12×2DB), output/debt-create-identity-20261112.log/XML. Son IntegrityError yanıt düzenlemesinden sonra identity **6PASS20.31s**, output/debt-create-identity-final-20261112.log/XML.6 önceki30ileörtüşür;36benzersiz denmez. Replay1borç/0notificationjob, amount/type/description/due değişimi409, deleted409, invalidUUID422, foreign404/parent403 ve0yazma doğrulandı. Backend yeni değişti; eski906full kabulü bu nonce eki için tamtekrar sayılmaz, güncel kanıt hedef30+6dır. Frontend/Android kaynak değişmedi.
**SonAPK alındı ve kullanıcıya hazırlandı:** imza+SHA+aynıKotlin kaynağı doğrulandı. Downloads **C:/Users/Merve/Downloads/SCS360-debug-20261112-600e36ac.apk**,37227097byte,SHA256600e36ac272f0cd753b5ae18d59a158d46d6daa918ff3e90405fe562ca93188a. İmmutable kaynak .codex-build/artifacts/SCS360-Android-debug-invoice-draft-20261112-600e36ac.apk. Android değişmediği için yeniden build/test yok. Debug/emülatörAPI varsayılanı; fiziksel cihaz/production kabulü yapılmadı, kurulum/APKpush yok.
**Remote doğrulandı:** Mobile **1967f0e27c6b53e73272ddb7efa22fb09b788d5e**, API **614d90aeb90e78426f02737b6436551d5a4bd3a1**,codex/source-sync-20261111;267mobile/806APIkaynak/sır taraması0;izolecheckouttemiz/rootindexboş/dirty veMainveriler korunur. output/github-debt-create-identity-20261112.json. Gerçek mesaj/ödeme/deploy ve kullanıcıuygulamalarına müdahale yok.
**Sıradaki somut iç iş:** Native debtcreate session durableUUID/bodyyi aktör/workspace/şube kapsamında saklayıp bu endpoint'e whitelistDTO ile bağla. /debts/student-options finanswrite minimal gerçek seçenekleri tam sayfala; formdaki state.students varsayımı, VMfakeinvoiceNo/id ve APIöncesiRoomyazımı kaldır. Kayıpyanıt aynıUUID ile replay/ACK/hata/draft ve gerçekKotlin→FastAPI/tempDB kabulü gerekir; henüz tamamlanmadı. Sonraupdate/delete/satırDTOsayfalama/veli ve diğer açık modüller. Dışdevice/provider/store kabulü ayrı açık. OtomasyonACTIVE;içişlerbitmedi. Başlangıçordinary=true83/weekly13,reset/credits yok; sonraki yeni iş öncesi guardkontrol.


**12 Kasım tahakkuk formu UI checkpoint:** Legacy invoiceAlertDialog yerine bounded600dp/90%viewport/LazyColumn/IMEpad native FinanceInvoiceDraftDialog. Örnek15000tutar, sabit2026vade ve otomatikilk öğrenci seçimi kaldırıldı; açıklama/tutar/tarih boş, kullanıcı girer. Saltokuma düğmeleri kapalı/48dp; kuruş+vade+öğrenci validasyonu vardır. Submit sonrası başarı iddiası/otomatikclose yok, aynı açık taslak tekrar gönderilmez. Resmi fatura/makbuz üretilmediği açıklanır. **Bu UI kabulüdür; tahakkuk yazma akışının canonical DTO/idempotency kabulü değildir.** VM.addInvoice eski uydurma invoiceNo/id ve repository.addInvoice API öncesiRoom yazımı hâlâ açık ve öncelikli; bu yollar tamamlandı denmez.
**6/6etkilenenUItestPASS,0skip/fail/error5m41s**, output/native-invoice-draft-20261112.log/XML; actualFinancePortal formu açılır ve workspacechange kapanır, blankamount/due ve invaliddraft0callback, landscape780x360/sistemfont2/48dp/tamviewport/saltokuma kontrolü. Önceki AlertDialog idling senaryosu yeni forma karşı başarıyla geçti. Diğer13/14/93 testler eski checkpoint'tir; bu6onlara ek benzersiz toplam diye sunulmaz. Backend/frontend değişmedi;906backend ve344frontend kabulleri korunur, tekrar yok.
**AynıMainSHA debugAPK/imza PASS2m17s**,37227097byte,SHA256600e36ac272f0cd753b5ae18d59a158d46d6daa918ff3e90405fe562ca93188a;yerel C:/Okul360/.codex-build/artifacts/SCS360-Android-debug-invoice-draft-20261112-600e36ac.apk. output/native-invoice-draft-proof-20261112.json. Kurulum/deploy/APKpush/gerçeködeme/mesaj yok. **Remote doğrulandı:** Mobile **e320b35cda61b462f4f8af015c6886b935c56500**, API **a46ec9b9c130a6eaeb86f7720f593c5f53c921dc**,dal codex/source-sync-20261111;izolecheckouttemiz,267mobile/805APIkaynak/sır taraması0. WIP727d2cb6 tarihseldir. Rootindexboş/dirty veMainDB/hesap/kullanıcıuygulamaları korunur. output/github-native-invoice-draft-20261112.json.
**Sıradaki somut iç iş:** Native canonical borç/tahakkuk yazma: whitelistDebtCreate(debt_type,student_id,amount,due_date,description), serverUUID/ACK, durable request_id ile duplicate/kayıpyanıt güvenliği, finance.write minimal /debts/student-options tam sayfalama; Roomprewrite/fakeinvoiceNo kaldır. Form seçimini state.students varsayımı yerine yetkili seçeneklere bağla, gerçekAPI/tempDB kabulü yap. Legacy addInvoice/createDebt veupdate/delete akışları da aynı canonical sözleşmeye taşınmalı. Sonra ödeme/gider satır DTO/sayfalama/veli/customrolelogin/aylıkyoklama. PhysicalA26/IME/print/crypto/iOS/provider/HTTPS/store dış kabul açık. OtomasyonACTIVE;içişlerbitmedi. Son guardordinary=true79/weekly12;her yeni iş öncesi kontrol, herhangi100ise yeni geliştirme/test/build yok/reset/credits yok.


**12 Kasım finans UI kapsam checkpoint:** FinancePresentationScope aktör/kurum/workspace/şube/rol/izin/login durumuyla eşitlik anahtarıdır. FinancePortal tab/dialog/FAB state ve app-level makbuz/quickpayment state bu kapsamla sıfırlanır; yalnız liste yenilenmesi taslağı kapatmaz. Native cash/receipt eski immutable scope ile yeniden çizilirse içeriği hemen gizler ve kapanır; bekleyen tahsilat UUID/body silinmez. Backend değişmedi,906backend kabulü korunur.
**Güncel etkilenen14/14PASS,0skip/fail/error1m53s**, output/native-finance-scope-current-20261112.log/XML; branchchange gerçek FinancePortal tahsilat dialogunu/FAB kapatır, role/izin/actor/workspace/logout anahtarı değişir, ordinary refresh değişmez, stale receipt kapanır. Önceki93tam Android bu yeni UI kaynağı için full kabulü değildir; mevcut scope/cash/receipt14etkilenen vaka geçti. İlk üç hedefkoşuda13PASS/1invoiceAlertDialog idling/animasyon hatası vardı; yeni fatura dialoguna ilişkin UItest kabulü hâlâ açık. Son test gerçek tahsilat dialogu üzerinden güvenlik regresyonudur; önceki başarısızinvoice senaryosu tamamlandı denmez. Testler izole503HTTP, Main API/DB yok.
**Aynı kaynak APK/imza PASS2m46s**,37237522byte,SHA2561e903bbf4d65df9d943bebe90e78388f87355034220aa38a111b74ab0e4f5bc9;yerel C:/Okul360/.codex-build/artifacts/SCS360-Android-debug-finance-scope-20261112-1e903bbf.apk. output/native-finance-scope-proof-20261112.json;kurulum/APKpush yok. Remote Mobile **ec6c75ba1cd3a1945075f2e27da13c09ed815be1**, API **a44f4607550aca02176e1c541b97f86dd53b334c**,codex/source-sync-20261111.265mobile/805web-API kaynak,sır taraması0; izolecheckouttemiz/rootindexboş/dirty kullanıcıdeğişiklikleri korunur. WIPc85665dd tarihseldir. Gerçek mesaj/ödeme/deploy ve uygulama kapatma yok.
**Sonraki iş:** invoiceAlertDialog test idling ve fatura formunun canonical payload/gerçek seçenek/boş varsayılanları; sonra debt/payment/expense sayfalama/DTO, veliCRUD/customrolelogin/aylık yoklama. Fiziksel A26/IME/Androidprint/hardwarecrypto/iOS/provider/HTTPS/store kabulü ayrı açık. Otomasyon ACTIVE; içişler bitmedi. Değişmeyen backend/full testleri tekrarlama; yeni UI kapsamını14test kanıtından fazlası diye sunma. Son guardordinary=true49/weekly8;reset/credits yok.


<!-- native-receipt-20261112:start -->
**12 Kasım güncel makbuz/PDF ve tam test checkpoint:** Invoice/FinancePortal/repository örnek makbuz üretimi kaldırıldı; PaymentReceipt örnek kişi/kurum/numara varsayılanları boşaltıldı. NativeReceiptClient tüm borç-payment sayfalarını100er yükler; UUID/payment/debt/receipt bağını doğrular. Gerçek belge numarası/tarih/ACTIVE-CANCELLED durumu, tahsilat ve belge anındaki kalan öğrenci borcu gösterilir. Sunucu PDF Content-Type/%PDF/20MB sınırı ve immutable aktör/kapsam kontrolüyle indirilir; Android PrintManager aynı byte'ları kullanıcı PDFkaydetme/yazdırma arayüzüne aktarır. Gerçek cihaz print-service kabulü yapılmadı; yazdırıldı/indirildi iddiası yok. Backend payments debt_id filtresi erişim kontrolüyle ve debt_id/receipt_id metadata ile bağlandı.
**Güncel tam backend iki koşu birleşimi906benzersizPASS/2beklenenDBvaryantSKIP,0fail/error.** İlk full518PASS/390SKIP940.72s; PostgreSQL tamamlayıcı390PASS/2SKIP/516deselected1663.45s; tekrar eden2başarı tek sayıldı. Kalan2: unknown legacy enum yalnızSQLite; independent org row-lock race yalnızPostgreSQL. Her ikisinin desteklenenDB varyantı geçti. output/backend-full-receipt-20261112.log/XML + backend-pg-receipt-20261112.log/XML ve mergedJSON. PostgreSQL yalnız ayrı scs360_acceptance_receipt_20261112/127.0.0.1:55436, önceden çalışan testcluster; Main DB/account yok, mevcutPGsunucusu kapatılmadı. Backendkaynakları koşular boyunca aynı. Frontend değişmedi; önceki344PASS/tsc/Vite kabulü bu kaynak için korunur, gereksiz tekrar yok.
**Tam Android93/93PASS,0skip/fail/error24m50s**: output/native-receipt-full-20261112.log ve full-xml. Yeni3gerçekwire testi101makbuz/100sayfasınırı, empty/403, yanlışpayment/HTML-PDFret ve staleactor0HTTP kontrol eder. Main/testSHA freeze ile eşleşti. **Gerçek Kotlin/FastAPI/tempSQLite1PASS/1PGdeselected303.35s:** iki gerçekmakbuz/payment bağları + serverPDFheader; kayıpcommittedACK idempotency, kısmi30.01+10=40.01/kalan60,2receipt/2audit/2yalıtılmışnotificationjob/gerçekdelivery0,404/403. output/native-receipt-real-api-20261112.json/log/pytest/XML. Bu provider/physicalA26 kabulü değildir.
**Aynı kaynak debugAPK/imza PASS6m34s:** 37237517byte;SHA256 **fd65ce6b51b21fed9e67431eb5d69f9f2cb2e2ae172de545f5493ca15d762135**;min24/target36/com.aistudio.okul360.hdtcca. Yerel immutable **C:/Okul360/.codex-build/artifacts/SCS360-Android-debug-receipt-20261112-fd65ce6b.apk**; output/native-receipt-artifacts-20261112.json/accepted manifest. Varsayılan API emülatör10.0.2.2; gerçekHTTPS uydurulmadı. Kurulum/üretim dağıtım/APKpush yok. Eski90test/APK55eb0ed0 tarihseldir.
**Final remote doğrulandı:** Mobile **81c075c238521939d65c9f82b22edce1417bc1ae**, API **cfb521659daa17e8ba1cc5dfc96df5230e9cc986**, dal codex/source-sync-20261111. İzole checkout'lar temiz;263mobile/805web-API source,sır taraması0, localRootindex boş/dirty ve Mainveriler korunur. WIP50bdc57d/cc66ce34 ve ara548ab7fd/c46786c1 tarihseldir. DB/env/hesap/keystore/upload/cache/APK/log push edilmedi. output/github-native-receipt-checkpoint-20261112.json. Gerçek mesaj/ödeme/iade/deploy yok; kullanıcı uygulamaları kapatılmadı.
**Kullanıcının mevcut tam otomatik test ve push isteği bu checkpoint için tamamlandı. Tüm özelliklerin üretim kabulü tamamlanmış değildir.** Sonraki somut iç işler: native debt/payment/expense satır DTO/sayfalama/mutasyonları, portal dialog scope lifecycle, veliCRUD/customrolelogin, aylık/derse ait yoklama/diğermodüller. A26/IME/AndroidKeyStore/Androidprint/iOS ve gerçek provider/HTTPS/store kabulü dış bağımlılık. Otomasyon ACTIVE; yalnız dış adımlar kaldı denmez. Kaynak değişmeden tamamlanan906/93testi tekrar çalıştırma. Son başarılı usageordinary=true20/weekly3; reset/credits kullanılmadı.
<!-- native-receipt-20261112:end -->


<!-- native-cash-20261112:start -->
**12 Kasım güncel native nakit/havale tahsilat checkpoint:** API öncesi Room/öğrenci bakiyesi düşümü ve isme göre eşleştirme kaldırıldı. Legacy recordPayment yazmaz; sunucudaki güncel borcu yükleyen native editörü açar. Raw kart yolu success/paymentId üretmez. NativeCashCollection aktör/base/workspace/şube/borç anahtarında kalıcı UUID/body, ortak editör kilidi, değişmiş borç preflight, aynı isteği yeniden doğrulama ve sunucu ACK/makbuz kullanır. Yalnız CASH/BANK_TRANSFER/EFT whitelist, virgül/nokta kuruş girişi. Kısmi tahsilat yerelde PAID yapılmaz; OS bildirimi/SMS gönderildi iddiası yok. GetDebt org/branch metadata ile seçili kapsam doğrulanır. Yazma yetkisi yoksa kayıt düğmesi kapalı; Root açık workspace ister. Online sağlayıcı tahsilatı manuel defter kaydından ayrıdır.
**Tam native90/90PASS,0fail/error/skip16m49s**: output/native-cash-full-20261112.log ve full-xml. Source freeze output/native-cash-full-source-20261112.json; Main/test SHA sonrasında aynı. İlk11test9PASS/2UIFAIL (LazyColumn düğmesine kaydırmadan bakma), ikincihedef testte getOrNull sürüm hatasıyla derlenmedi; test düzeltilip güncel full geçti. Başarısız ara koşular kabul sayılmaz. Saltokuma/şube/kurum/staleactor0HTTP/kayıpACK/durableUUID/kuruşlar/2xfont320portre ve780yatay48dp/tamviewport testleri var; fizikselA26/IME kabulü değildir.
**Gerçek Kotlin/FastAPI/geçiciSQLite1PASS/1PGdeselected107.57s:** committed ilk POST yanıtı düşürüldü; aynıUUID/body tekrarında tek tahsilat. İkinci açık işlem farklıUUID;30.01CASH+10.00EFT=40.01, kalan60.00;2payment/2receipt/2PAYMENTaudit/2yalıtılmışoutboxjob, gerçekdelivery0. Seçili yanlışşube clientreddi, yabancı404/veli403 ve fazla ödeme reddi. output/native-cash-real-api-20261112.json/log/pytest/XML. Gerçek ödeme sağlayıcısı kabulü değildir. Backend bütünlük12PASS/12PGdeselected34.67s; PostgreSQL kabulü bu koşuda yok.
**Aynı Main SHA'dan debugAPK/imza PASS2m43s:** apksigner exit0/aapt com.aistudio.okul360.hdtcca,min24/target36;37237549byte;SHA256 **55eb0ed013c9fe44ae92b6e939448eac487e0a1650658c38d36039d979f5a3fd**. Yerel immutable **C:/Okul360/.codex-build/artifacts/SCS360-Android-debug-cash-20261112-55eb0ed0.apk**; output/native-cash-artifacts-20261112.json ve accepted manifest. API varsayılanı emülatör10.0.2.2; gerçekHTTPS uydurulmadı, kurulum/üretim yayınlama yok. Önceki c698454b/82test tarihseldir.
**Remote doğrulandı:** Mobile **d803b1581f4befdca096c291443b26a317ee5d6e**, API **f33de08c8301bbece0af92f4110b1d1630d999ce**, dal codex/source-sync-20261111. İzole checkout D:/Okul360-publish/SCS360Mobile ve SCS360 temiz;260mobile/805web-API kaynak,sır taraması0. WIPefca31a4/8066da38 ve24a2dc15/3e21d8b7 tarihseldir. DB/env/hesap/keystore/upload/cache/APK/log push edilmedi; Root index boş/dirty korunur, Main DB'ye işlem ve kullanıcı uygulamalarına müdahale yok. output/github-native-cash-checkpoint-20261112.json.
**Sonraki somut iç iş:** getReceiptForInvoice eski sentetik makbuz fallback ve ReceiptDialog(invoice) gerçek belgeye bağlanmalı; sonra borç/tahsilat/gider satır DTO/sayfalama ve veli CRUD. FinancePortal yerel dialoglarının workspace/şube değişiminde kapanması ve eski tutarın yeni kapsamta kalmaması için UI lifecycle kabulü ayrıca açık; istemci eski scope ile HTTP göndermez. Özel rol login, aylık/derse ait yoklama, diğer modüller; gerçek A26/IME/AndroidKeyStore/iOS/sağlayıcı/HTTPS/mağaza kabulü açık. Yalnız dış işler kaldı denmez; otomasyon ACTIVE.90testi kaynak değişmeden tekrarlama. Son guard ordinary=true36/weekly99; her yeni geliştirme/test/derlemeden önce kontrol et; herhangi100 ise yeni iş başlatma/reset/credits kullanma.
<!-- native-cash-20261112:end -->


<!-- native-finance-20261112:start -->
**12 Kasım güncel native finans özeti kabulü:** getFinanceSummary hata→sıfır fallback kaldırıldı. Webin /api/ai/payment-forecast kayıtlı defter servisi, sunucuda doğrulanan branch_id, BigDecimal/nullable DTO, hata/yenileme bağlı. Borca işlenen ödeme, tamamlanmış tahsilat, kalan ve gecikmiş borç ayrı gösterilir. Örnek para/yıllık/şube serileri ve öğrenci adına göre veli borcu eşleştirmesi kaldırıldı. Gider/net kasa/veli/şube serileri henüz bağlı değil; açıkça yüklenmedi denir. Borç/tahsilat satırları/mutasyonları henüz canonical kabul edilmedi; tüm finans eşitliği değildir.
**Tam native82/82PASS,0fail/error/skip17m48s**; output/native-finance-summary-full-20261112.log ve full-xml arşivi. İlk15test14PASS/1gerçekFAIL: ortak HTTP200/success:false unwrap hatası giderildi ve full geçti. Root görsel testi yavaştı, doğal tamamlandı; durdurma koruması sürecin zaten çıktığını gördü, hiçbir süreç kapatılmadı. Backend özet9PASS/8koşulluSKIP + ilgili analiz5PASS/5koşulluSKIP; bu koşu PostgreSQL tam kabulü değildir.
**Gerçek Kotlin/FastAPI/geçiciSQLite1PASS/1PGdeselected115.55s:**102borç tam toplam/kuruşlar, seçilişube101borç, tamamlanmış1tahsilat/pending+iptal hariç, yabancı404/veli403,4GET/0yazma, DB102borç+3ödeme sabit/bildirim işi0. output/native-finance-summary-real-api-20261112.json/log/pytest/XML. Gerçek ödeme sağlayıcısı kabulü değildir.
**Aynı Main Kotlin SHA'dan debug APK/imza PASS2m48s**, apksigner exit0/aapt com.aistudio.okul360.hdtcca/min24/target36;37248409byte;SHA256 **c698454ba3f7ca3a01521913d459495e67cc58310fa11c1dd94a347aad96e712**. Yerel immutable artifact **C:/Okul360/.codex-build/artifacts/SCS360-Android-debug-finance-summary-20261112-c698454b.apk**; output/native-finance-summary-artifacts-20261112.json ve accepted manifest. Varsayılan API emülatör10.0.2.2, gerçekHTTPS uydurulmadı; kurulum/üretim yayınlama yok. Eski79c6a7c5 APK tarihseldir.
**Remote doğrulandı:** Mobile **c75127bf755fc0a608e7dff12a95543b669d5267**, API **75630daa11615dd86ddb469b507fc32cea83ff20**, dal codex/source-sync-20261111. İzole checkout D:/Okul360-publish/SCS360Mobile ve SCS360 temiz;255mobile/804web-API kaynak/sır taraması0. WIPd87385f9/c215afc2 ve82test kaydı4966d0b4/5e41085f tarihseldir. DB/env/hesap/keystore/upload/cache/APK/log yayınlanmadı. Root index boş/dirty ve kullanıcı uygulamaları korunur. output/github-finance-summary-checkpoint-20261112.json.
**Sonraki somut iç iş:** native canonical borç/tahsilat satır sayfalama/DTO/payload/ACK; getInvoices/getDebts/getExpenses eski arayüz ve recordPayment/CreateInvoice mutasyonları.82testi kaynak değişmeden tekrarlama. Sonra veli bağlama/CRUD, özel rol native login/görünümü, aylık/derse ait yoklama ve diğer modüller. A26/IME/AndroidKeyStore/iOS ve gerçek sağlayıcı/HTTPS/mağaza kabulü açık. Yalnız dış işler kaldı denmez; otomasyon ACTIVE. Önceki primary100 bekleyişi doğal yenilenmeyle bitti; reset/credits yok. Son guard ordinary=true2/weekly94; her yeni geliştirme/test/derlemeden önce kontrol et.
<!-- native-finance-20261112:end -->


11 Kasım 2026 kullanıcı talebi: yüklü Android APK ile webin işlevleri eşit olmalı; A26'da tablo, kaydırma ve sayfa taşmaları düzeltilmeli. Kullanıcı A26'daki sürümün **yüklü Android APK** olduğunu doğruladı. Bağlı ADB cihazı bulunmuyor; gerçek A26 kabulü yapılmış sayılmaz.

**Kesin kullanıcı tercihi:** Mevcut native Android ekranları korunacak ve bütün işlemleri ayrı ayrı eşitlenecek. WebView/ortak web ekranına dönüşüm yapılmayacak; bu tercih için tekrar soru sorma.

## Kabul ölçütleri

- Başlık, gezinme, filtre ve işlem düğmeleri ekran içinde kalır. Uzun içerik sayfanın tamamını yatay kaydırmaz.
- Dar pencerede kartlar; seçilmiş tablo görünümünde yalnız tablonun sınırları içinde yatay kaydırma. Başlık ve satırlar aynı sütun genişliklerini ve kaydırma konumunu kullanır.
- Pencere/dönüş değişiminde yerleşim güncellenir. Sistem yazı ölçeği küçültülerek erişilebilirlik ayarı geçersiz kılınmaz.
- İşlem başarısı gerçek API onayına bağlıdır. Yetki/ağ hatası yerel kayıt, ödeme veya bildirim başarısı üretmez.
- Aynı hesap, kurum, rol, veri, filtre, sayfalama ve yazma kuralları iki istemcide de geçerlidir. Görünen aynı ekran adı eşitlik kanıtı değildir.
- Sağlayıcı/mağaza/cihaz kabulü ayrı kanıttır. Sentetik HTTP testleri gerçek ödeme kabulü değildir.

## Başlangıç envanteri

`output/app-web-contract-inventory-20261111.json` statik kaynak taramasıdır: web navigasyonunda65girdi; Kotlin Retrofit tarafında kaynakta referansı görülen167metot. Bunların44bildiriminde normalize edilmiş verb/path çifti mevcut OpenAPI kataloğunda bulunamadı. Bu44sayısı44canlıhata anlamına gelmez: eski fallback veya kullanılmayan dal olabilir. Örneğin repository.getInvoices gerçekte getDebts kullanır. Her çağrı yolu, payload ve DTO ayrıca doğrulanmalıdır.

Kesin bulunan farklar:

| Alan | Web/API | Android APK | Kabul durumu |
|---|---|---|---|
| Kurum/paket/üyelik yönetimi | Önceki tam web/API kabulü var | Gerçek paket CRUD, kurum açma/kapama, üyelik PUT ve açık workspace bağlı; manuel fatura/iade/uzlaştırma yer tutucuları var | Tam eşit değil |
| Yerel rol seçimi | JWT/kurum erişimi sunucuda | switchRole artık kimliği kopyalamaz; yalnız gerçek etkin rollerin görünümünü seçer. Eksik/legacy profil ADMIN olmaz; Root için gerçek is_super_admin gerekir. Alternatif login'deki e-postadan rol/örnek Firebase profili ve sahte token kaldırıldı |4rol testi ve tam38native test koşusunda geçti; gerçek API bağlam yarışları ayrıca açık |
| İzin/onay kayıtları | Gerçek kayıt API'si | Repository.getConsents hata halinde örnek gezi izinleri üretebiliyor | Eşit değil |
| Rehberlik yazımı | Gerçek API onayı | Repository.createGuidanceRecord hata halinde yalnız yerel listeye ekleyip başarı döndürebiliyor | Eşit değil |
| Diğer eski repository çağrıları |65web gezinme girdisi / mevcut OpenAPI | Bazı adlar eski endpoint ve yerel fallback kullanıyor; statik envanter hazır | İşlem bazlı kabul gerekli |
| SaaS mağaza ödemesi | Web/PWA sağlayıcı akışı ayrı | Store ürünleri/receipt entegrasyonu henüz yok; kapalı | Dış mağaza girdisi ve iç entegrasyon gerekli |
| Kurum tahsilatı | iyzico/PayTR/Craftgate/Sipay ve Craftgate bağlı banka POS | Hosted checkout + sunucu durum doğrulama bağlı | Gerçek sağlayıcı anahtarları/HTTPS kabulü bekliyor |

## Devam eden yerleşim düzeltmesi

Ortak tablo araçları başlık satırından ayrıldı.10sayfadaki14LazyColumn tablosuna ayrı viewport/scroll scope eklendi; finansın birbirini dışlayan sekmeleri ayrı scope anahtarı kullanır. Kolon ağırlıkları ve iç boşluklar başlık/veri için ortaktır. Minimum genişlikler ve yazı ölçeği okunabilir sütunları korur; kart modu gerçek içerik genişliğine göre seçilir. İşlem ikonlarının dokunma alanı48dp oldu. AppContentWrapper'ın genişlik kısıtı sırası ve ana içerik sarmalayıcıları düzeltildi.

Testler:8pencere (320×780,360×780,393×852,412×915,600×960,780×360,840×1100,1280×800dp) ×3yazı ölçeği (1,1.5,2); başlık/satır hizası, beraber kaydırma, sayfanın sabit kalması, içerik genişliği sınırı ve AUTO kart seçimi. İki test toplam48konfigürasyon adımı içerir. Gerçek Students/Platform ekranları için20senaryo da geçti: `output/native-responsive-tests-rechecked-20261111.log`18JUnitPASS1m38s. İlk deneme yalnız testte DpRect.width sürüm farkından derlenmedi; başarısız koşu kabul sayılmaz.

`output/native-all-responsive-20261111.log` tam native paket **38/38PASS5m45s** ve3yeni ekran görüntüsü üretti. Görsel inceleme, geometri testlerine rağmen Root2×yazı başlığının ekranı kapattığını buldu. Bu nedenle kabul kapanmadı: başlık+sekmeler listeye taşındı, sekmeler sticky/yatay erişilebilir oldu,6düğme grubu sarılır hale geldi; gerçek bekleyen fatura durumları sayılıyor. Root kritik kurum oluşturma düğmesinin büyük yazıda portrait/landscape erişilebilirliği ve ek landscape görseli yeni regresyondur. Son kaynakla `output/native-all-responsive-rechecked-20261111.log` çalışıyor; sonuç henüz yok. Önceki38PASS yeni Header kaynağının kabulü değildir. Orijinal greeting.png korunur; kayıt çıktıları output/native-* adlarında, cleanup kapalıdır.

Henüz açık: gerçek cihaz ve diğer native ekranlar, bütün API/payload/DTO eşitliği, repository'nin sahte yerel yazma/örnek izin fallback'leri; aktör/kurum değişiminde geç isteklerin ve kapsamı belirsiz önbelleğin gizliliği. Bu dosya tüm ekranların veya tüm testlerin bittiği beyanı değildir.

## Güncel checkpoint ve sonraki aşama

Responsive tam40/40PASS8m (`native-all-responsive-rechecked-20261111.log`); dört görsel incelendi, Root2×yazıda portre/yatay kritik düğme erişimi geçti. Kaynak SHA manifesti `native-responsive-checkpoint-20261111.json`. Gerçek A26 bağlı değil; mevcut APK eski.

Bundan sonraki API/oturum kaynağı henüz kabul edilmedi: epoch scope, gerçek login/me, AndroidKeyStore AES-GCM token kasası;118I/O kapsamı/144API catch'te sahte başarı kaldırıldı. Örnek izin ve rehberlik fallback tablosu önceki checkpoint durumudur; son kaynakta kaldırılmıştır, test bekler. Kurumsuz/aktörsüz legacy disk satırları korunur fakat gösterilmez; kapsamlı offline cache açık. Geç yanıt workspace/logout/branch/yetki değişiminde reddedilir. İki derleme OS native bellek yetersizliğiyle durdu; farklı JDK17/768MB tek-worker compile denemesi sürüyor.40PASS bu yeni kaynağı kapsamaz. Canonical endpoint/payload/DTO ve saf yerel ViewModel işlemleri hâlâ tek tek eşitlenecek; web/native tam eşit değildir.

## Güncel native API/oturum kabulü

`native-api-bound-scope-tests-20261111.log`: tam51/51PASS,0skip/0fail11m49s;145Kotlin SHA + XML kanıtı `native-api-bound-scope-accepted-20261111.json`. Token kasası, gerçek login/me, rol politikası, geç yanıt ve eski gövdenin yeni aktör tokenıyla gönderilmemesi geçti. Tüm Retrofit tanımları eager validate edildi; anket gövdesi wildcard hatası giderildi. Aynı tokenla yeniden giriş eski scope'u canlandırmaz. Önceki47koşu46PASS/1wildcardFAIL idi, başarı sayılmaz. Bu sentetik HTTP/Compose kabulüdür;44statik adayın canonical endpoint/payload/DTO eşitliği veya gerçek A26/sağlayıcı kabulü değildir.


### Native yoklama — 12 Kasım devam checkpoint

- Günlük yükleme/düzenleme gerçek FastAPI ve geçici SQLite üzerinden gerçek Kotlin istemcisinde geçti: 102öğrenci, iki sayfa, notes/version/HALF_DAY, aynı nonce/body kayıp yanıt tekrarı,409/403/404, tek audit, bildirim işi0.
- Tam Android58test PASS/0skip5m26s; ardından yalnız test görsel/kaydırma çağrıları değişti;3pencere/2xfont native render testi PASS ve görseller incelendi. Aynı uygulama kaynağından APK/imza PASS.
- Aylık/derse ait native yoklama API henüz bağlı değil; sahte takvim gösterilmez. Gerçek A26 kabulü değildir.
- Kaynak dalı codex/source-sync-20261111: Mobile dfcd16d, API fb53973e (remote doğrulandı).


### Native öğrenci/sınıf — 12 Kasım kabul checkpoint

- Gerçek geçiciSQLite/FastAPI/Kotlin istemci1PASS/1PGdeselected103s:102öğrenci sayfalama, CRUD/403/404/409/422, yalnız öğrenciyazma yetkili rolün minimal seçenekleri/oluşturması, sağlık notu korunması ve Room sentinel aynılığı.
- Tam Android74PASS/0skip13m5s; uygulama değişmeden test kaydırma/görsel güçlendirmesi sonrası UI10PASS7m37s.10ayrıca benzersiz vaka değildir.
- Üç gerçek ekran qualifierı/sistemfont2/48dp/tamviewport kontrolü;3nativePNG incelendi. Class-save rasteri senkron sorunu nedeniyle kanıt dışı; fizikselA26 kabulü değildir.
- Aynı uygulama kaynağı debugAPK/imza PASS; SHA79c6a7c5...,yerel artifactmanifest.
- Remote Mobile e793d594dd41a7c46210dee80158897ed40eb492; API6fcb3b6b9d83c49f37a40a38e6c49bd0767c4755, codex/source-sync-20261111.
- Veli ilişkileri, özel rol native login, finans ve diğer modüller açık. Sonraki öncelik getFinanceSummary hata durumunda0fallback ve canonical finans işlemleridir.

Son WIP normalpush: Mobile32ba2bbb508b8a6c5d04dd150c1db37ba37b25c6; API134a359f0c9b5577f46f7d4f1548192f0c2684fd;275mobile/809API,sır0,indexkorunur. UI2PASS kabul metadatası sıradaki normalpush ile güncelleniyor.

**12 Kasım 17:42 heartbeat — salt okuma gider keşfi (kaynak/test/build/push değişmedi):** ordinary=true primary99/weekly31. Son104/922 kabul ve08640430APK geçerli; index korunur. Native Retrofit **/api/expenses** kullanır (operations.py→operations_service); frontend ExpensesPage **/api/finance/expenses** kullanır. İki APIyi karıştırıp DTO bug'ı varsayma: /api/expenses listesi zaten title/date/category/branch_id döndürüyor. Ancak branch_id query parametresi route/service içinde yok; seçilen şube filtresi uygulanmıyor (tenant guard ayrıca yetkili dalları korur). ExpenseCreate(common.py) amount:str ister; native Expense.amount:Double display modeli POST ediliyor. Create yanıtı yalnız id/title/amount/date içerir; category/branch_id eksikliği native varsayılanları/localExpenses cache'i etkileyebilir. Boş liste cevabında localExpenses fallback hâlâ mevcut. Bunlar kod incelemesi bulguları; yeni gerçek API testi yapılmadı, gider kabulü verilmedi. **Sonraki iş:** iki gerçek endpoint'in geçici DB kontrat testiyle amount/branch/create-ACK farkını doğrula; selectedbranch ve canonical DTO'yu dar düzelt, boş API listesini authoritative tut. Aynı104/922 testleri kaynak değişmeden tekrarlama. Bu kontrolde yeni geliştirme/test/derleme başlatılmadı; kaynaklar önceki iki remote SHA ile aynı. Reset/credits kullanılmadı.

### 13 Kasım — kurum sahibi kurum içi tam erişim checkpoint

Kurum sahibi (`owner`) artık kurumuna ait tüm modül/sayfalara ve aynı kurumun tüm şubelerine erişir; kurum/şube kapsamı dışına çıkamaz. Web/native navigasyon ve API izin bağlamı eşitlendi. `super_admin`, SaaS platform yönetimi ve sohbet denetimi yalnız gerçek Root superadmin'de kaldı. Paket kotaları ve endpoint iş kuralları aynen uygulanır.

Kanıt: backend unit **4 passed**; backend SQLite API **2 passed, 2 PostgreSQL varyantı skipped** (tenant şube erişimi/başka kurum 404); frontend auth/navigation **76 passed**; Android hedef native gezinme testi **1 passed** (Gradle BUILD SUCCESSFUL). Gerçek cihaz/A26, PostgreSQL varyantları ve sağlayıcı kabulü bu testlerin kapsamı değildir.

Yayın: `codex/source-sync-20261111`; SCS360Mobile `1b3a93a55e6aa7b6466c4d59c78eeb16b831e9dc`, SCS360 `014bbafec088ddd664a1c33c0ec9d6e6bddc1148` (uzak SHA doğrulandı). İçerik WIP doğrulamasıdır; satış/üretim kabulü değildir.

Sonraki iş: kalan mobil modül işlemlerini web ile gerçek endpoint/DTO/yetki/kapsam üzerinden işlem bazlı karşılaştırmaya devam et; fiziksel A26/mağaza ve gerçek ödeme sağlayıcısı kabulini ayrı tut. Bu checkpoint gerçek cihaz, ödeme veya canlı yayın gerçekleştirmedi.

## 13 Kasım — yayın SHA tutarsızlığı

Gider notları kabul artefaktındaki remote SHA kayıtları doğrudan GitHub dalıyla eşleşmiyor; kabul manifestinde de üç bağımlı Android kaynak dosyasının hash’i sonradan değişmiş. Ayrıntı `docs/remote-expense-notes-verification-20261113.md`. Test edilmemiş parçalı kaynak push edilmedi; tüm geniş çalışma ağacı korunuyor. Sonraki adım kaynak snapshot’ını uzlaştırıp yalnız etkilenen kabul testlerini geçici SQLite/izole sağlayıcıyla çalıştırmak, sonra açıkça seçilmiş kaynakları normal push ile doğrulamak.

### Follow-up verification — 13 Kasım, 13:56

The claimed `fe7e…`/`5db9…` commits are not current branch heads, but the source is present: the source-sync helper copied the exact accepted 12 Android and 8 API/web expense files into the isolated publisher checkouts, after which both checkouts remained clean. Thus no code delta was needed; `git ls-remote` confirmed current heads Mobile `1b3a93a55e6aa7b6466c4d59c78eeb16b831e9dc`, SCS360 `cc3c88ac3f8951ae3757d760be303738aaa2f8f4`.

Affected regressions after the three Android file changes: backend temporary-SQLite expense contract **9 passed, 9 skipped** (PostgreSQL-specific cases); frontend expense form **8 passed**; Android `FinanceScopeUiTest` **3**, `NativeExpenseClientTest` **3**, and `NativeExpenseUiTest` **4** passed (10 total, Gradle BUILD SUCCESSFUL). No production DB or delivery provider was used. This verifies these focused contracts, not all mobile modules or physical A26 acceptance.

Next: continue parent/custom-role and remaining module API/DTO parity; track physical device, iOS, provider and store acceptance separately.

### Veli/özel rol eşitliği — 13 Kasım checkpoint

21/21 hedefli native test ve geçici SQLite üzerinden gerçek native giriş/API köprüsü geçti; veli işlemlerinde şube/öğretmen kapsamı, atomik bağlantı ve başka sınıf/kurum reddi doğrulandı. Android dalındaki ilgili kaynaklar mevcut yayın ağacıyla aynı. Eski remote SHA raporu başlığı göstermiyordu; güncel SHA ve sınırlar `docs/native-parent-parity-checkpoint-20261113.md` içinde. Kalan: operasyon modülleri ve legacy rol yönetimi API/DTO eşitliği; fiziksel cihaz/iOS/mağaza/sağlayıcı kabulü ayrı.

### Native kütüphane katalog CRUD — 13 Kasım

Kitap ayrıntı/düzenleme/silme akışı mevcut API ve gerçek rol yetkileriyle doğrulandı. UI hedefi 7/7; geçici SQLite üzerinden gerçek native API köprüsü 1/1. Eski katalog sürümünde 409, ödünç geçmişli silmede 409, salt-okur edit/delete 403; katalog/stok değişikliği kalıcı. Bu sonuç yalnız bu modül hedefini kapsar; A26 fiziksel kabulü ve diğer modüller tamamlanmış sayılmaz. Kayıt/push SHA bilgisi `docs/CALISMA_DURUMU.md` içinde yayın doğrulamasından sonra tamamlanacak.

SCS360Mobile native kaynak SHA `3ea8cdb0768c5249e44d847e8682226b3eff80e7`, SCS360 test/docs SHA `03aa0bf2792e4872a6a15f5c537f6896ede512d0`; iki uzak dal da `codex/source-sync-20261111` üzerinde doğrulandı.

### Kütüphane web/native liste sayfalaması — 13 Kasım

`/api/library/books` artık tenant-scoped paginated response verir ve iki istemcinin de kullandığı sorgu parametrelerini destekler. Arama webde sunucuya gider; Android sayfaları tüketir. Doğrulama: backend SQLite **7/7**, native UI **8/8**, gerçek Android API bridge (geçici SQLite) **1/1**, web UI **3/3**, frontend build başarılı; hedefli ESLint ve F821/F823 temiz. PG varyantı ve fiziksel cihaz bu checkpoint’te çalıştırılmadı.
Mobil liste istemcisi/testi `1b9447251a4e6a062d1f079a22659639285de796`, API ve geçici SQLite regresyonu `d34368bbda886be27412d5ab98ce2bf9cea216ee` SHA’larıyla `codex/source-sync-20261111` dalında doğrulandı.


### Web yoklama formu — 13 Kasım

Mevcut kayıt yükleme/düzenleme: backend 6/6 SQLite, 6 PostgreSQL varyantı skip; web UI 7/7; build başarılı. Yeni kayıt seçilmeden varsayılan “Geldi” yazılmaz. Ayrıntı `docs/native-attendance-editor-checkpoint-20261113.md`; tam mobil/A26 kabulü değildir.
Sınıf/tarih değişince mevcut yoklama sunucudan yeniden yüklenir; eski durum/not/version korunur. Yeni satırlar açıkça durum seçilene kadar UNRECORDED kalır ve yazılmaz. Hedefli backend SQLite 6/6 geçti (6 PostgreSQL varyantı skip), web UI 7/7 ve frontend build geçti. Ayrıntı: docs/native-attendance-editor-checkpoint-20261113.md. Tam native/web kabulü veya A26 fiziksel testi değildir.

Remote checkpoint: SCS360 codex/source-sync-20261111 653bcff455f63fc863dd028213e6e19408851fbb (normal push verified).

### 26 Kasım — Backend debug loglarında öğrenci/sınıf verisi

`/api/debts` debug çıktısındaki öğrenci UUID’leri ve `/api/classes` ile class repository içindeki örnek sınıf/öğretmen adları ve kimlikleri kaldırıldı. Yalnız hassas içerikli stdout yazımları silindi; API DTO/payload ve erişim akışı değiştirilmedi. Kod push SHA’sı `c8c3c33c9623e712a39d0355fec82382fc60351f`. Bu statik kaynak değişikliğidir; hedefli test çalıştırılmadı, canlı konteyner loglarında eski kayıtların silindiğini veya uçtan uca KVKK uyumunu kanıtlamaz.

### 13 Kasım — kütüphane hatırlatma UI WIP

Gerçek notification job oluşturmayan reminder API çağrısı web kütüphane ekranından ve teslim edildi metninden çıkarıldı. Target `library-reminder-availability.test.tsx` **1/1 PASS** (sandbox TEMP rename EPERM'inden sonra workspace temp klasörüyle). Backend endpointi doğrudan çağrıldığında yanıltıcı başarı cevabı vermeyi sürdürüyor; bu API düzeltmesi veya satış kabulü değildir. Sıradaki iş backend endpointini geçici DB ile izole edip, outbox/provider yokken başarı bildirmeyecek şekilde düzeltmek.

## 13 Kasım — kütüphane reminder API düzeltildi

Önceki UI WIP kaydındaki backend sahte başarı açığı kapandı: POST reminder artık library.write ister, tüm kimliklerde açık gönderilmedi mesajıyla 503 verir; bildirim gönderimi henüz uygulanmadığı için teslim iddiası yok. Geçici SQLite FastAPI hedefi 3 PASS/3 PostgreSQL varyantı deselected: writer503, reader/student.write403, anonim401; NotificationJob/Payment0. İlk sandbox koşusu sonuç vermedi, kesildi; tanılı izole DB koşusu6.58s geçti. Ayrıntı docs/library-reminder-api-checkpoint-20261113.md. Tüm modüller/tam test paketi/cihaz kabulü tamam denmez. Sonraki iç iş native personel izin/nöbet DTO/yetki ve server readback eşitliği.
Yayın: SCS360 codex/source-sync-20261111 remote SHA 38eda44bac1f167a9a3aace6748e8d457d11c68e; normal push/ls-remote doğrulandı. Mobile kaynağı bu checkpointte değişmedi. Root index SHA 451980ef4e031c79a2ee6992ed06eac424c8ef3e aynı; unrelated WIP korunur.


## 13 Kasım — native personel izin API checkpoint

İki native gezinme yolu korunarak gerçek izin/nöbet GET, izin POST, review PUT ve kalıcı liste readback bağlandı. Yerel izin kimliği/onay ve sahte bildirim/uydurma değerlendirme gerekçeleri kaldırıldı. Form boş tarihlerle açılır, gün sayısı tarihlerden hesaplanır; onay/readback gelmeden kapanmaz. Yatay/büyük yazıda AlertDialog non-idle hatası bounded native Dialog ile düzeltildi. Final benzersiz native hedefler5client+1UI=6PASS; ayrı geçici SQLite API1PASS/1PGdeselected. Önceki4 ve başarısızUI koşuları final sayıya eklenmedi. Ayrıntı docs/native-staff-checkpoint-20261113.md. Sıradaki iç iş gerçek kullanıcı/şube seçenekleriyle native nöbet oluşturma, açık review yorum girişi ve personel rol/kapsam varyantları; sonra kalan operasyon modülleri. Tam parite/cihaz/iOS/sağlayıcı/mağaza/release kabulü verilmedi.

Yayın doğrulandı (normal push/ls-remote): codex/source-sync-20261111 Mobile f21f8934ce211faa542337ed205f8f4d982e8fd9; SCS360 dacdc2a638d7d0eb4a25580152927fee91c89391. Root index451980ef4e031c79a2ee6992ed06eac424c8ef3e korundu. Gerçek mesaj/ödeme/iade/deploy yok. Bu checkpointte APK üretilmedi; önceki APK yeni personel değişikliklerini içermez.

## Güvenlik ve KVKK

- Web cookie oturumu WIP: backend HttpOnly access/refresh cookie uçları, CSRF+Origin doğrulaması, frontend token depolamama ve refresh akışı eklendi. Android bearer auth değişmedi. Backend 4/4, frontend 27/27, TypeScript, compileall ve Ruff geçti. Dış firewall/TLS/WAF, dağıtık rate limit, pentest ve KVKK işletme kabulü açık. Kaynak SHA yayın sonrası kaydedilecek.
- Nginx başlıkları WIP: HSTS, eşit CSP (`object-src 'none'` dahil) ve proxy upstream sürüm başlığı gizleme kaynakta eklendi. Canlı alan adı/edge config doğrulanmadı. `security.txt`, gerçek ve izlenen bildirim kanalı belirlenmediği için açık.

### Auth/CSRF, limiter ve Nginx regression kabulü (WIP)

İzole checkout'taki local WIP'nin cookie/CSRF'yi kaldırıp web token'larını local/session storage'a aldığı ve Nginx/limiter güvenlik ayarlarını düşürdüğü incelendi. Bu çalışma ağacındaki WIP güvenli kaynak HEAD durumuna geri alındı; canlı deploy yok. Backend `test_security_hardening.py` + `test_web_session_security.py`: **27 PASS**. Frontend auth store, API refresh ve app: **18 PASS**. Backend ilk koşuda yeni zorunlu TCKN key alanı eksik test fixture nedeniyle başarısız oldu; sentetik fixture eklendikten sonra aynı grup geçti. Frontend ilk app fixture bearer state kullandığından cookie modeliyle uyumsuzdu; cookie state ile düzeltildikten sonra geçti. Local WIP kaynakları remote'a alınmadı; bu checkpoint yalnız hedef test/dokümanları içerir. Onaylı security.txt iletişim adresi, gerçek prod HTTPS/edge yanıtı, provider/cihaz ve KVKK işletme kabulü açık kalır. Checkpoint SHA `84c8db9788a3f262fb2b57e3df12c578a71d29a9` normal push/`ls-remote` ile doğrulandı. WIP; production acceptance değildir.

### 26 Kasım 2026 — Kimlik verisi ve checkout kabul testleri (WIP)

İzole backend: **7 birim PASS**, ilgili tenant/şube/checkout regresyonları **20 PASS / 17 SKIP**, kurum tax identifier liste dışı/owner read+audit senaryosu **1 PASS / 1 SKIP**. İzole frontend checkout: **4 PASS** (kimlik alanı varsayılan maskesi/göster-gizle ve ödeme/iade readback). SlowAPI reminder endpoint importundaki eksik `Request` parametresi düzeltildi; checkout `Cache-Control` assertion'ı `no-store` direktifi varlığını kontrol ediyor. Bu testler geçici DB/fixture ve component testidir; provider, cihaz veya prod acceptance değildir.

Canlı salt-okunur HEAD/GET gözlemi: HTTP 200, `Server: nginx/1.18.0 (Ubuntu)`, `X-Content-Type-Options: nosniff`; bu yanıtta HSTS/CSP/frame/referrer/permissions başlıkları görülmedi. `/.well-known/security.txt` SPA HTML döndürüyor. Deployment yapılmadı. Onaylı izlenen güvenlik iletişim adresi, gerçek TLS/edge başlıkları ve auth/CSRF WIP incelemesi açık. Remote başlangıç SHA `802401cbc02f0e16fec314c44dbb971d169d1282`; test checkpoint SHA `93fff979ef5cad2864ffc0ad9f77a5055601fffd` normal push/`ls-remote` ile doğrulandı. **WIP; canlıya hazır, eksiksiz siber güvenlik veya KVKK uyumu kabulü değildir.**
- Normal push/`ls-remote` doğrulandı: SCS360 `codex/source-sync-20261111` SHA `7892eb31aad20e3847cc40f89fa877cf158aa402`. Canlı edge'e dağıtım veya güvenlik kabulü değildir.
- Paylaşımlı Redis rate-limit WIP: üretim başlangıcı authenticated shared store olmadan reddediliyor; Compose servisi özel iç ağda ve dış portsuz. İzole config 17/17, YAML kontrolü ve backend/frontend auditleri geçti. İlk dev audit Black CVE-2026-114134 buldu; 26.10.1 ile giderildi. Docker yok; gerçek ortak sayaç doğrulanmadı.
- Normal push/`ls-remote` doğrulandı: SCS360 `codex/source-sync-20261111` SHA `436938cc9e2ea71ff36802885aa3bc3232738306`. Gerçek Redis/Docker ve üretim kabulü değildir.
- Geliştirici bağımlılık düzeltmesi push doğrulandı: SCS360 `codex/source-sync-20261111` SHA `81195e5722cc42cc38d5567dd2888ea0896cde9a`. WIP; canlı/KVKK kabulü değildir.
- Nginx asset başlık kalıtımı WIP: `/assets/` alt konumunda `add_header` üst seviye başlıkları düşürebildiği için güvenlik başlıkları bu konuma da eklendi; HSTS `includeSubDomains` ayarı kaynakta. Hedefli backend 18/18, Ruff geçti. Statik metin testi Nginx davranışını/container’ı veya canlı edge’i doğrulamaz; alt alan adlarının HTTPS envanteri ve Nginx runtime testi açık.
- Normal push/`ls-remote` doğrulandı: SCS360 `codex/source-sync-20261111` SHA `d4864250ea4de148c0bbe1b0090543f6d3624246`. Canlı dağıtım veya güvenlik kabulü değildir.
- Devam kaydı SHA: SCS360 `codex/source-sync-20261111` `48596b7bed2a67b4b3b0361c1ef15e9f848b8ce3`. WIP; `nginx -t`, gerçek TLS/edge ve alt alan adı kontrolü bekliyor.
- CSRF hata yanıtı WIP: özel 403 dönüşü `Permissions-Policy`, API no-store ve diğer güvenlik başlıklarını içeriyor. Hedefli backend 19/19, Ruff geçti. SCS360 `codex/source-sync-20261111` SHA `9db5bbd0107f6bea7d93a98b449175d61ecc065b`; gerçek Nginx/TLS kabulü değildir.
- Public Nginx başlık tekilleştirmesi WIP: proxy upstream’den `Server`, `X-Powered-By` ve security headers kopyalarını gizliyor. Statik regresyon dahil backend 20/20, Ruff geçti. Nginx runtime/container ve TLS edge doğrulanmadı. SCS360 `codex/source-sync-20261111` SHA `63bd0120db199cf041b0125a07a9740a0cecf798`.
- Rate-limit Redis WIP: remote `redis://` artık reddediliyor; `rediss://` veya yalnız private Compose `rate-limit-store` bağlantısı kabul ediliyor. Hedefli backend 22/22, Ruff geçti. Redis/TLS runtime testi yok. SCS360 `codex/source-sync-20261111` SHA `d249c2976ca645fa329ff3bbc8e92e05ac85d51f`.
- Nginx host routing WIP: bilinmeyen `Host` default vhost’ta 444 ile reddediliyor. Nginx statik config kontrolleri dahil backend 23/23, Ruff geçti; Nginx runtime ve canlı TLS edge doğrulanmadı. SCS360 `codex/source-sync-20261111` SHA `1d5221973d86d4b8f9538c5b0020a70824e1d632`.
- Güvenlik devam notlarının çakışan tekrarları temizlendi; Web cookie durumu ve `includeSubDomains` dağıtım koşulu tutarlı biçimde kaydedildi. Normal push/`ls-remote`: SCS360 `codex/source-sync-20261111` SHA `88fb67803249d62aa5c55a750504306dc5c53127`. WIP; canlı kabulü değildir.

### 26 Kasım — Veli analizi hata ve log mahremiyeti

Veli analiz endpoint’inde kişisel/metrik debug çıktıları kaldırıldı; beklenmeyen hata API iç hata metni/traceback’ini açmadan 503 döner, sunucuda yalnız exception türü kaydedilir. Kaynak SCS360 `codex/source-sync-20261111` SHA `6e8c21ee`; hedefli API/frontend testi çalıştırılmadı. Bu yalnız tek endpoint’tir; aynı analiz dosyasındaki diğer eski hata/log yolları ve canlı loglar ayrıca incelenmeli.

### 26 Kasım — Web analiz hata konsolu

Parent/class analiz çağrılarının Axios hata nesnesini `console.error` ile yazması kaldırıldı. `reportClientError` üretimde sessizdir; DEV’de yalnız whitelist hata alanları yazar. SCS360 kaynak SHA `fe88e0eb`; frontend testi/build çalıştırılmadı. Tüm istemci konsol çıktılarının genel denetimi tamamlanmadı.

### 26 Kasım — Ödev analizi hata mahremiyeti

`/api/ai/ai-homework-analysis` exception metni ve traceback’i stdout’a yazmıyor; boş/sıfır değerlerle yanlış başarı vermek yerine genel 503 döndürüyor ve hata türünü kaydediyor. SCS360 kaynak SHA `6ab1a930`; hedefli test çalıştırılmadı. Bu analiz router’ının kalan eski hata yolları ayrıca taranmalı.

### 26 Kasım — Veli/iletişim analiz hataları

Parent satisfaction’ın bildirim/duyuru sorgu hatalarında sessizce kısmi başarı döndürmesi kaldırıldı; hata genel 503 olur. Veli memnuniyeti ve iletişim analizleri exception içeriği/traceback’i dışa veya loga yazmaz; yalnız hata türü loglanır. SCS360 kaynak SHA `494cd631`; hedefli test çalıştırılmadı. Diğer AI analiz yolları tamamlanmış sayılmaz.

### 26 Kasım — Analiz placeholder’ları kapatıldı

Personel analiz hatası iç detay/traceback döndürmüyor. Veriye bağlı olmayan kütüphane ve kart analizleri kart numarasını da yansıtan sıfır/tahmin placeholder’ları sunmuyor; şimdilik genel 503. SCS360 SHA `39b92001`; hedefli test çalıştırılmadı. Gerçek tenant-scoped analiz DTO’ları daha sonra eklenmeli.

### 26 Kasım — Kalan AI analiz hata yolları

Parent-engagement ve kurum/sınıf/personel/kaynak/risk/operasyonel analiz catch blokları kişisel exception/traceback içeriği yazmaz; boş metrikle sahte başarı yerine genel 503 döndürür, beklenen `AppException` durumları korunur. SCS360 `codex/source-sync-20261111` SHA `4d9fcfea50e35f4f1a0b66ebdb1dd16c1279e1fa` doğrulandı. Test/build çalıştırılmadı. Bu kaynak checkpoint’i canlı/kapsamlı güvenlik veya KVKK kabulü değildir; başka endpointler ve runtime hâlâ incelenmeli.

### 26 Kasım — Chatbot log mahremiyeti

Chatbot route, intent handler, context/history/date servisleri ve OpenAI/Ollama adaptörlerindeki hata ayrıntısı/traceback logları kaldırıldı; sabit işlem etiketi ve exception sınıfı kalıyor. SCS360 SHA `f9107087bf303fac105df0f5c27c178bfbe01b99`; hedefli test/build yok. Başka backend logları ve harici LLM veri aktarımı bu checkpoint’te denetlenmedi.

Chatbot intent sorgusu, beklenmeyen dönem metni ve LLM JSON parse gövdesi de logdan çıkarıldı. SCS360 `codex/source-sync-20261111` SHA `f4a635a9dbe494ff27591b26bfb00d56e673c260`; statik diff kontrolü geçti, test/build yapılmadı. Harici sağlayıcıya gönderilen kişisel verilerin kapsamı hâlâ canlı öncesi açık.

### 26 Kasım — Chatbot prompt veri minimizasyonu

Intent endpoint'ine geçmişteki serbest mesajlar yerine yalnız bilinen intent etiketleri eklenir; mevcut sorgu metni hâlâ LLM'ye gider ve harici sağlayıcı varsayılan kapalıdır. SCS360 SHA `4b7faf049fd1cb083aa0a96fb2e393d3f361f3df`. Test/build yok; bu KVKK veya sağlayıcı kabulü değildir.
Chatbot request loglarında sorgu metni ve kullanıcı/öğrenci/öğretmen/kurum UUID'leri artık yoktur; test/build yapılmadı. SHA `dd386dd1c4e12778ce7ddfb1ac467e9d899116b7`; eski canlı loglar ve audit ekranı erişimi ayrı doğrulanacak.

## Güvenlik kabul durumu — chatbot veri dışa aktarımı (WIP)

- Ham audit okuma/geri bildirim yazma `CHATBOT_AUDIT_TEXT_ACCESS_ALLOWED=true`; dataset export ayrıca `CHATBOT_DATASET_EXPORT_ALLOWED=true` ve seçili kurum çalışma alanı gerektirir. İki ayar da varsayılan kapalıdır.
- Bu kaynak katmanı kontrolüdür. Sağlayıcı/amaç/hukuki dayanak, aydınlatma ve gerekli izin, alan minimizasyonu, eğitim ortamı, saklama/silme ve canlı yapılandırma doğrulanmadan güvenlik ya da KVKK kabulü sayılmaz.
- Statik `git diff --check` geçti; test veya derleme yapılmadı.
- Kaynak commit SCS360 `codex/source-sync-20261111` SHA `245301330cc4dfc7d0d8f0783be543bc2a804c24` normal push ve `ls-remote` ile doğrulandı. Sonraki somut inceleme: tenant audit endpoint'inde tam sohbet metni, operatör erişim izi ve saklama/silme.
- Raw audit okumak/düzeltmek `CHATBOT_AUDIT_TEXT_ACCESS_ALLOWED=true`; indirmek ayrıca `CHATBOT_DATASET_EXPORT_ALLOWED=true` gerektirir. SCS360 kaynak SHA `d0d37a234eefbca57c7f989f1c7b1ac8d1a99ea8` normal push ve `ls-remote` ile doğrulandı. Test/build yok; bu KVKK/canlı kabulü değildir.
- Ham chatbot audit saklama `CHATBOT_AUDIT_STORAGE_ALLOWED=true` gerektirir; ayar kapalıyken audit metrikleri ve kullanıcı konuşma geçmişi 503 döner. Önceden kaydedilen kayıtlar/loglar burada silinmez. Statik diff kontrolü dışında test/build yok.
- Kaynak SHA `e309e80f87bd3e67d05a1d07cca7325f41d2c13c` normal push/`ls-remote` ile doğrulandı. Önceki DB/yedek/log kayıtları için erişim izi, saklama süresi ve doğrulanmış silme akışı açık.
- Yeni audit metadata'sı öğrenci ve öğretmen UUID alanlarını içermez; geçmiş satırlar temizlenmiş değildir.
- Audit API/UI gönderen adını, kullanıcı/kurum kimliğini, session ID'yi ve dahili metadata'yı dışarı vermez; soru/yanıt erişimi varsayılan-kapalı audit-text gate ve tenant scope gerektirir. SCS360 SHA `42312556bb7fc68d9bd9c0cfff6060cca35c051b` doğrulandı; eski verinin retention/silme kabulü açık.
- Audit API/UI gönderen adını, kullanıcı/kurum kimliğini, session ID'yi ve dahili metadata'yı dışarı vermez; soru/yanıt erişimi ayrı varsayılan-kapalı kapı ve tenant scope gerektirir. Statik diff kontrolü; test/build yok.
- Bu kaynak checkpoint SCS360 `codex/source-sync-20261111` SHA `867c48278b74ce2f0e68250890fc80bf728123bb` normal push/`ls-remote` ile doğrulandı. Test/build yok; geçmiş verinin saklama/silme kabulü açık.

Chatbot dış LLM hedefleri açık transfer ayarına ek olarak `CHATBOT_EXTERNAL_DATA_TRANSFER_HOSTS` içinde tam host eşleşmesi ve HTTPS/443 gerektirir; allowlist varsayılan boştur. Statik diff kontrolü dışında test/build çalıştırılmadı. Dış ağ egress ve veri işleme şartları ayrıca doğrulanmalı.
Parola sıfırlama tokenı paint öncesi component state'e alınır ve history replace ile URL'den çıkarılır. SCS360 SHA `798d7f1521f8b4e150e70f4c9fbcf9948141335a` push/`ls-remote` ile doğrulandı; statik diff dışında test/build yok. Mail/ingress logları ayrıca incelenmeli.
Kaynak checkpoint SCS360 `codex/source-sync-20261111` SHA `1f69701d2d656a1374d7ba67b10bb1dd8843f639` push/`ls-remote` ile doğrulandı. Canlı DNS/firewall egress ve sağlayıcı veri işleme kabulü yapılmadı.

### 26 Kasım — Chatbot veri export filtresi (WIP)

Dışa aktarım artık seçili kurum kapsamından yalnız onaylanmış (`VERIFIED`) ve eğitim için hazır işaretlenmiş (`is_fine_tuning_ready=true`) kayıtları verir; API, UI parametrelerinden bağımsız olarak bu filtreleri uygular. Kurum seçilmemiş istek reddedilir. Statik `git diff --check` geçti; test/build yok. SCS360 `codex/source-sync-20261111` SHA `670122f94b9c2b46576b2802e5c4adb50b20aecc` normal push ve `ls-remote` ile doğrulandı. Canlı dağıtım, hukuki/KVKK ya da sağlayıcı kabulü değildir; erişim izi ve veri saklama/silme çalışması açık.

Chatbot dataset export uç noktası ortak rate-limit deposunda IP başına `2/minute` ile sınırlandı. Statik diff kontrolü; test/derleme/runtime yok. SCS360 SHA `31b346722baebd049590ef02d714999c2e9c96ea`. WIP; rate-limit deposunun dağıtık runtime ve 429 güvenlik başlıkları doğrulanmalı.

### 26 Kasım — Parola reset tokenının fragment kullanması (WIP)

Yeni e-posta linklerinde token `#token=` fragment’inde; istemci fragment veya eski query tokenını ilk aşamada belleğe alıp URL geçmişini temizliyor. Query fallback yalnız eski link uyumluluğu içindir ve eski ilk istek/log kayıtlarındaki tokenları geri silemez. Statik diff kontrolü geçti; test/build yapılmadı. SCS360 `codex/source-sync-20261111` SHA `0b9e091a0ed09a863f08899d315c4753ff4ab564` normal push/`ls-remote` ile doğrulandı. E-posta/ingress runtime ve KVKK kabulü açık.

### 26 Kasım — Chatbot harici sağlayıcı özel hedef koruması (WIP)

Harici provider URL allowlist doğrulaması artık private/reserved IP literal ve yerel/özel DNS suffix hedeflerini reddediyor; allowlist + opt-in + HTTPS/443 devam ediyor. Statik diff kontrolü; test/build/runtime yok. SCS360 SHA `08e14a7948d3bdcb7b0249b6ee8219a554925829` normal push/`ls-remote` ile doğrulandı. DNS rebinding ve network egress firewall kabulü açık.

Rate-limit route için eksik `Request`/ortak `limiter` importları düzeltildi. Statik diff kontrolü dışında test/build yapılmadı; kaynak SCS360 `codex/source-sync-20261111` SHA `8611f0226c00f17858f2ace1daa5c6fd0ca82bdd`. Import smoke ve endpoint testleri açık; canlı/KVKK kabulü değil.

### 26 Kasım — Chatbot içerik erişim olayları (WIP)

Audit metnini listeleme, feedback güncelleme ve eğitim dataset export artık `audit_logs` tablosuna içerik kopyalamayan aktör/kurum/olay özeti yazar; IP de tutulduğu için onaylı retention ve log erişim politikası gerekir. Audit liste 20/dk, feedback update 10/dk ile sınırlandı. Statik diff kontrolü; test/build/DB runtime yok. SCS360 SHA `8d908baa04f58da9378491ba309b4ba17490e4c9` normal push/`ls-remote` ile doğrulandı. Kalıcılık, rollback, 429 ve saklama/silme kabulü açık.

### 26 Kasım — Parola reset brute-force sınırı (WIP)

`POST /auth/reset-password` ortak rate-limit deposunda IP başına 5/dakika ile sınırlandı. Statik diff kontrolü dışında test/build/runtime yapılmadı. SCS360 `codex/source-sync-20261111` SHA `ee930a857a335b530ef5ebe046bc752a59ba0427` push/`ls-remote` ile doğrulandı. Dağıtık rate limit, 429, proxy IP ve reset token expiry/runtime kabulü açık.

### 26 Kasım — Reset token proxy erişim logları (WIP)

Yeni linkte fragment token HTTP isteğine gitmez; legacy query linki için frontend/public exact `/reset-password` konumlarında access logging kapalı ve public Referrer-Policy no-referrer. Statik diff kontrolü geçti; Nginx runtime/TLS testi yok. SCS360 SHA `78ffa647f4347fff43cb1f0bf509971be48a02fb` push/`ls-remote` ile doğrulandı. Error/mail logs ve eski kayıtlar açık.

### 26 Kasım — Bildirim sağlayıcısı hata verisi (WIP)

Outbox worker artık kalıcı `provider_response` alanına allowlist ile süzülmüş sınırlı durum/kod/opaque mesaj kimliği yazar ve başarısız gönderimde sabit genel hata döndürür. Traceback, iş kimliği ve istisna mesajı loglanmaz. `git diff --check` dışında test/build/runtime yok. SCS360 `codex/source-sync-20261111` SHA `f8947cf9bb0061394d25d5cbb3858c8d8cd265e8` push/`ls-remote` doğrulandı. İzole test, API alıcı scope incelemesi, geçmiş kayıt/log retention-silme, sağlayıcı ve canlı ingress kabulü açık; canlı/KVKK onayı değildir.

### 26 Kasım — Bildirim raporu alıcılarının şube kapsamı (WIP)

Atanmış şubeleri bulunan `communications.read` kullanıcılarının teslim raporları yalnız o şubelerin bildirim işlerini sorgular; `branch_id=NULL` kurum geneli yayın alıcı listeleri kapsam dışında kalır. Kurum/platform yöneticisi davranışı değişmez. Statik `git diff --check` dışında test/build/DB runtime yok. SCS360 SHA `ae2e4f54d49a21ea9a0b6dcca1c8dd4090c660f7` push/`ls-remote` doğrulandı. İzole tenant regressions ve API endpointlerin ayrı kontrolü açık; WIP, canlı/KVKK kabulü değildir.

### 26 Kasım — Outbox geçmişi şube sınırı (WIP)

Atanmış şubesi bulunan kullanıcılar outbox geçmişinde yalnız kendi şube kimliklerine bağlı `NotificationJob` kayıtlarını görür. Branchless kurum-geneli bildirimlerde alıcı/mesaj içeriği liste, detay, retry ve silme sorgularından çıkar. Statik `git diff --check` dışında test/build/runtime yok. SCS360 SHA `b020cb2c8f18e4f9ebbf552adc6333aa955588fc` push/`ls-remote` doğrulandı. Geçici DB tenant regressions ve kurum sahibi/portal rol kabulü açık; WIP, KVKK/canlı kabulü değildir.

### 26 Kasım — Bildirim liste/detay/yönetim şube kapsamı (WIP)

Şubeli aktörün bildirim listesi branchless kurum-geneli işleri dışlar; detay, silme ve tekrar kuyruğa alma uçları da işin şubesini atanmış şubelerle karşılaştırır ve eşleşmeyeni 404 ile gizler. Hedefli statik diff kontrolü geçti; test/build/DB runtime yok. SCS360 `201e5af4088fc27f90642981d55e904a35d0044c` push/`ls-remote` doğrulandı. Çoklu şube kullanıcısının kendi branchless işi, izole kurum/şube regressions ve canlı/KVKK kabulü açık.

### 26 Kasım — Broadcast işlerinde tenant/şube hedefi (WIP)

Broadcast list/detail/update/send/cancel/report lookup’ları şubeli aktör için yalnız atanmış şubedeki hedef-şube veya hedef-sınıf işlerine erişir; şube/sınıf hedefi olmayan kurum-geneli kayıtlar görünmez ve değiştirilemez. Statik diff kontrolü dışında test/build/DB runtime yok. SCS360 SHA `8af46648f30ba7af404f8e8119d26ddf2ea180e8` push/`ls-remote` doğrulandı. Geçici DB tenant regressions ve çok şubeli generic notification akışı açık; WIP, canlı/KVKK kabulü değildir.

### 26 Kasım — Bildirim provider response ve eski hata metni API filtreleme (WIP)

Yeni ve geçmiş bildirim kayıtlarının response’ları ortak güvenli alıcıdan geçirilir: serbest provider gövdesi/hata mesajı yerine sınırlı operasyonel metadata ve sabit genel hata metni döner. Bu, eski kayıtları/yedekleri/logları geriye dönük silmez. Statik diff kontrolü dışında test/build/DB/provider runtime yok. SCS360 SHA `16fd01b035551cc7be856b16a8c40cd5a442d2e0` push/`ls-remote` doğrulandı. İzin listesi, tenant API ve retry regresyonları; retention/silme ve canlı/KVKK kabulü açık.

### 26 Kasım — Manuel bildirim endpointi sınırları (WIP)

`POST /api/notifications/send` IP başına 5/dk ile sınırlandı; şubeli kullanıcıya atanmış şube zorunlu, başlık/gövde/alıcı adet ve alan uzunlukları sınırlı, CR/LF reddedilir. `git diff --check` dışında test veya sağlayıcı çağrısı yok. SCS360 SHA `3f6cf3da93273f22f9ff207af309966d282e6713` push/`ls-remote` doğrulandı. Alıcı adresinin kurumun izinli kayıtlı kontağı olduğunu doğrulama açık; canlı gönderim/KVKK kabulü değildir.

### 26 Kasım 2026 — Manuel bildirim alıcı allowlist'i (WIP)

Manuel `POST /api/notifications/send` yalnız seçili kurum/şubedeki kayıtlı veli/personel iletişim adreslerini kabul eder; veli kayıtlarında bildirim tercihi aranır, kişi adı DB kaydından alınır ve normalize tekrarlar tekilleştirilir. Seçili şube, personel scope'una da uygulanır. Kod SHA `56d4dba1ce50eff716e7a8f68e7c593259717e69` normal push/`ls-remote` ile doğrulandı. Yalnız `git diff --check` yapıldı; test/build/provider/DB runtime ve KVKK/canlı kabul yok. Sıradaki iş diğer bildirim üretim uçlarında alıcı allowlist ve kanal opt-in incelemesi; sonra geçici DB regresyonları.

### 26 Kasım 2026 — Bildirim kuyruğu tenant/şube kapsamı (WIP)

`POST /api/notifications` açık kurum bağlamı ister; şube kullanıcılarında tek atanmış şube varsayılanı veya çoklu atamada seçili atanmış şube kullanılır. Veli alıcıları aktif kurum öğrenci bağı ve bildirim tercihinden, personel alıcıları branch-aware staff scope'tan çözülür; 500 alıcı ve 10.000 karakter sınırı, 5/dk IP limiti uygulanır. SCS360 kod SHA `2e82c25dd1f8db7f437aaddc50d5e4872897ac01` push/`ls-remote` ile doğrulandı. Test/build/provider/canlı doğrulama yok; WIP.

### 26 Kasım 2026 — Borç hatırlatma batch sınırı (WIP)

Gecikmiş borç bildirimi endpointi `5/dk` ile sınırlandı; 100'den çok debt ID reddedilir, tekrar eden kimlikler azaltılır ve geçersiz UUID 500 yerine doğrulama hatası döndürür. Kod SHA `614323aee46b347a1725974f42c8634fc433837c` push/`ls-remote` doğrulandı. Yalnız statik diff kontrolü; test, build, gerçek SMS/DB runtime yok. Canlı/KVKK kabulü değildir.

### 26 Kasım 2026 — Bildirim oluşturma şube seçimi (WIP)

Web bildirim modalı, yazma yetkisiyle sınırlı `/notifications/branch-options` API'sinden şube seçenekleri alıp `branch_id` payload alanını gönderir. Çoklu atanmış şubesi olan kullanıcıda seçim zorunlu; backend veri kapsamını tekrar doğrular. Kaynak SHA `8a0a6991aa5ac2862c32bb59763594c090a008b7` push/`ls-remote` doğrulandı. Test/build/canlı API kabulü yapılmadı; WIP.

### 26 Kasım 2026 — Opsiyonel şube DTO düzeltmesi (WIP)

Kurum geneli bildirim formu artık boş branch seçimini `branch_id: null` gönderir; backend UUID/null payload ile uyumludur. Kaynak SHA `0dcfa5f23a42d6dd3c6d5f894abedbf6977dc799` normal push/`ls-remote` ile doğrulandı. Test/build/canlı API yok.

### 26 Kasım 2026 — Makbuz bildirim endpointleri (WIP)

Makbuz e-posta/SMS/WhatsApp kuyruğu 10/dk rate limit uygular ve ilgili öğrenciye bağlı, `receive_notifications` açık veliyi seçer. Kaynak SHA `e69cccc95780cff11c15a599f2ba5c3da358ecf6` push/`ls-remote` doğrulandı. Yalnız statik diff; test/build/provider/canlı doğrulama yok; WIP.

### 26 Kasım 2026 — Ödeme hatırlatması API sınırı (WIP)

Finansal hatırlatma endpointi 5/dk ve en fazla 100 borç ID'siyle sınırlandırıldı; mevcut kayıtlı veli/tenant tercih kontrolleri korunur. SHA `0491db2dfbc472befc902d5e6bda530e45d7e3bb` push/`ls-remote` doğrulandı. Yalnız statik diff; test/build/sandbox veya canlı ileti yok.

### 26 Kasım 2026 — Broadcast oluştur/gönder hız sınırı (WIP)

Toplu ileti taslak oluşturma ve send uçlarında 5/dk IP rate limit eklendi; tenant/şube kontrolleri korunur. SHA `ed27badba35691b58d8d4c2cf6f13ef80934f9af` push/`ls-remote` doğrulandı. Statik diff dışında test/build/canlı gönderim yok.

### 26 Kasım 2026 — Canlı web başlık kontrolü (WIP)

Salt okunur HEAD `https://scs360.com.tr/` HTTP 200 yanıtında `Server: nginx/1.18.0 (Ubuntu)` ve `X-Content-Type-Options: nosniff` görüldü; HSTS/CSP/frame/referrer/permissions başlıkları görünmedi. `/.well-known/security.txt` 200 dönüyor ancak security.txt değil SPA HTML'i. Bu tek yol gözlemi sertifika zincirini veya tam canlı kabulü doğrulamaz. Kod SHA `b42384bfbf3d05bc7dd7669ef8ecc3906a711cc3`; site/deploy değişmedi.

### Backend import/export hata ve tenant kontrolleri (WIP)

Öğrenci Excel içe aktarımına upload-byte ve 5.000 satır sınırı, tenant'a bağlı aktif sınıf/şube kontrolü ve satır savepoint'i eklendi; başarısız kayıtlarda öğrenci numarası/ham istisna metni saklandı/döndürülmedi. Ortak dosya parser'ı ve chatbot dataset export hataları da iç exception ayrıntısını dışarı vermiyor. Kaynak SHA `5ff948a3c02f01fd94cd8166132cc41fc62c4e4b` remote branch'te doğrulandı. Yalnız statik diff check; test, build veya DB runtime yok. Geçici DB regressions, upload kötüye kullanım doğrulaması, sağlık verisi süreçleri ve canlı/KVKK kabulü açık.

Öğrenci `.xlsx` yükleme yoluna ZIP üye sayısı (`<= 1.024`) ve toplam açılmış içerik (`<= 64 MiB`) sınırı da eklendi. Kaynak SHA `041dad12cb04e67514bdc8bc3f2cc925f79977a8` remote branch'te doğrulandı. Test/build yok; sıkıştırma bombası örnekleri, eşzamanlı yükleme kaynak sınırları ve canlı/KVKK kabulü açık.

Randevu toplantı linki frontend'de yalnız kullanıcı bilgisi içermeyen HTTPS URL olduğunda görünür; yeni sekme `noopener noreferrer`, referrer `no-referrer` kullanır. Kaynak SHA `31afdcc12754efd94a945c691bd512ea7e926205` remote branch'te doğrulandı. Yalnız statik diff check; test/build/API runtime yok, WIP.

Randevu DTO'su henüz WIP: UI create payload'u sabit örnek kullanıcı ve backend alan adlarıyla uyuşmayan `date/time_slot` içeriyor; status update `PATCH` kullanırken backend `PUT /{id}/status` sunuyor. Canlı kabul öncesi gerçek options/slot API'siyle eşleştirilmeli; statik gözlem, API runtime/test yok.

Düzeltme: uygulama route'ı zaten `communications/AppointmentsPage` ve gerçek seçenek/slot/create DTO'sunu kullanıyordu; sabit örnekli kopya route edilmeyen `operations/OperationPages.tsx` içindeydi ve kaldırılarak gerçek sayfaya re-export edildi. Aktif status çağrısı `PUT /{id}/status` oldu. Kaynak SHA `6723edbf14bce088ba1ca800c6c8a7e4051bb6f7` remote branch'te doğrulandı. Mevcut test assertion güncellendi, çalıştırılmadı; WIP. Non-parent create ve parent_id semantiği açık inceleme konusu.

### 26 Kasım 2026 — Makbuz API tenant/şube kabulü (WIP)

Makbuz detail/PDF/print/notification queue uçları tenant-scoped yüklemeye geçti; liste uç noktasında kurum ve atanmış şube filtresi var. Makbuz ilişkisel verileri de kurumla eşleştiriliyor. Hedefli geçici SQLite API seti **2 PASS, 2 PostgreSQL SKIP**: tenant dışı kullanıcı altı doğrudan/çıktı/bildirim endpointinden `404` aldı, makbuz veya bildirim işi oluşturulmadı; yabancı kurum ve atanmış şube dışı öğrenci listeleri boş kaldı; mevcut yetkili akış PDF ve yazdırmayı korudu. TCKN create/update değer yankısı ve value-free audit için daha önce koşulmuş **2 PASS, 2 SKIP** değişmeyen kaynak doğrulaması korunuyor. Canlı DB/deploy/provider yok. WIP; KVKK/canlı kabul değildir. `docs/CALISMA_DURUMU.md` sonraki hedef ve genel sınırlamaları içerir.

Finansal ilişki taraması ayrıca öğrenci ödeme geçmişinde tenant ve öğrenci şubesi filtresi olmayan satır sorgusunu buldu; kanonik ödeme/öğrenci bağının tutarsız olduğu durumda satırın gösterilmesi engellendi. Aynı iki hedefli testte yerel öğrenciye yabancı kurumdan bağlı sentetik Payment satırı sonuçta yer almadı; 2 PASS/2 PG skip. Bu test geniş finansal CRUD veya tüm veritabanı tutarlılık kısıtlarının kabulü değildir.

Borç seçenekleri/öğrenci etiketleri, kalan borç toplamı ve iptal edilen makbuz ilişkileri için ikinci tenant+branch tutarlılık katmanı eklendi. Hedefli geçici SQLite API/service doğrulaması aynı iki test fonksiyonunda **2 PASS, 2 PostgreSQL SKIP**; sayı önceki receipt/tenant testlerinin üzerine ek vaka sayısı değildir. Ödeme sağlayıcı, canlı ödeme ve canlı DB kullanılmadı; WIP.

### TCKN rutin API yanıtlarında gizli (WIP, 26.11.2026)

Kurum listesi/detayı ve create/update yanıtları vergi/kimlik numarasını artık açık taşımıyor. Ayrı, owner/platform-admin yetkili, sabit amaç kodlu ve 5/dakika sınırlı reveal POST'u numarayı ayrı döndürüyor; audit kaydı yalnız amaç ve değer bulunma bilgisini içeriyor. Yönetim formu kullanıcı onayı ister, açık değeri en fazla 30 saniye gösterir ve gizleme kontrolü sunar. İzole backend testi 2 PASS/2 PostgreSQL SKIP; frontend davranış testi 5 PASS. Canlı veri, gerçek numara veya sağlayıcı kullanılmadı. WIP; yasal dayanak, aydınlatma, retention/erasure, sağlayıcı veri aktarımı ve canlı kabul ayrı açık maddelerdir.

Açık kimlik numarası isteği route değişiminde iptal edilir; bu UI düzeltmesinin targeted testi **5 PASS**, code SHA `e92660627976c10f063e1cae7d956a75aefef270` remote branch'te doğrulandı.

### HTTP hata yanıtında yapılandırılmış veri sızıntısı azaltımı (WIP, 26.11.2026)

HTTPException nesne tipindeki detail değerleri API'den genel hata olarak döner; sabit string mesajlar korunur. test_response_errors.py 6 PASS; code SHA fc454354fcba46a2e1ace7008be7579ae27abe5a remote doğrulandı. Serbest metin PII, sağlayıcı ve log/telemetri kontrolleri açık.

### Hata yanıtında TCKN desenini maskeleme (WIP, 26.11.2026)

API hata mesajları/error alanlarındaki kesintisiz 11 haneli diziler maskeleniyor; structured HTTPException detayları genel hata olarak kalıyor. Hedefli test_response_errors.py 7 PASS; code SHA 260ef123963351300b1d5eb123604c08643ce3b7 remote doğrulandı. Formatlı TCKN, diğer PII ve log/telemetri kabulü açık.

### Frontend dev tanısında TCKN maskeleme (WIP, 26.11.2026)

reportClientError geliştirme konsoluna yazmadan önce 11 haneli dizileri maskeler. diagnostics.test.ts 2 PASS; code SHA 57bb398cc0be970e2f8afd3ab09e351987b628ee remote doğrulandı. Production logging/telemetry ve diğer PII kabulü açık.

### Güvenlik checkpoint'i — hata metninde biçimli TCKN (WIP, 26.11.2026)

Backend hata filtresi ve frontend development tanısı 11 haneli dizileri kesintisiz/boşluk/tire biçimlerinde maskeliyor. Backend hedefli regresyonu 7 PASS, frontend `diagnostics.test.ts` 2 PASS. Kod SHA `f2cb5d4d55c1b5636ed63e01116ca8b72e02532f` remote `codex/source-sync-20261111` dalında doğrulandı. Bu dar kapsamlı korumadır; production log/telemetry/APM, diğer kişisel veri, farklı biçimler ve sağlayıcı gövdeleri ayrıca incelenmeli. KVKK/canlı kabulü değildir.

### Güvenlik checkpoint'i — SQL debug parametre maskeleme (WIP, 26.11.2026)

SQLAlchemy engine `hide_parameters=True` ile oluşturuluyor. `test_security_hardening.py`: 24 PASS; bu test grubu gerçek DB/provider kullanmadı. Kod SHA `525667eef329d5d5ede988d5b818ab51d064acb7` remote dalda doğrulandı. Diğer log/telemetry çıkışları, prod ayarları ve KVKK/canlı kabulü açık.

### Güvenlik checkpoint'i — noktalı TCKN hata filtresi (WIP, 26.11.2026)

Hata yanıtı ve development diagnostics katmanında boşluk, tire ve nokta ayraçlı 11 haneli diziler de maskeleniyor. Backend 7 PASS, frontend 2 PASS. Kaynak SHA `65ca3da993e76c7840245b4724541fb885d9049a` remote `codex/source-sync-20261111` dalında doğrulandı. Production log/telemetry/APM, diğer kişisel veriler ve provider payload'ları ayrıca kabul edilmeli; bu değişiklik KVKK/canlı kabulü değildir.

### Güvenlik checkpoint'i — kurum response DTO'sunda TCKN yok (WIP, 26.11.2026)

Kurum input şemasından ayrı response DTO'su TCKN/VKN alanını hiç tanımlamaz. Güvenlik regresyon grubu 25 PASS. Kod SHA `d6b39237963b8ff80e3f3bd87502ca169f9a6440` remote branch'te doğrulandı. Bu, tüm API veya KVKK/canlı kabulü değildir.

### Dış kabul engeli — HTTPS başlık/security.txt (26.11.2026, WIP)

Salt okunur kontrol ana sayfada 200, Server sürüm başlığı ve yalnız gözlenen `nosniff` korumasını gösterdi; `/.well-known/security.txt` SPA HTML. Deploy yapılmadı. Onaylı güvenlik iletişim adresi ve yetkili dış dağıtım operatörü olmadan canlı başlık/security.txt kabul edilemez. Gerçek yayın sonrası doğrulama ve TLS/site-wide kapsamı açık.

### Güvenlik checkpoint'i — readiness bileşen bilgisini azaltma (WIP, 26.11.2026)

`/api/ready` artık DB bileşen durumunu yanıta yazmaz. Sahte DB ile security hardening grubu 26 PASS. Kod SHA `f4d9946443221e34e2f039aab6d8f43e62b8474a` remote dalda doğrulandı; deploy yapılmadı. Canlı header/security.txt ve runtime kabulü açık.

### Güvenlik checkpoint'i — create audit'te TCKN çözülmüyor (WIP, 26.11.2026)

Kurum oluşturma audit'i artık şifreli vergi kimlik değerini çözmeden input varlığıyla üretiliyor; test getter'ın hiç okunmadığını doğruladı: 1 PASS, 1 PostgreSQL SKIP. Kod `7a68b6feaeb142990a70d2a841d429d0263f3a8c`, test `d8e219da4827f78ec3e6497fb27fd994621fb92b` remote dalda doğrulandı. KVKK veya tam TCKN akışı kabulü değildir.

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


### Güvenlik checkpoint'i — Kantin RFID şube izolasyonu (WIP, 26.11.2026)

Kantin rolünün RFID listesinde kurum/şube filtresini atlayan özel dal kaldırıldı. Regresyon: test_canteen_rfid_list_stays_inside_assigned_branch (izole SQLite) **1 PASS**. Kod SHA 2e49322c3b34d53b73a5491b5a16546945d2f17b remote dalda doğrulandı. Tüm SQL/API erişimleri veya KVKK/canlı kabulü değildir; kalan Core sorguları ve prod dağıtımındaki dış güvenlik başlıkları açık.


### Güvenlik checkpoint'i — Şubesiz alıcı listesi ve RFID (WIP, 26.11.2026)

- Kantin RFID listesi artık her rolde tenant kurum/şube filtresini uygular; SQLite regresyonu 1 PASS, kod SHA 2e49322c3b34d53b73a5491b5a16546945d2f17b.
- Mesaj alıcısı keşfinde atanmamış normal personel boş kurum-geneli liste alır; geniş kurum rolleri korunur. Hedefli SQLite regresyonu 1 PASS, 1 PostgreSQL varyantı SKIP; kod SHA 7469853b9a61abc7f5c15c70539e21c54ac47cc3.
- Bu testler izole yerel SQLite kullanır. Diğer SQL/API yolları, TCKN/PII tüm kanalları ve deploy sonrası internet yüzeyi ayrıca kabul edilmelidir; WIP, KVKK veya canlı kabulü değildir.


### Güvenlik checkpoint'i — SaaS ödeme kimlik biçimi filtresi (WIP, 26.11.2026)

Ödeme başlangıcında kimlik/vergi alanı boşluk/nokta/tire ayraçlarından temizlenip 10/11 ASCII rakamla sınırlandırılır. Hatalı uzunluk, harf ve Unicode rakamlar provider'a ulaşmadan 422 alır. İzole SQLite testi: 4 PASS, 4 PostgreSQL varyantı SKIP; checkout ve provider çağrısı oluşmadığı doğrulandı. Kod 78b08eecf6121a3b8f5e1294bad95b2a2cd670a9 remote dalda doğrulandı. Bu, numaranın gerçek/geçerli olduğunun doğrulaması veya hukuki/KVKK kabulü değildir; provider ve kurumsal veri yaşam döngüsü açık.


Bu checkpoint sonrası hedefli geriye dönük doğrulama: mesaj branch-limit/send akışı 1 PASS + 1 PostgreSQL SKIP; geçerli üyelik ödeme nonce/idempotent retry akışı 1 PASS + 1 PostgreSQL SKIP. Üretim DB/provider testi değildir.

### Güvenlik checkpointi — Duyuru/bildirim şube izolasyonu (WIP, 26.11.2026)

Şubesi atanmamış sıradan personelin kurum geneli duyuru ve bildirim oluşturması; branchless geçmiş kuyrukları, alıcı adreslerini ve sonuç/tekrar/silme işlemlerini okuması engellendi. Kurum geneli yetkili roller korundu. Geçici SQLite regresyonu: **3 PASS, 3 PostgreSQL varyantı SKIP**. Kod SHA `cc4bb12f03c2b79f11b6ed63ca6df1d165678c8f` remote dala push edildi. Gerçek bildirim/provider teslimi yapılmadı; üretim ve KVKK kabulü açık.


### Güvenlik checkpointi — Outbox geçmişinde şube izolasyonu (WIP, 26.11.2026)

Outbox liste, sayaç ve kayıt işlemleri kurum-geneli rol olmayanlarda yalnız atanmış/ilişki kapsamındaki şubeleri döndürür; eski şubesiz job satırlarının recipient address alanları ve retry/delete işlemleri kapsam dışı kalır. Kurum-geneli yönetici rolleri korunur. Hedefli testler: 2 PASS, 2 PostgreSQL varyantı SKIP; izole SQLite. Kod SHA `7004fe20c2fbe118e8d60348221d56c6e4bf5777` remote dala push edildi; sağlayıcıya gerçek ileti gönderilmedi. Üretim ve KVKK kabulü açık.

### Güvenlik checkpointi — Dashboard ve rapor şube izolasyonu (WIP, 26.11.2026)

Boş şube atamalı sıradan hesaplarda özet, chart, finans/borç/gecikmiş borç, doluluk, şube performansı, yoklama ve export sorguları kurum geneli metrik döndürmez; kurum geneli roller saklı kapsamı korur. İlişkiyle yetkili öğrenci erişimi korunmuş; private,no-store dosya headerı middleware tarafından ezilmez. Hedefli geçici SQLite backend kümesi 42 PASS, 16 PostgreSQL varyantı SKIP. Kod SHA `5ae0136c758a7b9652addc68114e08c7ee20fee8` remote dala push edildi. Canlı PostgreSQL, production veya KVKK/hukuk kabulü yapılmadı.

### Güvenlik WIP — Kantin ve okul ödeme incelemesi tenant kapsamı (26.11.2026)

Boş şube atamalı sıradan hesaplar kantin cüzdan/ciro özetini veya okul ödeme inceleme kayıtlarını kurum geneline genişletemez. Kurum-geneli roller ve açık branch atamaları korunmuştur. İzole SQLite sonucu **19 PASS, 21 PostgreSQL varyantı SKIP**; kod `caa226210929a287a2fd95a18b5dd62581635955`. Canlı PostgreSQL, ödeme sağlayıcısı, KVKK/hukuk veya üretim kabulü değildir; kalan tenant Core SQL yolları ve TCKN/log/yedek/retention akışları açıktır.
### Güvenlik WIP — Şubesiz dosya deposu kapsamı (26.11.2026)

Legacy dosya router helper'ı şubesiz tenant'ın kurum-geneli `all` klasörünü okumasını, silmesini veya upload hedefi olarak seçmesini engeller; kurum-geneli roller korunur. İzole SQLite: **8 PASS, 7 PostgreSQL varyantı SKIP**. Test doğrudan legacy fonksiyon/helper seviyesindedir; router uygulama route listesine eklenmedi ve dış API kabulü yapılmadı. Kod `b2f920332c8136a162af145d18c2187b1f850cce`. Tüm dosya uçları/gerçek depolama ve prod kabulü açık.
### Güvenlik WIP — Eski ilaç bildirimi adaptöründe öğretmen ilişkisi (26.11.2026)

Eski `/api/parent/notices` adaptörü teacher rolünü yalnız şubeyle sınırlandırıp aynı şubedeki ilişkisiz öğrencilerin ilaç kayıtlarını döndürmüyordur; şimdi yalnız atanmış/ilişkili öğrenci kapsamı kullanır. Hedefli geçici SQLite testleri **3 PASS, 3 PostgreSQL varyantı SKIP**. Kod `ae0cb270c048e0c53fba5db43ce96ed7109e0494`. Sağlık modülü bütünü, canlı veritabanı ve KVKK/hukuk kabulü açık.

### Güvenlik WIP — Backend API CSP (26.11.2026)

API başarı ve hata yanıtları ile CSRF ret yanıtlarına içerik çalıştırmayan CSP eklendi (`default-src 'none'`, `frame-ancestors 'none'`, `base-uri 'none'`, `form-action 'none'`, `object-src 'none'`). Uygulama içi ve Nginx kaynak ayarları canlı edge başlıklarının dağıtıldığını kanıtlamaz. Test/build/deploy yapılmadı; canlı header/security.txt kontrolü ve KVKK/TCKN operasyon kabulleri açık.


### Güvenlik WIP — TCKN görüntülemede yeniden doğrulama (26.11.2026)

Kurum vergi/kimlik numarası API reveal'u her defasında mevcut parolayı doğrular; Web formu parolayı maskeleyip istek sonrası temizler, kapanma sırasında açık isteği iptal eder. İstek şeması unknown field kabul etmez. Hedefli geçici SQLite backend **1 PASS, 1 PostgreSQL varyantı SKIP**; frontend **1 PASS, 4 hedef dışı SKIP**. Build çalıştırılmadı; bu kabul değildir. Eski istemci çağrısı uyumluluğu doğrulanmadı. KVKK işleme amacı/dayanağı, provider/HTTPS ve production kabulü açık.


### Güvenlik WIP — API CSP header regresyonu (27.11.2026)

API başarı ve CSRF ret yanıtlarında içerik çalıştırmayan CSP’yi doğrulayan hedefli testler **2/2 PASS**. Yalnız uygulama middleware’i kabul edildi; Nginx/container ve canlı yanıt doğrulanmadı.


### Güvenlik WIP — PDF yardımcısında TCKN veri minimizasyonu (27.11.2026)

Kullanılmayan legacy invoice PDF helper'ı `organization_data.tax_number` alanını artık otomatik yazdırmıyor. Sentetik, bellek içi PDF kontrolü **1 PASS**; gerçek API/DB/provider yok ve helper kayıtlı route tarafından çağrılmıyor. Bu belge/receipt kabulü değildir.

### Güvenlik WIP — Öğrenci Excel ve Nginx (29.11.2026)

| Kontrol | Doğrulama | Açık kabul |
| --- | --- | --- |
| Öğrenci Excel export ve import | İzole SQLite API ile ihracat ve XLSX içe aktarma 2 PASS. Sağlık alanları export dışında. Bilinen sağlık sütunlu import dosyası kayıt yazılmadan 400 alıyor. | Eski XLS ve PostgreSQL |
| API CSP ve security.txt | Kaynak 6 PASS. İki Nginx yapılandırması Windows loopback HTTP'de tek API CSP ve security.txt için dosya yokken 404, varken metin 200 sağladı. | Linux container, dış TLS ve başlıklar, onaylı güvenlik iletişim kanalı |

### Güvenlik WIP — Öğrenci içe aktarma sözleşmesi (29.11.2026)

Ortak CSV/XLSX sınırları ve sağlık sütunu retleri geçici SQLite API üzerinde 2 PASS. Web seçici XLSX ve CSV kabul eder, şablon API anahtarlarını kullanır ve kısmi veya boş içe aktarmayı tam başarı olarak göstermez. Vitest 3 PASS. Tam TypeScript, PostgreSQL ve eski XLS kabulü açık.

### Güvenlik WIP — Kart import ve temiz Web derlemesi (29.11.2026)

Kart import uçlarında ham hata ve kart no gösterimi kaldırıldı. Geçici SQLite 2 PASS. Temiz kaynak kopyasında TypeScript ve Vite derlemesi PASS. PostgreSQL, gerçek cihaz ve canlı Web kabulü açık.

29 Kasım 2026 PostgreSQL kabulü: ayrı, geçici PostgreSQL 18 sürecinde öğrenci Excel ve kart import testleri 5 PASS. Geçici DB ve süreç test sonunda kapatıldı. Sonraki iç iş eski XLS bağımlılığını ve dosya biçimi sözleşmesini doğrulamak. Canlı sunucu ve KVKK işletme kabulleri açık.

### 29 Kasım 2026 — Eski XLS için izole doğrulama (WIP)

Geçici paket dizinindeki xlrd 2.0.2 ile sentetik XLS, mevcut eski öğrenci import API'sinde sınandı. SQLite 1 PASS. Sağlık sütunu reddedildi ve geçerli kaydın numarasındaki baştaki sıfırlar korundu. Üretim bağımlılığı ve Web dosya biçimi sözleşmesi henüz değişmedi. Test başında birincil pencere %99, sonuçta %100. Sonraki kontrol izin verirse legacy API için xlrd pinini yayımla ve PostgreSQL varyantını doğrula.

### 29 Kasım 2026 — Eski XLS API bağımlılığı ve kabulü (WIP)

`4b02f4986ac06bc8cc4cc16c1a63a7bfa8132474` eski öğrenci API'si için üretimde xlrd 2.0.2 kullanır. Test bağımlılığı xlwt sentetik dosyayı bellekte üretir. Hedefli API kontrolü geçici SQLite 1 PASS ve PostgreSQL 18 1 PASS. Sağlık sütunu kayıt öncesinde reddedildi ve öğrenci numarasının baştaki sıfırları korundu. Ortak Web içe aktarma API'si XLSX/CSV sözleşmesini korur. Canlı kullanım doğrulanmadı. Sıradaki iç iş kurum kimlik numarası değiştirme yetkisini daraltmak ve Web formunu buna uydurmak.

### Güvenlik WIP — Makbuz ve tanı günlükleri (29.11.2026)

Web makbuzu ek öğrenci profil sorgusu açmıyor ve genel şablonlar kurum kimlik/vergi numarasını yazdırmıyor. Vitest 2 PASS ve temiz TypeScript PASS. API tanısı 5 PASS, Nginx erişim logu kaynak 2 PASS ve yerel HTTP 2 proxy PASS. Uzak ingress, APM ve hata logu kabulü açık.

### 29 Kasım 2026 — Web ve native oturum uyumluluğu (WIP)

`c685c4b6487aebde41feef816b1dbd374ab049f2` aynı sentetik öğretmen hesabıyla gerçek API oturumlarını sınar. Web giriş, Secure/HttpOnly cookie, CSRF ile profil yazma, oturum yenileme ve çıkış geçti. Native Bearer giriş, profil yazma ve Web çıkışından sonra token yenileme geçti. İki istemci aynı kurum ve şube kapsamına erişti ve kurum dışı öğrenci kaydı reddedildi. Geçici SQLite 1 PASS, ayrı geçici PostgreSQL 18 1 PASS. İstemci veya oturum davranışı değiştirilmedi. Gerçek tarayıcı HTTPS/ingress ve fiziksel Android APK ile uçtan uca giriş, yenileme ve yetkili ekran kabulü açık. Mobil kaynak dalı bu adımda değişmedi.

### Güvenlik WIP — TCKN/VKN kaldırma izi (29.11.2026)

Uygulamada şifreli alan ve parmak izi kaldırılır. Denetim izi değer içermez ve tekrarda çoğalmaz. Geçici SQLite ve PostgreSQL'de oluşturma ve kaldırma 4 PASS. Yedek, sağlayıcı ve canlı KVKK kabulü açık.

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

### 29 Kasım 2026 — Eski reset kayıtları (WIP)

`59ff7dbf67990340cbb160b38fdc259b6f74d8b5` eski SENT/FAILED/CANCELLED parola sıfırlama gövdelerini bir saat sonra en fazla 20 satırlık gruplarla temizler. Aktif kilitli ve yeni kayıtlar ile diğer bildirimler korunur. Gönderim durumu değişmez. Geçici SQLite 1 PASS. PostgreSQL ve canlı worker kabulü açık.

Birincil kullanım penceresi %100. Sonraki izinli iç iş Web üretim derlemesinde source map kapalı ayarını açıkça belirtmek, proxy üzerinden .map dosyalarını engellemek ve JS çalışırken source map yayınlanmadığını doğrulamak. Tarayıcıya gönderilen çalıştırılabilir kod Inspect ile görülebilir.


- **30 Kasım 2026, Web kaynak haritaları:** İzole üretim derlemesi, 104 JS paketinde harita/referans taraması, iki Nginx katmanında 404 ile API/statik yönlendirme ve dar/geniş Chromium ana sayfa/giriş kontrolü geçti. Kaynak SHA `d81988e9a810f931a2e648dabb24f36394367b67`. Staging HTTPS, gerçek oturum ve canlı kenar kabulü açık.


- **1 Aralık 2026, kurum TCKN/VKN:** Web’de sekme/sayfa terkinde gizleme ve iptal, maskeli API kaydında değer içermeyen onay. Vitest 5 PASS, TS PASS, SQLite 2 PASS, PostgreSQL 2 PASS. Kaynak `624705580753ab0cc85ad4a62d6cc403f150fdfd`. Dış HTTPS ve oturum kabulü açık.


- **1 Aralık 2026, oturum ve HTTPS:** Gerçek FastAPI + iki yerel Nginx katmanı + Chromium ile Web çerez oturumu ve ayrı mobil Bearer API akışı geçti. Test edilen kaynak `c3a269078fbdf18d509f9247aa466d6ac03b11d3`. Dış staging adresi/hesap erişimi, kamu TLS zinciri ve fiziksel Android kabulü açık.


- **1 Aralık 2026, izole dış HTTPS:** Genel güven zinciri, iki yerel Nginx katmanı, test giriş koruması, JS 200/.map 404, gerçek Web çerez ve mobil Bearer API oturumları geçti. Kaynak `e6dde6ba78ba3f80ad82bffa602fc05b5d4bfab5`. Native Android UI kabulü sürüyor.


- **1 Aralık 2026, native Android dış oturum:** Android 16/API 36 ayrı test APK'sında güvenilir dış HTTPS giriş, öğretmen çalışma alanı, yeniden açılışta oturum ve yerel çıkış geçti. Aynı geçici ortamda Web ve mobil Bearer API de geçti. Mobil kaynak `02b2a1f31adbafd930813f97faeb122584c77971`. Fiziksel cihaz ve canlı yayın kabulü açık.


- **1 Aralık 2026, canlı HTTPS ve A26:** scs360.com.tr dış TLS 1.3 ve standart güven zinciri ile HEAD 200. Fiziksel A26 ADB bağlantısı ve APK oturum kabulü bekliyor. Canlı dağıtım ve kurulu APK değişikliği yok.


- **1 Aralık 2026, fiziksel A26:** SM-A266B Android 17/API 37 üzerinde ayrı APK ve dış HTTPS ile native giriş, oturumun yeniden açılışta geri gelmesi ve yerel çıkış 3 PASS. Mobil kaynak `02b2a1f31adbafd930813f97faeb122584c77971`. Test paketi kaldırıldı. Kurulu APK ve canlı ortam korundu.


- **1 Aralık 2026, satış sitesi ve katalog:** Gerçek ekran görüntüleri, etkin aylık/yıllık paketler ve kayıt seçimi izole Chromium’da üç boyutta doğrulandı. Katalog SQLite 2 PASS, PostgreSQL 2 PASS. Altı yeni paket yerel geliştirme veritabanında etkin. Kaynak `1e75587ea9dbc43bc6df9012202c38f0af77c9d7`. Canlı yayın açık.


- **1 Aralık 2026, aylık/yıllık satış E2E:** Ayrı kurumlarda Kampüs 3.990 TL/1 ay ve 39.900 TL/12 ay, kayıt, inceleme, etkinleşme ve tekil fatura geçti. SQLite 2 PASS + PostgreSQL 18 2 PASS, sağlayıcı izole. Kaynak `0d132ec17b79c91e49422f112f25569d743309c8`. Gerçek sağlayıcı sandbox ve canlı kabulü açık.


- **1 Aralık 2026, paket ödeme matrisi:** Başlangıç ve Kurumsal aylık/yıllık 4 PASS (PostgreSQL 18, Edge, izole sağlayıcı). Önceki Kampüs kabulü ile altı seçenek kapsandı. Kaynak `7b3df770905941521b5db3beb9f732b9b25df986`. Gerçek sağlayıcı sandbox ve canlı kabulü açık.

- **1 Aralık 2026, SaaS ödeme geçidi güvenliği.** Hazırlık ve geçit aynı yapılandırma kurallarını kullanıyor. Geçici SQLite ve izole sağlayıcıyla **34 PASS, 15 PostgreSQL senaryosu atlandı**. Gerçek iyzico sandbox aylık/yıllık kabulü için ayrı SaaS anahtarları ve izole dış HTTPS callback bekleniyor.

- **1 Aralık 2026, web tahsilat notu.** Onaydan sonra yeni tahsilat notu tarayıcı oturum kaydından çıkarılıyor. Sonucu bilinmeyen işlem aynı kimlik ve içerikle devam ediyor. İzole Vitest **11 PASS**.

- **1 Aralık 2026, veli kapsamı ve rapor dışa aktarımı.** Web çerezi ve native bearer ile yetkili veli erişimi ve şube sınırları korundu. CSV/XLSX metin ve sayısal alanları test edildi. Geçici SQLite/PostgreSQL 18 **3 PASS**, web Vitest **5 PASS**. Canlı kabulü açık.

- **1 Aralık 2026, hesap ve oturum güvenliği.** Kurum sahibi hesabı için yetki sınırı, parola/kurtarma iptali ve web/native oturum ailesi denetlendi. Geçici SQLite/PostgreSQL 18 **18 PASS**, indeks geçişi dahil. Önceden verilmiş eski JWT'ler imzalı süreleri dolana kadar geçerli. Gerçek canlı kabulü açık.

- **1 Aralık 2026, Android sunucu çıkışı API.** Yeni bearer oturumuna bağlı gövdesiz çıkış ayrı oturumları etkilemeden çalıştı. Eski istemci sözleşmesi ve web çıkışı da geçti. Geçici SQLite/PostgreSQL 18 **4 PASS**. Native istemci doğrulaması ayrı.

- **1 Aralık 2026, eski web tahsilat notu.** Eski makbuz açılırken tarayıcıdaki not temizleniyor ve yeni tahsilat isteği gönderilmiyor. İzole Vitest **12 PASS**.

- **1 Aralık 2026, Android çıkış ve veri gizliliği.** Room yedek kapsamı, sağlık alanları çıkarılmış CSV, FileProvider sınırı, pano davranışı ve hedef oturum çıkışı doğrulandı. Kotlin/Robolectric **14 PASS**. SCS360Mobile `cd358657f781048a2e4c8cf8da8e4e8086a16c35`. Fiziksel cihazda başarıyla paylaşma, cihaz aktarımı ve izole dış HTTPS sunucu çıkışı ayrı kabul gerektiriyor.

- **1 Aralık 2026, web gider saklama.** Onaylanan işlem tarayıcıda yalnız kimlik ve onay durumuyla saklanıyor. Belirsiz sonuçta tekil tekrar sözleşmesi korundu. Vitest **9 PASS**, TypeScript **PASS**.

- **1 Aralık 2026, Android yoklama CSV ve oturum.** Hassas alanların CSV'den çıkarılması için Kotlin **1 PASS**, mobil SHA `2b949b0145b30f3886c0b7c138f93561c4e920a8`. Geçici yerel HTTPS'de native hedef oturum iptali ve web çerezli giriş/yenileme/çıkış geçti. Dış HTTPS tüneli bağlantı hatası verdi. Fiziksel A26, dış HTTPS ve iyzico sandbox kabulü açık.

- **1 Aralık 2026, dış HTTPS ve A26 yeniden kontrolü.** Quick Tunnel adres tahsisi HTTP 429. ADB cihaz listesi boş. Fiziksel CSV paylaşımı ve dış HTTPS sunucu çıkışı bekliyor.

- **1 Aralık 2026, iki depoda kaynak eşitlemesi.** Web/API, kök altyapı ve ayrı Android/Expo kaynaklarının uzak kapsamı doğrulandı. Mobil SHA `2b949b0145b30f3886c0b7c138f93561c4e920a8`. Bu kayıt kaynak eşitlemesini kapsıyor. Fiziksel cihaz, dış HTTPS ve sağlayıcı kabulü açık.

- **1 Aralık 2026, Oracle web yayın betiği.** TypeScript/Vite ve dört gerçek WebP derleme kontrolü geçti. Doğrulayıcı, HTML geri dönüşünü ve aynı türde eski görsel içeriğini reddetti. Canlı yeni sürüm doğrulaması yetkili Cloud Shell çalıştırmasını bekliyor.

- **1 Aralık 2026, Oracle ilk vergi numarası anahtarı kurulumu.** Kullanıcının dağıtımı anahtar ön kontrolünde durdu. Hazırlık betiği altı sentetik senaryoda doğrulandı. Canlı anahtar ve yayın kabulü bekliyor.

- **1 Aralık 2026, öğrenci belgeleri ve kaynak kapsamı.** Belge yetkileri için geçici veritabanında 2 PASS. Geniş öğrenci okuma rolü kimlik/sağlık belgelerinin içeriğini veya listesini alamıyor. Güncel kaynak ağacında çalışma dosyası kontrolü ve sentetik engelleme geçti. Dış HTTPS cihaz kabulü ve tarihsel Git kopyalarının değerlendirilmesi açık.

- **2 Aralık 2026, Oracle logları ve Kotlin kaynak kontrolü.** Yapılandırılmış istek logunda sentetik sorgu görünmedi. İzole Kotlin derlemesi ve BuildConfig sentetik sır kontrolü geçti. Oracle host proxy, Firebase ve fiziksel cihaz kabulü açık.

- **2 Aralık 2026, Web çıkış ve oturum geri yükleme.** İzole 25 Vitest PASS, TypeScript PASS. Çerezli çıkış yanıtı alınamadığında uyarı ve yeniden deneme, oturum değiştiren gecikmiş yanıt ve başarılı çıkış doğrulandı. Dış HTTPS tarayıcı kabulü ayrı.

- **2 Aralık 2026, Expo güvenli oturum saklama.** 11 Node PASS ve Android/iOS/Web Metro JS export PASS. Native SecureStore cihaz geçişi ve izole HTTPS sunucu çıkışı açık. Ayrı Expo Web derleme hedefinde yeniden yükleme yeniden giriş gerektirir.

- **2 Aralık 2026, Oracle Redis ön kontrolü.** Yüklü backend imajı ile yeni derleme olmadan etkin ayarlar ve PING denenebilir. İzole Compose kapsamı ve 7 sentetik senaryo PASS. Gerçek Oracle ağı ve erişim kabulü açık.

- **2 Aralık 2026, Oracle özel Redis hazırlığı.** Gerçek Compose yapılandırma çözümlemesi ile 8 izole senaryo PASS. Oracle hizmet hazırlığı ve gerçek kimlik doğrulamalı PING bekliyor.

- **2 Aralık 2026, Oracle Redis ortam dosyası ayrımı.** Paylaşılan .env ile önceki fark yeniden üretildi. Ayrı servis dosyasıyla 9 izole senaryo PASS. Oracle Redis kurulumu ve gerçek PING kabulü açık.

- **2 Aralık 2026, Oracle Redis canlı bağlantı kabulü.** Kullanıcının Cloud Shell çıktısında aday backend'den kimlik doğrulamalı Redis PING başarılı. Yeni backend, veritabanı geçişi ve web yayını için uçtan uca kabul bekliyor.

- **2 Aralık 2026, API hedefi ve ortam güvenliği.** 14 Vitest, TypeScript, 12 Node ve 21 geçici DB pytest PASS. Yapılandırılmış API dışına istemci istekleri reddedilir. PostgreSQL ve Redis ayar kapıları devrede. Çalışan canlı servis ve ayrı fiziksel cihaz kabulü açık.

- **2 Aralık 2026, Git geçmişi ve bağlantı ayarı.** İki uzak SCS360 dalı temiz geçmişte. Yeni GitHub klonu 839 hedef yol olmadan doğrulandı. GitHub eski nesne önbelleği için destek adımı açık. PostgreSQL ve Redis ayarları ile redaksiyon için 27 geçici DB pytest PASS. Canlı ve fiziksel cihaz kabulü kapsam dışında.

- **2 Aralık 2026, Office yükleme doğrulaması.** Kullanılan Office yükleme yolunda arşiv boyutu, giriş sayısı, tekrar eden giriş ve kabul edilen DOCX/PPTX için odaklı testler geçti. Birim ve SQLite 11 PASS, izole PostgreSQL 5 PASS. Canlı saha ve cihaz işlemi yapılmadı.

- **2 Aralık 2026, özel dosya saklama güvenliği.** Kısıtlı dosya oluşturma, yarım yazmanın temizlenmesi, geçersiz ödev ekinin reddi ve kurum/şube erişimi odaklı kontrollerde doğrulandı. İlk koşuda 22 kontrol ve test verisindeki şube atamaları düzeltildikten sonraki koşuda 15 kontrol geçti. Mevcut üretim dosya izinleri ile cihaz ve saha kabulleri açık.

- **2 Aralık 2026, Oracle şifreli veritabanı yedeği.** PostgreSQL 18 ve age 1.4 ile 10.000 sentetik kayıt, sıra, ilişki ve indeks ayrı boş veritabanına eksiksiz geri döndü. Yanlış anahtar ve bozuk arşiv geri yüklemeyi başlatmadı. Canlı açık anahtar kurulumu ve Oracle ön kontrolü bekliyor.

- **2 Aralık 2026, izole Oracle açık anahtar ön kontrolü.** Gerçek yayın betiğinde sekiz `--preflight` senaryosu geçti. Age ve backend doğrulayıcı gerçek, SSH ve Docker Compose yerel test sınırları, Redis eş ucu loopback RESP test sunucusuydu. Gerçek Oracle ve Linux dosya izinleri saha kabulü açık.

- **2 Aralık 2026, Linux Oracle ön kontrolü.** İzole Alpine WSL2 ortamında `root:root 0600`, gerçek SSH, Compose ve Redis kimlik doğrulaması doğrulandı. İki başarı ve altı ret senaryosu geçti. Gerçek Oracle üzerindeki saha kabulü açık.

- **Oracle saha ön kontrolü, kullanıcı doğrulaması.** Age v1.4.0, iki SHA-256 kontrolü, `root:root 0600` ve `86969d6429e3-20261201-204942` aday imajıyla `--preflight` başarılı olarak bildirildi. Şifreli üretim yedeği, veritabanı geçişi ve yayın bu ön kontrolün dışında.

- **Oracle şifreli yedek ve geri yükleme, kullanıcı doğrulaması.** Şifreli üretim yedeği, SHA-256 kontrolleri ve ayrı PostgreSQL ortamında şema/veri geri yükleme başarılı olarak bildirildi. Üretim rolleri, erişim izinleri, veritabanı geçişi ve dağıtım bu kabulün dışında.

- **3 Aralık 2026, PostgreSQL rol ve izin kabulü.** Kullanıcı ayrı PostgreSQL ortamında `ROL/ACL DOĞRULANDI` çıktısını bildirdi. Rol üyelikleri, sahiplikler, nesne izinleri ve RLS tanımları üretimden alınan katalogla eşleşti. Üretim kimlik doğrulaması ve bağlantı kuralları bu kabulün dışında.

- **3 Aralık 2026, PostgreSQL HBA provası.** Ayrı Linux ortamında gerçek PostgreSQL 16 ile SCRAM, TLS, doğru/yanlış/eksik geçici parola ve TCP `trust` reddi doğrulandı. Oracle'dan alınacak gerçek HBA paketiyle kullanıcı doğrulaması açık.

- **3 Aralık 2026, kullanıcı yetkileri ve API hata güvenliği.** SQLite ve geçici PostgreSQL’de rol/şube sınırı, kullanıcı düzenleme ve web/mobil oturum kontrolleri 28 PASS. API 500 başlıkları, CORS ve CSRF dahil birim kontrolleri 19 PASS. Canlı ve cihaz kabulü bu koşunun dışında.

- **3 Aralık 2026, ters vekil ve oturum kabulü.** 44 backend, 6 web istemci ve 17 Kotlin/Robolectric testi geçti. Gerçek Nginx ve Redis ile sahte başlıklar hız sınırını değiştirmedi. Yerel HTTPS üzerinden web çerezi ve Android bearer ile giriş, yenileme, çıkış, oturum ayrımı ve HTTPS yönlendirmesinin korunması doğrulandı. Oracle'daki gerçek vekil IP'si ve fiziksel A26 kabulü açık.

- **3 Aralık 2026, Oracle backend portu ve vekil provası.** İzole Linux'ta host Nginx bağlantısı için backend'in gördüğü vekil IP'si ölçüldü. Redis hız sınırı bağımsız istemci bütçelerini korudu. Gerçek SSH ve Compose ile `--preflight` 3 kabul ve 9 ret senaryosunda beklenen sonucu verdi. Oracle saha ön kontrolü ve fiziksel A26 kabulü açık.

- **3 Aralık 2026, LAN test paketi ve Compose adres ayrımı.** Gerçek Compose ile backend'in önce başladığı koşuda backend ve iki vekil ayrı adresleri korudu. İzole Linux'ta yalnız HTTPS portu yayımlandı. Web çerezli ve Android bearer oturumları yerel HTTPS üzerinden geçti. Raspberry Pi ve fiziksel A26 kabulü ayrı.

- **3 Aralık 2026, LAN HTTPS vekili güvenlik denetimi.** Yinelenen API güvenlik başlıkları giderildi. LAN yapılandırıcısının dört testi ve Pi'deki `nginx -t` aday kontrolü geçti. Vekil yalnız açık IPv4 alt ağını kabul edecek biçimde yapılandırıldı.

## 6 Aralık 2026 — ImmuniWeb raporu takip durumu (WIP)

- Kod: React/React DOM 19.3.1, `cross-spawn` 7.1.1; frontend npm advisory taraması 0 bilinen zafiyet. CSP aynı kaynağa daraltıldı. Compose Nginx imajı digest ile sabit. Oracle yayın betiği başlık ve sürüm gizlemesini migration öncesi kontrol eder; sözdizimi kontrolü geçti, davranış ve Oracle çalışma kabulü yapılmadı.
- Canlı salt-okunur gözlem: HTTPS ana sayfası `nginx/1.18.0 (Ubuntu)`/HTTP 1.1; `nosniff` var, rapordaki diğer başlıklar yok. `security.txt` ve gizlilik/KVKK yolları gerçek içerik yerine SPA HTML'i döndürüyor. DS kaydı yok; NS kayıtları Güzel Hosting'i gösteriyor. Bunlar WIP gözlemdir, tam TLS veya WAF kabulü değildir.
- Kapanış kanıtı: TLS ön uçta başlıkların dağıtım sonrası yeniden ölçümü; DNSSEC için DS ve doğrulanmış DNS yanıtı; WAF'ın etkin olduğuna dair sağlayıcı/kenar kanıtı; doğrulanmış security.txt iletişim adresi ve hukuk/işletme onaylı KVKK bildirimi. Wildcard CORS, uydurma iletişim veya eksik hukuki metin eklenmedi.
- Oracle, canlı uygulama ve kurulu APK'ya dokunulmadı. Önceki remote SHA `86e80855ce75b99b703c2d851b7e69a1214b3edd`; sıradaki iş dış TLS/DNS/WAF yapılandırması ve doğrulanmış yasal/iletişim bilgileri sonrası bağımsız yeniden kabul.

### 6 Aralık 2026 — Finans tekrar-deneme verisi (WIP)

- Nakit tahsilat/gider bekleyen işlemlerinde browser storage yalnız işlem UUID'sini tutar; eski v1 gider gövdeleri izinli açılışta UUID-only kayda geçirilir. Yeniden açılışta yeniden gönderimden önce aktör/kurum/şube kontrollü API durum sorgusu yapılır. Silinmiş gider ancak sunucuda doğrulanınca yeni UUID ile açılabilir; iptal/eksik tahsilat otomatik tekrarlanmaz.
- Frontend odaklı testler 23 PASS; TypeScript üretim build'i PASS. Backend hedefli izole test sonucu 23 PASS, 23 PostgreSQL vakası test DB bağlantısı yokluğu nedeniyle SKIP. Canlı/provider/ödeme ve cihaz kabulü değildir.
- Kaynak commit `dbab439779175c9b87d5b3fa39613d8f1549e43b` SCS360 `codex/source-sync-20261111` dalında `git ls-remote` ile doğrulandı. Canlı TLS/DNSSEC/WAF ve doğrulanmış security.txt/KVKK metni dış kabul olarak açıktır.

### 6 Aralık 2026 — KVKK kabul sonucu: KABUL EDİLMEDİ

- Salt-okunur kod/doküman incelemesi ve güncel KVKK Kurumu kaynaklarıyla değerlendirme `docs/SECURITY_AND_KVKK_READINESS.md` dosyasına eklendi. KVKK/gizlilik sayfa route'u veya gerçek yayımlanmış metin, ilgili kişi başvuru süreci, amaç/dayanak/retention envanteri, çocuk/veli yetki modeli, silme-yedek imha kanıtı, alt işleyen/yurt dışı aktarım sözleşmesi ve ihlal müdahale tatbikatı kabul dosyasında yok.
- Kurum TCKN'sinde bazı teknik korumalar mevcut; öğrenci sağlık alanları açık ORM kolonları ve SaaS üyelik isteği kimlik numarasını ödeme sağlayıcısına iletiyor. Bunlar tek başına hukuka aykırılık hükmü değildir; amaç, işleme şartı, erişim/saklama ve aktarım kanıtı olmadan uyum kabulü verilemez.
- Kod sahibi tek başına veri sorumlusu adına hukuki dayanak, gerçek şirket bilgisi, saklama süresi veya sağlayıcı sözleşmesi uyduramaz. Bu nedenle sonuç **ret/açık**. Bu checkpoint'te test/build/canlı/Oracle/APK çalıştırılmadı.

### 7 Aralık 2026 — Öğrenci sağlık notu API minimizasyonu (WIP)

- Genel öğrenci listesi/detay yanıtı, kullanıcıda `health.read` olsa da `health_notes` alanını döndürmez; sağlık verileri ayrı `/api/health-records` yetki sınırında kalır.
- Geçici SQLite hedefli test: **2 passed, 2 PostgreSQL varyantı skipped** (test DB bağlantısı sağlanmadı). Canlı/Oracle/kurulu APK ve gerçek öğrenci verisi kullanılmadı.
- KVKK kabulü hâlâ **KABUL EDİLMEDİ**; diğer sağlık uçları, altyapı şifrelemesi, saklama/imha ve işletme/hukuk kanıtları ayrıca kapanmalıdır.
- Kod commit'i `00f7c21ff2186bb519e8ba268a641b2b3fd6635f` SCS360 `codex/source-sync-20261111` dalına normal push edildi ve uzak SHA doğrulandı.

### 7 Aralık 2026 — Sağlık kaydı kurum kapsamı (WIP)

- Genel `/api/infirmary/health-records` listesi ve başka kurum öğrencisi ID'siyle doğrudan sorgu, yalnız geçici SQLite fixture'ında doğrulandı: **1 geçti, 1 PostgreSQL varyantı atlandı** (test DB'si yok).
- KVKK sonucu değişmedi: **KABUL EDİLMEDİ**. Bu dar test tüm sağlık uçlarını, saha altyapısını veya operasyonel/hukuki yükümlülükleri kabul etmez.
- Test ve kayıt checkpoint'i `062bcfc2aa6ae828d46161068cace3d9d4e6fb87` SCS360 `codex/source-sync-20261111` dalına normal push edildi; uzak SHA doğrulandı.

### 7 Aralık 2026 — Kimlik içeren checkout özeti için anahtar ayrımı (WIP)

- Tekrar-deneme fingerprint anahtarı JWT imza anahtarından ayrıldı; dedicated SaaS checkout secret ile alan ayrımlı HMAC kullanılıyor. Kimlik numarası test harici log/audit gövdesine yazılmıyor.
- İzole SQLite doğrulaması: checkout **16 geçti, 15 PostgreSQL vakası atlandı**; TCKN ciphertext/gizleme/owner+parola+amaç/audit/silme **6 geçti, 3 PostgreSQL vakası atlandı**. Harici ödeme yapılmadı.
- KVKK sonucu **KABUL EDİLMEDİ** olarak kalır; diğer teknik ve işletme/hukuk kanıtları tamamlanmadı.
- Kod/test commit'i `74a9c2fd636d0bafbe2ff3a0ea6f264367dc2537` SCS360 `codex/source-sync-20261111` dalında doğrulandı.
### 7 Aralık 2026 — Güvenlik kabul matrisi ek kontrolü (WIP)

| Alan | Bu turdaki kontrol | Sonuç / sınır |
|---|---|---|
| Sağlık API rol/tenant regresyonları | Geçici SQLite: infirmary workflow, student profile privacy, student address | 13 geçti, 13 PostgreSQL varyantı atlandı; bu üç test kümesi dışında tam API kabulü değildir |
| Frontend bağımlılıkları | npm audit --ignore-scripts | 0 bilinen açık |
| Backend bağımlılıkları | pip-audit denemesi | Araç bu ortamda kurulu değil; CVE taraması açık |
| Hassas sağlık verisinin DB saklaması | ORM alanları ve migration gereksinimi incelendi | Açık metin saklama; DB/volume şifrelemesi doğrulanmadı. Key/atomik migration/rotation/restore testi bekliyor |
| KVKK ve canlı altyapı | Bu turda dış/işletme kanıtı alınmadı | Kabul edilmedi; canlıya/Oracle'a/kurulu APK'ya erişilmedi |

\n
### 8 Aralık 2026 — E-posta sağlayıcısı testi (WIP)

| Alan | Kontrol | Sonuç / sınır |
|---|---|---|
| SMTP sağlayıcı | Ağ çağrısı sahte SMTP ile kesildi; TLS/message/auth/disabled/error paths | 3 geçti; gerçek e-posta gönderilmedi |
| Uçtan uca teslimat | Alıcı posta kutusu ve sağlayıcı sandbox | Bu turda çalıştırılmadı; kabul edilmedi |

### 8 Aralık 2026 — SMTP implicit TLS kontrolü (WIP)

| Kontrol | Sonuç |
|---|---|
| 465 implicit TLS / 587 STARTTLS / ağsız taşıyıcı regresyonları | 4 geçti |
| Gerçek SMTP 465 erişimi | Bağlantı zaman aşımı; ileti gönderilmedi |
| Alıcı kutusu teslimi ve uygulama OTP/sıfırlama entegrasyonu | Kabul edilmedi; gerçek test yok |

### 8 Aralık 2026 — Markalı e-posta tasarımı (WIP)

| Kontrol | Sonuç / sınır |
|---|---|
| Responsive HTML + text alternative / escaping | 5 test geçti; dış resim ve takipçi yok |
| SMTP endpoint testi | Güzel Hosting `mt-odin-win.guzelhosting.com:465` tek iletiyi kabul etti |
| Gmail gelen kutusu/Spam ve gerçek uygulama OTP entegrasyonu | Teslim kanıtı yok; uygulama OTP'si gönderilmedi |

### 8 Aralık 2026 — E-posta veya Authenticator ile giriş (WIP)

| Alan | Kontrol | Sonuç / sınır |
|---|---|---|
| Web oturumu | İkinci faktör öncesi/sonrası | MFA öncesi cookie verilmedi; gerçek SMTP teslimi yok |
| Android Kotlin oturumu | İkinci faktör öncesi/sonrası | MFA öncesi bearer/session yok; hedefli sözleşme testi geçti, fiziksel cihaz yok |
| E-posta OTP/TOTP | Süre, tek kullanımlık, deneme/replay sınırı ve sır şifreleme | Backend 4 geçti; 4 PostgreSQL varyantı atlandı; TOTP anahtarı ayrı `AUTHENTICATOR_ENCRYPTION_KEY` ister |
| Web UI | E-posta veya Authenticator seçimi ve hesap güvenliğinden kurulum | Vitest 2 geçti; gerçek posta kutusu/sağlayıcı kabulü değil |
| DB | Migration `043` | Yeni geçici SQLite DB'de doğrulandı; production PostgreSQL'e uygulanmadı |
| Dış/cihaz kabulü | SMTP, PostgreSQL, Android fiziksel cihaz, Oracle/canlı | Açık; kurulu APK ve canlıya dokunulmadı |
| Kaynak push | API/web ve Kotlin Android | SCS360 `4261cdd2b9a56c302d9dacf826780007dec1ff0c`; SCS360Mobile `752565cc51b6679f5d7a23ec22eece6bd5f933e1`; iki remote ref doğrulandı |
| Kullanıcı test ortamı | Yalnız loopback API/web ve geçici SQLite | `127.0.0.1:5006` + `127.0.0.1:5173`, health/UI 200; dış/LAN erişimi yok, SMTP kapalı |

### 9 Aralık 2026 — Authenticator kurulum QR kodu (WIP)

| Alan | Kontrol | Sonuç / sınır |
|---|---|---|
| QR gösterimi | Yerel SVG QR `otpauth://` URI ile oluşturuluyor | Hedef UI testi 1 geçti; QR için dış servis/istek yok |
| Yedek kurulum yolu | Elle anahtar ve uygulama deep link'i | Mevcut; test sırrı hassastır, paylaşılmamalı |
| Web üretim derlemesi | TypeScript ve Vite | Başarılı; uyarılar bağımlılık yorum anotasyonlarıyla ilgili |
| Bağımlılık taraması | `npm install` sonrası audit | 0 bilinen açık |
| Dış kabul | Gerçek posta, PostgreSQL, Android cihaz, canlı yayın | Açık; yalnız localhost testinde çalışıldı |
| Kaynak push | Authenticator QR UI ve test/dokümantasyon | SCS360 `1c56674361d427cb38a911cf51aaa0637a9e39a1` remote ref doğrulandı; mobil kaynakta değişiklik yok |
| Yerel e-posta MFA | SMTP 465 / 587 erişim kontrolü | TCP bağlantısı zaman aşımı; OTP gönderilmedi; SMTP çıkış erişimi veya güvenilir relay bekliyor |

### 9 Aralık 2026 — Süperadmin kurum silme popup'ı (WIP)

| Alan | Kontrol | Sonuç / sınır |
|---|---|---|
| Frontend onay görünümü | Kurum tablosundan silme düğmesine basınca onay popup'ı | Ortak erişilebilir modal bileşenine taşındı; test/build bu değişiklikte çalıştırılmadı |
| Silme doğrulaması | Kurum adını mobil otomatik düzeltme kapalıyken yazma | Mevcut ad eşleşmesi, API yanıtı ve liste geri okuma korundu |
| Etki | Kurum erişimi ve hesapları | Soft-delete; okul/öğrenci, mali ve denetim kayıtları bu işlemle silinmez |
| Kaynak push | SCS360 `codex/source-sync-20261111` | UI kodu `ea787fe6` normal push edildi; devam kaydı için doküman checkpoint'i sırada |
| Canlı kabul | scs360.com.tr / Oracle | Yapılmadı; kaynak push'u canlı dağıtım değildir |

### 9 Aralık 2026 — Güvenlik ve doğrulama menüsü (WIP)

| Alan | Kontrol | Sonuç / sınır |
|---|---|---|
| Menü etiketi | “Güvenlik ve doğrulama” hizası/dar görünüm | Satır kırılmasına uygun etiket ve dar ekran genişliği uygulandı; test/build çalıştırılmadı |
| MFA ayarları | Profil menüsünden açılma | E-posta ve Authenticator ayarları erişilebilir modal içinde açılır |
| Rota uyumluluğu | `/account-security` | Doğrudan sayfa rotası korundu |
| Kaynak push | SCS360 `codex/source-sync-20261111` | `5c548e88c2fc3de779a49762178f7e4959689515`, uzak ref doğrulandı |
| Canlı kabul | scs360.com.tr / Oracle | Yapılmadı; kaynak push'u canlı dağıtım değildir |
