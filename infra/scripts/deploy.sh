#!/usr/bin/env bash
set -euo pipefail

# ============================================================================
# SKRIP DEPLOYMENT DEVSECOPS ITCORNER.ID
# Target: Web/App Server DMZ (10.10.10.2)
# ============================================================================

DOCKER_CMD="${DOCKER_CMD:-docker}"
REMOTE_DOCKER_CMD="${REMOTE_DOCKER_CMD:-docker}"
SSH_CMD="${SSH_CMD:-ssh}"

WEB_SERVER_IP="${WEB_SERVER_IP:-10.10.10.2}"
WEB_SERVER_USER="${WEB_SERVER_USER:-rks301}"
BASTION_IP="${BASTION_IP:-10.10.20.2}"
BASTION_USER="${BASTION_USER:-${WEB_SERVER_USER}}"
USE_BASTION_JUMP="${USE_BASTION_JUMP:-false}"
SSH_STRICT_HOST_KEY="${SSH_STRICT_HOST_KEY:-accept-new}"

CONTAINER_NAME="${CONTAINER_NAME:-itcorner_web}"
IMAGE_NAME="${IMAGE_NAME:-itcorner-app:latest}"
ROLLBACK_IMAGE="${ROLLBACK_IMAGE:-itcorner-app:rollback}"
APP_DIR="${APP_DIR:-/home/${WEB_SERVER_USER}/itcorner-id}"
APP_ENV_FILE="${APP_ENV_FILE:-${APP_DIR}/.env}"
DEPLOY_STATE_FILE="${DEPLOY_STATE_FILE:-${APP_DIR}/.deploy_state}"
NETWORK_MODE="${NETWORK_MODE:-host}"
DOCKER_NETWORK="${DOCKER_NETWORK:-itcorner-net}"
RESTART_POLICY="${RESTART_POLICY:-unless-stopped}"

APP_PORT="${APP_PORT:-5000}"
CANDIDATE_PORT="${CANDIDATE_PORT:-5051}"
CANDIDATE_HEALTH_RETRIES="${CANDIDATE_HEALTH_RETRIES:-10}"
CANDIDATE_HEALTH_DELAY="${CANDIDATE_HEALTH_DELAY:-2}"

# Override opsional; jika kosong, nilai dibaca langsung dari ${APP_ENV_FILE} di VM
DB_HOST="${DB_HOST:-}"
DB_PORT="${DB_PORT:-}"
DB_NAME="${DB_NAME:-}"
REDIS_HOST="${REDIS_HOST:-}"
REDIS_PORT="${REDIS_PORT:-}"
FLASK_ENV="${FLASK_ENV:-}"

for pvar in APP_PORT CANDIDATE_PORT; do
  pval="${!pvar}"
  if ! [[ "${pval}" =~ ^[0-9]+$ ]] || [ "${pval}" -lt 1 ] || [ "${pval}" -gt 65535 ]; then
    echo "[ERROR] Nilai ${pvar} tidak valid (harus angka port 1-65535)." >&2
    exit 1
  fi
done
if [ "${APP_PORT}" = "${CANDIDATE_PORT}" ]; then
  echo "[ERROR] CANDIDATE_PORT tidak boleh sama dengan APP_PORT (${APP_PORT})." >&2
  exit 1
fi

# Pastikan image lokal tersedia sebelum memulai koneksi ke VM
if ! "${DOCKER_CMD}" image inspect "${IMAGE_NAME}" >/dev/null 2>&1; then
  echo "[ERROR] Image lokal '${IMAGE_NAME}' tidak ditemukan (DOCKER_CMD=${DOCKER_CMD}). Jalankan docker build terlebih dahulu." >&2
  exit 1
fi

NEW_IMAGE_ID=$("${DOCKER_CMD}" image inspect --format '{{.Id}}' "${IMAGE_NAME}")
if [ -z "${NEW_IMAGE_ID}" ]; then
  echo "[ERROR] Gagal membaca ID image lokal '${IMAGE_NAME}'." >&2
  exit 1
fi

DEPLOY_ID="$(date -u +%Y%m%dT%H%M%SZ)-$$"

SSH_OPTS=(-o "StrictHostKeyChecking=${SSH_STRICT_HOST_KEY}")
if [ "${USE_BASTION_JUMP}" = "true" ]; then
  echo "[DEPLOY] Menggunakan Jump Host (${BASTION_USER}@${BASTION_IP})..."
  SSH_OPTS+=(-J "${BASTION_USER}@${BASTION_IP}")
fi

b64_arg() {
  printf ':%s' "$1" | base64 | tr -d '\r\n'
}

# Serialisasi override environment secara aman tanpa word splitting atau eval
OVERRIDE_LINES=""
for var_name in DB_HOST DB_PORT DB_NAME REDIS_HOST REDIS_PORT FLASK_ENV; do
  var_val="${!var_name}"
  if [ -n "${var_val}" ]; then
    OVERRIDE_LINES+="${var_name}=${var_val}"$'\n'
  fi
done
OVERRIDE_B64=$(b64_arg "${OVERRIDE_LINES}")
REDIS_HOST_B64=$(b64_arg "${REDIS_HOST}")
REDIS_PORT_B64=$(b64_arg "${REDIS_PORT}")
FLASK_ENV_B64=$(b64_arg "${FLASK_ENV}")

