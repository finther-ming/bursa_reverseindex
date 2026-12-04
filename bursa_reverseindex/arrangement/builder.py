import errno
import os
import shutil
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from bursa_reverseindex.manifest import ManifestRow, read_manifest, write_manifest
from bursa_reverseindex.tsv import write_rows

MANAGED_ROOTS = ("companies", "structured_warrants", "_UNKNOWN_COMPANY")
INDEX_FOLDER = "_index"
README_TEXT = """# Bursa documents arranged by company

Every file here is a hard link to the crawled copy in bursa_source/mirror, so it takes no extra disk space.

    companies/<COMPANY NAME>/<CATEGORY>/<YEAR>/<ann_id>_<file_id>_<original filename>
    structured_warrants/<ISSUER>/<WARRANT CODE>/<CATEGORY>/<YEAR>/...
    _UNKNOWN_COMPANY/<CATEGORY>/<YEAR>/<file_id>_<original filename>

CATEGORY is Bursa's attachment code: DS, GA, FR, GM, EMTS, TEN, LIP, DMP, or _UNCATEGORISED.
YEAR is the Date Announced of the announcement that links the file. A file found by its text takes the year of
the announcements just before and after it when they agree, otherwise "undated".

_index/files.tsv has one row per file with the method and confidence used to name its company:
  exact_link, exact_link_other_type, link_confirmed_by_text   high: the announcement page links to this file
  text_in_time_window, text_anywhere                          medium: company named in the document text
  llm_read                                                    medium: picked by the local LLM, a best guess
  unresolved                                                  the file is under _UNKNOWN_COMPANY
"""


@dataclass
class ArrangeStats:
    linked: int = 0
    copied: int = 0
    unchanged: int = 0
    replaced: int = 0
    removed: int = 0
    missing_source: int = 0

    def summary(self) -> str:
        return (
            f"linked {self.linked}, copied {self.copied}, unchanged {self.unchanged}, replaced {self.replaced}, "
            f"removed stale {self.removed}, missing source {self.missing_source}"
        )


def place(source: Path, target: Path, stats: ArrangeStats) -> None:
    if target.exists():
        if os.path.samefile(source, target):
            stats.unchanged += 1
            return
        target.unlink()
        stats.replaced += 1
    target.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.link(source, target)
        stats.linked += 1
    except OSError as error:
        if error.errno != errno.EXDEV:
            raise
        shutil.copy2(source, target)
        stats.copied += 1


def remove_stale(output_root: Path, expected: set[str]) -> int:
    removed = 0
    for root_name in MANAGED_ROOTS:
        root = output_root / root_name
        if not root.exists():
            continue
        for folder, subfolders, files in os.walk(root, topdown=False):
            for name in files:
                path = os.path.join(folder, name)
                if path not in expected:
                    os.unlink(path)
                    removed += 1
            if folder != str(root) and not os.listdir(folder):
                os.rmdir(folder)
    return removed


def write_index(output_root: Path, rows: list[ManifestRow]) -> None:
    index = output_root / INDEX_FOLDER
    write_manifest(index / "files.tsv", rows)
    entities = Counter((row.entity, row.kind, row.target_relpath.rsplit("/", 3)[0]) for row in rows if row.entity)
    write_rows(
        index / "entities.tsv",
        ("entity", "kind", "folder", "documents"),
        ((entity, kind, folder, count) for (entity, kind, folder), count in sorted(entities.items())),
    )
    (output_root / "README.md").write_text(README_TEXT, encoding="utf-8")


def arrange(manifest_path: Path, source_root: Path, output_root: Path) -> ArrangeStats:
    rows = list(read_manifest(manifest_path))
    stats = ArrangeStats()
    expected: set[str] = set()
    for row in rows:
        source = source_root / row.source_relpath
        target = output_root / row.target_relpath
        if not source.exists():
            stats.missing_source += 1
            continue
        expected.add(str(target))
        place(source, target, stats)
    stats.removed = remove_stale(output_root, expected)
    write_index(output_root, rows)
    return stats
