import sys
import os
import errno
import logging
import uuid
from dotenv import load_dotenv
# Membaca konfigurasi dari file .env
load_dotenv()

from werkzeug.security import generate_password_hash, check_password_hash
from datetime import datetime, timedelta
from flask import Flask, current_app, render_template, request, redirect, session, url_for, flash, jsonify
from flask_wtf.csrf import CSRFError
from werkzeug.middleware.proxy_fix import ProxyFix
from app.extensions import db, migrate, csrf, limiter, mail
from app.routes import register_blueprints
from app.utils.cancellations import register_cli_commands
from sqlalchemy.engine import URL
from app.models import User, Product, Payment, Order, OrderItem, ProductReview
from decimal import Decimal, InvalidOperation
from io import BytesIO
from PIL import Image, ImageOps, UnidentifiedImageError

app = Flask(__name__)

# Mempercayai satu reverse proxy (Nginx)
app.wsgi_app = ProxyFix(
    app.wsgi_app,
    x_for=1,
    x_proto=1,
    x_host=0,
    x_port=0,
    x_prefix=0
)

app.secret_key = os.environ["FLASK_SECRET_KEY"]

# Keamanan cookie sesi
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SECURE"] = (
    os.getenv("SESSION_COOKIE_SECURE", "false").lower() == "true"
)
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
app.config["PERMANENT_SESSION_LIFETIME"] = timedelta(hours=12)

# Validasi Host header (defense-in-depth di lapisan Flask)
_default_trusted_hosts = "itcorner.id,127.0.0.1,localhost"
_trusted_hosts_raw = os.getenv("TRUSTED_HOSTS", _default_trusted_hosts)
app.config["TRUSTED_HOSTS"] = [
    host.strip() for host in _trusted_hosts_raw.split(",") if host.strip()
]

# Konfigurasi upload gambar produk
# Maksimal request 2,5 MB: file 2 MB + ruang overhead multipart.
app.config["MAX_CONTENT_LENGTH"] = (2 * 1024 * 1024) + (512 * 1024)

app.config["PRODUCT_UPLOAD_FOLDER"] = os.path.join(
    app.root_path,
    "static",
    "uploads",
    "products"
)

app.config["PROFILE_UPLOAD_FOLDER"] = os.path.join(
    app.root_path,
    "static",
    "uploads",
    "profiles"
)

# Penyimpanan privat bukti pembayaran (tidak berada di static).
app.config["PAYMENT_PROOF_UPLOAD_FOLDER"] = os.path.join(
    os.path.dirname(app.root_path),
    "private_uploads",
    "payment_proofs"
)


def _ensure_upload_dir_best_effort(path):
    """Siapkan direktori upload saat startup; jangan gagalkan boot container pada mount read-only."""
    if os.path.isdir(path):
        return False
    try:
        os.makedirs(path, exist_ok=True)
        return True
    except OSError as exc:
        if exc.errno in (errno.EROFS, errno.EACCES, errno.EPERM):
            logging.warning(
                "STARTUP UPLOAD DIR SKIPPED (READ-ONLY/PERMISSION): path=%s (%s)",
                path,
                exc.strerror or exc,
            )
            return False
        raise


for _upload_dir_key in (
    "PRODUCT_UPLOAD_FOLDER",
    "PROFILE_UPLOAD_FOLDER",
    "PAYMENT_PROOF_UPLOAD_FOLDER",
):
    _ensure_upload_dir_best_effort(app.config[_upload_dir_key])

