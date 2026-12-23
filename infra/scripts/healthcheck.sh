#!/usr/bin/env bash
set -euo pipefail

# ============================================================================
# SKRIP HEALTHCHECK & ROLLBACK EKSPLISIT ITCORNER.ID
# Memisahkan pemeriksaan internal (via SSH di Web VM) dan pemeriksaan eksternal
# ============================================================================

REMOTE_DOCKER_CMD="${REMOTE_DOCKER_CMD:-docker}"
SSH_CMD="${SSH_CMD:-ssh}"

WEB_SERVER_IP="${WEB_SERVER_IP:-10.10.10.2}"
WEB_SERVER_USER="${WEB_SERVER_USER:-rks301}"
BASTION_IP="${BASTION_IP:-10.10.20.2}"
BASTION_USER="${BASTION_USER:-${WEB_SERVER_USER}}"
USE_BASTION_JUMP="${USE_BASTION_JUMP:-false}"
SSH_STRICT_HOST_KEY="${SSH_STRICT_HOST_KEY:-accept-new}"

INTERNAL_HEALTH_URL="${INTERNAL_HEALTH_URL:-http://127.0.0.1:5000/health}"
EXTERNAL_HEALTH_URL="${EXTERNAL_HEALTH_URL:-}"
EXTERNAL_HEALTH_HOST="${EXTERNAL_HEALTH_HOST:-itcorner.id}"
HEALTH_RETRIES="${HEALTH_RETRIES:-10}"
HEALTH_DELAY="${HEALTH_DELAY:-2}"

CONTAINER_NAME="${CONTAINER_NAME:-itcorner_web}"
ROLLBACK_IMAGE="${ROLLBACK_IMAGE:-itcorner-app:rollback}"
APP_DIR="${APP_DIR:-/home/${WEB_SERVER_USER}/itcorner-id}"
APP_ENV_FILE="${APP_ENV_FILE:-${APP_DIR}/.env}"
DEPLOY_STATE_FILE="${DEPLOY_STATE_FILE:-${APP_DIR}/.deploy_state}"
NETWORK_MODE_FALLBACK="${NETWORK_MODE_FALLBACK:-host}"
DOCKER_NETWORK="${DOCKER_NETWORK:-itcorner-net}"
APP_PORT="${APP_PORT:-5000}"

# Override opsional; jika kosong, nilai dibaca langsung dari ${APP_ENV_FILE} di VM
DB_HOST="${DB_HOST:-}"
DB_PORT="${DB_PORT:-}"
DB_NAME="${DB_NAME:-}"
REDIS_HOST="${REDIS_HOST:-}"
REDIS_PORT="${REDIS_PORT:-}"
FLASK_ENV="${FLASK_ENV:-}"

case "${INTERNAL_HEALTH_URL}" in
  http://*|https://*) ;;
  *)
    echo "[ERROR] INTERNAL_HEALTH_URL harus diawali http:// atau https:// (saat ini: ${INTERNAL_HEALTH_URL})" >&2
    exit 1
    ;;
esac

SSH_OPTS=(-o "StrictHostKeyChecking=${SSH_STRICT_HOST_KEY}")
if [ "${USE_BASTION_JUMP}" = "true" ]; then
  echo "[HEALTHCHECK] Menggunakan Jump Host (${BASTION_USER}@${BASTION_IP})..."
  SSH_OPTS+=(-J "${BASTION_USER}@${BASTION_IP}")
fi

b64_arg() {
  printf ':%s' "$1" | base64 | tr -d '\r\n'
}

OVERRIDE_LINES=""
for var_name in DB_HOST DB_PORT DB_NAME REDIS_HOST REDIS_PORT FLASK_ENV; do
  var_val="${!var_name}"
  if [ -n "${var_val}" ]; then
    OVERRIDE_LINES+="${var_name}=${var_val}"$'\n'
  fi
done
OVERRIDE_B64=$(b64_arg "${OVERRIDE_LINES}")
FLASK_ENV_B64=$(b64_arg "${FLASK_ENV}")
REDIS_HOST_B64=$(b64_arg "${REDIS_HOST}")
REDIS_PORT_B64=$(b64_arg "${REDIS_PORT}")