REMOTE_DOCKER_CMD_B64=$(b64_arg "${REMOTE_DOCKER_CMD}")
CONTAINER_NAME_B64=$(b64_arg "${CONTAINER_NAME}")
IMAGE_NAME_B64=$(b64_arg "${IMAGE_NAME}")
ROLLBACK_IMAGE_B64=$(b64_arg "${ROLLBACK_IMAGE}")
APP_DIR_B64=$(b64_arg "${APP_DIR}")
APP_ENV_FILE_B64=$(b64_arg "${APP_ENV_FILE}")
DEPLOY_STATE_FILE_B64=$(b64_arg "${DEPLOY_STATE_FILE}")
NETWORK_MODE_B64=$(b64_arg "${NETWORK_MODE}")
DOCKER_NETWORK_B64=$(b64_arg "${DOCKER_NETWORK}")
RESTART_POLICY_B64=$(b64_arg "${RESTART_POLICY}")
APP_PORT_B64=$(b64_arg "${APP_PORT}")
CANDIDATE_PORT_B64=$(b64_arg "${CANDIDATE_PORT}")
CANDIDATE_RETRIES_B64=$(b64_arg "${CANDIDATE_HEALTH_RETRIES}")
CANDIDATE_DELAY_B64=$(b64_arg "${CANDIDATE_HEALTH_DELAY}")
DEPLOY_ID_B64=$(b64_arg "${DEPLOY_ID}")
NEW_IMAGE_ID_B64=$(b64_arg "${NEW_IMAGE_ID}")

