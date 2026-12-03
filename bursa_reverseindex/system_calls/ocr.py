import os
import tempfile
from pathlib import Path

from bursa_reverseindex.system_calls.pdf import render_pages

RENDER_DPI = 200
ENGINE: dict[str, object] = {}


def load_engine():
    if "engine" not in ENGINE:
        os.environ.setdefault("OMP_NUM_THREADS", "1")
        try:
            from rapidocr import RapidOCR
        except ImportError:
            from rapidocr_onnxruntime import RapidOCR
        ENGINE["engine"] = RapidOCR()
    return ENGINE["engine"]


def available() -> bool:
    try:
        load_engine()
    except Exception:
        return False
    return True


def lines_from(output) -> list[str]:
    texts = getattr(output, "txts", None)
    if texts is not None:
        return [str(text) for text in texts]
    result = output[0] if isinstance(output, tuple) else output
    return [str(item[1]) for item in result or []]


def ocr_image(path: Path) -> str:
    try:
        output = load_engine()(str(path))
    except Exception:
        return ""
    return "\n".join(lines_from(output))


def ocr_pdf(path: Path, pages: int = 2) -> str:
    with tempfile.TemporaryDirectory(prefix="bursa_ocr_") as folder:
        images = render_pages(path, Path(folder), 1, pages, RENDER_DPI)
        return "\n".join(ocr_image(image) for image in images)
