import sys
import time
from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, replace
from pathlib import Path

from bursa_reverseindex.config import Settings
from bursa_reverseindex.manifest import ManifestRow, write_manifest
from bursa_reverseindex.parallel import process_pool
from bursa_reverseindex.resolution.aliases import alias_hits, learn_aliases
from bursa_reverseindex.resolution.documents import FOLDER_TYPES, Document, read_documents, walk_mirror, write_documents
from bursa_reverseindex.resolution.linking import Evidence, LinkEvidence, LinkIndex, Window
from bursa_reverseindex.resolution.names import WARRANT_WORDS, Entity, classify, core, safe_filename
from bursa_reverseindex.resolution.pages import scan_pages
from bursa_reverseindex.resolution.review_store import accepted_reviews
from bursa_reverseindex.resolution.textmatch import (
    CANDIDATE_RULE,
    GLOBAL_RULE,
    WINDOW_RULE,
    CompanyDictionary,
    Mention,
    pick,
    rank,
)
from bursa_reverseindex.resolution.texts import extract
from bursa_reverseindex.resolution.years import YearLookup, calibrate
from bursa_reverseindex.tsv import read_rows, write_rows

WINDOW_MARGIN = 3000
WINDOW_MAX_SPAN = 60000
UNKNOWN_ROOT = "_UNKNOWN_COMPANY"
UNCATEGORISED = "_UNCATEGORISED"
UNDATED = "undated"
PROGRESS_EVERY = 2000
PAGE_HEADER = ("ann_id", "company", "page_year", "stamp_year")
LINK_HEADER = ("ann_id", "attachment_id", "attachment_type", "filename_key")
NOT_ISSUER_ENDINGS = ("INVESTMENT BANK",)
LLM_READ = "llm_read"
LLM_CONFIRMED = "id_and_type_confirmed_by_llm"


def log(message: str) -> None:
    print(time.strftime("%H:%M:%S ") + message, file=sys.stderr, flush=True)


def searchable_company(key: str, entity: Entity) -> bool:
    return (
        entity.kind == "company"
        and "BURSA" not in key.split()
        and not WARRANT_WORDS.search(key)
        and not key.endswith(NOT_ISSUER_ENDINGS)
    )


def build_index(settings: Settings) -> str:
    settings.work.mkdir(parents=True, exist_ok=True)
    page_rows, link_rows, samples = [], [], []
    for page in scan_pages(settings.html, settings.workers):
        page_rows.append((page.ann_id, page.company or "", page.year or "", page.stamp_year or ""))
        link_rows.extend(
            (page.ann_id, link.attachment_id, link.attachment_type, link.filename_key) for link in page.links
        )
        if page.year:
            samples.append((page.ann_id, page.year))
    page_rows.sort(key=lambda row: row[0])
    write_rows(settings.pages_tsv, PAGE_HEADER, page_rows)
    write_rows(settings.links_tsv, LINK_HEADER, link_rows)
    calibration = calibrate(samples)
    write_rows(settings.years_tsv, ("bucket", "year"), sorted(calibration.items()))
    log(f"pages {len(page_rows)}, links {len(link_rows)}")
    documents = walk_mirror(settings.mirror, settings.workers)
    write_documents(settings.documents_tsv, documents)
    named = sum(1 for row in page_rows if row[1])
    return f"pages {len(page_rows)} (named {named}), links {len(link_rows)}, documents {len(documents)}"


@dataclass(frozen=True)
class Resolution:
    core: str | None
    ann_id: int | None
    attachment_type: str | None
    method: str
    confidence: str
    window: Window | None = None


@dataclass(frozen=True)
class TextEvidence:
    method: str
    length: int
    mentions: dict[str, Mention]


