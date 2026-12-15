#!/usr/bin/env bash
set -euo pipefail

WEB_SERVER_IP="${WEB_SERVER_IP:-10.10.10.2}"
WEB_SERVER_USER="${WEB_SERVER_USER:-rks301}"
HEALTH_URL="https://${WEB_SERVER_IP}/health"
CONTAINER_NAME="itcorner_web"

SECRET_B64=""
if [ -n "${FLASK_SECRET_KEY:-}" ]; then
  SECRET_B64=$(printf '%s' "${FLASK_SECRET_KEY}" | base64 -w0 2>/dev/null || printf '%s' "${FLASK_SECRET_KEY}" | base64 | tr -d '\n')
fi

echo "[HEALTHCHECK] Menunggu 5 detik agar worker Gunicorn selesai booting..."
sleep 5

echo "[HEALTHCHECK] Memeriksa endpoint ${HEALTH_URL}..."
for i in {1..5}; do
  STATUS_CODE=$(curl -k -s -o /dev/null -w "%{http_code}" "${HEALTH_URL}" || echo "000")
  if [ "${STATUS_CODE}" == "200" ]; then
    echo "[HEALTHCHECK] Sukses! Aplikasi merespons HTTP 200 OK."
    exit 0
  fi
  echo "[HEALTHCHECK] Percobaan ${i}/5 gagal (HTTP ${STATUS_CODE}), menunggu 3 detik..."
  sleep 3
done

echo "[ROLLBACK] Healthcheck gagal! Menampilkan log terakhir kontainer lalu mengembalikan ke image stabil (itcorner-app:rollback)..."
ssh -o StrictHostKeyChecking=no "${WEB_SERVER_USER}@${WEB_SERVER_IP}" "
  set -eu
  docker logs --tail 30 ${CONTAINER_NAME} || true
  if docker images -q itcorner-app:rollback | grep -q .; then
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
      itcorner-app:rollback \
      sh -c 'if [ -f /app/app/app.py ]; then exec gunicorn --bind 127.0.0.1:5000 app.app:app; else exec gunicorn --bind 127.0.0.1:5000 app:app; fi'
    echo '[ROLLBACK] Pemulihan otomatis ke versi stabil berhasil.'
  else
    echo '[ROLLBACK] Tidak ada image rollback sebelumnya.'
  fi
"
exit 1