REMOTE_STAGE1_SCRIPT=$(cat <<'EOS1'
set -euo pipefail

b64_decode_arg() {
  local raw
  raw=$(printf '%s' "${1:-}" | base64 -d)
  printf '%s' "${raw#:}"
}

REMOTE_DOCKER_CMD=$(b64_decode_arg "${1:-}")
CONTAINER_NAME=$(b64_decode_arg "${2:-}")
ROLLBACK_IMAGE=$(b64_decode_arg "${3:-}")
APP_DIR=$(b64_decode_arg "${4:-}")
APP_ENV_FILE=$(b64_decode_arg "${5:-}")
DEPLOY_STATE_FILE=$(b64_decode_arg "${6:-}")
NETWORK_MODE=$(b64_decode_arg "${7:-}")
DOCKER_NETWORK=$(b64_decode_arg "${8:-}")
DEPLOY_ID=$(b64_decode_arg "${9:-}")
NEW_IMAGE_ID=$(b64_decode_arg "${10:-}")
REDIS_HOST_OVR=$(b64_decode_arg "${11:-}")
REDIS_PORT_OVR=$(b64_decode_arg "${12:-}")
APP_PORT=$(b64_decode_arg "${13:-}")
CANDIDATE_PORT=$(b64_decode_arg "${14:-}")

mkdir -p "${APP_DIR}"
LOCK_DIR="${APP_DIR}/.deploy.lockdir"
LOCK_OWNER_FILE="${LOCK_DIR}/owner"
LOCK_ACQUIRED="false"
STAGE1_COMPLETE="false"

# Catatan: Jika koneksi SSH putus mendadak atau proses remote di-SIGKILL setelah Tahap 1 sukses,
# ${LOCK_DIR} dapat tertinggal (stale lock) dan perlu diperiksa/dihapus manual setelah memastikan tidak ada deploy aktif.
cleanup_stage1_lock() {
  if [ "${LOCK_ACQUIRED}" = "true" ] && [ "${STAGE1_COMPLETE}" != "true" ] && [ -d "${LOCK_DIR}" ]; then
    local current_owner=""
    current_owner=$(cat "${LOCK_OWNER_FILE}" 2>/dev/null || true)
    if [ "${current_owner}" = "${DEPLOY_ID}" ]; then
      rm -f "${LOCK_OWNER_FILE}" >/dev/null 2>&1 || true
      rmdir "${LOCK_DIR}" >/dev/null 2>&1 || true
    fi
  fi
}
trap cleanup_stage1_lock EXIT

if ! mkdir "${LOCK_DIR}" 2>/dev/null; then
  echo "[ERROR] Proses deployment lain sedang berjalan pada VM (${LOCK_DIR} aktif)." >&2
  exit 1
fi
LOCK_ACQUIRED="true"
if ! printf '%s\n' "${DEPLOY_ID}" > "${LOCK_OWNER_FILE}" 2>/dev/null; then
  rmdir "${LOCK_DIR}" >/dev/null 2>&1 || true
  echo "[ERROR] Gagal mencatat kepemilikan lock deployment di ${LOCK_OWNER_FILE}." >&2
  exit 1
fi

if [ ! -f "${APP_ENV_FILE}" ]; then
  echo "[ERROR] File environment tidak ditemukan di VM: ${APP_ENV_FILE}" >&2
  exit 1
fi

# Pembaca .env kompatibel Docker (--env-file) tanpa source/eval dan tanpa mencetak isi .env
read_env_var_safe() {
  local target_key="$1"
  local env_file="$2"
  local found_val=""
  local raw_line trimmed_line raw_val first_char inner_val

  while IFS= read -r raw_line || [ -n "${raw_line}" ]; do
    raw_line="${raw_line%$'\r'}"
    trimmed_line="${raw_line#"${raw_line%%[![:space:]]*}"}"
    [ -n "${trimmed_line}" ] || continue
    case "${trimmed_line}" in
      \#*) continue ;;
    esac

    case "${trimmed_line}" in
      "${target_key}="*)
        raw_val="${trimmed_line#"${target_key}="}"
        raw_val="${raw_val#"${raw_val%%[![:space:]]*}"}"
        raw_val="${raw_val%"${raw_val##*[![:space:]]}"}"

        if [ -n "${raw_val}" ]; then
          first_char="${raw_val:0:1}"
          if [ "${first_char}" = '"' ]; then
            if [[ "${raw_val}" =~ ^\"([^\"]*)\"([[:space:]]*#.*)?$ ]]; then
              inner_val="${BASH_REMATCH[1]}"
            else
              echo "[ERROR] Format nilai ${target_key} di ${env_file} memiliki tanda kutip ganda tidak valid." >&2
              return 1
            fi
          elif [ "${first_char}" = "'" ]; then
            if [[ "${raw_val}" =~ ^\'([^\']*)\'([[:space:]]*#.*)?$ ]]; then
              inner_val="${BASH_REMATCH[1]}"
            else
              echo "[ERROR] Format nilai ${target_key} di ${env_file} memiliki tanda kutip tunggal tidak valid." >&2
              return 1
            fi
          else
            if [[ "${raw_val}" =~ ^([^[:space:]]+)[[:space:]]+#.*$ ]]; then
              inner_val="${BASH_REMATCH[1]}"
            elif [[ "${raw_val}" =~ [[:space:]] ]]; then
              echo "[ERROR] Format nilai ${target_key} di ${env_file} mengandung spasi tanpa tanda kutip atau komentar tidak valid." >&2
              return 1
            else
              inner_val="${raw_val}"
            fi
          fi
        else
          inner_val=""
        fi

        case "${inner_val}" in
          *'$'*|*$'\n'*|*[[:space:]]*)
            echo "[ERROR] Nilai ${target_key} di ${env_file} mengandung karakter atau ekspansi variabel yang tidak didukung." >&2
            return 1
            ;;
        esac
        found_val="${inner_val}"
        ;;
      *)
        continue
        ;;
    esac
  done < "${env_file}"

  printf '%s' "${found_val}"
}

# Validasi env wajib aplikasi tanpa pernah mencetak nilainya
for req_key in FLASK_SECRET_KEY DB_PASSWORD REDIS_PASSWORD; do
  req_val=$(read_env_var_safe "${req_key}" "${APP_ENV_FILE}")
  if [ -z "${req_val}" ]; then
    echo "[ERROR] Variabel wajib ${req_key} kosong atau tidak ditemukan di ${APP_ENV_FILE}." >&2
    exit 1
  fi
done
echo "[DEPLOY] Validasi variabel wajib (.env) lulus (nilai dirahasiakan)."

if [ "${NETWORK_MODE}" != "host" ]; then
  if ! "${REMOTE_DOCKER_CMD}" network inspect "${DOCKER_NETWORK}" >/dev/null 2>&1; then
    echo "[ERROR] Docker network ${DOCKER_NETWORK} belum tersedia di VM. Buat atau sesuaikan network terlebih dahulu tanpa menghapus Redis." >&2
    exit 1
  fi
fi

EFFECTIVE_REDIS_HOST="${REDIS_HOST_OVR}"
if [ -z "${EFFECTIVE_REDIS_HOST}" ]; then
  EFFECTIVE_REDIS_HOST=$(read_env_var_safe "REDIS_HOST" "${APP_ENV_FILE}")
fi
if [ -z "${EFFECTIVE_REDIS_HOST}" ]; then
  if [ "${NETWORK_MODE}" = "host" ]; then
    EFFECTIVE_REDIS_HOST="127.0.0.1"
  else
    EFFECTIVE_REDIS_HOST="itcorner_redis"
  fi
fi

EFFECTIVE_REDIS_PORT="${REDIS_PORT_OVR}"
if [ -z "${EFFECTIVE_REDIS_PORT}" ]; then
  EFFECTIVE_REDIS_PORT=$(read_env_var_safe "REDIS_PORT" "${APP_ENV_FILE}")
fi
if [ -z "${EFFECTIVE_REDIS_PORT}" ]; then
  EFFECTIVE_REDIS_PORT="6379"
fi

if ! [[ "${EFFECTIVE_REDIS_PORT}" =~ ^[0-9]+$ ]] || [ "${EFFECTIVE_REDIS_PORT}" -lt 1 ] || [ "${EFFECTIVE_REDIS_PORT}" -gt 65535 ]; then
  echo "[ERROR] Nilai REDIS_PORT tidak valid (harus berupa angka port 1-65535)." >&2
  exit 1
fi

if [ "${EFFECTIVE_REDIS_HOST}" = "127.0.0.1" ] || [ "${EFFECTIVE_REDIS_HOST}" = "localhost" ] || [ "${NETWORK_MODE}" = "host" ]; then
  if ! (exec 3<>"/dev/tcp/${EFFECTIVE_REDIS_HOST}/${EFFECTIVE_REDIS_PORT}") 2>/dev/null; then
    echo "[ERROR] Redis target ${EFFECTIVE_REDIS_HOST}:${EFFECTIVE_REDIS_PORT} tidak dapat dijangkau." >&2
    exit 1
  fi
  exec 3>&- 3<&- || true
  echo "[DEPLOY] Redis ${EFFECTIVE_REDIS_HOST}:${EFFECTIVE_REDIS_PORT} terverifikasi dapat dijangkau."
else
  NET_CONTAINER_NAMES=$("${REMOTE_DOCKER_CMD}" network inspect --format '{{range .Containers}}{{.Name}} {{end}}' "${DOCKER_NETWORK}")
  REDIS_VERIFIED="false"
  for cname in ${NET_CONTAINER_NAMES}; do
    [ -n "${cname}" ] || continue
    C_RUNNING=$("${REMOTE_DOCKER_CMD}" inspect --format '{{.State.Running}}' "${cname}" 2>/dev/null || echo "false")
    C_ALIASES=$("${REMOTE_DOCKER_CMD}" inspect --format "{{with index .NetworkSettings.Networks \"${DOCKER_NETWORK}\"}}{{range .Aliases}}{{.}} {{end}}{{end}}" "${cname}" 2>/dev/null || true)
    if [ "${cname}" = "${EFFECTIVE_REDIS_HOST}" ]; then
      if [ "${C_RUNNING}" = "true" ]; then
        REDIS_VERIFIED="true"
        break
      fi
    else
      for alias in ${C_ALIASES}; do
        if [ "${alias}" = "${EFFECTIVE_REDIS_HOST}" ] && [ "${C_RUNNING}" = "true" ]; then
          REDIS_VERIFIED="true"
          break 2
        fi
      done
    fi
  done

  if [ "${REDIS_VERIFIED}" != "true" ]; then
    echo "[ERROR] Target Redis '${EFFECTIVE_REDIS_HOST}' (nama container maupun alias jaringan aktif) tidak ditemukan pada network '${DOCKER_NETWORK}'." >&2
    echo "[ACTION] Periksa status Redis atau hubungkan container Redis secara manual ke '${DOCKER_NETWORK}'." >&2
    exit 1
  fi
  echo "[DEPLOY] Redis target '${EFFECTIVE_REDIS_HOST}' terverifikasi aktif di network '${DOCKER_NETWORK}'."
fi

# Preflight port CANDIDATE_PORT (default 5051) tidak sedang dipakai
CAND_DOCKER_BUSY=$("${REMOTE_DOCKER_CMD}" ps --format '{{.Names}} {{.Ports}}' | grep -E ":${CANDIDATE_PORT}->" | awk '{print $1}' | tr '\n' ' ' || true)
if [ -n "${CAND_DOCKER_BUSY// /}" ]; then
  echo "[ERROR] Port kandidat ${CANDIDATE_PORT} sedang dipakai container: ${CAND_DOCKER_BUSY}. Deployment dibatalkan." >&2
  exit 1
fi
if command -v ss >/dev/null 2>&1; then
  if ss -ltn 2>/dev/null | grep -Eq ":${CANDIDATE_PORT}([[:space:]]|$)"; then
    echo "[ERROR] Port kandidat ${CANDIDATE_PORT} sedang listening pada host. Deployment dibatalkan." >&2
    exit 1
  fi
fi
echo "[DEPLOY] Port kandidat ${CANDIDATE_PORT} tersedia."

# Preflight port APP_PORT (5000) tidak dipegang container lain selain CONTAINER_NAME
FOREIGN_PORT_CONTAINERS=$("${REMOTE_DOCKER_CMD}" ps --format '{{.Names}} {{.Ports}}' | grep -E ":${APP_PORT}->" | awk -v target="${CONTAINER_NAME}" '$1 != target {print $1}' | tr '\n' ' ' || true)
if [ -n "${FOREIGN_PORT_CONTAINERS// /}" ]; then
  echo "[ERROR] Port ${APP_PORT} sedang dipakai container lain: ${FOREIGN_PORT_CONTAINERS}. Hentikan secara terkontrol terlebih dahulu. Deployment dibatalkan." >&2
  exit 1
fi
TARGET_RUNNING="false"
if "${REMOTE_DOCKER_CMD}" ps --format '{{.Names}}' | grep -Eq "^${CONTAINER_NAME}$"; then
  TARGET_RUNNING="true"
fi
if [ "${TARGET_RUNNING}" != "true" ] && command -v ss >/dev/null 2>&1; then
  if ss -ltn 2>/dev/null | grep -Eq ":${APP_PORT}([[:space:]]|$)"; then
    echo "[ERROR] Port ${APP_PORT} sedang listening pada host sementara ${CONTAINER_NAME} tidak berjalan. Periksa proses/container pemilik port ${APP_PORT}." >&2
    exit 1
  fi
fi
echo "[DEPLOY] Preflight port ${APP_PORT} lulus."

mkdir -p \
  "${APP_DIR}/app/static/uploads/products" \
  "${APP_DIR}/private_uploads/payment_proofs"

HAS_ROLLBACK="false"
ROLLBACK_IMAGE_ID=""
OLD_RESTART_POLICY=""
OLD_NET_MODE=""
OLD_NETWORKS_B64=""
OLD_PORTS_B64=""
OLD_MOUNTS_B64=""
OLD_ENV_B64=""
OLD_USER_B64=""
OLD_WORKDIR_B64=""
OLD_EXTRA_HOSTS_B64=""
OLD_CMD_B64=""

if "${REMOTE_DOCKER_CMD}" ps -a --format '{{.Names}}' | grep -Eq "^${CONTAINER_NAME}$"; then
  OLD_IMAGE_ID=$("${REMOTE_DOCKER_CMD}" inspect --format '{{.Image}}' "${CONTAINER_NAME}")
  if [ -z "${OLD_IMAGE_ID}" ]; then
    echo "[ERROR] Gagal membaca ID image dari kontainer lama ${CONTAINER_NAME}. Deployment dibatalkan." >&2
    exit 1
  fi

  # Validasi konfigurasi yang tidak aman direkonstruksi (mode host didukung penuh)
  OLD_NET_MODE=$("${REMOTE_DOCKER_CMD}" inspect --format '{{.HostConfig.NetworkMode}}' "${CONTAINER_NAME}" 2>/dev/null || true)
  case "${OLD_NET_MODE}" in
    none|container:*)
      echo "[ERROR] NetworkMode container lama '${OLD_NET_MODE}' tidak didukung untuk rekonstruksi rollback aman. Deployment dibatalkan." >&2
      exit 1
      ;;
  esac

  OLD_PRIVILEGED=$("${REMOTE_DOCKER_CMD}" inspect --format '{{.HostConfig.Privileged}}' "${CONTAINER_NAME}" 2>/dev/null || echo "false")
  if [ "${OLD_PRIVILEGED}" = "true" ]; then
    echo "[ERROR] Container lama berjalan dalam mode privileged; rollback tidak merekonstruksi flag tersebut. Deployment dibatalkan." >&2
    exit 1
  fi

  OLD_CAP_ADD=$("${REMOTE_DOCKER_CMD}" inspect --format '{{range .HostConfig.CapAdd}}{{.}} {{end}}' "${CONTAINER_NAME}" 2>/dev/null || true)
  if [ -n "${OLD_CAP_ADD// /}" ]; then
    echo "[ERROR] Container lama memiliki CapAdd khusus yang tidak direkonstruksi saat rollback. Deployment dibatalkan." >&2
    exit 1
  fi

  OLD_DEVICES=$("${REMOTE_DOCKER_CMD}" inspect --format '{{range .HostConfig.Devices}}{{.PathOnHost}} {{end}}' "${CONTAINER_NAME}" 2>/dev/null || true)
  if [ -n "${OLD_DEVICES// /}" ]; then
    echo "[ERROR] Container lama memiliki device mapping khusus yang tidak direkonstruksi saat rollback. Deployment dibatalkan." >&2
    exit 1
  fi

  C_ENTRY=$("${REMOTE_DOCKER_CMD}" inspect --format '{{json .Config.Entrypoint}}' "${CONTAINER_NAME}" 2>/dev/null || echo "null")
  I_ENTRY=$("${REMOTE_DOCKER_CMD}" image inspect --format '{{json .Config.Entrypoint}}' "${OLD_IMAGE_ID}" 2>/dev/null || echo "null")
  if [ "${C_ENTRY}" != "${I_ENTRY}" ]; then
    echo "[ERROR] Container lama memiliki override Entrypoint yang berbeda dari image aslinya; rollback dibatalkan sebelum container disentuh." >&2
    exit 1
  fi

  OLD_RESTART_NAME=$("${REMOTE_DOCKER_CMD}" inspect --format '{{.HostConfig.RestartPolicy.Name}}' "${CONTAINER_NAME}" 2>/dev/null || true)
  OLD_RESTART_MAX=$("${REMOTE_DOCKER_CMD}" inspect --format '{{.HostConfig.RestartPolicy.MaximumRetryCount}}' "${CONTAINER_NAME}" 2>/dev/null || echo "0")
  if [ "${OLD_RESTART_NAME}" = "on-failure" ] && [ "${OLD_RESTART_MAX}" -gt 0 ] 2>/dev/null; then
    OLD_RESTART_POLICY="on-failure:${OLD_RESTART_MAX}"
  else
    OLD_RESTART_POLICY="${OLD_RESTART_NAME}"
  fi

  OLD_USER=$("${REMOTE_DOCKER_CMD}" inspect --format '{{.Config.User}}' "${CONTAINER_NAME}" 2>/dev/null || true)
  OLD_WORKDIR=$("${REMOTE_DOCKER_CMD}" inspect --format '{{.Config.WorkingDir}}' "${CONTAINER_NAME}" 2>/dev/null || true)
  OLD_EXTRA_HOSTS_RAW=$("${REMOTE_DOCKER_CMD}" inspect --format '{{range .HostConfig.ExtraHosts}}{{.}}{{"\n"}}{{end}}' "${CONTAINER_NAME}" 2>/dev/null || true)
  OLD_NETWORKS_RAW=$("${REMOTE_DOCKER_CMD}" inspect --format '{{range $k, $_ := .NetworkSettings.Networks}}{{$k}}{{"\n"}}{{end}}' "${CONTAINER_NAME}" 2>/dev/null || true)
  OLD_PORTS_RAW=$("${REMOTE_DOCKER_CMD}" inspect --format '{{range $p, $conf := .HostConfig.PortBindings}}{{range $conf}}{{if .HostIp}}{{.HostIp}}:{{end}}{{.HostPort}}:{{$p}}{{"\n"}}{{end}}{{end}}' "${CONTAINER_NAME}" 2>/dev/null || true)
  OLD_MOUNTS_RAW=$("${REMOTE_DOCKER_CMD}" inspect --format '{{range .Mounts}}{{.Type}}|{{.Name}}|{{.Source}}|{{.Destination}}|{{.RW}}{{"\n"}}{{end}}' "${CONTAINER_NAME}" 2>/dev/null || true)
  OLD_ENV_ALL=$("${REMOTE_DOCKER_CMD}" inspect --format '{{range .Config.Env}}{{.}}{{"\n"}}{{end}}' "${CONTAINER_NAME}" 2>/dev/null || true)
  OLD_CMD_RAW=$("${REMOTE_DOCKER_CMD}" inspect --format '{{range .Config.Cmd}}{{.}}{{"\n"}}{{end}}' "${CONTAINER_NAME}" 2>/dev/null || true)

  while IFS= read -r m_line; do
    [ -n "${m_line}" ] || continue
    m_type="${m_line%%|*}"
    case "${m_type}" in
      bind|volume) ;;
      *)
        echo "[ERROR] Tipe mount container lama '${m_type}' tidak didukung untuk rekonstruksi rollback. Deployment dibatalkan." >&2
        exit 1
        ;;
    esac
  done <<< "${OLD_MOUNTS_RAW}"

  # Saring hanya variabel non-rahasia (kredensial tetap dibaca dari .env saat rollback)
  OLD_ENV_SAFE=""
  while IFS= read -r env_line; do
    [ -n "${env_line}" ] || continue
    env_key="${env_line%%=*}"
    case "${env_key}" in
      *PASSWORD*|*SECRET*|*TOKEN*|*KEY*|*CREDENTIAL*|*AUTH*|*PASS*|*DSN*|PATH|HOME|HOSTNAME|PYTHON*|GPG_KEY|LANG)
        continue
        ;;
      *)
        OLD_ENV_SAFE+="${env_line}"$'\n'
        ;;
    esac
  done <<< "${OLD_ENV_ALL}"

  OLD_NETWORKS_B64=$(printf '%s' "${OLD_NETWORKS_RAW}" | base64 | tr -d '\r\n')
  OLD_PORTS_B64=$(printf '%s' "${OLD_PORTS_RAW}" | base64 | tr -d '\r\n')
  OLD_MOUNTS_B64=$(printf '%s' "${OLD_MOUNTS_RAW}" | base64 | tr -d '\r\n')
  OLD_ENV_B64=$(printf '%s' "${OLD_ENV_SAFE}" | base64 | tr -d '\r\n')
  OLD_USER_B64=$(printf '%s' "${OLD_USER}" | base64 | tr -d '\r\n')
  OLD_WORKDIR_B64=$(printf '%s' "${OLD_WORKDIR}" | base64 | tr -d '\r\n')
  OLD_EXTRA_HOSTS_B64=$(printf '%s' "${OLD_EXTRA_HOSTS_RAW}" | base64 | tr -d '\r\n')
  OLD_CMD_B64=$(printf '%s' "${OLD_CMD_RAW}" | base64 | tr -d '\r\n')

  if ! "${REMOTE_DOCKER_CMD}" tag "${OLD_IMAGE_ID}" "${ROLLBACK_IMAGE}"; then
    echo "[ERROR] Gagal membuat tag rollback ${ROLLBACK_IMAGE} dari image lama. Kontainer aktif tidak disentuh." >&2
    exit 1
  fi

  VERIFY_ROLLBACK_ID=$("${REMOTE_DOCKER_CMD}" image inspect --format '{{.Id}}' "${ROLLBACK_IMAGE}")
  if [ "${VERIFY_ROLLBACK_ID}" != "${OLD_IMAGE_ID}" ]; then
    echo "[ERROR] Verifikasi image rollback gagal (ID tidak cocok). Kontainer aktif tidak disentuh." >&2
    exit 1
  fi

  HAS_ROLLBACK="true"
  ROLLBACK_IMAGE_ID="${OLD_IMAGE_ID}"
  echo "[DEPLOY] Snapshot rollback tersimpan: ${ROLLBACK_IMAGE} (${ROLLBACK_IMAGE_ID})."