REMOTE_DOCKER_CMD_B64=$(b64_arg "${REMOTE_DOCKER_CMD}")
CONTAINER_NAME_B64=$(b64_arg "${CONTAINER_NAME}")
INTERNAL_HEALTH_URL_B64=$(b64_arg "${INTERNAL_HEALTH_URL}")
ROLLBACK_IMAGE_B64=$(b64_arg "${ROLLBACK_IMAGE}")
APP_DIR_B64=$(b64_arg "${APP_DIR}")
APP_ENV_FILE_B64=$(b64_arg "${APP_ENV_FILE}")
DEPLOY_STATE_FILE_B64=$(b64_arg "${DEPLOY_STATE_FILE}")
NETWORK_MODE_FALLBACK_B64=$(b64_arg "${NETWORK_MODE_FALLBACK}")
DOCKER_NETWORK_B64=$(b64_arg "${DOCKER_NETWORK}")
APP_PORT_B64=$(b64_arg "${APP_PORT}")
HEALTH_RETRIES_B64=$(b64_arg "${HEALTH_RETRIES}")
HEALTH_DELAY_B64=$(b64_arg "${HEALTH_DELAY}")

REMOTE_CHECK_SCRIPT=$(cat <<'EOS_CHK'
set -euo pipefail
b64_decode_arg() {
  local raw
  raw=$(printf '%s' "${1:-}" | base64 -d)
  printf '%s' "${raw#:}"
}
REMOTE_DOCKER_CMD=$(b64_decode_arg "${1:-}")
CONTAINER_NAME=$(b64_decode_arg "${2:-}")
INTERNAL_HEALTH_URL=$(b64_decode_arg "${3:-}")

if ! "${REMOTE_DOCKER_CMD}" ps --format '{{.Names}}' | grep -Eq "^${CONTAINER_NAME}$"; then
  echo "NOT_RUNNING"
  exit 0
fi
RESP=$(curl -s -w '\n%{http_code}' "${INTERNAL_HEALTH_URL}" || printf '\n000')
CODE=$(printf '%s' "${RESP}" | tail -n 1 | tr -d '[:space:]')
BODY=$(printf '%s' "${RESP}" | sed '$d')
if [ "${CODE}" = "200" ] && printf '%s' "${BODY}" | grep -Eq '"status"[[:space:]]*:[[:space:]]*"ok"'; then
  echo "200"
else
  echo "${CODE}"
fi
EOS_CHK
)

echo "[HEALTHCHECK] Memeriksa layanan secara internal di Web Server (${WEB_SERVER_IP} -> ${INTERNAL_HEALTH_URL})..."

INTERNAL_STATUS="000"
for attempt in $(seq 1 "${HEALTH_RETRIES}"); do
  set +e
  INTERNAL_OUTPUT=$("${SSH_CMD}" "${SSH_OPTS[@]}" "${WEB_SERVER_USER}@${WEB_SERVER_IP}" \
    bash -s -- "${REMOTE_DOCKER_CMD_B64}" "${CONTAINER_NAME_B64}" "${INTERNAL_HEALTH_URL_B64}" <<< "${REMOTE_CHECK_SCRIPT}" 2>&1)
  SSH_RC=$?
  set -e

  if [ "${SSH_RC}" -ne 0 ]; then
    echo "[ERROR] Gagal terhubung ke Web Server via SSH (rc=${SSH_RC}). Rollback dibatalkan agar tidak mengubah resource secara buta." >&2
    echo "${INTERNAL_OUTPUT}" >&2
    exit 1
  fi

  INTERNAL_STATUS=$(printf '%s' "${INTERNAL_OUTPUT}" | tail -n 1 | tr -d '[:space:]')
  if [ "${INTERNAL_STATUS}" = "200" ]; then
    break
  fi

  if [ "${attempt}" -lt "${HEALTH_RETRIES}" ]; then
    sleep "${HEALTH_DELAY}"
  fi
done

