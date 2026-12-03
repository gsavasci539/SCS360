# Ters vekil ve istemci IP'si

Backend, hız sınırı için bağlantının kaynak IP'sini kullanır. Bağlantı kaynağı
`TRUSTED_PROXY_IPS` içinde olduğunda, tek bir geçerli `X-Forwarded-For` adresi
istemci IP'si olarak kabul edilir. Boş, yinelenen veya zincir içeren başlıklarda
bağlantı adresine dönülür. `X-Real-IP` ve `Forwarded` hız sınırını etkilemez.

## Docker Compose

Paketle gelen Nginx ve frontend vekili varsayılan olarak `edge-api` ağında
`10.244.254.2` ve `10.244.254.3` adreslerini kullanır. Backend'in kendi
adresi `10.244.254.4` olarak ayrılır. Böylece backend önce başlasa da vekil
adreslerini almaz. Güven listesine yalnız iki vekil adresi girer. Ağ mevcut
bir ağla çakışırsa Compose ortamında `SCS360_EDGE_SUBNET`,
`SCS360_EDGE_NGINX_IP`, `SCS360_EDGE_FRONTEND_IP` ve
`SCS360_EDGE_BACKEND_IP` birlikte ayarlanır. Üç adres aynı yeni alt ağda ve
birbirinden farklı olmalıdır.

## Oracle yayın ön kontrolü

1. Backend portunu yalnızca yetkili ters vekilin erişebildiği bir ağda tutun.
   Oracle'daki host Nginx için port gerekiyorsa Compose'ta açıkça döngü
   adresine bağlayın. Örnek bağlama `127.0.0.1:5006:5006`. Vekil aynı özel
   Docker ağındaysa backend portu için host yayını gerekmeyebilir.
   [Docker port yayımlama kuralları](https://docs.docker.com/engine/network/port-publishing/)
2. İzole ortamda backend'in Nginx bağlantısında gördüğü kaynak adresi doğrulayın.
   Container ağı, bağlantının kaynak adresini değiştirebilir. Sonuçta doğrulanan
   tam IPv4 veya IPv6 adreslerini `backend.env` içindeki `TRUSTED_PROXY_IPS`
   değerine virgülle ayırarak yazın. Alt ağ, alan adı ve joker karakter
   kabul edilmez.
3. Son yetkili Nginx vekilinde API istekleri için aşağıdaki ayarları kullanın.
   `X-Forwarded-Proto` uygulama yönlendirmelerinde HTTPS'nin korunmasını sağlar.
   Nginx'in önünde ayrı bir yük dengeleyici varsa `$remote_addr` yalnız yetkili
   dengeleyicilerin bağlantılarında doğrulanmış gerçek istemciyi göstermelidir.
   Bunu zinciri aynen iletmek yerine Nginx'in güvenilir bağlantı politikasında
   yapılandırın. TLS önde sonlandırılıyorsa protokolü yalnız doğrulanmış
   dengeleyici bilgisinden üretin.

   ```nginx
   proxy_set_header X-Forwarded-For $remote_addr;
   proxy_set_header X-Forwarded-Proto $scheme;
   ```

4. Yeni backend imajıyla yayın betiğinin `--preflight` adımını çalıştırın.
   Ön kontrol, çözümlenen Compose ayarlarında backend portunun dış
   arayüzlere bağlanmasını ve host veya paylaşılan ağ ad alanını reddeder.
   Aday imajda dolu vekil izin listesini ve Redis bağlantısını da doğrular.
   Trafiğin geçeceği vekilden iki ayrı istemci çıkışıyla farklı istemci
   bütçeleri gözlendiğinde, giriş ve oturum yenileme kabulünü tamamlayın.

Desteklenen Uvicorn çalıştırıcıları ASGI kapsamındaki bağlantı adresini korumak
için `--no-proxy-headers` veya `proxy_headers=False` kullanır. Farklı bir
çalıştırıcıda da bu ayarı koruyun.

## LAN HTTPS test ortamı

`scripts/render-lan-nginx.py`, frontend Nginx ayarından LAN sürümünü üretir.
`--lan` değerinde test adresinin bulunduğu gerçek yerel IPv4 ağını kullanın.
Vekil, bağlantının kaynak adresini bu ağla karşılaştırır ve API'ye sabit
HTTPS ana makine adresini iletir. Nginx erişim kaydında zaman, istek kimliği,
yöntem, durum ve süre bulunur. Ham istek verileri ve istemci IP'si
LAN Nginx kaydında yer almaz.
