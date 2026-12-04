import json
import random
import time
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass
from pathlib import Path

from bursa_reverseindex.config import Settings
from bursa_reverseindex.resolution.aliases import alias_hits, aliased_companies
from bursa_reverseindex.resolution.documents import Document
from bursa_reverseindex.resolution.names import compact, normalize
from bursa_reverseindex.resolution.pipeline import (
    WINDOW_MARGIN,
    WINDOW_MAX_SPAN,
    Context,
    collect_text,
    decide,
    log,
    needs_review,
    percent,
    text_pick,
)
from bursa_reverseindex.resolution.review_store import (
    ACCEPTED,
    PROMPT_VERSION,
    ReviewRecord,
    append_record,
    read_records,
)
from bursa_reverseindex.resolution.textmatch import Mention, rank
from bursa_reverseindex.resolution.texts import extract
from bursa_reverseindex.resolution.validate import ground_truth
from bursa_reverseindex.system_calls.llm import LlmUnavailable

Ask = Callable[[list[dict[str, str]], dict], str]

NONE = "NONE"
MAX_CANDIDATES = 12
EXCERPT_CHARS = 6000
EVIDENCE_LIMIT = 200
MIN_QUOTE_CHARS = 4
QUOTE_WORD_SHARE = 0.8
MAX_CONSECUTIVE_FAILURES = 5
PROGRESS_EVERY = 50
DEFAULT_VALIDATION_SAMPLE = 3000
DEFAULT_AGREEMENT_SAMPLE = 100
ACCEPTED_CONFIDENCE = frozenset({"high", "medium"})
CATEGORY_MEANING = {
    "DS": "document submitted to Bursa, often privately: director undertakings, PN21 annexures, "
    "authorised representatives, drafts for review",
    "GA": "attachment to a general announcement",
    "FR": "attachment to a financial results announcement",
    "GM": "general meeting notice, circular or poll result",
    "EMTS": "entitlement or corporate action attachment",
    "TEN": "tender or listing attachment",
}
SYSTEM_PROMPT = (
    "You sort documents filed with Bursa Malaysia. Decide which listed company the document belongs to: the "
    "company that filed it, or whose own affairs it reports. Advisers, principal advisers, investment banks, "
    "underwriters, share registrars, company secretaries, auditors, solicitors, valuers, trustees, deal "
    "counterparties and group companies mentioned in passing are not the owner. Letterheads, signature blocks, "
    "'on behalf of the Board of X' and the subject line are strong signs of the owner. Choose only from the "
    "candidate list. Answer NONE when the owner is not clear or is not in the list. First copy one short exact "
    "quote from the document text or filename that names the owner, then give the company and your confidence."
)


@dataclass(frozen=True)
class Candidate:
    core: str
    name: str
    strong: int
    plain: int
    in_filename: bool
    nearby: bool
    linked: bool

    def describe(self) -> str:
        facts = [f"named {self.strong} times followed by Berhad/Bhd and {self.plain} times without"]
        if self.in_filename:
            facts.append("matches the filename")
        if self.nearby:
            facts.append("made an announcement of the same type around the same time")
        if self.linked:
            facts.append("one of its announcements links an attachment with this id")
        return f"{self.name}: " + "; ".join(facts)


@dataclass(frozen=True)
class Verdict:
    verdict: str
    core: str = ""
    answer: str = ""
    confidence: str = ""
    evidence: str = ""


@dataclass(frozen=True)
class ReviewJob:
    document: Document
    method: str
    text: str
    candidates: list[Candidate]


def one_line(text: str) -> str:
    return " ".join(text.split())


def excerpt(text: str) -> str:
    lines = (one_line(line) for line in text.splitlines())
    return "\n".join(line for line in lines if line)[:EXCERPT_CHARS]