class Context:
    def __init__(self, settings: Settings):
        self.company_by_ann: dict[int, str] = {}
        self.stamp_years: dict[int, int] = {}
        self.page_years: dict[int, int] = {}
        self.page_count = 0
        for row in read_rows(settings.pages_tsv):
            self.page_count += 1
            ann_id = int(row["ann_id"])
            if row["company"]:
                self.company_by_ann[ann_id] = row["company"]
            if row["stamp_year"]:
                self.stamp_years[ann_id] = int(row["stamp_year"])
            if row["page_year"]:
                self.page_years[ann_id] = int(row["page_year"])
        core_of_name: dict[str, str] = {}
        self.core_by_ann: dict[int, str] = {}
        names_by_core: dict[str, Counter] = defaultdict(Counter)
        for ann_id, name in self.company_by_ann.items():
            if name not in core_of_name:
                core_of_name[name] = core(name)
            key = core_of_name[name]
            if key:
                self.core_by_ann[ann_id] = key
                names_by_core[key][name] += 1
        self.canonical = {key: names.most_common(1)[0][0] for key, names in names_by_core.items()}
        self.entities: dict[str, Entity] = {key: classify(name) for key, name in self.canonical.items()}
        company_cores = [key for key, entity in self.entities.items() if searchable_company(key, entity)]
        self.dictionary = CompanyDictionary(company_cores)
        company_set = frozenset(company_cores)
        self.company_anns = sorted(a for a, key in self.core_by_ann.items() if key in company_set)
        self.company_ann_cores = [self.core_by_ann[a] for a in self.company_anns]
        self.index = LinkIndex()
        for row in read_rows(settings.links_tsv):
            self.index.add_link(
                int(row["ann_id"]), int(row["attachment_id"]), row["attachment_type"], row["filename_key"]
            )
        if settings.ann_to_file.exists():
            for row in read_rows(settings.ann_to_file):
                if row.get("file_id", "").isdigit() and row.get("ann_id", "").isdigit():
                    self.index.add_listing(int(row["ann_id"]), int(row["file_id"]), row["category"].upper())
        self.index.finish()
        self.years = YearLookup({int(row["bucket"]): int(row["year"]) for row in read_rows(settings.years_tsv)})
        self.documents: list[Document] = read_documents(settings.documents_tsv)

    def learn_aliases(self, labelled: Iterable[tuple[Document, str]]) -> dict[str, str]:
        cores = self.dictionary.cores
        return learn_aliases((document.filename, key) for document, key in labelled if key in cores)

    def cores_of(self, anns: Iterable[int]) -> set[str]:
        return {self.core_by_ann[a] for a in anns if a in self.core_by_ann}

    def window_cores(self, window: Window, excluded: frozenset[int] = frozenset()) -> frozenset[str]:
        start = bisect_left(self.company_anns, window.low)
        stop = bisect_right(self.company_anns, window.high)
        if not excluded:
            return frozenset(self.company_ann_cores[start:stop])
        return frozenset(
            self.company_ann_cores[i] for i in range(start, stop) if self.company_anns[i] not in excluded
        )

    def ann_year(self, ann_id: int) -> int | None:
        return self.stamp_years.get(ann_id) or self.page_years.get(ann_id) or self.years.year(ann_id)

    def year_of(self, resolution: Resolution) -> int | None:
        if resolution.ann_id is not None:
            return self.ann_year(resolution.ann_id)
        if resolution.window is not None:
            years = {self.ann_year(ann_id) for ann_id in resolution.window.neighbours}
            return years.pop() if len(years) == 1 else None
        return None


def single_core(context: Context, evidence: Evidence | None) -> str | None:
    if evidence is None:
        return None
    cores = context.cores_of(evidence.anns)
    return next(iter(cores)) if len(cores) == 1 else None


def first_ann(context: Context, evidence: Evidence, key: str) -> int:
    return min(a for a in evidence.anns if context.core_by_ann.get(a) == key)


def trusts_folder(document: Document) -> bool:
    return document.folder in FOLDER_TYPES and not document.masked


def link_resolution(
    context: Context, document: Document, evidence: LinkEvidence
) -> tuple[Resolution | None, dict[str, tuple[int, str]]]:
    same = single_core(context, evidence.same_type)
    if same:
        found = evidence.same_type
        return Resolution(same, first_ann(context, found, same), found.attachment_type, "exact_link", "high"), {}
    other = single_core(context, evidence.other_type)
    listing = context.cores_of(evidence.listing.anns) if evidence.listing else set()
    if other and (not listing or listing == {other} or not trusts_folder(document)):
        found = evidence.other_type
        resolution = Resolution(
            other, first_ann(context, found, other), found.attachment_type, "exact_link_other_type", "high"
        )
        return resolution, {}
    candidates: dict[str, tuple[int, str]] = {}
    for found in (evidence.same_type, evidence.other_type, evidence.listing):
        if found is None:
            continue
        for ann_id in sorted(found.anns):
            key = context.core_by_ann.get(ann_id)
            if key and key not in candidates:
                candidates[key] = (ann_id, found.attachment_type)
    return None, candidates


def text_pick(
    context: Context,
    document: Document,
    attachment_type: str | None,
    mentions: dict[str, Mention],
    aliases: dict[str, str],
    excluded: frozenset[int] = frozenset(),
) -> tuple[str | None, str, Window | None]:
    filename_hits = context.dictionary.filename_matches(document.filename)
    hits = alias_hits(document.filename, aliases)
    window = None
    if attachment_type:
        window = context.index.window(attachment_type, document.file_id, WINDOW_MARGIN, WINDOW_MAX_SPAN, excluded)
    if window:
        allowed = context.window_cores(window, excluded)
        chosen = pick(rank(mentions, filename_hits, allowed, hits), WINDOW_RULE)
        if chosen:
            return chosen, "text_in_time_window", window
    chosen = pick(rank(mentions, filename_hits, None, hits), GLOBAL_RULE)
    if chosen:
        return chosen, "text_anywhere", window
    return None, "unresolved", window


