import html
import os
import re
from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import parse_qs

from bursa_reverseindex.parallel import process_pool

COMPANY_CELL = re.compile(r"<td[^>]*class=[\"']company_name[\"'][^>]*>\s*([^<]+?)\s*</td>", re.I)
AFTER_TITLE = re.compile(
    r"</h3>\s*<table[^>]*>\s*(?:<tbody[^>]*>\s*)?<tr[^>]*>\s*<td[^>]*>\s*([^<]+?)\s*</td>", re.I
)
FIRST_CELL = re.compile(
    r"<table[^>]*>\s*(?:<tbody[^>]*>\s*)?<tr[^>]*>\s*<td[^>]*>\s*([^<]+?)\s*</td>\s*</tr>", re.I
)
DOWNLOAD_LINK = re.compile(
    r"href=[\"']([^\"']*?/FileAccess/apbursaweb/download/?\?[^\"']+)[\"'][^>]*>(.*?)</a>", re.I | re.S
)
TAG = re.compile(r"<[^>]+>")
NOT_KEY = re.compile(r"[^a-z0-9]")
DATE_IN_WORDS = re.compile(
    r"\b\d{1,2}(?:st|nd|rd|th)?[\s-]+(?:JAN|FEB|MAR|APR|MAY|JUN|JUL|AUG|SEP|OCT|NOV|DEC)[A-Z]*[\s,-]+((?:19|20)\d{2})\b",
    re.I,
)
DATE_WITH_SLASHES = re.compile(r"\b\d{1,2}/\d{1,2}/((?:19|20)\d{2})\b")
TIMESTAMP = re.compile(r"\b\d{2}/\d{2}/((?:19|20)\d{2}) \d{2}:\d{2}:\d{2} [AP]M\b")
DATE_ANNOUNCED = re.compile(
    r"Date\s+Announced\s*</td>\s*<td[^>]*>\s*(?:<[^>]+>\s*)*"
    r"\d{1,2}[\s/-]+(?:[A-Z]{3,9}|\d{1,2})[\s/-]+((?:19|20)\d{2})\b",
    re.I,
)
FIELD_LABELS = {"TYPE", "NAME", "SUBJECT", "NO", "DATE", "CONTENTS", "REMARKS", "DESCRIPTION"}


@dataclass(frozen=True, order=True)
class PageLink:
    attachment_id: int
    attachment_type: str
    filename_key: str


@dataclass(frozen=True)
class Page:
    ann_id: int
    company: str | None
    year: int | None
    stamp_year: int | None
    links: tuple[PageLink, ...]


def filename_key(name: str) -> str:
    return NOT_KEY.sub("", html.unescape(name).lower())


def attachment_type(name: str) -> str:
    upper = name.strip().upper()
    for suffix in ("_ATTACHMENTS", "_ATTACHMENT"):
        if upper.endswith(suffix):
            return upper[: -len(suffix)]
    return upper


def clean_cell(value: str) -> str:
    return " ".join(html.unescape(value).split())


def looks_like_entity(value: str) -> bool:
    return len(value) >= 3 and value == value.upper() and value.strip(" :") not in FIELD_LABELS


def find_company(text: str) -> str | None:
    for pattern in (COMPANY_CELL, AFTER_TITLE):
        found = pattern.search(text)
        if found:
            return clean_cell(found.group(1)) or None
    found = FIRST_CELL.search(text)
    if found and looks_like_entity(clean_cell(found.group(1))):
        return clean_cell(found.group(1))
    return None


def find_links(text: str) -> tuple[PageLink, ...]:
    links = set()
    for href, label in DOWNLOAD_LINK.findall(text):
        query = parse_qs(html.unescape(href).split("?", 1)[1])
        ids, names = query.get("id"), query.get("name")
        if ids and names and ids[0].strip().isdigit():
            key = filename_key(TAG.sub(" ", label))
            links.add(PageLink(int(ids[0]), attachment_type(names[0]), key))
    return tuple(sorted(links))


def page_year(text: str) -> int | None:
    years = Counter(int(y) for y in DATE_IN_WORDS.findall(text))
    years.update(int(y) for y in DATE_WITH_SLASHES.findall(text))
    if not years:
        return None
    top = max(years.values())
    return max(year for year, count in years.items() if count == top)


def stamp_year(text: str) -> int | None:
    for pattern in (DATE_ANNOUNCED, TIMESTAMP):
        found = pattern.search(text)
        if found:
            return int(found.group(1))
    return None


def parse_page(ann_id: int, text: str) -> Page:
    return Page(ann_id, find_company(text), page_year(text), stamp_year(text), find_links(text))


def scan_bucket(folder: str) -> list[Page]:
    pages = []
    with os.scandir(folder) as entries:
        for entry in entries:
            stem, _, extension = entry.name.partition(".")
            if extension != "html" or not stem.isdigit():
                continue
            with open(entry.path, "rb") as handle:
                text = handle.read().decode("utf-8", "replace")
            pages.append(parse_page(int(stem), text))
    return pages


def scan_pages(html_root: Path, workers: int) -> Iterator[Page]:
    with os.scandir(html_root) as entries:
        buckets = sorted(entry.path for entry in entries if entry.is_dir())
    with process_pool(workers) as pool:
        for pages in pool.map(scan_bucket, buckets, chunksize=4):
            yield from pages