def shortlist(
    context: Context,
    document: Document,
    mentions: dict[str, Mention],
    aliases: dict[str, str],
    attachment_type: str | None,
    linked: frozenset[str] = frozenset(),
    excluded: frozenset[int] = frozenset(),
) -> list[Candidate]:
    filename_hits = context.dictionary.filename_matches(document.filename)
    hits = alias_hits(document.filename, aliases)
    chosen = [core for _, core in rank(mentions, filename_hits, None, hits)][:MAX_CANDIDATES]
    chosen += [core for core in sorted(linked) if core in context.dictionary.cores and core not in chosen]
    window = None
    if attachment_type:
        window = context.index.window(attachment_type, document.file_id, WINDOW_MARGIN, WINDOW_MAX_SPAN, excluded)
    nearby = context.window_cores(window, excluded) if window else frozenset()
    candidates = []
    for core in chosen:
        mention = mentions.get(core, Mention(0, 0))
        in_filename = core in filename_hits or hits[core] > 0
        candidates.append(
            Candidate(core, context.canonical[core], mention.strong, mention.plain, in_filename, core in nearby,
                      core in linked)
        )
    return candidates


def build_messages(document: Document, method: str, text: str, candidates: list[Candidate]) -> list[dict[str, str]]:
    category = document.folder or "_UNCATEGORISED"
    meaning = CATEGORY_MEANING.get(category, "attachment of unknown type")
    source = "read by OCR, may contain recognition errors" if method == "ocr" else f"extracted with {method}"
    listing = "\n".join(f"{number}. {candidate.describe()}" for number, candidate in enumerate(candidates, 1))
    user = (
        f"Filename: {document.filename}\n"
        f"Bursa category: {category} ({meaning})\n"
        f"Text from the first pages, {source}:\n<<<\n{excerpt(text)}\n>>>\n\n"
        f"Candidate listed companies:\n{listing}\n\n"
        "Which candidate does this document belong to?"
    )
    return [{"role": "system", "content": SYSTEM_PROMPT}, {"role": "user", "content": user}]


def answer_schema(candidates: list[Candidate]) -> dict:
    return {
        "type": "object",
        "properties": {
            "evidence": {"type": "string", "maxLength": EVIDENCE_LIMIT},
            "company": {"type": "string", "enum": [candidate.name for candidate in candidates] + [NONE]},
            "confidence": {"type": "string", "enum": ["high", "medium", "low"]},
        },
        "required": ["evidence", "company", "confidence"],
        "additionalProperties": False,
    }


def quote_found(evidence: str, shown_text: str) -> bool:
    needle = compact(evidence)
    if len(needle) < MIN_QUOTE_CHARS:
        return False
    if needle in compact(shown_text):
        return True
    words = normalize(evidence).split()
    present = set(normalize(shown_text).split())
    return bool(words) and sum(word in present for word in words) >= QUOTE_WORD_SHARE * len(words)


def quote_names(evidence: str, candidate: Candidate, aliases: dict[str, str]) -> bool:
    return compact(candidate.core) in compact(evidence) or candidate.core in aliased_companies(evidence, aliases)


def judge(content: str, candidates: list[Candidate], shown_text: str, aliases: dict[str, str]) -> Verdict:
    try:
        answer = json.loads(content)
    except ValueError:
        return Verdict("bad_answer", evidence=one_line(content)[:EVIDENCE_LIMIT])
    if not isinstance(answer, dict):
        return Verdict("bad_answer", evidence=one_line(content)[:EVIDENCE_LIMIT])
    name = str(answer.get("company", ""))
    evidence = one_line(str(answer.get("evidence", "")))
    confidence = str(answer.get("confidence", ""))
    chosen = next((candidate for candidate in candidates if candidate.name == name), None)
    if chosen is None:
        return Verdict(NONE.lower() if name == NONE else "bad_answer", "", name, confidence, evidence)
    if confidence not in ACCEPTED_CONFIDENCE:
        verdict = "unsure"
    elif not quote_found(evidence, shown_text):
        verdict = "quote_not_found"
    elif not quote_names(evidence, chosen, aliases):
        verdict = "quote_misses_name"
    else:
        verdict = ACCEPTED
    return Verdict(verdict, chosen.core, name, confidence, evidence)