def text_resolution(
    context: Context,
    document: Document,
    candidates: dict[str, tuple[int, str]],
    evidence: TextEvidence | None,
    aliases: dict[str, str],
) -> Resolution:
    mentions = evidence.mentions if evidence else {}
    if candidates:
        filename_hits = context.dictionary.filename_matches(document.filename)
        hits = alias_hits(document.filename, aliases)
        chosen = pick(rank(mentions, filename_hits, frozenset(candidates), hits), CANDIDATE_RULE)
        if chosen:
            ann_id, attachment_type = candidates[chosen]
            return Resolution(chosen, ann_id, attachment_type, "link_confirmed_by_text", "high")
        if len(candidates) == 1:
            only = next(iter(candidates))
            ann_id, attachment_type = candidates[only]
            rival = pick(rank(mentions, filename_hits, None, hits), GLOBAL_RULE)
            confidence = "low" if rival and rival != only else "medium"
            return Resolution(only, ann_id, attachment_type, "id_and_type", confidence)
    attachment_type = document.types[0] if document.types else None
    chosen, method, window = text_pick(context, document, attachment_type, mentions, aliases)
    if chosen:
        return Resolution(chosen, None, attachment_type, method, "medium", window)
    return Resolution(None, None, attachment_type, method, "none", window)


TEXT_WORKER: dict[str, object] = {}


def init_text_worker(cores: list[str], cache_dir: str, use_ocr: bool) -> None:
    TEXT_WORKER["dictionary"] = CompanyDictionary(cores)
    TEXT_WORKER["cache_dir"] = Path(cache_dir)
    TEXT_WORKER["use_ocr"] = use_ocr


def text_job(job: tuple[str, str]) -> tuple[str, TextEvidence]:
    path, relpath = job
    try:
        method, text = extract(Path(path), relpath, TEXT_WORKER["cache_dir"], TEXT_WORKER["use_ocr"])
    except OSError:
        return relpath, TextEvidence("error", 0, {})
    return relpath, TextEvidence(method, len(text.strip()), TEXT_WORKER["dictionary"].mentions(text))


def collect_text(
    settings: Settings, context: Context, documents: list[Document], use_ocr: bool
) -> dict[str, TextEvidence]:
    jobs = [(str(settings.mirror / document.relpath), document.relpath) for document in documents]
    found: dict[str, TextEvidence] = {}
    if not jobs:
        return found
    initargs = (sorted(context.dictionary.cores), str(settings.text_cache), use_ocr)
    with process_pool(settings.workers, init_text_worker, initargs) as pool:
        for count, (relpath, evidence) in enumerate(pool.map(text_job, jobs, chunksize=4), 1):
            found[relpath] = evidence
            if count % PROGRESS_EVERY == 0 or count == len(jobs):
                log(f"text {count}/{len(jobs)}")
    return found


def category_for(document: Document, attachment_type: str | None) -> str:
    if attachment_type:
        return attachment_type.removeprefix("EA_")
    return document.folder or UNCATEGORISED


def output_name(document: Document, ann_id: int | None) -> str:
    prefix = f"{ann_id}_{document.file_id}" if ann_id else str(document.file_id)
    return safe_filename(f"{prefix}_{document.filename}")


def unique_target(target: str, used: set[str]) -> str:
    candidate, number = target, 1
    stem, dot, extension = target.rpartition(".")
    while candidate in used:
        number += 1
        candidate = f"{stem}__{number}.{extension}" if dot and "/" not in extension else f"{target}__{number}"
    used.add(candidate)
    return candidate


def manifest_rows(context: Context, decisions: dict[str, Resolution]) -> list[ManifestRow]:
    rows, used = [], set()
    for document in context.documents:
        resolution = decisions[document.relpath]
        entity = context.entities.get(resolution.core) if resolution.core else None
        year = context.year_of(resolution)
        year_part = str(year) if year else UNDATED
        category = category_for(document, resolution.attachment_type)
        folders = entity.folders if entity else (UNKNOWN_ROOT,)
        filename = output_name(document, resolution.ann_id)
        target = unique_target("/".join((*folders, category, year_part, filename)), used)
        rows.append(
            ManifestRow(
                source_relpath=document.relpath,
                target_relpath=target,
                entity=context.canonical.get(resolution.core, "") if resolution.core else "",
                kind=entity.kind if entity else "unknown",
                category=category,
                year=year_part,
                ann_id=str(resolution.ann_id or ""),
                file_id=document.file_id,
                method=resolution.method,
                confidence=resolution.confidence,
            )
        )
    return rows


