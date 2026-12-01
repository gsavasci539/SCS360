#!/usr/bin/env bash
set -Eeuo pipefail

if [[ $# != 3 || ! $1 =~ ^[[:alnum:]][[:alnum:].-]*$ || ! -f $2 || ! $3 =~ ^localhost/scs360/backend:amd64-[0-9a-f]{12}-[0-9]{8}-[0-9]{6}$ ]]; then
  echo 'Kullanım: bash prepare-oracle-redis.sh SUNUCU SSH_ANAHTAR_YOLU YÜKLÜ_BACKEND_IMAGE' >&2
  exit 2
fi
ssh -T -i "$2" -o IdentitiesOnly=yes -o ConnectTimeout=15 "ubuntu@$1" "sudo env CANDIDATE_IMAGE='$3' bash -se" <<'REMOTE'
set -Eeuo pipefail
umask 077
cd /opt/scs360
exec 9>>.rebuild.lock
flock -n 9 || { echo 'Başka bir yayın işlemi çalışıyor.' >&2; exit 1; }
python3 - <<'PYTHON'
import copy
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import signal
import stat
import subprocess
import tempfile


APP = Path.cwd()
STORE = "rate-limit-store"
NETWORK = "rate-limit-private"
URI = "RATE_LIMIT_STORAGE_URI"
IMAGE = os.environ["CANDIDATE_IMAGE"]
REDIS_IMAGE = "redis:8.12.0-alpine3.23"
STORE_DIR = APP / ".oracle-rate-limit"
CLIENT_ENV = STORE_DIR / ".env"
COMPOSE = APP / "compose.yml"
ENV_FILE = APP / ".env"
PROJECT = "scs360-new"
NETWORK_NAME = f"{PROJECT}_{NETWORK}"
NO_URI = {None, "", "memory://"}


class PreparationError(Exception):
    pass


def command(args, failure, *, stdin=None, timeout=35):
    result = subprocess.run(args, input=stdin, text=True, capture_output=True, timeout=timeout)
    if result.returncode != 0:
        raise PreparationError(failure)
    return result.stdout


def compose(file, env_file):
    return ("docker", "compose", "-p", PROJECT, "--project-directory", str(APP),
            "-f", str(file), "--env-file", str(env_file))


def model(args):
    result = command((*args, "config", "--format", "json"), "Compose ayarları doğrulanamadı.")
    return json.loads(result)


def field(lines, start, end, key, indent):
    prefix = " " * indent
    pattern = re.compile(rf"^{prefix}{re.escape(key)}:[ \t]*([^\r\n]*)")
    matches = [(index, match[1]) for index in range(start, end) if (match := pattern.match(lines[index]))]
    if not matches:
        return None
    if len(matches) != 1:
        raise PreparationError(f"Compose {key} alanı satır bazında güvenle genişletilemedi.")
    index, value = matches[0]
    end = next((pos for pos in range(index + 1, end)
                if lines[pos].strip() and not lines[pos].lstrip().startswith("#")
                and len(lines[pos]) - len(lines[pos].lstrip(" ")) <= indent), end)
    return index, end, value.strip()


def block(lines, start, end, key, indent):
    entry = field(lines, start, end, key, indent)
    if entry is None:
        return None
    index, end, value = entry
    if value and not value.startswith("#"):
        raise PreparationError(f"Compose {key} alanı satır bazında güvenle genişletilemedi.")
    return index, end


def add_service_settings(lines, name, service):
    services = block(lines, 0, len(lines), "services", 0)
    service_range = block(lines, services[0] + 1, services[1], name, 2) if services else None
    if not service_range or service.get("network_mode"):
        raise PreparationError(f"Compose {name} ağ yapısı güvenle genişletilemedi.")
    start, end = service_range
    environment = field(lines, start + 1, end, "environment", 4)
    if environment and URI in service.get("environment", {}):
        first, last, value = environment
        if value and not value.startswith("#") and URI in value:
            raise PreparationError(f"Compose {name} içinde etkin Redis geçersiz kılma satırı düzenlenemedi.")
        existing = re.compile(rf"^      (?:{URI}:|-[ \t]*{URI}(?:=|[ \t]*$))")
        for pos in range(first + 1, last):
            if existing.match(lines[pos]):
                del lines[pos]
                end -= 1
                if not any(line.strip() and not line.lstrip().startswith("#") for line in lines[first + 1:last - 1]):
                    del lines[first]
                    end -= 1
                break

    relative_env = "./.oracle-rate-limit/.env"
    env_file = field(lines, start + 1, end, "env_file", 4)
    if env_file is None:
        lines[start + 1:start + 1] = ["    env_file:\n", f"      - {relative_env}\n"]
    else:
        first, last, value = env_file
        continuation = any(line.strip() and not line.lstrip().startswith("#") for line in lines[first + 1:last])
        if not value or value.startswith("#"):
            lines.insert(last, f"      - {relative_env}\n")
        elif value.startswith("["):
            flow = re.fullmatch(r"\[(.*)\]([ \t]*(?:#.*)?)", value)
            if flow is None or continuation:
                raise PreparationError(f"Compose {name} için env_file listesi güvenle genişletilemedi.")
            entries = flow[1].strip().rstrip(",")
            separator = ", " if entries else ""
            lines[first] = f"    env_file: [{entries}{separator}{relative_env}]{flow[2]}\n"
        else:
            if continuation:
                raise PreparationError(f"Compose {name} için env_file satırı güvenle genişletilemedi.")
            lines[first:first + 1] = ["    env_file:\n", f"      - {value}\n", f"      - {relative_env}\n"]

    services = block(lines, 0, len(lines), "services", 0)
    start, end = block(lines, services[0] + 1, services[1], name, 2)
    networks = block(lines, start + 1, end, "networks", 4)
    if networks:
        first, last = networks
        entries = [line for line in lines[first + 1:last] if line.strip() and not line.lstrip().startswith("#")]
        entry = f"      - {NETWORK}\n" if entries and entries[0].startswith("      - ") else f"      {NETWORK}:\n"
        lines.insert(first + 1, entry)
    else:
        if set(service.get("networks", {})) != {"default"}:
            raise PreparationError(f"Compose {name} mevcut ağları güvenle korunamadı.")
        lines[start + 1:start + 1] = ["    networks:\n", "      default:\n", f"      {NETWORK}:\n"]


def compose_patch(original, baseline, consumers):
    lines = original.splitlines(keepends=True)
    if lines and not lines[-1].endswith("\n"):
        lines[-1] += "\n"
    for name in consumers:
        add_service_settings(lines, name, baseline["services"][name])
    start, _ = block(lines, 0, len(lines), "services", 0)
    lines.insert(start + 1, f'''  {STORE}:
    image: {REDIS_IMAGE}
    restart: unless-stopped
    command: [redis-server, /usr/local/etc/redis/redis.conf]
    read_only: true
    tmpfs: [/data]
    volumes:
      - ./.oracle-rate-limit/redis.conf:/usr/local/etc/redis/redis.conf:ro
    networks:
      - {NETWORK}
''')
    networks = block(lines, 0, len(lines), "networks", 0)
    if networks:
        lines.insert(networks[0] + 1, f"  {NETWORK}:\n    internal: true\n")
    else:
        lines.insert(start, f"networks:\n  {NETWORK}:\n    internal: true\n")
    return "".join(lines)


def describe_differences(before, after):
    def label(value):
        return value if re.fullmatch(r"[A-Za-z0-9_.-]{1,48}", value) else "alan"

    paths = []
    for section in sorted(before.keys() | after.keys()):
        if before.get(section) == after.get(section):
            continue
        if section != "services":
            paths.append(label(section))
            continue
        old_services, new_services = before.get(section, {}), after.get(section, {})
        for name in sorted(old_services.keys() | new_services.keys()):
            path = f"services.{label(name)}"
            if name not in old_services or name not in new_services:
                paths.append(path)
                continue
            old, new = old_services[name], new_services[name]
            paths.extend(f"{path}.{label(key)}" for key in sorted(old.keys() | new.keys()) if old.get(key) != new.get(key) or (key in old) != (key in new))
    return ", ".join(paths[:6]) or "yapı"


def verify_model(before, after, consumers, uri):
    after = copy.deepcopy(after)
    store = after.get("services", {}).pop(STORE, {})
    net = after.get("networks", {}).pop(NETWORK, {})
    if (store.get("image") != REDIS_IMAGE or store.get("ports") or store.get("network_mode")
            or set(store.get("networks", {})) != {NETWORK}
            or net.get("internal") is not True or net.get("name") != NETWORK_NAME):
        raise PreparationError("Redis'in portsuz, özel ağ kapsamı doğrulanamadı.")
    for name in consumers:
        entry = after["services"][name]
        old = before["services"][name]
        if entry.get("environment", {}).pop(URI, None) != uri:
            raise PreparationError(f"Compose {name} için etkin Redis adresi doğrulanamadı.")
        # Some Compose versions omit env_file after resolving the environment.
        if "env_file" in entry:
            env_files = entry["env_file"]
            appended = env_files[-1] if env_files else None
            raw_path = appended.get("path") if isinstance(appended, dict) else appended
            if not raw_path or (APP / raw_path).resolve() != CLIENT_ENV:
                raise PreparationError(f"Compose {name} için ayrı Redis ortam dosyası doğrulanamadı.")
            env_files.pop()
            if "env_file" not in old and not env_files:
                entry.pop("env_file")
        if NETWORK not in entry.get("networks", {}):
            raise PreparationError(f"Compose {name} için Redis ağı doğrulanamadı.")
        entry["networks"].pop(NETWORK)
        if URI in old.get("environment", {}):
            entry["environment"][URI] = old["environment"][URI]
        if "environment" not in old and not entry["environment"]:
            entry.pop("environment")
    if before != after:
        raise PreparationError("Compose farkı beklenen Redis değişikliklerinin dışına çıktı. Alanlar: " + describe_differences(before, after))


def atomic_write(destination, data, mode):
    file_handle = tempfile.NamedTemporaryFile(dir=APP, prefix=".oracle-redis-", delete=False)
    temporary = Path(file_handle.name)
    try:
        with file_handle as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        temporary.chmod(mode)
        os.replace(temporary, destination)
    finally:
        temporary.unlink(missing_ok=True)


PING = '''
import time
from app.core.config import get_settings
from redis import Redis

uri = get_settings().RATE_LIMIT_STORAGE_URI
for attempt in range(10):
    try:
        with Redis.from_url(uri, socket_connect_timeout=2, socket_timeout=2) as client:
            if client.ping() is True:
                break
    except Exception:
        pass
    time.sleep(1)
else:
    raise SystemExit(1)
'''


def prepare():
    if any(not path.is_file() or path.is_symlink() for path in (COMPOSE, ENV_FILE)):
        raise PreparationError("Oracle Compose ve ortam dosyaları doğrulanamadı.")
    baseline = model(compose(COMPOSE, ENV_FILE))
    services = baseline.get("services", {})
    if "backend" not in services or "db" not in services:
        raise PreparationError("Beklenen Oracle backend ve DB hizmetleri bulunamadı.")
    consumers = [name for name in ("backend", "worker") if name in services]
    for name in consumers:
        if services[name].get("environment", {}).get(URI) not in NO_URI:
            raise PreparationError(f"{name} için mevcut Redis adresi korunuyor. Yalnız ön kontrolü çalıştırın.")
    if (STORE in services or NETWORK in baseline.get("networks", {}) or STORE_DIR.exists()
            or any(re.search(r"(?:^|/)(redis|valkey)(?:[:@]|$)", service.get("image", ""), re.I)
                   for service in services.values())):
        raise PreparationError("Mevcut Redis/Valkey veya özel ağ bulundu. Yeni bir Redis kurulmadı.")
    if command(("docker", "ps", "-aq", "--filter", f"label=com.docker.compose.project={PROJECT}",
                "--filter", f"label=com.docker.compose.service={STORE}"), "Redis konteynerleri okunamadı.").strip():
        raise PreparationError("Mevcut Redis konteyneri bulundu. Yeni bir Redis kurulmadı.")
    if NETWORK_NAME in command(("docker", "network", "ls", "--format", "{{.Name}}"), "Docker ağları okunamadı.").splitlines():
        raise PreparationError("Mevcut Redis ağı bulundu. Yeni bir Redis kurulmadı.")
    command(("docker", "image", "inspect", IMAGE), "Ön kontrol için gereken backend imajı sunucuda bulunamadı.")
    base_compose, base_env = COMPOSE.read_bytes(), ENV_FILE.read_bytes()
    secret = secrets.token_hex(32)
    uri = f"redis://:{secret}@{STORE}:6379/0"
    compose_data = compose_patch(base_compose.decode(), baseline, consumers).encode()
    with tempfile.TemporaryDirectory(dir=APP, prefix=".oracle-redis-candidate-") as folder:
        trial = Path(folder)
        candidate = trial / "compose.yml"
        candidate.write_bytes(compose_data)
        dc = compose(candidate, ENV_FILE)
        override = trial / "image.yml"
        override.write_text(f"services:\n  backend:\n    image: {IMAGE}\n")

        STORE_DIR.mkdir(mode=0o700)
        redis_conf = STORE_DIR / "redis.conf"
        started = compose_installed = False
        backup = None
        try:
            atomic_write(CLIENT_ENV, f"{URI}={uri}\n".encode(), 0o600)
            verify_model(baseline, model(dc), consumers, uri)
            backup = APP / "backups" / ("redis-" + datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S-%f"))
            backup.mkdir(parents=True, mode=0o700)
            shutil.copy2(COMPOSE, backup / COMPOSE.name)

            password_hash = hashlib.sha256(secret.encode()).hexdigest()
            redis_conf.write_text(f'''bind 0.0.0.0
protected-mode yes
save ""
appendonly no
maxmemory 128mb
maxmemory-policy noeviction
user default reset on #{password_hash} ~* &* +@all
''')
            redis_conf.chmod(0o444)
            started = True
            command((*dc, "up", "-d", "--no-deps", "--no-build", STORE),
                    "Özel Redis hizmeti başlatılamadı.", timeout=180)
            command((*dc, "-f", str(override), "run", "-T", "--rm", "--no-deps", "--pull", "never",
                     "--entrypoint", "python", "backend", "-"),
                    "Aday backend'den kimlik doğrulamalı Redis PING tamamlanamadı.", stdin=PING, timeout=65)
            if COMPOSE.read_bytes() != base_compose or ENV_FILE.read_bytes() != base_env:
                raise PreparationError("Hazırlık sırasında Oracle ayar dosyaları değişti. Üzerine yazılmadı.")
            compose_installed = True
            atomic_write(COMPOSE, compose_data, stat.S_IMODE(COMPOSE.stat().st_mode))
            verify_model(baseline, model(compose(COMPOSE, ENV_FILE)), consumers, uri)
        except BaseException:
            restore_failed = False
            if compose_installed:
                try:
                    atomic_write(COMPOSE, base_compose, stat.S_IMODE((backup / COMPOSE.name).stat().st_mode))
                except OSError:
                    restore_failed = True
            try:
                if started:
                    command((*dc, "rm", "--stop", "--force", STORE), "Yeni Redis hizmeti geri alınamadı.")
                    networks = command(("docker", "network", "ls", "--format", "{{.Name}}"), "Docker ağları okunamadı.")
                    if NETWORK_NAME in networks.splitlines():
                        command(("docker", "network", "rm", NETWORK_NAME), "Yeni Redis ağı temizlenemedi.")
                if redis_conf.exists():
                    redis_conf.chmod(0o600)
                    redis_conf.unlink()
                CLIENT_ENV.unlink(missing_ok=True)
                STORE_DIR.rmdir()
            except (PreparationError, OSError, subprocess.SubprocessError):
                restore_failed = True
            if restore_failed:
                details = f" Ayar yedeği: {backup}" if backup else ""
                raise PreparationError("Geri alma eksik kaldı. Yayın yapmayın." + details) from None
            raise
    print("Redis PING doğrulandı. Özel Redis yapılandırıldı. Çalışan backend ve web değiştirilmedi.")
    print(f"Ayar yedeği: {backup}")


def interrupted(_signum, _frame):
    raise PreparationError("Redis hazırlığı kesildi.")


for interrupt in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
    signal.signal(interrupt, interrupted)

try:
    prepare()
except PreparationError as exc:
    raise SystemExit(str(exc)) from None
except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError):
    raise SystemExit("Oracle Redis hazırlığı tamamlanamadı. Canlı yayın başlatılmadı.") from None
PYTHON
REMOTE
