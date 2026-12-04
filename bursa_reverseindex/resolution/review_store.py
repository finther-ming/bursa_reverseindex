import csv
from dataclasses import astuple, dataclass, fields
from pathlib import Path

from bursa_reverseindex.tsv import read_rows

PROMPT_VERSION = "1"
ACCEPTED = "accepted"


@dataclass(frozen=True)
class ReviewRecord:
    relpath: str
    version: str
    model: str
    verdict: str
    core: str
    answer: str
    confidence: str
    evidence: str


FIELDS = tuple(field.name for field in fields(ReviewRecord))


def append_record(path: Path, record: ReviewRecord) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fresh = not path.exists()
    with open(path, "a", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle, delimiter="\t", lineterminator="\n")
        if fresh:
            writer.writerow(FIELDS)
        writer.writerow(astuple(record))


def read_records(path: Path) -> list[ReviewRecord]:
    if not path.exists():
        return []
    records = []
    for row in read_rows(path):
        record = ReviewRecord(**{name: row.get(name) or "" for name in FIELDS})
        if record.version == PROMPT_VERSION and record.relpath:
            records.append(record)
    return records


def accepted_reviews(path: Path) -> dict[str, str]:
    return {record.relpath: record.core for record in read_records(path) if record.verdict == ACCEPTED and record.core}
