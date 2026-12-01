#!/usr/bin/env bash
set -Eeuo pipefail
umask 077

if [[ $# != 2 ]]; then
  echo "Kullanım: bash $0 SUNUCU_IP SSH_ANAHTAR_YOLU" >&2
  exit 2
fi
host=$1
key_path=$2
[[ $host =~ ^[[:alnum:]][[:alnum:].-]*$ && -f $key_path ]] || {
  echo 'Sunucu adresi veya SSH anahtarı yolu geçersiz.' >&2
  exit 2
}
ssh -T -i "$key_path" -o IdentitiesOnly=yes -o ConnectTimeout=15 "ubuntu@$host" 'sudo bash -se' <<'REMOTE'
set -Eeuo pipefail
umask 077
cd /opt/scs360
exec 9>.rebuild.lock
flock -n 9 || { echo 'Başka bir yayın işlemi çalışıyor.' >&2; exit 1; }
python3 - <<'PYTHON'
from base64 import urlsafe_b64encode
from pathlib import Path
import json
import os
import re
import secrets
import stat
import subprocess
import tempfile
from urllib.parse import unquote, urlsplit


NAME = "ORGANIZATION_TAX_NUMBER_ENCRYPTION_KEY"
REUSE = ("JWT_SECRET_KEY", "SCHOOL_PAYMENT_ENCRYPTION_KEY", "SAAS_CHECKOUT_ENCRYPTION_KEY")
COMPOSE = ("docker", "compose", "-p", "scs360-new", "-f", "compose.yml", "--env-file", ".env")
ENV_FILE = Path("backend.env")


def stop(message):
    raise SystemExit(message)


def output(args, message, sql=None):
    result = subprocess.run(args, input=sql, text=True, capture_output=True)
    if result.returncode:
        stop(message)
    return result.stdout


def resolved():
    return json.loads(output((*COMPOSE, "config", "--format", "json"), "Compose ayarları çözümlenemedi."))["services"]["backend"]["environment"]


def inspect(service):
    ids = output((*COMPOSE, "ps", "-q", service), "Compose hizmeti okunamadı.").split()
    if len(ids) != 1 or not re.fullmatch(r"[0-9a-f]{12,64}", ids[0]):
        stop(f"Tek bir çalışan {service} hizmeti doğrulanamadı.")
    item = json.loads(output(("docker", "inspect", ids[0]), "Çalışan hizmet okunamadı."))[0]
    env = dict(entry.split("=", 1) for entry in item["Config"]["Env"] if "=" in entry)
    return ids[0], item, env


def require_first_migration(effective):
    db_id, db, env = inspect("db")
    url = urlsplit(effective.get("DATABASE_URL") or "")
    database = env.get("POSTGRES_DB") or env.get("POSTGRES_USER") or "postgres"
    if (url.scheme.split("+", 1)[0] != "postgresql" or url.hostname not in {"db", db["Name"].lstrip("/")}
            or url.port not in (None, 5432) or unquote(url.path.lstrip("/")) != database):
        stop("Backend'in PostgreSQL hedefi ile yayın yedeğinin hedefi eşleştirilemedi. Anahtar eklenmedi.")
    sql = """
SELECT version_num FROM public.alembic_version;
SELECT (
  count(*) FILTER (WHERE column_name = 'tax_number') = 1
  AND count(*) FILTER (WHERE column_name IN ('tax_number_ciphertext', 'tax_number_fingerprint')) = 0
)::int
FROM information_schema.columns
WHERE table_schema = 'public' AND table_name = 'organizations';
"""
    result = output(("docker", "exec", "-i", db_id, "sh", "-ec",
        'PGOPTIONS="-c default_transaction_read_only=on" exec psql -XAt -v ON_ERROR_STOP=1 '
        '-U "${POSTGRES_USER:-postgres}" -d "${POSTGRES_DB:-${POSTGRES_USER:-postgres}}"'),
        "PostgreSQL şema sürümü salt okunur doğrulanamadı.", sql).split()
    if len(result) != 2 or not re.fullmatch(r"0[0-3][0-9]|040", result[0]) or result[0] == "000" or result[1] != "1":
        stop("041 öncesi şema doğrulanmadı. Şifreli kayıtlar için mevcut anahtarı güvenli depodan geri alın.")


def write_atomic(data, info, mode):
    with tempfile.NamedTemporaryFile(dir=ENV_FILE.parent, prefix=".backend-env-", delete=False) as temp:
        candidate = Path(temp.name)
        try:
            os.fchown(temp.fileno(), info.st_uid, info.st_gid)
            os.fchmod(temp.fileno(), mode)
            temp.write(data)
            temp.flush()
            os.fsync(temp.fileno())
            temp.close()
            os.replace(candidate, ENV_FILE)
        finally:
            candidate.unlink(missing_ok=True)


def main():
    info = ENV_FILE.lstat()
    if not stat.S_ISREG(info.st_mode):
        stop("backend.env normal bir dosya olmalı.")
    original = ENV_FILE.read_bytes()
    content = original.decode("utf-8-sig")
    pattern = re.compile(r"(?m)^[ \t]*(?:export[ \t]+)?" + NAME + r"[ \t]*=[ \t]*(.*)$")
    entries = list(pattern.finditer(content))
    if len(entries) > 1:
        stop("backend.env içinde yinelenen anahtar tanımı var. Değerler korunuyor.")

    effective = resolved()
    current = effective.get(NAME) or ""
    _, _, live_env = inspect("backend")
    live = live_env.get(NAME) or ""
    if current:
        if re.fullmatch(r"[A-Za-z0-9_-]{43}=", current) and current not in {effective.get(name) for name in REUSE} and live in ("", current):
            print("Compose zaten ayrı ve Fernet biçiminde bir vergi numarası anahtarı görüyor.")
            return
        stop("Compose mevcut, geçersiz veya farklı bir anahtar görüyor. Değeri değiştirmeden kaynağını kontrol edin.")
    if live or (entries and entries[0][1].strip() not in {"", "''", '""'}):
        stop("Çalışan backend veya backend.env mevcut bir anahtar tanımı içeriyor. Değer korunuyor.")
    require_first_migration(effective)
    key = urlsafe_b64encode(secrets.token_bytes(32)).decode("ascii")

    if entries:
        match = entries[0]
        eol = "\r" if match[0].endswith("\r") else ""
        updated = content[:match.start()] + f"{NAME}={key}{eol}" + content[match.end():]
    else:
        eol = "\r\n" if "\r\n" in content else "\n"
        updated = content + (eol if content and not content.endswith("\n") else "") + f"{NAME}={key}{eol}"
    if ENV_FILE.read_bytes() != original:
        stop("backend.env kontrol sırasında değişti. Yeni anahtar eklenmedi.")
    backup_base = Path("backups")
    backup_base.mkdir(mode=0o700, exist_ok=True)
    if backup_base.is_symlink() or not backup_base.is_dir():
        stop("Güvenli yedek dizini doğrulanamadı. Anahtar eklenmedi.")
    backup = Path(tempfile.mkdtemp(dir=backup_base, prefix="tax-key-env-"))
    (backup / "backend.env").write_bytes(original)
    encoding = "utf-8-sig" if original.startswith(b"\xef\xbb\xbf") else "utf-8"
    write_atomic(updated.encode(encoding), info, 0o600)
    verified = False
    try:
        verified = secrets.compare_digest(resolved().get(NAME) or "", key)
    finally:
        if not verified:
            write_atomic(original, info, stat.S_IMODE(info.st_mode))
    if not verified:
        stop("Compose yeni anahtarı backend.env dosyasından okumuyor. Dosya geri alındı.")
    print("ANAHTAR HAZIR. Compose anahtarı okuyor. Geçiş ve servis yeniden başlatma uygulanmadı.")


try:
    main()
except (OSError, UnicodeError, ValueError, TypeError, KeyError, IndexError) as exc:
    stop(f"Ayar güvenle doğrulanamadı ({type(exc).__name__}). Değer yazdırılmadı.")
PYTHON
REMOTE