else
  echo "[DEPLOY] Kontainer lama ${CONTAINER_NAME} tidak tersedia; deployment awal tanpa rollback image dan tidak ada resource lain yang dihapus."
fi

TMP_STATE=$(mktemp "${DEPLOY_STATE_FILE}.tmp.XXXXXX")
cat > "${TMP_STATE}" <<EOF
DEPLOY_ID=${DEPLOY_ID}
STATE_STATUS=DEPLOYING
CONTAINER_NAME=${CONTAINER_NAME}
DEPLOYED_IMAGE_ID=${NEW_IMAGE_ID}
HAS_ROLLBACK=${HAS_ROLLBACK}
ROLLBACK_IMAGE=${ROLLBACK_IMAGE}
ROLLBACK_IMAGE_ID=${ROLLBACK_IMAGE_ID}
OLD_RESTART_POLICY=${OLD_RESTART_POLICY}
OLD_NET_MODE=${OLD_NET_MODE}
OLD_NETWORKS_B64=${OLD_NETWORKS_B64}
OLD_PORTS_B64=${OLD_PORTS_B64}
OLD_MOUNTS_B64=${OLD_MOUNTS_B64}
OLD_ENV_B64=${OLD_ENV_B64}
OLD_USER_B64=${OLD_USER_B64}
OLD_WORKDIR_B64=${OLD_WORKDIR_B64}
OLD_EXTRA_HOSTS_B64=${OLD_EXTRA_HOSTS_B64}
OLD_CMD_B64=${OLD_CMD_B64}
EOF
chmod 600 "${TMP_STATE}"
mv -f "${TMP_STATE}" "${DEPLOY_STATE_FILE}"

