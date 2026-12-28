from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

try:
    WIB_TZ = ZoneInfo("Asia/Jakarta")
except ZoneInfoNotFoundError:
    WIB_TZ = timezone(timedelta(hours=7))


def format_rupiah(amount):
    return f"Rp{amount:,.0f}".replace(',', '.')


def format_wib_datetime(dt, fmt="%d %b %Y, %H:%M"):
    """Konversi datetime UTC (naive/aware) ke format tampilan WIB (Asia/Jakarta)."""
    if dt is None:
        return "-"
    utc_dt = (
        dt.replace(tzinfo=timezone.utc)
        if dt.tzinfo is None
        else dt.astimezone(timezone.utc)
    )
    return f"{utc_dt.astimezone(WIB_TZ).strftime(fmt)} WIB"

def get_current_date_indo():
    bulan_indo = [
        "Januari", "Februari", "Maret",
        "April", "Mei", "Juni",
        "Juli", "Agustus", "September",
        "Oktober", "November", "Desember"
    ]

    now = datetime.now()

    return f"{now.day} {bulan_indo[now.month - 1]} {now.year}"


def escape_ilike_pattern(value):
    """Escape karakter wildcard SQL LIKE (\\, %, _) dan bentuk pola substring."""
    escaped = (
        value
        .replace("\\", "\\\\")
        .replace("%", "\\%")
        .replace("_", "\\_")
    )
    return f"%{escaped}%"