def run_jobs(jobs: Iterable[ReviewJob], ask: Ask, store: Path, model: str, aliases: dict[str, str]) -> Counter:
    tally: Counter = Counter()
    consecutive_failures = 0
    asked_seconds = 0.0
    for count, job in enumerate(jobs, 1):
        if not job.candidates:
            verdict = Verdict("no_candidates")
        else:
            messages = build_messages(job.document, job.method, job.text, job.candidates)
            started = time.monotonic()
            try:
                content = ask(messages, answer_schema(job.candidates))
            except LlmUnavailable as error:
                tally["failed"] += 1
                consecutive_failures += 1
                log(f"LLM call failed for {job.document.relpath}: {error}")
                if consecutive_failures >= MAX_CONSECUTIVE_FAILURES:
                    log("LLM keeps failing; stopping, rerun to continue where this left off")
                    break
                continue
            consecutive_failures = 0
            asked_seconds += time.monotonic() - started
            tally["asked"] += 1
            shown = excerpt(job.text) + "\n" + job.document.filename
            verdict = judge(content, job.candidates, shown, aliases)
        record = ReviewRecord(
            job.document.relpath, PROMPT_VERSION, model, verdict.verdict, verdict.core, verdict.answer,
            verdict.confidence, verdict.evidence,
        )
        append_record(store, record)
        tally[verdict.verdict] += 1
        if count % PROGRESS_EVERY == 0:
            pace = asked_seconds / tally["asked"] if tally["asked"] else 0.0
            log(f"reviewed {count}, accepted {tally[ACCEPTED]}, {pace:.1f}s per LLM call")
    return tally


def read_text(settings: Settings, document: Document, use_ocr: bool) -> tuple[str, str]:
    try:
        return extract(settings.mirror / document.relpath, document.relpath, settings.text_cache, use_ocr)
    except OSError:
        return "error", ""


def review(settings: Settings, use_ocr: bool, ask: Ask, model: str, limit: int | None = None) -> str:
    decided = decide(settings, use_ocr)
    context = decided.context
    done = {record.relpath for record in read_records(settings.review_tsv)}
    targets = [
        document
        for document in context.documents
        if needs_review(decided.decisions[document.relpath]) and document.relpath not in done
    ]
    if limit is not None:
        targets = targets[:limit]
    log(f"documents to review {len(targets)}, reviewed before {len(done)}")

    def jobs() -> Iterator[ReviewJob]:
        for document in targets:
            resolution = decided.decisions[document.relpath]
            attachment_type = resolution.attachment_type or (document.types[0] if document.types else None)
            evidence = decided.texts.get(document.relpath)
            mentions = evidence.mentions if evidence else {}
            linked = frozenset(decided.link_candidates.get(document.relpath, {}))
            candidates = shortlist(context, document, mentions, decided.aliases, attachment_type, linked)
            method, text = read_text(settings, document, use_ocr)
            yield ReviewJob(document, method, text, candidates)

    tally = run_jobs(jobs(), ask, settings.review_tsv, model, decided.aliases)
    overall = Counter(record.verdict for record in read_records(settings.review_tsv))
    lines = [f"this run: {dict(tally)}", "all reviews on file:"]
    lines += [f"  {verdict:20s} {count:7d}" for verdict, count in overall.most_common()]
    report = "\n".join(lines) + "\n"
    settings.review_report.write_text(report, encoding="utf-8")
    return report