def process_product_image(file):
    if not file or not file.filename:
        return None

    try:
        # Membaca file gambar
        image_data = file.read()

        if not image_data:
            raise ValueError("File gambar kosong.")

        # Memeriksa format gambar sebenarnya
        image = Image.open(BytesIO(image_data), formats=("JPEG", "PNG", "WEBP"))
        image.verify()

        # Membuka ulang untuk pemrosesan
        image = Image.open(BytesIO(image_data), formats=("JPEG", "PNG", "WEBP"))

        allowed_formats = {
            "JPEG": "jpg",
            "PNG": "png",
            "WEBP": "webp"
        }

        if image.format not in allowed_formats:
            raise ValueError("Format gambar harus JPG, PNG, atau WebP.")

        # Mencegah gambar berdimensi berlebihan
        if image.width > 4000 or image.height > 4000:
            raise ValueError("Dimensi gambar maksimal 4000 x 4000 piksel.")

        # Memperbaiki orientasi gambar
        image = ImageOps.exif_transpose(image)

        # Mengubah ke RGB agar metadata dan konten tidak ikut terbawa
        image = image.convert("RGB")

        # Nama file acak
        filename = f"{uuid.uuid4().hex}.jpg"

        upload_path = os.path.join(
            app.config["PRODUCT_UPLOAD_FOLDER"],
            filename
        )

        # Menyimpan ulang sebagai JPEG
        image.save(upload_path, format="JPEG", quality=85, optimize=True)

        return f"uploads/products/{filename}"

    except (UnidentifiedImageError, OSError, ValueError) as error:
        raise ValueError(f"Gambar tidak valid: {error}")


# ==========================================
# KONFIGURASI DATABASE (SQLAlchemy)
# ==========================================
database_url = URL.create(
    drivername="postgresql+psycopg2",
    username=os.getenv("DB_USER", "postgres"),
    password=os.environ["DB_PASSWORD"],
    host=os.getenv("DB_HOST", "localhost"),
    port=int(os.getenv("DB_PORT", "5432")),
    database=os.getenv("DB_NAME", "itcorner_db")
)

app.config["SQLALCHEMY_DATABASE_URI"] = database_url
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
app.config["SQLALCHEMY_ENGINE_OPTIONS"] = {
    "pool_pre_ping": True,
    "pool_recycle": 300,
}

# ==========================================
# KONFIGURASI EMAIL (SMTP GENERIK / OPSIONAL)
# ==========================================
app.config["MAIL_SERVER"] = (os.getenv("MAIL_SERVER") or "").strip() or None
app.config["MAIL_PORT"] = int((os.getenv("MAIL_PORT") or "587").strip())
app.config["MAIL_USE_TLS"] = (os.getenv("MAIL_USE_TLS") or "True").strip().lower() == "true"
app.config["MAIL_USE_SSL"] = (os.getenv("MAIL_USE_SSL") or "False").strip().lower() == "true"
app.config["MAIL_USERNAME"] = (os.getenv("MAIL_USERNAME") or "").strip() or None
app.config["MAIL_PASSWORD"] = (os.getenv("MAIL_PASSWORD") or "").strip() or None
app.config["MAIL_DEFAULT_SENDER"] = (os.getenv("MAIL_DEFAULT_SENDER") or "").strip() or None

# ==========================================
# KONFIGURASI MIDTRANS SNAP (SANDBOX / OPSIONAL)
# ==========================================
app.config["MIDTRANS_ENABLED"] = (
    os.getenv("MIDTRANS_ENABLED", "false").strip().lower() == "true"
)
app.config["MIDTRANS_IS_PRODUCTION"] = (
    os.getenv("MIDTRANS_IS_PRODUCTION", "false").strip().lower() == "true"
)
app.config["MIDTRANS_SERVER_KEY"] = (
    os.getenv("MIDTRANS_SERVER_KEY") or ""
).strip()
app.config["MIDTRANS_CLIENT_KEY"] = (
    os.getenv("MIDTRANS_CLIENT_KEY") or ""
).strip()


db.init_app(app)
migrate.init_app(app, db)
csrf.init_app(app)
mail.init_app(app)

# Konfigurasi Flask-Limiter menggunakan Redis
redis_password = os.environ["REDIS_PASSWORD"]
redis_host = os.getenv("REDIS_HOST", "redis")
redis_port = os.getenv("REDIS_PORT", "6379")

app.config["RATELIMIT_STORAGE_URI"] = (
    f"redis://:{redis_password}@{redis_host}:{redis_port}/0"
)

