# Fungsi bersama untuk skrip Linux. Di-source, bukan dijalankan langsung.
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$ROOT_DIR"

# Baca satu nilai dari .env (tanpa men-source seluruh file). Contoh: env_value WEB_HOST 127.0.0.1
env_value() {
  local v=""
  [ -f .env ] && v="$(grep -E "^$1=" .env | tail -n1 | cut -d= -f2- | tr -d '"'"'"'\r')"
  printf '%s' "${v:-$2}"
}

info() { printf '\033[1;34m==>\033[0m %s\n' "$*"; }
warn() { printf '\033[1;33m[!]\033[0m %s\n' "$*" >&2; }
fail() { printf '\033[1;31m[x]\033[0m %s\n' "$*" >&2; exit 1; }

require_cmd() {
  command -v "$1" >/dev/null 2>&1 || fail "Perintah '$1' tidak ditemukan. $2 (lihat docs/LINUX_SETUP.md)"
}

require_docker() {
  require_cmd docker "Instal Docker Engine + plugin Compose."
  docker compose version >/dev/null 2>&1 || fail "Plugin 'docker compose' tidak ada. Instal paket docker-compose-plugin."
  if ! docker info >/dev/null 2>&1; then
    fail "Tidak bisa mengakses Docker. Pastikan service berjalan (sudo systemctl start docker) dan user Anda ada di grup docker (sudo usermod -aG docker \$USER, lalu logout/login)."
  fi
}
