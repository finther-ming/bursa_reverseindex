from bisect import bisect_left
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass

from bursa_reverseindex.resolution.documents import Document
from bursa_reverseindex.resolution.pages import filename_key

NEIGHBOUR_STEPS = 50
CRAWLER_SUFFIX = ".bin"


def document_keys(filename: str) -> tuple[str, ...]:
    if filename.lower().endswith(CRAWLER_SUFFIX):
        return filename_key(filename[: -len(CRAWLER_SUFFIX)]), filename_key(filename)
    return (filename_key(filename),)


@dataclass(frozen=True)
class Evidence:
    attachment_type: str
    anns: frozenset[int]


@dataclass(frozen=True)
class Window:
    low: int
    high: int
    neighbours: frozenset[int]


@dataclass(frozen=True)
class LinkEvidence:
    same_type: Evidence | None
    other_type: Evidence | None
    listing: Evidence | None


class LinkIndex:
    def __init__(self) -> None:
        self.exact: dict[tuple[int, str, str], set[int]] = defaultdict(set)
        self.by_key: dict[tuple[int, str], set[int]] = defaultdict(set)
        self.types: set[str] = set()
        self.sorted_ids: dict[str, list[int]] = {}

    def add_link(self, ann_id: int, attachment_id: int, attachment_type: str, key: str) -> None:
        self.exact[(attachment_id, attachment_type, key)].add(ann_id)
        self.by_key[(attachment_id, attachment_type)].add(ann_id)
        self.types.add(attachment_type)

    def add_listing(self, ann_id: int, attachment_id: int, attachment_type: str) -> None:
        self.by_key[(attachment_id, attachment_type)].add(ann_id)
        self.types.add(attachment_type)

    def finish(self) -> None:
        ids = defaultdict(set)
        for attachment_id, attachment_type in self.by_key:
            ids[attachment_type].add(attachment_id)
        self.sorted_ids = {attachment_type: sorted(values) for attachment_type, values in ids.items()}

    def exact_anns(self, attachment_id: int, attachment_type: str, keys: tuple[str, ...]) -> set[int]:
        for key in keys:
            anns = self.exact.get((attachment_id, attachment_type, key))
            if anns:
                return anns
        return set()

    def evidence(self, document: Document) -> LinkEvidence:
        keys = document_keys(document.filename)
        same = None
        for attachment_type in document.types:
            anns = self.exact_anns(document.file_id, attachment_type, keys)
            if anns:
                same = Evidence(attachment_type, frozenset(anns))
                break
        other_anns: set[int] = set()
        other_type = None
        for attachment_type in sorted(self.types - set(document.types)):
            anns = self.exact_anns(document.file_id, attachment_type, keys)
            if anns:
                other_anns |= anns
                other_type = other_type or attachment_type
        other = Evidence(other_type, frozenset(other_anns)) if other_type else None
        listing = None
        if document.types:
            anns = self.by_key.get((document.file_id, document.types[0]))
            if anns:
                listing = Evidence(document.types[0], frozenset(anns))
        return LinkEvidence(same, other, listing)

    def first_clear(self, attachment_type: str, positions: Iterable[int], excluded: frozenset[int]) -> set[int]:
        ids = self.sorted_ids[attachment_type]
        for position in positions:
            anns = self.by_key[(ids[position], attachment_type)]
            if not anns & excluded:
                return anns
        return set()

    def neighbour_anns(
        self, attachment_type: str, attachment_id: int, excluded: frozenset[int] = frozenset()
    ) -> tuple[set[int], set[int]]:
        ids = self.sorted_ids.get(attachment_type)
        if not ids:
            return set(), set()
        position = bisect_left(ids, attachment_id)
        below = range(position - 1, max(position - 1 - NEIGHBOUR_STEPS, -1), -1)
        start = position + 1 if position < len(ids) and ids[position] == attachment_id else position
        above = range(start, min(start + NEIGHBOUR_STEPS, len(ids)))
        return (
            self.first_clear(attachment_type, below, excluded),
            self.first_clear(attachment_type, above, excluded),
        )

    def window(
        self,
        attachment_type: str,
        attachment_id: int,
        margin: int,
        max_span: int,
        excluded: frozenset[int] = frozenset(),
    ) -> Window | None:
        below, above = self.neighbour_anns(attachment_type, attachment_id, excluded)
        if not below or not above:
            return None
        values = below | above
        low, high = min(values), max(values)
        if high - low > max_span:
            return None
        return Window(low - margin, high + margin, frozenset(values))
