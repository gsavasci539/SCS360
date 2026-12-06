#!/usr/bin/env bash
set -Eeuo pipefail
umask 077
verify_web_files() {
  local domain=$1 manifest=$2 response=$3 expected file route content_type actual
  shift 3
  while read -r expected file; do
    file=${file#\*}
    route="/$file"
    if [[ $file == index.html ]]; then route=/; fi
    content_type=$(curl -q --noproxy '*' --fail --silent --show-error --compressed \
      --connect-timeout 8 --max-time 20 --output "$response" --write-out '%{content_type}' "$@" "https://$domain$route") || return
    case "$file:$content_type" in
      index.html:text/html*|*.webp:image/webp*) ;;
      *) printf 'Yanlış içerik türü: %s (%s)\n' "$route" "$content_type" >&2; return 1 ;;
    esac
    actual=$(sha256sum "$response")
    if [[ ${actual%% *} != "$expected" ]]; then
      printf 'İçerik derlenen sürümle eşleşmiyor: %s\n' "$route" >&2
      return 1
    fi
  done < "$manifest"
}

REPO=https://github.com/gsavasci539/SCS360.git
BRANCH=codex/source-sync-20261111
IP=${SCS360_HOST:?SCS360_HOST gerekli}
DOMAIN=scs360.com.tr
KEY=${SCS360_SSH_KEY:?SCS360_SSH_KEY gerekli}
MODE=deploy
COMMIT=
if (( $# )); then
  if [[ $# != 2 || $1 != --preflight || ! $2 =~ ^localhost/scs360/backend:amd64-[0-9a-f]{12}-[0-9]{8}-[0-9]{6}$ ]]; then
    echo 'Kullanım: publish-oracle-release.sh [--preflight YÜKLÜ_BACKEND_IMAGE]' >&2
    exit 2
  fi
  MODE=preflight
  IMAGE=$2
fi
WORK=$(mktemp -d /tmp/scs360-rebuild.XXXXXX)
STAMP=$(date +%Y%m%d-%H%M%S)
SSH=(-i "$KEY" -o IdentitiesOnly=yes -o ConnectTimeout=15)
cleanup() { if [[ -d "$WORK/podman-root" ]]; then podman unshare rm -rf -- "$WORK/podman-root" 2>/dev/null || true; fi; rm -rf -- "$WORK" 2>/dev/null || true; }
trap cleanup EXIT
trap 'echo "HATA: Cloud Shell satir $LINENO" >&2' ERR
test -f "$KEY"
if [[ $MODE == deploy ]]; then
for x in git ssh curl python3 podman tar gzip; do command -v "$x" >/dev/null; done
echo '===== 1. GITHUB KAYNAK KONTROLÜ ====='
git clone --depth 1 --single-branch --branch "$BRANCH" "$REPO" "$WORK/repo"
bash "$WORK/repo/scripts/check-source-artifacts.sh"
COMMIT=$(git -C "$WORK/repo" rev-parse HEAD)
IMAGE="localhost/scs360/backend:amd64-${COMMIT:0:12}-$STAMP"
echo "Commit: $COMMIT"
test -f "$WORK/repo/frontend/package-lock.json"
test -f "$WORK/repo/backend/requirements.txt"
test -d "$WORK/repo/backend/app"
echo '===== 2. SUNUCU KONTROL ====='
ssh -nT "${SSH[@]}" "ubuntu@$IP" 'sudo test -f /opt/scs360/compose.yml && sudo test -f /opt/scs360/.env && sudo test -f /opt/scs360/backend.env && sudo test -f /var/www/scs360/index.html && sudo nginx -t && sudo docker ps --format "table {{.Names}}\t{{.Status}}" && df -h /'
echo '===== 3. NODE / FRONTEND BUILD ====='
if ! command -v node >/dev/null || ! command -v npm >/dev/null || [[ $(node -p 'process.versions.node.split(".")[0]') -lt 22 ]]; then
  case $(uname -m) in aarch64|arm64) ARCH=arm64;; x86_64) ARCH=x64;; *) exit 1;; esac
  VERSION=$(curl -fsSL https://nodejs.org/dist/index.json | python3 -c 'import json,sys; print(next(x["version"] for x in json.load(sys.stdin) if x["version"].startswith("v22.")))')
  FILE="node-$VERSION-linux-$ARCH.tar.xz"
  curl -fsSL --retry 3 "https://nodejs.org/dist/$VERSION/$FILE" -o "$WORK/$FILE"
  curl -fsSL "https://nodejs.org/dist/$VERSION/SHASUMS256.txt" -o "$WORK/SHASUMS256.txt"
  (cd "$WORK"; grep "  $FILE\$" SHASUMS256.txt | sha256sum -c -)
  mkdir "$WORK/node"; tar -xf "$WORK/$FILE" -C "$WORK/node" --strip-components=1
  export PATH="$WORK/node/bin:$PATH"; rm -f "$WORK/$FILE"
fi
(cd "$WORK/repo/frontend"; npm_config_cache="$WORK/npm-cache" npm ci --no-audit --no-fund; VITE_API_BASE_URL=/api npm run build)
test -s "$WORK/repo/frontend/dist/index.html"
(
  cd "$WORK/repo/frontend"
  assets=(images/scs360-school-office.webp images/scs360-product-organization.webp
          images/scs360-product-teacher.webp images/scs360-product-finance.webp)
  for asset in "${assets[@]}"; do
    [[ -s "dist/$asset" ]] && cmp -s "public/$asset" "dist/$asset" || {
      printf 'Derlemede güncel görsel eksik: %s\n' "$asset" >&2; exit 1;
    }
  done
  cd dist
  sha256sum index.html "${assets[@]}" > .scs360-release.sha256
  cp .scs360-release.sha256 "$WORK/frontend-release.sha256"
  tar -czf "$WORK/frontend.tgz" .
)
rm -rf "$WORK/repo/frontend/node_modules" "$WORK/npm-cache"
echo '===== 4. BACKEND AMD64 BUILD ====='
if ! python3 -m pip --version >/dev/null 2>&1; then
  curl -fsSL --retry 3 https://bootstrap.pypa.io/get-pip.py -o "$WORK/get-pip.py"
  python3 "$WORK/get-pip.py" --target "$WORK/hostpip"
  export PYTHONPATH="$WORK/hostpip${PYTHONPATH:+:$PYTHONPATH}"
fi
mkdir -p "$WORK/imagectx/backend" "$WORK/imagectx/deps"
python3 -m pip install -r "$WORK/repo/backend/requirements.txt" --target "$WORK/imagectx/deps" --no-compile --no-cache-dir --ignore-installed --implementation cp --python-version 3.12 --abi cp312 --only-binary=:all: --platform manylinux_2_36_x86_64 --platform manylinux_2_35_x86_64 --platform manylinux_2_34_x86_64 --platform manylinux_2_31_x86_64 --platform manylinux_2_28_x86_64 --platform manylinux_2_27_x86_64 --platform manylinux_2_17_x86_64 --platform manylinux2014_x86_64
python3 - "$WORK/imagectx/deps" <<'PY'
import pathlib,struct,sys
for p in pathlib.Path(sys.argv[1]).rglob('*'):
    if not p.is_file(): continue
    with p.open('rb') as f: b=f.read(20)
    if b[:4]==b'\x7fELF' and struct.unpack('<H' if b[5]==1 else '>H',b[18:20])[0]!=62:
        raise SystemExit(f'Wrong ELF architecture: {p}')
PY
tar -C "$WORK/repo/backend" --exclude='./.git' --exclude='./.env' --exclude='./.env.*' --exclude='./.venv' --exclude='./uploads' --exclude='./private_uploads' --exclude='./tests' --exclude='*.db' --exclude='*.db-*' --exclude='*.db.*' --exclude='*.sqlite*' --exclude='*.log*' --exclude='*.dump' --exclude='__pycache__' --exclude='*.pyc' -cf - . | tar -C "$WORK/imagectx/backend" -xf -
cat > "$WORK/imagectx/Containerfile" <<'DOCKERFILE'
FROM --platform=linux/amd64 docker.io/library/python:3.12-slim
WORKDIR /app
COPY --chown=10001:10001 deps/ /opt/scs360deps/
COPY --chown=10001:10001 backend/ /app/
ENV PYTHONPATH=/opt/scs360deps PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 NUMEXPR_NUM_THREADS=1 HOME=/tmp
USER 10001:10001
EXPOSE 5006
CMD ["python", "-m", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "5006", "--workers", "1", "--no-access-log", "--no-proxy-headers"]
DOCKERFILE
POD=(podman --root "$WORK/podman-root" --runroot "$WORK/podman-run")
"${POD[@]}" build --arch amd64 --os linux --jobs=1 --format docker -f "$WORK/imagectx/Containerfile" -t "$IMAGE" "$WORK/imagectx"
test "$("${POD[@]}" image inspect "$IMAGE" --format '{{.Architecture}}')" = amd64
echo '===== 5. SUNUCUYA AKTAR ====='
"${POD[@]}" save --format docker-archive "$IMAGE" | gzip -1 | ssh -T "${SSH[@]}" "ubuntu@$IP" 'bash -o pipefail -c "gzip -dc | sudo docker load"'
ssh -T "${SSH[@]}" "ubuntu@$IP" "cat > /tmp/scs360-frontend-$STAMP.tgz" < "$WORK/frontend.tgz"
echo '===== 6. DEPLOY ====='
fi
ssh -T "${SSH[@]}" "ubuntu@$IP" "sudo env NEW_IMAGE='$IMAGE' STAMP='$STAMP' COMMIT='$COMMIT' MODE='$MODE' bash -se" <<'REMOTE'
set -Eeuo pipefail
umask 077
verify_web_files() {
  local domain=$1 manifest=$2 response=$3 expected file route content_type actual
  shift 3
  while read -r expected file; do
    file=${file#\*}
    route="/$file"
    if [[ $file == index.html ]]; then route=/; fi
    content_type=$(curl -q --noproxy '*' --fail --silent --show-error --compressed \
      --connect-timeout 8 --max-time 20 --output "$response" --write-out '%{content_type}' "$@" "https://$domain$route") || return
    case "$file:$content_type" in
      index.html:text/html*|*.webp:image/webp*) ;;
      *) printf 'Yanlış içerik türü: %s (%s)\n' "$route" "$content_type" >&2; return 1 ;;
    esac
    actual=$(sha256sum "$response")
    if [[ ${actual%% *} != "$expected" ]]; then
      printf 'İçerik derlenen sürümle eşleşmiyor: %s\n' "$route" >&2
      return 1
    fi
  done < "$manifest"
}

APP=/opt/scs360
COMPOSE="$APP/compose.yml"
BACKUP_RECIPIENT_FILE=/etc/scs360-backup-recipient.pub
cd "$APP"
exec 9>>"$APP/.rebuild.lock"
flock -n 9 || { echo 'Başka bir yayın işlemi çalışıyor.'; exit 1; }
DC=(docker compose -p scs360-new -f "$COMPOSE" --env-file "$APP/.env")

check_backend_port_bindings() {
  # Read the resolved Compose model without printing environment values.
  "${DC[@]}" config --format json 2>/dev/null | python3 -c '
from ipaddress import ip_address
import json
import sys

try:
    backend = json.load(sys.stdin)["services"]["backend"]
except (ValueError, KeyError, TypeError):
    raise SystemExit("Backend Compose ağ ayarları doğrulanamadı.") from None

mode = backend.get("network_mode", "")
if mode == "host" or mode.startswith(("service:", "container:")):
    raise SystemExit("Backend için ana makine veya paylaşılan ağ ad alanı kullanılamaz.")

for binding in backend.get("ports", []):
    try:
        loopback = ip_address(binding.get("host_ip", "")).is_loopback
    except ValueError:
        loopback = False
    if not loopback:
        raise SystemExit("Backend portu yalnız döngü adresinde (127.0.0.1 veya ::1) yayımlanabilir.")
'
}

check_backup_encryption() {
  if ! command -v age >/dev/null; then
    echo 'Veritabanı yedeği için sunucuda age gerekli.' >&2
    return 1
  fi
  if [[ ! -f $BACKUP_RECIPIENT_FILE || -L $BACKUP_RECIPIENT_FILE || ! -r $BACKUP_RECIPIENT_FILE ]]; then
    echo 'Yedek alıcı anahtarı dosyası eksik veya okunamıyor.' >&2
    return 1
  fi
  if [[ $(stat -c '%u:%g:%a' -- "$BACKUP_RECIPIENT_FILE") != '0:0:600' ]]; then
    echo 'Yedek alıcı anahtarı dosyası root:root sahipliğinde ve 0600 izinli olmalı.' >&2
    return 1
  fi
  BACKUP_RECIPIENT=$(< "$BACKUP_RECIPIENT_FILE")
  if [[ ! $BACKUP_RECIPIENT =~ ^age1pq1[0-9a-z]+$ ]] ||
     ! age --encrypt --recipient "$BACKUP_RECIPIENT" </dev/null >/dev/null 2>&1; then
    echo 'Geçerli bir age1pq açık anahtarı ve bunu destekleyen age sürümü gerekli.' >&2
    return 1
  fi
}

check_public_tls_security_headers() {
  local headers status rc
  headers=$(mktemp /tmp/scs360-edge-headers.XXXXXX)
  if ! status=$(curl -q --noproxy '*' --silent --show-error --connect-timeout 8 --max-time 15 \
    --resolve "$DOMAIN:443:127.0.0.1" --dump-header "$headers" --output /dev/null \
    --write-out '%{http_code}' "https://$DOMAIN/"); then
    rm -f -- "$headers"
    echo 'TLS ön uç yanıtı doğrulanamadı; yayın durduruldu.' >&2
    return 1
  fi
  if [[ $status != 200 ]]; then
    rm -f -- "$headers"
    echo "TLS ön uç ana sayfa HTTP $status döndürdü; yayın durduruldu." >&2
    return 1
  fi
  if python3 - "$headers" <<'PY'
from pathlib import Path
import re
import sys

blocks = [block for block in Path(sys.argv[1]).read_text(errors="replace").split("\r\n\r\n") if block.strip()]
if not blocks:
    raise SystemExit("TLS ön uç başlıkları alınamadı.")
headers = {}
for line in blocks[-1].splitlines()[1:]:
    if ":" in line:
        name, value = line.split(":", 1)
        headers.setdefault(name.strip().lower(), []).append(value.strip())

def header(name):
    values = headers.get(name.lower(), [])
    return values[0] if len(values) == 1 else ""

checks = {
    "Strict-Transport-Security": bool(re.search(r"(?:^|;)\s*max-age=(\d+)", header("strict-transport-security"), re.I))
        and int(re.search(r"(?:^|;)\s*max-age=(\d+)", header("strict-transport-security"), re.I).group(1)) >= 31536000,
    "Content-Security-Policy": "default-src" in header("content-security-policy").lower()
        and "frame-ancestors 'none'" in header("content-security-policy").lower(),
    "X-Content-Type-Options": header("x-content-type-options").lower() == "nosniff",
    "X-Frame-Options": header("x-frame-options").upper() in {"DENY", "SAMEORIGIN"},
    "Referrer-Policy": header("referrer-policy").lower() in {"no-referrer", "strict-origin-when-cross-origin"},
    "Permissions-Policy": all(f"{name}=()" in header("permissions-policy").replace(" ", "").lower()
                               for name in ("camera", "microphone", "geolocation")),
    "Server version disclosure": not any(re.search(r"\b[A-Za-z][A-Za-z0-9._-]*(?:/|\s+)v?\d+(?:\.\d+)*(?:[-+][A-Za-z0-9._-]+)?\b", value, re.I)
                                             for value in headers.get("server", [])),
    "X-Powered-By disclosure": "x-powered-by" not in headers,
}
missing = [name for name, passed in checks.items() if not passed]
if missing:
    print("TLS ön uç güvenlik ön kontrolü başarısız: " + ", ".join(missing), file=sys.stderr)
    raise SystemExit(1)
print("TLS ön uç güvenlik başlıkları ve sürüm gizleme doğrulandı.")
PY
  then
    rc=0
  else
    rc=$?
  fi
  rm -f -- "$headers"
  return "$rc"
}

encrypt_database_backup() (
  set -o pipefail
  umask 077
  local destination=$1 temporary
  shift
  temporary=$(mktemp "${destination}.tmp.XXXXXXXX") || return
  trap 'rm -f -- "$temporary"' EXIT
  if ! "$@" | age --encrypt --recipient "$BACKUP_RECIPIENT" > "$temporary" || [[ ! -s $temporary ]]; then
    echo 'Şifreli veritabanı yedeği oluşturulamadı.' >&2
    return 1
  fi
  # Publish only a completed archive and preserve any existing backup.
  ln -T -- "$temporary" "$destination"
)

run_backend_preflight() {
  echo '===== BACKEND ORTAM ÖN KONTROLÜ ====='
  "$@" run -T --rm --no-deps --pull never --entrypoint python backend - <<'PREFLIGHT'
import os
from urllib.parse import urlsplit

from pydantic import ValidationError
from app.core.config import get_settings


def redis_configuration_issue():
    raw = os.environ.get("RATE_LIMIT_STORAGE_URI", "").strip()
    if not raw or raw == "memory://":
        return "Etkin değerde Redis adresi yok."
    try:
        uri = urlsplit(raw)
        host = uri.hostname or ""
    except ValueError:
        return "Redis adresi geçerli URL biçiminde değil."
    if uri.scheme not in {"redis", "rediss"} or not host:
        return "Redis adresinin protokolünü ve sunucu adını kontrol edin."
    if host in {"localhost", "127.0.0.1", "::1"} or host.endswith(".localhost"):
        return "Backend konteynerinin kendi loopback adresi kullanılmış."
    if uri.scheme == "redis" and host != "rate-limit-store":
        return "Uzak Redis için rediss:// kullanın. redis:// yalnız özel Compose ağı üzerindeki rate-limit-store hizmeti içindir."
    if not uri.password or len(uri.password) < 32 or "replace" in uri.password.lower():
        return "Redis parolası eksik, 32 karakterden kısa veya örnek değer."
    return "Etkin Redis adresi üretim doğrulamasından geçmedi."


try:
    settings = get_settings()
except ValidationError as exc:
    checks = (
        "APP_ENV", "CHATBOT_LLM_PROVIDER", "JWT_SECRET_KEY", "ORGANIZATION_TAX_NUMBER_ENCRYPTION_KEY",
        "tax identifier key", "CORS", "PASSWORD_RESET_URL", "callback", "DATABASE_URL", "TRUSTED_PROXY_IPS"
    )
    errors = exc.errors(include_input=False, include_context=False)
    relevant = {name for err in errors for name in checks
                if name.lower() in err["msg"].lower() or name.lower() in str(err["loc"]).lower()}
    if any("redis" in err["msg"].lower() or "rate_limit_storage_uri" in str(err["loc"]).lower() for err in errors):
        raise SystemExit("RATE_LIMIT_STORAGE_URI: " + redis_configuration_issue()) from None
    raise SystemExit("Geçersiz backend ortamı. Kontrol edilecek ayarlar: " + (", ".join(sorted(relevant)) or "backend.env")) from None

if settings.APP_ENV.strip().lower() != "production":
    raise SystemExit("Canlı yayın ön kontrolü: APP_ENV=production olmalı.")
if not urlsplit(settings.DATABASE_URL).scheme.startswith("postgresql"):
    raise SystemExit("Canlı yayın ön kontrolü: PostgreSQL DATABASE_URL gerekli.")
if "https://scs360.com.tr" not in settings.cors_origins_list:
    raise SystemExit("Canlı yayın ön kontrolü: CORS_ORIGINS ana sitenin HTTPS adresini içermeli.")
if not getattr(settings, "trusted_proxy_ips", ()):
    raise SystemExit("Canlı yayın ön kontrolü: aday imaj ve doğrulanmış ters vekil bağlantı adresleri için TRUSTED_PROXY_IPS gerekli.")
try:
    from redis import Redis
    with Redis.from_url(settings.RATE_LIMIT_STORAGE_URI, socket_connect_timeout=4, socket_timeout=4) as connection:
        if not connection.ping():
            raise RuntimeError("Redis PING failed")
except Exception as exc:
    raise SystemExit("RATE_LIMIT_STORAGE_URI biçimi geçerli. Redis PING başarısız. Ağı, parolayı ve TLS ayarını kontrol edin ("
                     + type(exc).__name__ + ").") from None
print("Backend yapılandırması ve Redis PING doğrulandı.")
PREFLIGHT
}

probe_candidate() (
  docker image inspect "$NEW_IMAGE" >/dev/null 2>&1 || { echo 'Bu backend imajı sunucuda bulunamadı.' >&2; exit 1; }
  override=$(mktemp /tmp/scs360-compose-preflight.XXXXXX)
  trap 'rm -f -- "$override"' EXIT
  printf 'services:\n  backend:\n    image: %s\n' "$NEW_IMAGE" > "$override"
  run_backend_preflight "${DC[@]}" -f "$override"
)
check_backend_port_bindings
check_public_tls_security_headers
probe_candidate
check_backup_encryption
if [[ $MODE == preflight ]]; then
  exit 0
fi

BACKUP="$APP/backups/$STAMP"
WEB=/var/www/scs360
STAGE="/var/www/.scs360-stage-$STAMP"
OLD_WEB="/var/www/.scs360-old-$STAMP"
ARCHIVE="/tmp/scs360-frontend-$STAMP.tgz"
mkdir -p "$APP/backups" "$STAGE"
mkdir "$BACKUP"
cp -a "$COMPOSE" "$APP/.env" "$APP/backend.env" "$BACKUP/"
OLD_IMAGE=$(docker inspect scs360-new-backend-1 --format '{{.Config.Image}}')
OLD_ID=$(docker inspect scs360-new-backend-1 --format '{{.Image}}')
docker tag "$OLD_ID" "localhost/scs360/backend:rollback-$STAMP"
printf '%s\n' "$OLD_IMAGE" > "$BACKUP/old-image.txt"
printf '%s\n' "$COMMIT" > "$BACKUP/commit.txt"
tar -xzf "$ARCHIVE" -C "$STAGE"
test -s "$STAGE/index.html"
WEB_MANIFEST="$BACKUP/frontend-release.sha256"
mv -- "$STAGE/.scs360-release.sha256" "$WEB_MANIFEST"
(cd "$STAGE"; sha256sum -c "$WEB_MANIFEST")
chmod -R a+rX "$STAGE"
test -d "$WEB"; test ! -L "$WEB"; test ! -e "$OLD_WEB"
test "$(docker inspect scs360-new-db-1 --format '{{.State.Health.Status}}')" = healthy
# Do not migrate while another worker could be writing to the DB.
if [[ -n $(docker ps --filter label=com.docker.compose.project=scs360-new --filter label=com.docker.compose.service=worker -q) ]]; then echo 'Aktif worker var, deploy durduruldu'; exit 1; fi
PHASE=before_migration
CHANGED=0
BACKEND_STOPPING=0
WEB_CHANGED=0
on_error() {
  rc=$?; trap - EXIT
  if [[ $rc != 0 ]]; then
    echo "DEPLOY HATASI: $PHASE; YEDEK: $BACKUP" >&2
    if [[ $WEB_CHANGED == 1 && -d "$OLD_WEB" ]]; then mv "$WEB" "$STAGE.failed" || true; mv "$OLD_WEB" "$WEB" || true; fi
    if [[ $CHANGED == 1 && $PHASE == before_migration ]]; then
      cp -a "$BACKUP/compose.yml" "$COMPOSE"
      if [[ $BACKEND_STOPPING == 1 ]]; then "${DC[@]}" up -d --no-deps --no-build backend || true; fi
    fi
    if [[ $PHASE != before_migration ]]; then echo 'Migration baslamis olabilir; DB otomatik geri yuklenmedi. Eski image ve DB yedegi saklandi.' >&2; fi
  fi
  exit "$rc"
}
trap on_error EXIT
CHANGED=1
python3 - "$COMPOSE" "$NEW_IMAGE" <<'PY'
from pathlib import Path
import re, sys
path = Path(sys.argv[1])
new_image = sys.argv[2]
lines = path.read_text().splitlines(keepends=True)
in_services = False
backend_index = None
for index, line in enumerate(lines):
    if re.match(r'^services:\s*(?:#.*)?$', line.strip()):
        in_services = True
        continue
    if in_services and line.strip() and not line.startswith((' ', '#', '\t')):
        in_services = False
    if in_services and re.match(r'^  backend:\s*(?:#.*)?$', line.rstrip('\r\n')):
        if backend_index is not None:
            raise SystemExit('Birden fazla backend servisi bulundu')
        backend_index = index
if backend_index is None:
    raise SystemExit('Compose dosyasinda services.backend bulunamadi')
image_indices = []
for index in range(backend_index + 1, len(lines)):
    line = lines[index]
    if line.strip() and not line.startswith((' ', '#', '\t')):
        break
    if re.match(r'^  [^ #\s][^:]*:', line):
        break
    if re.match(r'^    image:\s*\S+', line):
        image_indices.append(index)
if len(image_indices) != 1:
    raise SystemExit(f'backend.image satiri bulunamadi veya birden fazla: {len(image_indices)}')
i=image_indices[0]
original=lines[i].rstrip('\r\n')
lines[i] = '    image: ' + new_image + '\n'
path.write_text(''.join(lines))
print('backend.image degisti:', original.strip(), '->', new_image)
PY
"${DC[@]}" config -q
"${DC[@]}" run -T --interactive=false --rm --no-deps backend python -m alembic heads
echo '===== 7. BACKEND DURDUR / DB YEDEK ====='
BACKEND_STOPPING=1
"${DC[@]}" stop backend
encrypt_database_backup "$BACKUP/database.dump.age" \
  docker exec scs360-new-db-1 sh -c 'exec pg_dump -w -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc'
echo '===== 8. MIGRATION / BACKEND BASLAT ====='
PHASE=migration
"${DC[@]}" run -T --interactive=false --rm --no-deps backend python -m alembic upgrade head
PHASE=new_backend
"${DC[@]}" up -d --no-deps --no-build --force-recreate backend
READY=0
for i in $(seq 1 60); do
  if curl -q --noproxy '*' -fsS --max-time 8 -o /dev/null http://127.0.0.1:18082/api/ready; then READY=1; break; fi
  echo "Backend bekleniyor: $i/60"; sleep 5
done
if [[ $READY != 1 ]]; then "${DC[@]}" logs --tail=60 backend; exit 1; fi
ORIGIN_RESOLVE=(--resolve scs360.com.tr:443:127.0.0.1)
curl -q --noproxy '*' -fsS "${ORIGIN_RESOLVE[@]}" --max-time 15 https://scs360.com.tr/api/auth/web/csrf |
  python3 -c 'import json,sys; token=json.load(sys.stdin).get("data", {}).get("csrf_token"); assert isinstance(token,str) and token'
echo '===== 9. FRONTEND YAYINLA ====='
mv "$WEB" "$OLD_WEB"
if ! mv "$STAGE" "$WEB"; then mv "$OLD_WEB" "$WEB"; exit 1; fi
WEB_CHANGED=1
nginx -t
for URL in /api/ready /api/public/plans; do
  curl -q --noproxy '*' -fsS "${ORIGIN_RESOLVE[@]}" --max-time 20 -o /dev/null -w "$URL HTTP:%{http_code}\n" "https://scs360.com.tr$URL"
done
verify_web_files scs360.com.tr "$WEB_MANIFEST" "$BACKUP/frontend-response.tmp" "${ORIGIN_RESOLVE[@]}"
rm -f -- "$BACKUP/frontend-response.tmp"
printf '%s\n' "$COMMIT" > "$APP/deployed-commit.txt"
printf '%s\n' "$OLD_WEB" > "$BACKUP/old-frontend-path.txt"
rm -f "$ARCHIVE"
docker ps --format 'table {{.Names}}\t{{.Image}}\t{{.Status}}'
echo "DEPLOY BASARILI: $COMMIT; YEDEK: $BACKUP"
REMOTE
if [[ $MODE == preflight ]]; then
  exit 0
fi
echo '===== 10. PUBLIC HTTPS TEST ====='
if ! verify_web_files "$DOMAIN" "$WORK/frontend-release.sha256" "$WORK/public-response"; then
  echo 'Sunucudaki doğrulama geçti. Kamuya açık HTTPS henüz derlenen web dosyalarını vermiyor.' >&2
  exit 1
fi
echo "SCS360 FRONTEND + BACKEND DEPLOY TAMAMLANDI: $COMMIT"
