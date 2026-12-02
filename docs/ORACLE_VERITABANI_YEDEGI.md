# Oracle veritabanı yedeği ve geri yükleme

Yayın betiği PostgreSQL özel biçimli dökümünü doğrudan `age` ile şifreler. Tamamlanan arşiv `/opt/scs360/backups/<yayın-zamanı>/database.dump.age` altında saklanır. Üretici ve şifreleme başarılıysa arşiv son adıyla görünür. Yedek alınamazsa yayın veritabanı geçişinden önce durur.

## Yayın sunucusunu önceden hazırlama

1. Yayın sunucusunda ve kurtarma ortamında age 1.4 veya uyumlu bir sürüm kullanın. [Resmî kurulum seçenekleri](https://github.com/FiloSottile/age#installation)
2. Kurtarma ortamında `umask 077` ile `age-keygen -o scs360-recovery.age-identity` çalıştırın. `age-keygen -y scs360-recovery.age-identity > backup-recipient.pub` ile açık anahtarı çıkarın. Kurtarma anahtarını yetkili erişimle sunucudan ve yedekten ayrı saklayın.
3. Sadece `age1pq1` ile başlayan **açık anahtarı**, `sudo install -o root -g root -m 0600 backup-recipient.pub /etc/scs360-backup-recipient.pub` ile kurun. `--preflight` komutu dosyanın sahipliğini, izinlerini ve anahtarla şifreleme yapılabildiğini doğrular. Sembolik bağlantı reddedilir.

## Ayrı bir veritabanına geri yükleme

Arşivin sabit bir kopyasını yetkili kurtarma ortamında kullanın. `RECOVERY_DB`, önceden oluşturulan boş hedefi göstermelidir. Bağlantı için libpq ortam ayarlarını ve yetkili veritabanı rolünü kullanın. `RECOVERY_IDENTITY` ve `ARCHIVE` sırasıyla kurtarma anahtarının ve şifreli arşivin yerel yoludur.

```bash
set -Eeuo pipefail
age --decrypt --identity "$RECOVERY_IDENTITY" "$ARCHIVE" >/dev/null
age --decrypt --identity "$RECOVERY_IDENTITY" "$ARCHIVE" |
  pg_restore --single-transaction --exit-on-error --dbname="$RECOVERY_DB"
```

İlk komut, geri yükleme başlamadan arşivin tamamını doğrular. Geri yükleme tamamlandığında uygulama tablolarını, kayıt sayılarını ve gerekli erişim rollerini kontrol edin. [PostgreSQL geri yükleme seçenekleri](https://www.postgresql.org/docs/18/app-pgrestore.html)

Önceki `database.dump` dosyaları ve yayın sırasında kopyalanan ortam ayarları bu değişiklikten önceki saklama biçimlerini korur. Anahtar yenilenirken eski arşivlerin kurtarma anahtarlarını saklama politikası sona erene kadar erişilebilir tutun.