# Tandai Tahap 1 selesai sehingga lock tetap aktif hingga Tahap 2 selesai
STAGE1_COMPLETE="true"
EOS1
)

echo "[DEPLOY] Tahap 1: Preflight VM, validasi env wajib, Redis, port, konfigurasi lama, dan state atomik..."
"${SSH_CMD}" "${SSH_OPTS[@]}" "${WEB_SERVER_USER}@${WEB_SERVER_IP}" bash -s -- \
  "${REMOTE_DOCKER_CMD_B64}" "${CONTAINER_NAME_B64}" "${ROLLBACK_IMAGE_B64}" \
  "${APP_DIR_B64}" "${APP_ENV_FILE_B64}" "${DEPLOY_STATE_FILE_B64}" "${NETWORK_MODE_B64}" "${DOCKER_NETWORK_B64}" \
  "${DEPLOY_ID_B64}" "${NEW_IMAGE_ID_B64}" "${REDIS_HOST_B64}" "${REDIS_PORT_B64}" \
  "${APP_PORT_B64}" "${CANDIDATE_PORT_B64}" <<< "${REMOTE_STAGE1_SCRIPT}"

REMOTE_STAGE2_SCRIPT=$(cat <<'EOS2'
set -euo pipefail

b64_decode_arg() {
  local raw
  raw=$(printf '%s' "${1:-}" | base64 -d)
  printf '%s' "${raw#:}"
}

REMOTE_DOCKER_CMD=$(b64_decode_arg "${1:-}")
CONTAINER_NAME=$(b64_decode_arg "${2:-}")
IMAGE_NAME=$(b64_decode_arg "${3:-}")
APP_DIR=$(b64_decode_arg "${4:-}")
APP_ENV_FILE=$(b64_decode_arg "${5:-}")
DEPLOY_STATE_FILE=$(b64_decode_arg "${6:-}")
NETWORK_MODE=$(b64_decode_arg "${7:-}")
DOCKER_NETWORK=$(b64_decode_arg "${8:-}")
RESTART_POLICY=$(b64_decode_arg "${9:-}")
DEPLOY_ID=$(b64_decode_arg "${10:-}")
NEW_IMAGE_ID=$(b64_decode_arg "${11:-}")
OVERRIDE_DATA=$(b64_decode_arg "${12:-}")
FLASK_ENV_OVR=$(b64_decode_arg "${13:-}")
REDIS_HOST_OVR=$(b64_decode_arg "${14:-}")
REDIS_PORT_OVR=$(b64_decode_arg "${15:-}")
APP_PORT=$(b64_decode_arg "${16:-}")
CANDIDATE_PORT=$(b64_decode_arg "${17:-}")
CANDIDATE_RETRIES=$(b64_decode_arg "${18:-}")
CANDIDATE_DELAY=$(b64_decode_arg "${19:-}")

LOCK_DIR="${APP_DIR}/.deploy.lockdir"
LOCK_OWNER_FILE="${LOCK_DIR}/owner"
CANDIDATE_NAME="${CONTAINER_NAME}_candidate_${DEPLOY_ID}"
CANDIDATE_CREATED="false"

cleanup_stage2_lock() {
  if [ "${CANDIDATE_CREATED}" = "true" ]; then
    "${REMOTE_DOCKER_CMD}" rm -f "${CANDIDATE_NAME}" >/dev/null 2>&1 || true
  fi
  if [ -d "${LOCK_DIR}" ]; then
    local current_owner=""
    current_owner=$(cat "${LOCK_OWNER_FILE}" 2>/dev/null || true)
    if [ -z "${current_owner}" ] || [ "${current_owner}" = "${DEPLOY_ID}" ]; then
      rm -f "${LOCK_OWNER_FILE}" >/dev/null 2>&1 || true
      rmdir "${LOCK_DIR}" >/dev/null 2>&1 || true
    fi
  fi
}
trap cleanup_stage2_lock EXIT

mark_failed_before_replace() {
  if [ -f "${DEPLOY_STATE_FILE}" ]; then
    local tmp_fail
    tmp_fail=$(mktemp "${DEPLOY_STATE_FILE}.tmp.XXXXXX")
    sed 's/^STATE_STATUS=.*/STATE_STATUS=FAILED_BEFORE_REPLACE/' "${DEPLOY_STATE_FILE}" > "${tmp_fail}"
    chmod 600 "${tmp_fail}"
    mv -f "${tmp_fail}" "${DEPLOY_STATE_FILE}"
  fi
}

if ! "${REMOTE_DOCKER_CMD}" load <&3; then
  exec 3<&- || true
  echo "[ERROR] Gagal memuat image baru di VM sebelum kontainer lama disentuh." >&2
  mark_failed_before_replace
  exit 1
fi
exec 3<&- || true

ENV_ARGS=(--env-file "${APP_ENV_FILE}")
if [ -z "${FLASK_ENV_OVR}" ] && ! grep -Eq '^[[:space:]]*FLASK_ENV=' "${APP_ENV_FILE}"; then
  ENV_ARGS+=(-e "FLASK_ENV=production")
fi
if [ -z "${REDIS_HOST_OVR}" ] && ! grep -Eq '^[[:space:]]*REDIS_HOST=' "${APP_ENV_FILE}"; then
  if [ "${NETWORK_MODE}" = "host" ]; then
    ENV_ARGS+=(-e "REDIS_HOST=127.0.0.1")
  else
    ENV_ARGS+=(-e "REDIS_HOST=itcorner_redis")
  fi
fi
if [ -z "${REDIS_PORT_OVR}" ] && ! grep -Eq '^[[:space:]]*REDIS_PORT=' "${APP_ENV_FILE}"; then
  ENV_ARGS+=(-e "REDIS_PORT=6379")
fi
while IFS= read -r ovr_line; do
  [ -n "${ovr_line}" ] || continue
  ENV_ARGS+=(-e "${ovr_line}")
done <<< "${OVERRIDE_DATA}"

# 1. Uji container kandidat pada CANDIDATE_PORT dengan mount read-only SEBELUM menyentuh container lama
CAND_ARGS=(
  -d --name "${CANDIDATE_NAME}"
  "${ENV_ARGS[@]}"
  -v "${APP_DIR}/app/static/uploads:/app/app/static/uploads:ro"
  -v "${APP_DIR}/private_uploads:/app/private_uploads:ro"
)
if [ "${NETWORK_MODE}" = "host" ]; then
  CAND_ARGS+=(--network host)
  CAND_CMD=(gunicorn --bind "127.0.0.1:${CANDIDATE_PORT}" app.app:app)
else
  CAND_ARGS+=(--network "${DOCKER_NETWORK}" -p "127.0.0.1:${CANDIDATE_PORT}:${CANDIDATE_PORT}")
  CAND_CMD=(gunicorn --bind "0.0.0.0:${CANDIDATE_PORT}" app.app:app)
fi

echo "[DEPLOY] Menjalankan container kandidat ${CANDIDATE_NAME} di 127.0.0.1:${CANDIDATE_PORT} (mount :ro)..."
CANDIDATE_CREATED="true"
if ! "${REMOTE_DOCKER_CMD}" run "${CAND_ARGS[@]}" "${IMAGE_NAME}" "${CAND_CMD[@]}"; then
  echo "[ERROR] Gagal menjalankan container kandidat ${CANDIDATE_NAME}. Container lama TIDAK disentuh." >&2
  mark_failed_before_replace
  exit 1
fi

CAND_HEALTH_OK="false"
for attempt in $(seq 1 "${CANDIDATE_RETRIES}"); do
  CAND_RUNNING=$("${REMOTE_DOCKER_CMD}" inspect --format '{{.State.Running}}' "${CANDIDATE_NAME}" 2>/dev/null || echo "false")
  if [ "${CAND_RUNNING}" != "true" ]; then
    echo "[ERROR] Container kandidat ${CANDIDATE_NAME} berhenti sebelum lulus healthcheck." >&2
    break
  fi
  CAND_RESP=$(curl -s -w '\n%{http_code}' "http://127.0.0.1:${CANDIDATE_PORT}/health" || printf '\n000')
  CAND_CODE=$(printf '%s' "${CAND_RESP}" | tail -n 1 | tr -d '[:space:]')
  CAND_BODY=$(printf '%s' "${CAND_RESP}" | sed '$d')
  if [ "${CAND_CODE}" = "200" ] && printf '%s' "${CAND_BODY}" | grep -Eq '"status"[[:space:]]*:[[:space:]]*"ok"'; then
    CAND_HEALTH_OK="true"
    echo "[DEPLOY] Container kandidat lulus healthcheck HTTP 200 OK (percobaan ${attempt}/${CANDIDATE_RETRIES})."
    break
  fi
  if [ "${attempt}" -lt "${CANDIDATE_RETRIES}" ]; then
    sleep "${CANDIDATE_DELAY}"
  fi
done

if [ "${CAND_HEALTH_OK}" != "true" ]; then
  echo "[ERROR] Container kandidat gagal healthcheck di 127.0.0.1:${CANDIDATE_PORT}. Membersihkan kandidat saja; container lama TIDAK disentuh." >&2
  "${REMOTE_DOCKER_CMD}" logs --tail 30 "${CANDIDATE_NAME}" >&2 || true
  "${REMOTE_DOCKER_CMD}" rm -f "${CANDIDATE_NAME}" >/dev/null 2>&1 || true
  CANDIDATE_CREATED="false"
  mark_failed_before_replace
  exit 1
fi

"${REMOTE_DOCKER_CMD}" rm -f "${CANDIDATE_NAME}" >/dev/null 2>&1 || true
CANDIDATE_CREATED="false"

# 2. Cutover terkontrol ke APP_PORT (5000) hanya setelah kandidat terbukti sehat
RUN_ARGS=(
  -d --name "${CONTAINER_NAME}"
  --restart "${RESTART_POLICY}"
  "${ENV_ARGS[@]}"
  -v "${APP_DIR}/app/static/uploads:/app/app/static/uploads"
  -v "${APP_DIR}/private_uploads:/app/private_uploads"
)
if [ "${NETWORK_MODE}" = "host" ]; then
  RUN_ARGS+=(--network host)
  PROD_CMD=(gunicorn --bind "127.0.0.1:${APP_PORT}" app.app:app)
else
  RUN_ARGS+=(--network "${DOCKER_NETWORK}" -p "127.0.0.1:${APP_PORT}:${APP_PORT}")
  PROD_CMD=(gunicorn --bind "0.0.0.0:${APP_PORT}" app.app:app)
fi

if "${REMOTE_DOCKER_CMD}" ps -a --format '{{.Names}}' | grep -Eq "^${CONTAINER_NAME}$"; then
  "${REMOTE_DOCKER_CMD}" stop "${CONTAINER_NAME}"
  "${REMOTE_DOCKER_CMD}" rm "${CONTAINER_NAME}"
fi

"${REMOTE_DOCKER_CMD}" run "${RUN_ARGS[@]}" "${IMAGE_NAME}" "${PROD_CMD[@]}"

ACTUAL_STATE=$("${REMOTE_DOCKER_CMD}" inspect --format '{{.State.Running}} {{.Image}}' "${CONTAINER_NAME}" 2>/dev/null || true)
if [ "${ACTUAL_STATE}" != "true ${NEW_IMAGE_ID}" ]; then
  echo "[ERROR] Kontainer baru ${CONTAINER_NAME} gagal terverifikasi berjalan dengan image ${NEW_IMAGE_ID} (status: '${ACTUAL_STATE}')." >&2
  exit 1
fi

TMP_DONE=$(mktemp "${DEPLOY_STATE_FILE}.tmp.XXXXXX")
sed 's/^STATE_STATUS=.*/STATE_STATUS=DEPLOYED/' "${DEPLOY_STATE_FILE}" > "${TMP_DONE}"
chmod 600 "${TMP_DONE}"
mv -f "${TMP_DONE}" "${DEPLOY_STATE_FILE}"
EOS2
)