if [ "${INTERNAL_STATUS}" = "200" ]; then
  echo "[HEALTHCHECK] SUKSES! Pemeriksaan internal VM merespons HTTP 200 OK."

  if [ -n "${EXTERNAL_HEALTH_URL}" ]; then
    EXT_OPTS=(-s -o /dev/null -w "%{http_code}")
    if [ -n "${EXTERNAL_HEALTH_HOST}" ]; then
      EXT_OPTS+=(-H "Host: ${EXTERNAL_HEALTH_HOST}")
    fi
    if [[ "${EXTERNAL_HEALTH_URL}" == https://* ]]; then
      EXT_OPTS+=(-k)
    fi
    EXT_STATUS=$(curl "${EXT_OPTS[@]}" "${EXTERNAL_HEALTH_URL}" || echo "000")
    if [ "${EXT_STATUS}" = "200" ]; then
      echo "[HEALTHCHECK] Pemeriksaan eksternal (${EXTERNAL_HEALTH_URL}, Host: ${EXTERNAL_HEALTH_HOST}) juga merespons HTTP 200 OK."
    else
      echo "[WARN] Pemeriksaan eksternal (${EXTERNAL_HEALTH_URL}, Host: ${EXTERNAL_HEALTH_HOST}) merespons HTTP ${EXT_STATUS}, namun layanan internal VM sehat. Tidak melakukan rollback." >&2
    fi
  fi

  exit 0
fi

echo "[HEALTHCHECK] GAGAL! Pemeriksaan internal VM merespons '${INTERNAL_STATUS}'. Memvalidasi state dan prasyarat rollback..."

REMOTE_ROLLBACK_SCRIPT=$(cat <<'EOS_RB'
set -euo pipefail

b64_decode_arg() {
  local raw
  raw=$(printf '%s' "${1:-}" | base64 -d)
  printf '%s' "${raw#:}"
}

REMOTE_DOCKER_CMD=$(b64_decode_arg "${1:-}")
CONTAINER_NAME=$(b64_decode_arg "${2:-}")
ROLLBACK_IMAGE_FALLBACK=$(b64_decode_arg "${3:-}")
APP_DIR=$(b64_decode_arg "${4:-}")
APP_ENV_FILE=$(b64_decode_arg "${5:-}")
DEPLOY_STATE_FILE=$(b64_decode_arg "${6:-}")
NETWORK_MODE_FALLBACK=$(b64_decode_arg "${7:-}")
DOCKER_NETWORK_FALLBACK=$(b64_decode_arg "${8:-}")
OVERRIDE_DATA=$(b64_decode_arg "${9:-}")
FLASK_ENV_OVR=$(b64_decode_arg "${10:-}")
REDIS_HOST_OVR=$(b64_decode_arg "${11:-}")
REDIS_PORT_OVR=$(b64_decode_arg "${12:-}")
INTERNAL_HEALTH_URL=$(b64_decode_arg "${13:-}")
APP_PORT=$(b64_decode_arg "${14:-}")
HEALTH_RETRIES=$(b64_decode_arg "${15:-}")
HEALTH_DELAY=$(b64_decode_arg "${16:-}")
: "${FLASK_ENV_OVR}" "${REDIS_HOST_OVR}" "${REDIS_PORT_OVR}"

if [ ! -f "${DEPLOY_STATE_FILE}" ]; then
  echo "[ERROR] State deployment (${DEPLOY_STATE_FILE}) tidak ditemukan. Rollback dibatalkan tanpa menghapus kontainer aktif." >&2
  exit 1
fi

# Parser terkontrol: tidak pernah mengeksekusi .deploy_state sebagai kode shell
DEPLOY_ID=""
STATE_STATUS=""
STATE_CONTAINER=""
DEPLOYED_IMAGE_ID=""
HAS_ROLLBACK=""
ROLLBACK_IMAGE=""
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

while IFS= read -r line || [ -n "${line}" ]; do
  [ -n "${line}" ] || continue
  case "${line}" in
    *=*) ;;
    *)
      echo "[ERROR] Format baris tidak valid pada state deployment." >&2
      exit 1
      ;;
  esac
  key="${line%%=*}"
  val="${line#*=}"
  case "${key}" in
    DEPLOY_ID) DEPLOY_ID="${val}" ;;
    STATE_STATUS) STATE_STATUS="${val}" ;;
    CONTAINER_NAME) STATE_CONTAINER="${val}" ;;
    DEPLOYED_IMAGE_ID) DEPLOYED_IMAGE_ID="${val}" ;;
    HAS_ROLLBACK) HAS_ROLLBACK="${val}" ;;
    ROLLBACK_IMAGE) ROLLBACK_IMAGE="${val}" ;;
    ROLLBACK_IMAGE_ID) ROLLBACK_IMAGE_ID="${val}" ;;
    OLD_RESTART_POLICY) OLD_RESTART_POLICY="${val}" ;;
    OLD_NET_MODE) OLD_NET_MODE="${val}" ;;
    OLD_NETWORKS_B64) OLD_NETWORKS_B64="${val}" ;;
    OLD_PORTS_B64) OLD_PORTS_B64="${val}" ;;
    OLD_MOUNTS_B64) OLD_MOUNTS_B64="${val}" ;;
    OLD_ENV_B64) OLD_ENV_B64="${val}" ;;
    OLD_USER_B64) OLD_USER_B64="${val}" ;;
    OLD_WORKDIR_B64) OLD_WORKDIR_B64="${val}" ;;
    OLD_EXTRA_HOSTS_B64) OLD_EXTRA_HOSTS_B64="${val}" ;;
    OLD_CMD_B64) OLD_CMD_B64="${val}" ;;
    *)
      echo "[ERROR] Field tidak dikenal pada state deployment: ${key}" >&2
      exit 1
      ;;
  esac