def validate_review(
    settings: Settings,
    use_ocr: bool,
    ask: Ask,
    model: str,
    sample_size: int = DEFAULT_VALIDATION_SAMPLE,
    seed: int = 20261204,
    agreement_sample: int = DEFAULT_AGREEMENT_SAMPLE,
) -> str:
    log("loading index")
    context = Context(settings)
    truth = ground_truth(context)
    sample = random.Random(seed).sample(truth, min(sample_size, len(truth)))
    sampled = {document.relpath for document, *_ in sample}
    aliases = context.learn_aliases((document, key) for document, key, *_ in truth if document.relpath not in sampled)
    texts = collect_text(settings, context, [document for document, *_ in sample], use_ocr)
    groups: dict[str, list[tuple[Document, str, str, frozenset[int]]]] = defaultdict(list)
    for document, key, attachment_type, anns in sample:
        evidence = texts.get(document.relpath)
        mentions = evidence.mentions if evidence else {}
        chosen, _, _ = text_pick(context, document, attachment_type, mentions, aliases, frozenset(anns))
        group = "rules unresolved" if chosen is None else "rules right" if chosen == key else "rules wrong"
        groups[group].append((document, key, attachment_type, frozenset(anns)))
    rng = random.Random(seed)
    groups["rules right"] = rng.sample(groups["rules right"], min(agreement_sample, len(groups["rules right"])))
    selected = [(group, item) for group in sorted(groups) for item in groups[group]]
    log(", ".join(f"{group} {len(items)}" for group, items in sorted(groups.items())))
    done = {record.relpath for record in read_records(settings.review_validation_tsv)}
    listed: dict[str, bool] = {}

    def jobs() -> Iterator[ReviewJob]:
        for _, (document, key, attachment_type, anns) in selected:
            evidence = texts.get(document.relpath)
            mentions = evidence.mentions if evidence else {}
            candidates = shortlist(context, document, mentions, aliases, attachment_type, excluded=anns)
            listed[document.relpath] = key in {candidate.core for candidate in candidates}
            if document.relpath in done:
                continue
            method, text = read_text(settings, document, use_ocr)
            yield ReviewJob(document, method, text, candidates)

    run_jobs(jobs(), ask, settings.review_validation_tsv, model, aliases)
    records = {record.relpath: record for record in read_records(settings.review_validation_tsv)}
    tally: dict[str, Counter] = defaultdict(Counter)
    verdicts: dict[str, Counter] = defaultdict(Counter)
    mistakes = []
    for group, (document, key, _, _) in selected:
        record = records.get(document.relpath)
        counts = tally[group]
        counts["n"] += 1
        counts["listed"] += listed.get(document.relpath, False)
        if record is None:
            continue
        verdicts[group][record.verdict] += 1
        if record.verdict == ACCEPTED:
            counts["accepted"] += 1
            counts["correct"] += record.core == key
            if record.core != key:
                mistakes.append(f"  {group:17s} true={key[:34]:34s} picked={record.core[:34]:34s} "
                                f"{document.relpath} | {record.evidence[:80]}")
    lines = [
        f"LLM review holdout: {len(sample)} documents with a known company (seed {seed}), links hidden, model {model}.",
        "Each group is what the rules did with the same document; the LLM is asked about every document in",
        "'rules unresolved' and 'rules wrong', and about a sample of 'rules right' to check it agrees.",
        "",
        f"  {'group':18s} {'n':>5s} {'listed':>7s} {'accepted':>9s} {'correct':>8s} "
        f"{'precision':>10s} {'coverage':>9s}",
    ]
    for group in sorted(tally):
        counts = tally[group]
        lines.append(
            f"  {group:18s} {counts['n']:5d} {counts['listed']:7d} {counts['accepted']:9d} {counts['correct']:8d} "
            f"{percent(counts['correct'], counts['accepted']):>10s} {percent(counts['accepted'], counts['n']):>9s}"
        )
    lines += ["", "'listed' = the true company was among the candidates shown to the LLM.", "", "verdicts:"]
    for group in sorted(verdicts):
        lines.append(f"  {group:18s} " + ", ".join(f"{name} {count}" for name, count in verdicts[group].most_common()))
    lines += ["", f"accepted but wrong ({len(mistakes)}):", *mistakes]
    report = "\n".join(lines) + "\n"
    settings.review_validation_report.write_text(report, encoding="utf-8")
    return report