echo "[DEPLOY] Tahap 2: Mengirim image, menguji kandidat (port ${CANDIDATE_PORT}), dan cutover ke Web/App Server (${WEB_SERVER_IP}:${APP_PORT})..."
STAGE2_SCRIPT_B64=$(printf '%s' "${REMOTE_STAGE2_SCRIPT}" | base64 | tr -d '\r\n')
STAGE2_ARGS_STR="${REMOTE_DOCKER_CMD_B64} ${CONTAINER_NAME_B64} ${IMAGE_NAME_B64} ${APP_DIR_B64} ${APP_ENV_FILE_B64} ${DEPLOY_STATE_FILE_B64} ${NETWORK_MODE_B64} ${DOCKER_NETWORK_B64} ${RESTART_POLICY_B64} ${DEPLOY_ID_B64} ${NEW_IMAGE_ID_B64} ${OVERRIDE_B64} ${FLASK_ENV_B64} ${REDIS_HOST_B64} ${REDIS_PORT_B64} ${APP_PORT_B64} ${CANDIDATE_PORT_B64} ${CANDIDATE_RETRIES_B64} ${CANDIDATE_DELAY_B64}"

# Stream docker save di fd 3 (stdin ssh), sedangkan script & argumen dikirim dalam base64 murni tanpa eval
"${DOCKER_CMD}" save "${IMAGE_NAME}" | "${SSH_CMD}" "${SSH_OPTS[@]}" "${WEB_SERVER_USER}@${WEB_SERVER_IP}" \
  "exec 3<&0; printf %s ${STAGE2_SCRIPT_B64} | base64 -d | bash -s -- ${STAGE2_ARGS_STR}"

echo "[DEPLOY] Deployment ke Web/App Server (${WEB_SERVER_IP}) selesai dan terverifikasi (STATE=DEPLOYED)."
