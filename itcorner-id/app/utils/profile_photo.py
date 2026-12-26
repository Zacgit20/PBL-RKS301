import os
import uuid
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageOps, UnidentifiedImageError

MAX_PROFILE_IMAGE_BYTES = 2 * 1024 * 1024
MAX_PROFILE_IMAGE_DIMENSION = 4000
MAX_PROFILE_IMAGE_PIXELS = 16_000_000
PROFILE_UPLOAD_PREFIX = "uploads/profiles/"


def get_user_initials(name):
    """Hasilkan inisial 1-2 huruf dari nama pengguna (mis. 'Laila Rezky' -> 'LR')."""
    cleaned = (name or "").strip()
    if not cleaned:
        return "U"
    parts = [part for part in cleaned.split() if part]
    if len(parts) >= 2:
        return f"{parts[0][0]}{parts[-1][0]}".upper()
    return parts[0][0].upper()


def process_profile_image(file, upload_folder):
    """Validasi, bersihkan metadata, dan simpan foto profil sebagai JPEG UUID."""
    if not file or not file.filename:
        raise ValueError("Pilih file gambar terlebih dahulu.")

    image_data = file.read()
    if not image_data:
        raise ValueError("File gambar kosong.")

    if len(image_data) > MAX_PROFILE_IMAGE_BYTES:
        raise ValueError("Ukuran foto profil maksimal 2 MB.")

    try:
        image = Image.open(BytesIO(image_data), formats=("JPEG", "PNG", "WEBP"))

        # Periksa batas piksel dan dimensi sebelum decoding penuh / verify().
        if image.width * image.height > MAX_PROFILE_IMAGE_PIXELS:
            raise ValueError("Jumlah piksel gambar maksimal 16 juta.")

        if (
            image.width > MAX_PROFILE_IMAGE_DIMENSION
            or image.height > MAX_PROFILE_IMAGE_DIMENSION
        ):
            raise ValueError("Dimensi gambar maksimal 4000 x 4000 piksel.")

        image.verify()

        image = Image.open(BytesIO(image_data), formats=("JPEG", "PNG", "WEBP"))
        if image.format not in ("JPEG", "PNG", "WEBP"):
            raise ValueError("Format gambar harus JPG, PNG, atau WebP.")

        image = ImageOps.exif_transpose(image).convert("RGB")

        os.makedirs(upload_folder, exist_ok=True)
        filename = f"{uuid.uuid4().hex}.jpg"
        upload_path = os.path.join(upload_folder, filename)
        image.save(upload_path, format="JPEG", quality=85, optimize=True)
        return f"{PROFILE_UPLOAD_PREFIX}{filename}"
    except ValueError:
        raise
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as error:
        raise ValueError("Gambar tidak valid atau dimensinya terlalu besar.") from error


def delete_profile_image_file(relative_path, upload_folder):
    """Hapus file foto profil lama secara aman hanya di dalam direktori profil."""
    rel = (relative_path or "").strip().replace("\\", "/")
    if not rel.startswith(PROFILE_UPLOAD_PREFIX):
        return False

    filename = rel[len(PROFILE_UPLOAD_PREFIX):]
    if not filename or "/" in filename or "\\" in filename or filename in (".", ".."):
        return False

    base_dir = Path(upload_folder).resolve()
    target = (base_dir / filename).resolve()
    if target.parent != base_dir:
        return False

    if target.is_file():
        target.unlink()
        return True
    return False