done < "${DEPLOY_STATE_FILE}"

# Validasi field wajib dan integritas nilai
if [ -z "${DEPLOY_ID}" ] || [ -z "${STATE_STATUS}" ] || [ -z "${STATE_CONTAINER}" ] || [ -z "${DEPLOYED_IMAGE_ID}" ] || [ -z "${HAS_ROLLBACK}" ]; then
  echo "[ERROR] Field wajib pada state deployment tidak lengkap. Rollback dibatalkan." >&2
  exit 1
fi

if [ "${STATE_CONTAINER}" != "${CONTAINER_NAME}" ]; then
  echo "[ERROR] Nama kontainer pada state (${STATE_CONTAINER}) tidak cocok dengan target (${CONTAINER_NAME}). Rollback dibatalkan." >&2
  exit 1
fi

case "${STATE_STATUS}" in
  DEPLOYING|DEPLOYED) ;;
  *)
    echo "[ERROR] Status state '${STATE_STATUS}' tidak valid untuk rollback (kemungkinan gagal sebelum kontainer lama diganti atau state usang)." >&2
    exit 1
    ;;
esac

if [ "${HAS_ROLLBACK}" != "true" ] || [ -z "${ROLLBACK_IMAGE_ID}" ]; then
  echo "[ERROR] Tidak ada snapshot rollback valid yang tercatat pada state deployment. Kontainer aktif tidak disentuh." >&2
  exit 1
fi

TARGET_ROLLBACK_IMAGE="${ROLLBACK_IMAGE:-${ROLLBACK_IMAGE_FALLBACK}}"

if ! "${REMOTE_DOCKER_CMD}" image inspect "${TARGET_ROLLBACK_IMAGE}" >/dev/null 2>&1; then
  echo "[ERROR] Image rollback (${TARGET_ROLLBACK_IMAGE}) tidak ditemukan di VM. Kontainer aktif tidak disentuh." >&2
  exit 1
fi

ACTUAL_ROLLBACK_ID=$("${REMOTE_DOCKER_CMD}" image inspect --format '{{.Id}}' "${TARGET_ROLLBACK_IMAGE}")
if [ "${ACTUAL_ROLLBACK_ID}" != "${ROLLBACK_IMAGE_ID}" ]; then
  echo "[ERROR] ID image rollback tidak cocok dengan catatan state deployment. Rollback dibatalkan." >&2
  exit 1
fi

if [ ! -f "${APP_ENV_FILE}" ]; then
  echo "[ERROR] File environment tidak ditemukan di VM: ${APP_ENV_FILE}. Rollback dibatalkan." >&2
  exit 1
fi

CONTAINER_EXISTS="false"
if "${REMOTE_DOCKER_CMD}" ps -a --format '{{.Names}}' | grep -Eq "^${CONTAINER_NAME}$"; then
  CONTAINER_EXISTS="true"
  CURRENT_CONTAINER_IMAGE_ID=$("${REMOTE_DOCKER_CMD}" inspect --format '{{.Image}}' "${CONTAINER_NAME}")
  if [ "${CURRENT_CONTAINER_IMAGE_ID}" != "${DEPLOYED_IMAGE_ID}" ]; then
    echo "[ERROR] Kontainer ${CONTAINER_NAME} (${CURRENT_CONTAINER_IMAGE_ID}) bukan milik deployment yang sedang diuji (${DEPLOYED_IMAGE_ID}). Rollback dibatalkan." >&2
    exit 1
  fi
