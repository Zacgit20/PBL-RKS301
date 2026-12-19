#!/usr/bin/env bash
set -euo pipefail

# ============================================================================
# BACKUP POSTGRESQL TERENKRIPSI — RESTIC REST SERVER (--append-only)
# Sumber : db-server (10.10.30.2 - VLAN 30)
# Target : db-backup (10.10.30.3:8000 - VLAN 30, mode --append-only)
# Catatan: Set PGPASSWORD, RESTIC_REPOSITORY, dan RESTIC_PASSWORD via env/.env
#          (jangan hardcode password di dalam skrip).
# ============================================================================

DB_HOST="${DB_HOST:-127.0.0.1}"
DB_PORT="${DB_PORT:-5432}"
DB_NAME="${DB_NAME:-itcorner_db}"
DB_USER="${DB_USER:-postgres}"
RESTIC_REPOSITORY="${RESTIC_REPOSITORY:?Wajib set RESTIC_REPOSITORY (contoh: rest:http://10.10.30.3:8000/itcorner)}"
: "${RESTIC_PASSWORD:?Wajib set RESTIC_PASSWORD}"

DUMP_DIR="/tmp/itcorner_pg_dump"
TIMESTAMP="$(date +%Y%m%d_%H%M%S)"
DUMP_FILE="${DUMP_DIR}/${DB_NAME}_${TIMESTAMP}.sql"

mkdir -p "${DUMP_DIR}"
trap 'rm -f "${DUMP_FILE}"' EXIT

echo "[BACKUP] Membuat dump PostgreSQL ${DB_NAME}..."
pg_dump -h "${DB_HOST}" -p "${DB_PORT}" -U "${DB_USER}" "${DB_NAME}" > "${DUMP_FILE}"

echo "[BACKUP] Mengirim snapshot terenkripsi AES-256 ke Restic REST Server (--append-only)..."
restic backup "${DUMP_FILE}" --tag "postgresql" --tag "${DB_NAME}"

echo "[BACKUP] Memverifikasi daftar snapshot terbaru..."
restic snapshots --latest 3
echo "[BACKUP] Selesai. (Prune dijalankan hanya dari host db-backup, bukan db-server.)"
