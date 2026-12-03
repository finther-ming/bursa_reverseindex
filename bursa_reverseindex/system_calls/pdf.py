import subprocess
from pathlib import Path

TIMEOUT_SECONDS = 120


def pdf_text(path: Path, first_page: int = 1, last_page: int = 3) -> str:
    command = ["pdftotext", "-f", str(first_page), "-l", str(last_page), "-q", "-enc", "UTF-8", str(path), "-"]
    try:
        run = subprocess.run(command, capture_output=True, timeout=TIMEOUT_SECONDS)
    except (subprocess.TimeoutExpired, OSError):
        return ""
    return run.stdout.decode("utf-8", "replace")


def render_pages(path: Path, out_dir: Path, first_page: int, last_page: int, dpi: int) -> list[Path]:
    prefix = out_dir / "page"
    command = ["pdftoppm", "-r", str(dpi), "-f", str(first_page), "-l", str(last_page), "-png", str(path), str(prefix)]
    try:
        subprocess.run(command, capture_output=True, timeout=TIMEOUT_SECONDS)
    except (subprocess.TimeoutExpired, OSError):
        return []
    return sorted(out_dir.glob("page*.png"))