elif [ "${STATE_STATUS}" != "DEPLOYING" ]; then
  echo "[ERROR] Kontainer ${CONTAINER_NAME} tidak ada dan status state bukan DEPLOYING. Rollback dibatalkan." >&2
  exit 1
else
  echo "[ROLLBACK] Kontainer ${CONTAINER_NAME} belum terbentuk saat state DEPLOYING; melanjutkan pemulihan dari ${TARGET_ROLLBACK_IMAGE}."
fi

# Rekonstruksi network mode, command, port, mount, restart policy, dan env non-rahasia
PRIMARY_NET=""
EXTRA_NETS=()
if [ -n "${OLD_NETWORKS_B64}" ]; then
  NET_LIST=$(printf '%s' "${OLD_NETWORKS_B64}" | base64 -d)
  while IFS= read -r net_item; do
    [ -n "${net_item}" ] || continue
    if [ "${net_item}" != "host" ]; then
      if ! "${REMOTE_DOCKER_CMD}" network inspect "${net_item}" >/dev/null 2>&1; then
        echo "[ERROR] Network lama '${net_item}' tidak tersedia di VM. Rollback dibatalkan." >&2
        exit 1
      fi
    fi
    if [ -z "${PRIMARY_NET}" ]; then
      PRIMARY_NET="${net_item}"
    else
      EXTRA_NETS+=("${net_item}")
    fi
  done <<< "${NET_LIST}"
fi

TARGET_NET_MODE="${OLD_NET_MODE}"
if [ -z "${TARGET_NET_MODE}" ]; then
  if [ "${PRIMARY_NET}" = "host" ]; then
    TARGET_NET_MODE="host"
  elif [ -z "${PRIMARY_NET}" ]; then
    TARGET_NET_MODE="${NETWORK_MODE_FALLBACK}"
  else
    TARGET_NET_MODE="${PRIMARY_NET}"
  fi
fi

RESTART_POLICY="${OLD_RESTART_POLICY:-unless-stopped}"

RUN_ARGS=(
  -d --name "${CONTAINER_NAME}"
  --restart "${RESTART_POLICY}"
  --env-file "${APP_ENV_FILE}"
)

if [ "${TARGET_NET_MODE}" = "host" ]; then
  RUN_ARGS+=(--network host)
  EXTRA_NETS=()
else
  if [ -z "${PRIMARY_NET}" ]; then
    PRIMARY_NET="${DOCKER_NETWORK_FALLBACK}"
  fi
  if ! "${REMOTE_DOCKER_CMD}" network inspect "${PRIMARY_NET}" >/dev/null 2>&1; then
    echo "[ERROR] Network ${PRIMARY_NET} tidak tersedia. Rollback dibatalkan." >&2
    exit 1
  fi
  RUN_ARGS+=(--network "${PRIMARY_NET}")
  if [ -n "${OLD_PORTS_B64}" ]; then
    PORT_LIST=$(printf '%s' "${OLD_PORTS_B64}" | base64 -d)
    while IFS= read -r port_map; do
      [ -n "${port_map}" ] || continue
      RUN_ARGS+=(-p "${port_map}")
    done <<< "${PORT_LIST}"
  else
    RUN_ARGS+=(-p "127.0.0.1:${APP_PORT}:${APP_PORT}")
  fi
fi

