import io
import os

from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils.translation import gettext_lazy as _
from PIL import Image, ImageOps

MAX_UPLOAD_BYTES = 5 * 1024 * 1024
MAX_REQUEST_IMAGES = 5
IMAGE_COMPRESSION_MIN_BYTES = 50_000

ALLOWED_RASTER_EXTENSIONS = {".jpg", ".jpeg", ".png", ".gif", ".webp"}
ALLOWED_DOC_EXTENSIONS = ALLOWED_RASTER_EXTENSIONS | {".pdf", ".txt"}
SAFE_INLINE_IMAGE_TYPES = {
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".gif": "image/gif",
    ".webp": "image/webp",
}


def file_extension(name):
    return os.path.splitext(os.path.basename(str(name or "")))[1].lower()


def file_size(file_obj):
    try:
        return int(getattr(file_obj, "size", 0) or 0)
    except (OSError, ValueError, TypeError):
        return 0


def validate_upload_file(file_obj, *, allowed_extensions=ALLOWED_RASTER_EXTENSIONS, max_bytes=MAX_UPLOAD_BYTES, label=""):
    if file_obj is None:
        return None
    size = file_size(file_obj)
    if size > max_bytes:
        raise ValidationError(_("حجم الملف كبير جداً (الحد الأقصى 5 ميجابايت)."))
    ext = file_extension(getattr(file_obj, "name", ""))
    if ext not in allowed_extensions:
        if ext in ALLOWED_DOC_EXTENSIONS and ext in {".pdf", ".txt"}:
            raise ValidationError(_("يُسمح فقط بصور JPG أو PNG أو WebP أو GIF."))
        raise ValidationError(_("نوع الملف غير مسموح لأسباب أمنية. يُرجى رفع صورة صالحة."))
    return file_obj


def _has_alpha(img):
    return img.mode in ("RGBA", "LA") or (img.mode == "P" and "transparency" in img.info)


def compress_image(file_obj, *, max_side=1600, quality=82, min_bytes=IMAGE_COMPRESSION_MIN_BYTES):
    if file_obj is None:
        return None
    if file_extension(getattr(file_obj, "name", "")) not in ALLOWED_RASTER_EXTENSIONS:
        return file_obj
    if file_size(file_obj) < min_bytes:
        if hasattr(file_obj, "seek"):
            try:
                file_obj.seek(0)
            except (OSError, ValueError):
                pass
        return file_obj

    if hasattr(file_obj, "seek"):
        try:
            file_obj.seek(0)
        except (OSError, ValueError):
            pass

    try:
        with Image.open(file_obj) as opened:
            img = ImageOps.exif_transpose(opened)
            img.load()
            if _has_alpha(img):
                out = img.convert("RGBA")
                buffer = io.BytesIO()
                out.thumbnail((max_side, max_side), Image.Resampling.LANCZOS)
                out.save(buffer, format="PNG", optimize=True)
                suffix, content_type = ".png", "image/png"
            else:
                out = img.convert("RGB")
                buffer = io.BytesIO()
                out.thumbnail((max_side, max_side), Image.Resampling.LANCZOS)
                out.save(buffer, format="JPEG", quality=quality, optimize=True, progressive=True)
                suffix, content_type = ".jpg", "image/jpeg"
            data = buffer.getvalue()
    except Exception:
        if hasattr(file_obj, "seek"):
            try:
                file_obj.seek(0)
            except (OSError, ValueError):
                pass
        return file_obj

    base = os.path.splitext(os.path.basename(str(getattr(file_obj, "name", "") or "image")))[0][:80] or "image"
    cleaned_base = "".join(ch for ch in base if ch.isalnum() or ch in ("-", "_")) or "image"
    new_name = f"{cleaned_base}{suffix}"
    return SimpleUploadedFile(new_name, data, content_type=content_type)


def prepare_raster_upload(file_obj, *, max_side=1600, quality=82):
    validate_upload_file(file_obj, allowed_extensions=ALLOWED_RASTER_EXTENSIONS)
    return compress_image(file_obj, max_side=max_side, quality=quality)


def prepare_verification_doc(file_obj):
    if file_obj is None:
        return None
    validate_upload_file(file_obj, allowed_extensions=ALLOWED_DOC_EXTENSIONS)
    return compress_image(file_obj, max_side=2000, quality=85)
