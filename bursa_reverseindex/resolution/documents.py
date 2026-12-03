import os
import re
from dataclasses import dataclass
from functools import partial
from pathlib import Path

from bursa_reverseindex.parallel import process_pool
from bursa_reverseindex.tsv import read_rows, write_rows

FOLDER_TYPES = {"DS": "EA_DS", "GA": "EA_GA", "FR": "EA_FR", "GM": "EA_GM", "EMTS": "EA_EMTS", "TEN": "EA_TEN"}
FILENAME_TYPE = re.compile(r"_(EA_[A-Z]+)_ATTACHMENTS?\b", re.I)
MASK_MARKER = ".mask-placed"
HEADER = ("relpath", "file_id", "folder", "types", "filename", "size", "masked")


@dataclass(frozen=True)
class Document:
    relpath: str
    file_id: int
    folder: str
    types: tuple[str, ...]
    filename: str
    size: int
    masked: bool

    @property
    def extension(self) -> str:
        return os.path.splitext(self.filename)[1].lower()


def types_for(folders: list[str], filename: str) -> tuple[str, ...]:
    types = tuple(FOLDER_TYPES[name] for name in reversed(folders) if name in FOLDER_TYPES)
    if types:
        return types
    found = FILENAME_TYPE.search(filename)
    return (found.group(1).upper(),) if found else ()


def scan_range(mirror_root: str, range_folder: str) -> list[Document]:
    found = []
    with os.scandir(range_folder) as entries:
        id_folders = [entry for entry in entries if entry.is_dir() and entry.name.isdigit()]
    for id_folder in id_folders:
        masked = os.path.exists(os.path.join(id_folder.path, MASK_MARKER))
        for root, _, files in os.walk(id_folder.path):
            for name in files:
                if name.startswith("."):
                    continue
                full = os.path.join(root, name)
                relpath = os.path.relpath(full, mirror_root).replace(os.sep, "/")
                parts = relpath.split("/")
                folders = parts[2:-1]
                found.append(
                    Document(
                        relpath=relpath,
                        file_id=int(id_folder.name),
                        folder=folders[0] if folders else "",
                        types=types_for(folders, name),
                        filename=name,
                        size=os.path.getsize(full),
                        masked=masked,
                    )
                )
    return found


def walk_mirror(mirror_root: Path, workers: int) -> list[Document]:
    with os.scandir(mirror_root) as entries:
        ranges = sorted(entry.path for entry in entries if entry.is_dir() and not entry.name.startswith("_"))
    documents = []
    with process_pool(workers) as pool:
        for chunk in pool.map(partial(scan_range, str(mirror_root)), ranges):
            documents.extend(chunk)
    documents.sort(key=lambda document: document.relpath)
    return documents


def write_documents(path: Path, documents: list[Document]) -> None:
    rows = (
        (d.relpath, d.file_id, d.folder, ",".join(d.types), d.filename, d.size, int(d.masked)) for d in documents
    )
    write_rows(path, HEADER, rows)


def read_documents(path: Path) -> list[Document]:
    return [
        Document(
            relpath=row["relpath"],
            file_id=int(row["file_id"]),
            folder=row["folder"],
            types=tuple(t for t in row["types"].split(",") if t),
            filename=row["filename"],
            size=int(row["size"]),
            masked=row["masked"] == "1",
        )
        for row in read_rows(path)
    ]
