# 1. Gunakan base image Python
FROM python:3.12-slim

# UID/GID user non-root diselaraskan dengan kepemilikan direktori host 10.10.10.2
# (750 uploads dan 700 private_uploads milik rks301:rks301 = 1000:1000)
ARG APP_UID=1000
ARG APP_GID=1000

# 2. Perbarui paket OS base image untuk menambal CVE Debian yang sudah memiliki patch resmi
RUN DEBIAN_FRONTEND=noninteractive apt-get update \
    && DEBIAN_FRONTEND=noninteractive apt-get upgrade -y --no-install-recommends \
    && rm -rf /var/lib/apt/lists/*

# 3. Buat user & group non-root yang cocok dengan kepemilikan host (rks301:rks301)
RUN groupadd --gid "${APP_GID}" appuser \
    && useradd --uid "${APP_UID}" --gid "${APP_GID}" --create-home --shell /usr/sbin/nologin appuser

# 4. Tentukan direktori kerja utama di dalam kontainer
WORKDIR /app

# 5. Salin file requirements.txt untuk instalasi dependensi
COPY requirements.txt /app/

# 6. Perbarui pip dan instal pustaka Python tanpa menyimpan cache agar image tetap ringan
RUN pip install --no-cache-dir --upgrade pip \
    && pip install --no-cache-dir -r requirements.txt

# 7. Salin seluruh kode aplikasi dan migration Alembic dengan kepemilikan non-root
COPY --chown=appuser:appuser app/ /app/app/
COPY --chown=appuser:appuser migrations/ /app/migrations/

# 8. Siapkan direktori upload default dengan kepemilikan appuser
RUN mkdir -p /app/app/static/uploads/products /app/private_uploads/payment_proofs \
    && chown -R appuser:appuser /app

# 9. Jalankan kontainer sebagai user non-root
USER appuser

# 10. Buka port 5000 untuk aplikasi Flask
EXPOSE 5000

# 11. Perintah utama untuk menjalankan aplikasi menggunakan Gunicorn ke port 5000
CMD ["gunicorn", "--bind", "0.0.0.0:5000", "app.app:app"]
