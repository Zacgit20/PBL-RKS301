#!/usr/bin/env bash
set -euo pipefail

WEB_SERVER_IP="${WEB_SERVER_IP:-10.10.10.2}"
WEB_SERVER_USER="${WEB_SERVER_USER:-rks301}"
CONTAINER_NAME="itcorner_web"

SSH_CMD=(ssh -o StrictHostKeyChecking=no "${WEB_SERVER_USER}@${WEB_SERVER_IP}")

SECRET_B64=""
if [ -n "${FLASK_SECRET_KEY:-}" ]; then
  SECRET_B64=$(printf '%s' "${FLASK_SECRET_KEY}" | base64 -w0 2>/dev/null || printf '%s' "${FLASK_SECRET_KEY}" | base64 | tr -d '\n')
fi

echo "[DEPLOY] Menyimpan snapshot image kontainer aktif untuk persiapan Auto-Rollback..."
"${SSH_CMD[@]}" "
  if docker ps -a --format '{{.Names}}' | grep -Eq \"^${CONTAINER_NAME}\$\"; then
    docker commit ${CONTAINER_NAME} itcorner-app:rollback || true
  fi
"

echo "[DEPLOY] Mengirim dan menjalankan image terbaru di Web Server DMZ (${WEB_SERVER_IP})..."
docker save itcorner-app:latest | "${SSH_CMD[@]}" "
  set -eu
  docker load
  if [ -n '${SECRET_B64}' ]; then
    SECRET_KEY=\$(printf '%s' '${SECRET_B64}' | base64 -d)
  elif [ -f \"\$HOME/.itcorner_secret_key\" ]; then
    SECRET_KEY=\$(cat \"\$HOME/.itcorner_secret_key\")
  else
    SECRET_KEY=\$(head -c 32 /dev/urandom | od -An -tx1 | tr -d ' \n')
    printf '%s' \"\${SECRET_KEY}\" > \"\$HOME/.itcorner_secret_key\"
    chmod 600 \"\$HOME/.itcorner_secret_key\"
  fi
  docker stop ${CONTAINER_NAME} || true
  docker rm ${CONTAINER_NAME} || true
  docker run -d --name ${CONTAINER_NAME} \
    --restart always \
    --network host \
    -e FLASK_ENV=production \
    -e FLASK_SECRET_KEY=\"\${SECRET_KEY}\" \
    -e DB_HOST=10.10.30.2 \
    -e DB_PORT=5432 \
    -e DB_NAME=itcorner_db \
    -e DB_USER=postgres \
    -e DB_PASSWORD=postgrespassword \
    -e REDIS_HOST=127.0.0.1 \
    -e REDIS_PORT=6379 \
    -e REDIS_URL=redis://127.0.0.1:6379/0 \
    itcorner-app:latest \
    gunicorn --bind 127.0.0.1:5000 app.app:app
"

echo "[DEPLOY] Status kontainer pada Web Server DMZ:"
"${SSH_CMD[@]}" "docker ps --filter name=${CONTAINER_NAME}"
