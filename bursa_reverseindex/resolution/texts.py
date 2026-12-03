import hashlib
from pathlib import Path

from bursa_reverseindex.resolution import office_text
from bursa_reverseindex.system_calls import ocr, pdf

MIN_TEXT_CHARS = 200
OCR_PAGES = 2
SNIFF_BYTES = 1024
RETRY_WITH_OCR = frozenset({"pdftotext", "image-skipped"})
IMAGE_MAGIC = (b"\xff\xd8\xff", b"\x89PNG", b"II*\x00", b"MM\x00*", b"GIF8")


def cache_key(relpath: str) -> str:
    return hashlib.sha1(relpath.encode("utf-8")).hexdigest()


def sniff(path: Path) -> str:
    with open(path, "rb") as handle:
        head = handle.read(SNIFF_BYTES)
    if b"%PDF" in head:
        return "pdf"
    if head.startswith(b"\xd0\xcf\x11\xe0"):
        return "ole"
    if head.startswith(b"PK\x03\x04"):
        return "zip"
    if head.startswith(b"{\\rtf"):
        return "rtf"
    if head.startswith(IMAGE_MAGIC):
        return "image"
    return "other"


def is_thin(text: str) -> bool:
    return len(text.strip()) < MIN_TEXT_CHARS


def fresh_text(path: Path, use_ocr: bool) -> tuple[str, str]:
    kind = sniff(path)
    if kind == "pdf":
        text = pdf.pdf_text(path)
        if is_thin(text) and use_ocr:
            return "ocr", ocr.ocr_pdf(path, OCR_PAGES)
        return "pdftotext", text
    if kind == "image":
        return ("ocr", ocr.ocr_image(path)) if use_ocr else ("image-skipped", "")
    if kind == "zip":
        return "office", office_text.ooxml_text(path)
    if kind == "rtf":
        return "office", office_text.rtf_text(office_text.read_head(path))
    return ("office" if kind == "ole" else "raw"), office_text.binary_strings(office_text.read_head(path))


def read_cache(path: Path) -> tuple[str, str] | None:
    if not path.exists():
        return None
    method, _, text = path.read_text(encoding="utf-8", errors="replace").partition("\n")
    return method, text


def extract(path: Path, relpath: str, cache_dir: Path, use_ocr: bool) -> tuple[str, str]:
    key = cache_key(relpath)
    cache_file = cache_dir / key[:2] / f"{key}.txt"
    cached = read_cache(cache_file)
    if cached and not (use_ocr and cached[0] in RETRY_WITH_OCR and is_thin(cached[1])):
        return cached
    method, text = fresh_text(path, use_ocr)
    cache_file.parent.mkdir(parents=True, exist_ok=True)
    cache_file.write_text(method + "\n" + text, encoding="utf-8", errors="replace")
    return method, text