if [ -n "${OLD_MOUNTS_B64}" ]; then
  MOUNT_LIST=$(printf '%s' "${OLD_MOUNTS_B64}" | base64 -d)
  while IFS= read -r mount_spec; do
    [ -n "${mount_spec}" ] || continue
    if [[ "${mount_spec}" == *"|"* ]]; then
      IFS='|' read -r m_type m_name m_src m_dst m_rw <<< "${mount_spec}"
      ro_suffix=""
      if [ "${m_rw}" = "false" ]; then
        ro_suffix=":ro"
      fi
      case "${m_type}" in
        bind)
          if [ ! -e "${m_src}" ]; then
            echo "[ERROR] Path mount lama tidak tersedia di host: ${m_src}. Rollback dibatalkan." >&2
            exit 1
          fi
          RUN_ARGS+=(-v "${m_src}:${m_dst}${ro_suffix}")
          ;;
        volume)
          if ! "${REMOTE_DOCKER_CMD}" volume inspect "${m_name}" >/dev/null 2>&1; then
            echo "[ERROR] Named volume lama '${m_name}' tidak tersedia di VM. Rollback dibatalkan." >&2
            exit 1
          fi
          RUN_ARGS+=(-v "${m_name}:${m_dst}${ro_suffix}")
          ;;
        *)
          echo "[ERROR] Tipe mount '${m_type}' tidak didukung saat rollback. Rollback dibatalkan." >&2
          exit 1
          ;;
      esac
    else
      host_path="${mount_spec%%:*}"
      if [ ! -e "${host_path}" ]; then
        echo "[ERROR] Path mount lama tidak tersedia di host: ${host_path}. Rollback dibatalkan." >&2
        exit 1
      fi
      RUN_ARGS+=(-v "${mount_spec}")
    fi
  done <<< "${MOUNT_LIST}"
else
  if [ ! -d "${APP_DIR}/app/static/uploads" ] || [ ! -d "${APP_DIR}/private_uploads" ]; then
    echo "[ERROR] Direktori mount upload tidak tersedia di ${APP_DIR}. Rollback dibatalkan." >&2
    exit 1
  fi
  RUN_ARGS+=(
    -v "${APP_DIR}/app/static/uploads:/app/app/static/uploads"
    -v "${APP_DIR}/private_uploads:/app/private_uploads"
  )
fi

if [ -n "${OLD_USER_B64}" ]; then
  OLD_USER=$(printf '%s' "${OLD_USER_B64}" | base64 -d)
  if [ -n "${OLD_USER}" ]; then
    RUN_ARGS+=(--user "${OLD_USER}")
  fi
fi

if [ -n "${OLD_WORKDIR_B64}" ]; then
  OLD_WORKDIR=$(printf '%s' "${OLD_WORKDIR_B64}" | base64 -d)
  if [ -n "${OLD_WORKDIR}" ]; then
    RUN_ARGS+=(--workdir "${OLD_WORKDIR}")
  fi
fi

if [ -n "${OLD_EXTRA_HOSTS_B64}" ]; then
  EXTRA_HOSTS_LIST=$(printf '%s' "${OLD_EXTRA_HOSTS_B64}" | base64 -d)
  while IFS= read -r eh_item; do
    [ -n "${eh_item}" ] || continue
    RUN_ARGS+=(--add-host "${eh_item}")
  done <<< "${EXTRA_HOSTS_LIST}"
fi

if [ -n "${OLD_ENV_B64}" ]; then
  OLD_ENV_LIST=$(printf '%s' "${OLD_ENV_B64}" | base64 -d)
  while IFS= read -r env_item; do
    [ -n "${env_item}" ] || continue
    RUN_ARGS+=(-e "${env_item}")
  done <<< "${OLD_ENV_LIST}"
fi

while IFS= read -r ovr_line; do
  [ -n "${ovr_line}" ] || continue
  RUN_ARGS+=(-e "${ovr_line}")
done <<< "${OVERRIDE_DATA}"

RESTORE_CMD=()
if [ -n "${OLD_CMD_B64}" ]; then
  CMD_LIST=$(printf '%s' "${OLD_CMD_B64}" | base64 -d)
  while IFS= read -r cmd_part; do
    [ -n "${cmd_part}" ] || continue
    RESTORE_CMD+=("${cmd_part}")
  done <<< "${CMD_LIST}"
fi
if [ "${#RESTORE_CMD[@]}" -eq 0 ] && [ "${TARGET_NET_MODE}" = "host" ]; then
  RESTORE_CMD=(gunicorn --bind "127.0.0.1:${APP_PORT}" app.app:app)
fi

if [ "${CONTAINER_EXISTS}" = "true" ]; then
  "${REMOTE_DOCKER_CMD}" stop "${CONTAINER_NAME}"
  "${REMOTE_DOCKER_CMD}" rm "${CONTAINER_NAME}"
fi

if [ "${#RESTORE_CMD[@]}" -gt 0 ]; then
  "${REMOTE_DOCKER_CMD}" run "${RUN_ARGS[@]}" "${TARGET_ROLLBACK_IMAGE}" "${RESTORE_CMD[@]}"
