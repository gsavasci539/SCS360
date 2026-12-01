#!/usr/bin/env bash
set -euo pipefail

root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)
tracked_runtime=$(git -C "$root" ls-files --cached --ignored --exclude-per-directory=.gitignore)
if [[ -n $tracked_runtime ]]; then
  count=$(printf '%s\n' "$tracked_runtime" | wc -l)
  printf 'Yayın engellendi. Git %s çalışma dosyasını izliyor. .gitignore kurallarını kontrol edin.\n' "$count" >&2
  exit 1
fi
echo 'Kaynak kapsamı doğrulandı.'
