import random
from collections import Counter, defaultdict

from bursa_reverseindex.config import Settings
from bursa_reverseindex.resolution.documents import Document
from bursa_reverseindex.resolution.pipeline import Context, collect_text, log, percent, text_pick

DEFAULT_SAMPLE = 1500
DEFAULT_SEED = 20261203


def ground_truth(context: Context) -> list[tuple[Document, str, str, frozenset[int]]]:
    truth = []
    for document in context.documents:
        found = context.index.evidence(document).same_type
        if found is None:
            continue
        cores = context.cores_of(found.anns)
        if len(cores) != 1:
            continue
        key = next(iter(cores))
        if context.entities[key].kind == "company":
            truth.append((document, key, found.attachment_type, found.anns))
    return truth


def year_check(context: Context) -> tuple[int, int, int]:
    exact = near = total = 0
    for ann_id, year in context.stamp_years.items():
        guess = context.page_years.get(ann_id) or context.years.year(ann_id)
        total += 1
        exact += guess == year
        near += guess is not None and abs(guess - year) <= 1
    return exact, near, total


def format_table(tally: dict[str, Counter]) -> list[str]:
    lines = [f"  {'group':32s} {'n':>6s} {'placed':>7s} {'correct':>8s} {'precision':>10s} {'coverage':>9s}"]
    for group in sorted(tally, key=lambda name: (name != "all", name)):
        counts = tally[group]
        lines.append(
            f"  {group:32s} {counts['n']:6d} {counts['placed']:7d} {counts['correct']:8d} "
            f"{percent(counts['correct'], counts['placed']):>10s} {percent(counts['placed'], counts['n']):>9s}"
        )
    return lines


def validate(settings: Settings, use_ocr: bool, sample_size: int = DEFAULT_SAMPLE, seed: int = DEFAULT_SEED) -> str:
    log("loading index")
    context = Context(settings)
    truth = ground_truth(context)
    sample = random.Random(seed).sample(truth, min(sample_size, len(truth)))
    sampled = {document.relpath for document, *_ in sample}
    aliases = context.learn_aliases((document, key) for document, key, *_ in truth if document.relpath not in sampled)
    log(f"ground truth {len(truth)}, sample {len(sample)}, aliases learned without the sample {len(aliases)}")
    texts = collect_text(settings, context, [document for document, *_ in sample], use_ocr)
    tally: dict[str, Counter] = defaultdict(Counter)
    mistakes = []
    for document, key, attachment_type, anns in sample:
        evidence = texts.get(document.relpath)
        mentions = evidence.mentions if evidence else {}
        chosen, method, _ = text_pick(context, document, attachment_type, mentions, aliases, frozenset(anns))
        source = evidence.method if evidence else "missing"
        for group in ("all", f"text via {source}", f"category {document.folder or '-'}", f"rule {method}"):
            tally[group]["n"] += 1
            if chosen:
                tally[group]["placed"] += 1
                tally[group]["correct"] += chosen == key
        if chosen and chosen != key:
            mistakes.append(
                f"  {method:20s} {source:9s} true={key[:40]:40s} picked={chosen[:40]:40s} {document.relpath}"
            )
    exact, near, total = year_check(context)
    lines = [
        f"holdout: {len(sample)} documents whose company is known from an exact link (seed {seed}).",
        "Links are hidden and the company is guessed from document text and filename only,",
        "with the true announcement removed from the time window.",
        "",
        *format_table(tally),
        "",
        f"announcement date printed on {total} of {context.page_count} pages "
        f"({percent(total, context.page_count).strip()}); that date is the year used.",
        f"fallback estimate for pages without it, checked on pages with it: exact {percent(exact, total).strip()}, "
        f"within one year {percent(near, total).strip()}",
        "",
        f"wrong picks ({len(mistakes)}):",
        *mistakes,
    ]
    report = "\n".join(lines) + "\n"
    settings.validation_report.write_text(report, encoding="utf-8")
    return report
