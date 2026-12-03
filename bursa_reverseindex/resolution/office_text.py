import html
import re
import zipfile
from pathlib import Path

ASCII_RUN = re.compile(rb"[\x20-\x7e]{4,}")
UTF16_RUN = re.compile(rb"(?:[\x20-\x7e]\x00){4,}")
XML_TAG = re.compile(r"<[^>]+>")
RTF_CONTROL = re.compile(r"\\[a-zA-Z]+-?\d* ?|\\'[0-9a-fA-F]{2}|[{}]")
OOXML_PARTS = ("word/document.xml", "xl/sharedStrings.xml", "word/header", "ppt/slides/slide")
READ_LIMIT = 8_000_000


def read_head(path: Path, limit: int = READ_LIMIT) -> bytes:
    with open(path, "rb") as handle:
        return handle.read(limit)


def binary_strings(data: bytes) -> str:
    parts = [run.decode("ascii") for run in ASCII_RUN.findall(data)]
    parts.extend(run.decode("utf-16-le") for run in UTF16_RUN.findall(data))
    return "\n".join(parts)


def ooxml_text(path: Path) -> str:
    try:
        with zipfile.ZipFile(path) as archive:
            names = [name for name in archive.namelist() if name.startswith(OOXML_PARTS) and name.endswith(".xml")]
            chunks = [archive.read(name)[:READ_LIMIT].decode("utf-8", "replace") for name in names]
    except (zipfile.BadZipFile, OSError, KeyError):
        return ""
    return html.unescape(XML_TAG.sub(" ", " ".join(chunks)))


def rtf_text(data: bytes) -> str:
    return RTF_CONTROL.sub(" ", data.decode("latin-1"))
