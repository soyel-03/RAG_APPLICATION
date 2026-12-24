import io
import os
import shutil
from PIL import Image
import pytesseract

from app.config import get_settings
from app.utils.logging import get_logger

logger = get_logger(__name__)


def _configure_tesseract() -> None:
    settings = get_settings()
    if settings.TESSERACT_CMD:
        pytesseract.pytesseract.tesseract_cmd = settings.TESSERACT_CMD
        return
    default_win = r"C:\Program Files\Tesseract-OCR\tesseract.exe"
    if os.name == "nt" and os.path.exists(default_win):
        pytesseract.pytesseract.tesseract_cmd = default_win


def is_tesseract_available() -> bool:
    _configure_tesseract()
    cmd = pytesseract.pytesseract.tesseract_cmd or "tesseract"
    return shutil.which(cmd) is not None or os.path.exists(cmd)


def extract_text_from_image_bytes(image_bytes: bytes) -> str:
    """Run Tesseract OCR on raw image bytes."""
    _configure_tesseract()
    try:
        image = Image.open(io.BytesIO(image_bytes))
        if image.mode not in ("RGB", "L"):
            image = image.convert("RGB")
        text = pytesseract.image_to_string(image)
        return text.strip()
    except pytesseract.TesseractNotFoundError as exc:
        logger.warning("Tesseract OCR binary not found on system.")
        raise RuntimeError(
            "Tesseract OCR is not installed or not in PATH. Install Tesseract OCR to process scanned documents/images."
        ) from exc
    except Exception as exc:
        logger.error("OCR extraction failed: %s", exc)
        raise RuntimeError(f"OCR extraction failed: {exc}") from exc
