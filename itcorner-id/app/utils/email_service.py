import logging
from flask import current_app, url_for
from flask_mail import Message

from app.extensions import mail


def send_email_safe(subject, recipients, body, log_context="EMAIL"):
    """Kirim email via Flask-Mail secara aman tanpa menggagalkan transaksi caller."""
    if not current_app.config.get("MAIL_SERVER"):
        logging.warning(
            "%s SKIPPED: MAIL_SERVER belum dikonfigurasi.",
            log_context,
        )
        return False

    try:
        message = Message(
            subject=subject,
            recipients=recipients,
            body=body,
        )
        mail.send(message)
        logging.info("%s SENT", log_context)
        return True
    except Exception as exc:
        logging.warning(
            "%s FAILED (%s)",
            log_context,
            type(exc).__name__,
        )
        return False


def send_registration_email(user):
    """Kirim email pemberitahuan registrasi akun berhasil ke pengguna baru."""
    login_url = url_for("auth.login", _external=True)
    subject = "Selamat Datang di ITCorner.id - Registrasi Berhasil"
    body = (
        f"Halo {user.name},\n\n"
        "Terima kasih telah mendaftar di ITCorner.id.\n"
        "Akun Anda telah berhasil dibuat dan siap digunakan.\n\n"
        f"Silakan masuk melalui tautan berikut:\n{login_url}\n\n"
        "Jika Anda tidak merasa mendaftar, silakan abaikan email ini."
    )
    return send_email_safe(
        subject=subject,
        recipients=[user.email],
        body=body,
        log_context=f"REGISTER EMAIL user_id={user.id}",
    )