else
  "${REMOTE_DOCKER_CMD}" run "${RUN_ARGS[@]}" "${TARGET_ROLLBACK_IMAGE}"
fi

for extra_net in "${EXTRA_NETS[@]:-}"; do
  [ -n "${extra_net}" ] || continue
  "${REMOTE_DOCKER_CMD}" network connect "${extra_net}" "${CONTAINER_NAME}"
done

RESTORED_STATE=$("${REMOTE_DOCKER_CMD}" inspect --format '{{.State.Running}} {{.Image}}' "${CONTAINER_NAME}" 2>/dev/null || true)
if [ "${RESTORED_STATE}" != "true ${ROLLBACK_IMAGE_ID}" ]; then
  echo "[ERROR] Verifikasi kontainer rollback gagal (status: '${RESTORED_STATE}', diharapkan: 'true ${ROLLBACK_IMAGE_ID}')." >&2
  exit 1
fi

# Wajib verifikasi HTTP 200 setelah rollback selesai
RB_HEALTH_OK="false"
RB_CODE="000"
for attempt in $(seq 1 "${HEALTH_RETRIES}"); do
  RB_RESP=$(curl -s -w '\n%{http_code}' "${INTERNAL_HEALTH_URL}" || printf '\n000')
  RB_CODE=$(printf '%s' "${RB_RESP}" | tail -n 1 | tr -d '[:space:]')
  RB_BODY=$(printf '%s' "${RB_RESP}" | sed '$d')
  if [ "${RB_CODE}" = "200" ] && printf '%s' "${RB_BODY}" | grep -Eq '"status"[[:space:]]*:[[:space:]]*"ok"'; then
    RB_HEALTH_OK="true"
    break
  fi
  if [ "${attempt}" -lt "${HEALTH_RETRIES}" ]; then
    sleep "${HEALTH_DELAY}"
  fi
done

TMP_RB=$(mktemp "${DEPLOY_STATE_FILE}.tmp.XXXXXX")
if [ "${RB_HEALTH_OK}" = "true" ]; then
  sed 's/^STATE_STATUS=.*/STATE_STATUS=ROLLED_BACK/' "${DEPLOY_STATE_FILE}" > "${TMP_RB}"
  chmod 600 "${TMP_RB}"
  mv -f "${TMP_RB}" "${DEPLOY_STATE_FILE}"
  echo "[ROLLBACK] Verifikasi HTTP 200 OK pada ${INTERNAL_HEALTH_URL} berhasil (STATE_STATUS=ROLLED_BACK)."
else
  sed 's/^STATE_STATUS=.*/STATE_STATUS=ROLLBACK_UNHEALTHY/' "${DEPLOY_STATE_FILE}" > "${TMP_RB}"
  chmod 600 "${TMP_RB}"
  mv -f "${TMP_RB}" "${DEPLOY_STATE_FILE}"
  echo "[ERROR] Container rollback berjalan tetapi ${INTERNAL_HEALTH_URL} mengembalikan HTTP ${RB_CODE} (STATE_STATUS=ROLLBACK_UNHEALTHY)." >&2
  exit 1
fi
EOS_RB
)

"${SSH_CMD}" "${SSH_OPTS[@]}" "${WEB_SERVER_USER}@${WEB_SERVER_IP}" bash -s -- \
  "${REMOTE_DOCKER_CMD_B64}" "${CONTAINER_NAME_B64}" "${ROLLBACK_IMAGE_B64}" \
  "${APP_DIR_B64}" "${APP_ENV_FILE_B64}" "${DEPLOY_STATE_FILE_B64}" "${NETWORK_MODE_FALLBACK_B64}" "${DOCKER_NETWORK_B64}" \
  "${OVERRIDE_B64}" "${FLASK_ENV_B64}" "${REDIS_HOST_B64}" "${REDIS_PORT_B64}" \
  "${INTERNAL_HEALTH_URL_B64}" "${APP_PORT_B64}" "${HEALTH_RETRIES_B64}" "${HEALTH_DELAY_B64}" <<< "${REMOTE_ROLLBACK_SCRIPT}"

echo "[ROLLBACK] Kontainer telah dikembalikan dan terverifikasi sehat dari image rollback (${ROLLBACK_IMAGE})."
exit 1