def percent(part: int, whole: int) -> str:
    return f"{100 * part / whole:5.1f}%" if whole else "  n/a"


def summarize(rows: list[ManifestRow], texts: dict[str, TextEvidence]) -> str:
    total = len(rows)
    placed = sum(1 for row in rows if row.kind != "unknown")
    lines = [f"documents {total}", f"placed under a company or warrant {placed} ({percent(placed, total).strip()})", ""]
    lines.append("by method:")
    for method, count in Counter(row.method for row in rows).most_common():
        lines.append(f"  {method:34s} {count:8d} {percent(count, total)}")
    lines.append("by confidence:")
    for confidence, count in Counter(row.confidence for row in rows).most_common():
        lines.append(f"  {confidence:34s} {count:8d} {percent(count, total)}")
    lines.append("by kind:")
    for kind, count in Counter(row.kind for row in rows).most_common():
        lines.append(f"  {kind:34s} {count:8d} {percent(count, total)}")
    lines.append("text extraction for documents without a definite link:")
    for method, count in Counter(evidence.method for evidence in texts.values()).most_common():
        lines.append(f"  {method:34s} {count:8d}")
    lines.append("still unknown, by category and extension:")
    unknown = Counter((row.category, Path(row.source_relpath).suffix.lower()) for row in rows if row.kind == "unknown")
    for (category, extension), count in unknown.most_common(12):
        lines.append(f"  {category + ' ' + extension:34s} {count:8d}")
    return "\n".join(lines) + "\n"


@dataclass(frozen=True)
class Decided:
    context: Context
    decisions: dict[str, Resolution]
    texts: dict[str, TextEvidence]
    aliases: dict[str, str]
    link_candidates: dict[str, dict[str, tuple[int, str]]]


def decide(settings: Settings, use_ocr: bool) -> Decided:
    log("loading index")
    context = Context(settings)
    log(f"documents {len(context.documents)}, companies in dictionary {len(context.dictionary.cores)}")
    decisions: dict[str, Resolution] = {}
    pending: list[tuple[Document, dict[str, tuple[int, str]]]] = []
    labelled: list[tuple[Document, str]] = []
    for document in context.documents:
        resolution, candidates = link_resolution(context, document, context.index.evidence(document))
        if resolution:
            decisions[document.relpath] = resolution
            if resolution.method == "exact_link":
                labelled.append((document, resolution.core))
        else:
            pending.append((document, candidates))
    aliases = context.learn_aliases(labelled)
    log(f"linked directly {len(decisions)}, need text {len(pending)} (ocr {'on' if use_ocr else 'off'})")
    log(f"filename aliases learned {len(aliases)}")
    texts = collect_text(settings, context, [document for document, _ in pending], use_ocr)
    for document, candidates in pending:
        evidence = texts.get(document.relpath)
        decisions[document.relpath] = text_resolution(context, document, candidates, evidence, aliases)
    link_candidates = {document.relpath: candidates for document, candidates in pending if candidates}
    return Decided(context, decisions, texts, aliases, link_candidates)


def needs_review(resolution: Resolution) -> bool:
    return resolution.method == "unresolved" or resolution.confidence == "low"


def document_window(context: Context, document: Document, attachment_type: str | None) -> Window | None:
    if not attachment_type:
        return None
    return context.index.window(attachment_type, document.file_id, WINDOW_MARGIN, WINDOW_MAX_SPAN)


def apply_reviews(context: Context, decisions: dict[str, Resolution], reviews: dict[str, str]) -> int:
    applied = 0
    for document in context.documents:
        resolution = decisions[document.relpath]
        chosen = reviews.get(document.relpath)
        if not chosen or chosen not in context.dictionary.cores or not needs_review(resolution):
            continue
        if chosen == resolution.core:
            decisions[document.relpath] = replace(resolution, method=LLM_CONFIRMED, confidence="medium")
        else:
            window = resolution.window or document_window(context, document, resolution.attachment_type)
            attachment_type = resolution.attachment_type
            decisions[document.relpath] = Resolution(chosen, None, attachment_type, LLM_READ, "medium", window)
        applied += 1
    return applied


def resolve(settings: Settings, use_ocr: bool) -> str:
    decided = decide(settings, use_ocr)
    reviews = accepted_reviews(settings.review_tsv)
    applied = apply_reviews(decided.context, decided.decisions, reviews)
    log(f"LLM reviews applied {applied} (accepted on file {len(reviews)})")
    rows = manifest_rows(decided.context, decided.decisions)
    write_manifest(settings.manifest_tsv, rows)
    report = summarize(rows, decided.texts)
    settings.resolve_report.write_text(report, encoding="utf-8")
    return report
