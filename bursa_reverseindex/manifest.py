from collections.abc import Iterable, Iterator
from dataclasses import astuple, dataclass, fields
from pathlib import Path

from bursa_reverseindex.tsv import read_rows, write_rows


@dataclass(frozen=True)
class ManifestRow:
    source_relpath: str
    target_relpath: str
    entity: str
    kind: str
    category: str
    year: str
    ann_id: str
    file_id: int
    method: str
    confidence: str


FIELDS = tuple(field.name for field in fields(ManifestRow))


def write_manifest(path: Path, rows: Iterable[ManifestRow]) -> None:
    write_rows(path, FIELDS, (astuple(row) for row in rows))


def read_manifest(path: Path) -> Iterator[ManifestRow]:
    for row in read_rows(path):
        yield ManifestRow(**{**row, "file_id": int(row["file_id"])})