# Aktifkan header informasi rate limit
app.config["RATELIMIT_HEADERS_ENABLED"] = True

limiter.init_app(app)

register_blueprints(app)


def register_error_handlers(target_app):
    """Daftarkan handler CSRF dan HTTP 500 dengan pencatatan log aman."""

    def _sanitize_csrf_log_path(path):
        if path and path.startswith("/reset-password/"):
            return "/reset-password/<redacted>"
        if path and path.startswith("/verify-activation/"):
            return "/verify-activation/<redacted>"
        return path

    @target_app.errorhandler(CSRFError)
    def handle_csrf_error(error):
        current_app.logger.warning(
            "CSRF VALIDATION FAILED: path=%s, user_id=%s, IP=%s, reason=%s",
            _sanitize_csrf_log_path(request.path),
            session.get("user_id"),
            request.remote_addr,
            getattr(error, "description", None) or "unknown",
        )
        return (
            "Permintaan tidak valid (CSRF token tidak cocok atau kedaluwarsa).",
            400
        )

    _rate_limit_targets = {
        "customer.checkout": (
            "customer.checkout",
            "Kembali ke Halaman Checkout",
        ),
        "customer.upload_profile_photo": (
            "customer.profile",
            "Kembali ke Profil Saya",
        ),
    }

    def _wants_json_429():
        return (
            request.path.endswith("/midtrans/token")
            or request.path.endswith("/midtrans/status")
            or request.is_json
            or request.headers.get("X-Requested-With") == "XMLHttpRequest"
            or (
                request.accept_mimetypes["application/json"]
                > request.accept_mimetypes["text/html"]
            )
        )

    @target_app.errorhandler(429)
    def handle_rate_limit_error(error):
        current_app.logger.warning(
            "RATE LIMIT EXCEEDED: endpoint=%s, IP=%s",
            request.endpoint,
            request.remote_addr,
        )
        if _wants_json_429():
            if request.path.endswith("/midtrans/token"):
                message = "Terlalu banyak permintaan pembuatan sesi pembayaran. Silakan tunggu sebentar."
                return jsonify({"error": message}), 429
            if request.path.endswith("/midtrans/status"):
                message = "Terlalu banyak permintaan pemeriksaan status pembayaran. Silakan tunggu sebentar."
                return jsonify({"status": "error", "outcome": "rate_limited", "error": message}), 429
            message = "Terlalu banyak percobaan. Silakan coba beberapa saat lagi."
            return jsonify({"error": message}), 429

        target_info = _rate_limit_targets.get(request.endpoint)
        if target_info is not None:
            target_endpoint, back_label = target_info
            return (
                render_template(
                    "rate_limit.html",
                    rate_limit_message="Terlalu banyak percobaan. Silakan coba beberapa saat lagi.",
                    back_url=url_for(target_endpoint),
                    back_label=back_label,
                ),
                429,
            )

        return error.get_response()

    @target_app.errorhandler(500)
    def handle_internal_error(error):
        current_app.logger.exception(
            "INTERNAL SERVER ERROR: path=%s, user_id=%s, IP=%s",
            request.path,
            session.get("user_id"),
            request.remote_addr
        )
        return (
            "Terjadi kesalahan internal pada server. Silakan coba kembali nanti.",
            500
        )


register_error_handlers(app)
register_cli_commands(app)

# ==========================================
# KONFIGURASI LOGGING (MODUL 8 / OWASP A09)
# ==========================================
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s [%(levelname)s] %(message)s',
    datefmt='%Y-%m-%d %H:%M:%S',
    handlers=[logging.StreamHandler(sys.stdout)],
    force=True
)

log_werkzeug = logging.getLogger('werkzeug')
log_werkzeug.setLevel(logging.ERROR)



# Endpoint wajib untuk pengecekan kesehatan server oleh CI/CD (healthcheck.sh)

if __name__ == '__main__':
    app.run(debug=False)