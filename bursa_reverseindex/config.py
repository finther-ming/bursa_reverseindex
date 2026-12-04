import os
from dataclasses import dataclass
from pathlib import Path

DEFAULT_SOURCE = Path("/mnt/SSD2/finther_ming/bursa_source")
DEFAULT_WORK = Path("/mnt/SSD2/finther_ming/bursa_work")
DEFAULT_OUTPUT = Path("/mnt/SSD2/finther_ming/bursa_rawfiles")
DEFAULT_REMOTE = "finther_ming@192.168.100.129"
REMOTE_MIRROR = "/mnt/secstorage/bursa-mirror/"
REMOTE_HTML = "/mnt/secstorage/bursa-html-full/"
DEFAULT_LLM_ENDPOINT = "http://localhost:8090/v1"
DEFAULT_LLM_MODEL = "Qwen/Qwen3-Next-80B-A3B-Instruct-FP8"
REMOTE_HANDOVER_ITEMS = (
    "/mnt/secstorage/amirul_crawler/handover/INDEX",
    "/mnt/secstorage/amirul_crawler/handover/TO_IJAN",
    "/mnt/secstorage/amirul_crawler/handover/README.md",
)


def default_workers() -> int:
    return max(1, (os.cpu_count() or 2) // 2)


@dataclass(frozen=True)
class Settings:
    source: Path = DEFAULT_SOURCE
    work: Path = DEFAULT_WORK
    output: Path = DEFAULT_OUTPUT
    workers: int = 8

    @property
    def mirror(self) -> Path:
        return self.source / "mirror"

    @property
    def html(self) -> Path:
        return self.source / "html"

    @property
    def handover(self) -> Path:
        return self.source / "handover"

    @property
    def ann_to_file(self) -> Path:
        return self.handover / "INDEX" / "ann_to_file.tsv"

    @property
    def pages_tsv(self) -> Path:
        return self.work / "pages.tsv"

    @property
    def links_tsv(self) -> Path:
        return self.work / "links.tsv"

    @property
    def years_tsv(self) -> Path:
        return self.work / "years.tsv"

    @property
    def documents_tsv(self) -> Path:
        return self.work / "documents.tsv"

    @property
    def manifest_tsv(self) -> Path:
        return self.work / "manifest.tsv"

    @property
    def text_cache(self) -> Path:
        return self.work / "text"

    @property
    def resolve_report(self) -> Path:
        return self.work / "resolve_report.txt"

    @property
    def validation_report(self) -> Path:
        return self.work / "validation_report.txt"

    @property
    def review_tsv(self) -> Path:
        return self.work / "llm_review.tsv"

    @property
    def review_report(self) -> Path:
        return self.work / "review_report.txt"

    @property
    def review_validation_tsv(self) -> Path:
        return self.work / "llm_review_validation.tsv"

    @property
    def review_validation_report(self) -> Path:
        return self.work / "review_validation_report.txt"
