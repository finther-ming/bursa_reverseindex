from collections import Counter, defaultdict
from collections.abc import Iterable
from dataclasses import dataclass

from bursa_reverseindex.resolution.names import compact, normalize

SUFFIX_WORDS = frozenset({"BERHAD", "BHD"})
MIN_COMPACT_FILENAME_MATCH = 6
MAX_COMPACT_LENGTH = 80
STRONG_WEIGHT = 3
FILENAME_WEIGHT = 4
ALIAS_WEIGHT = 4
MAX_ALIASES_COUNTED = 2
EARLY_WEIGHT = 2
EARLY_TOKENS = 60


@dataclass(frozen=True)
class Mention:
    strong: int
    plain: int
    first: int = 0


@dataclass(frozen=True)
class Threshold:
    min_score: float
    ratio: float


WINDOW_RULE = Threshold(min_score=3, ratio=2.0)
GLOBAL_RULE = Threshold(min_score=10, ratio=4.0)
CANDIDATE_RULE = Threshold(min_score=1, ratio=1.5)


def plain_counts(core_name: str) -> bool:
    return len(core_name.split()) >= 2 or len(core_name) >= 8


class CompanyDictionary:
    def __init__(self, cores: Iterable[str]):
        self.cores = frozenset(c for c in cores if c)
        lengths: dict[str, set[int]] = defaultdict(set)
        for name in self.cores:
            words = name.split()
            lengths[words[0]].add(len(words))
        self.lengths_by_first = {word: tuple(sorted(sizes, reverse=True)) for word, sizes in lengths.items()}
        self.by_compact: dict[str, str] = {}
        for name in sorted(self.cores, key=len):
            key = compact(name)
            if len(key) >= MIN_COMPACT_FILENAME_MATCH:
                self.by_compact.setdefault(key, name)

    def mentions(self, text: str) -> dict[str, Mention]:
        tokens = normalize(text).split()
        counts: dict[str, list[int]] = {}
        position = 0
        while position < len(tokens):
            step = 1
            for size in self.lengths_by_first.get(tokens[position], ()):
                if position + size > len(tokens):
                    continue
                phrase = " ".join(tokens[position : position + size])
                if phrase in self.cores:
                    end = position + size
                    strong = end < len(tokens) and tokens[end] in SUFFIX_WORDS
                    counts.setdefault(phrase, [0, 0, position])[0 if strong else 1] += 1
                    step = size
                    break
            position += step
        return {name: Mention(strong, plain, first) for name, (strong, plain, first) in counts.items()}

    def filename_matches(self, filename: str) -> set[str]:
        text = compact(filename.rsplit(".", 1)[0])
        found = set()
        for start in range(len(text)):
            stop = min(len(text), start + MAX_COMPACT_LENGTH)
            for end in range(start + MIN_COMPACT_FILENAME_MATCH, stop + 1):
                name = self.by_compact.get(text[start:end])
                if name:
                    found.add(name)
        return found


def rank(
    mentions: dict[str, Mention],
    filename_hits: set[str],
    allowed: frozenset[str] | set[str] | None = None,
    alias_hits: Counter | None = None,
) -> list[tuple[float, str]]:
    alias_hits = alias_hits or Counter()
    pool = set(mentions) | filename_hits | set(alias_hits)
    if allowed is not None:
        pool &= allowed
    ranked = []
    for name in pool:
        mention = mentions.get(name, Mention(0, 0))
        counted_plain = mention.plain if plain_counts(name) else 0
        score = STRONG_WEIGHT * mention.strong + counted_plain
        if (mention.strong or counted_plain) and mention.first < EARLY_TOKENS:
            score += EARLY_WEIGHT
        if name in filename_hits:
            score += FILENAME_WEIGHT
        score += ALIAS_WEIGHT * min(alias_hits[name], MAX_ALIASES_COUNTED)
        if score > 0:
            ranked.append((float(score), name))
    ranked.sort(key=lambda item: (-item[0], item[1]))
    return ranked


def pick(ranked: list[tuple[float, str]], rule: Threshold) -> str | None:
    if not ranked:
        return None
    best = ranked[0][0]
    runner_up = ranked[1][0] if len(ranked) > 1 else 0.0
    if best >= rule.min_score and best > runner_up and best >= rule.ratio * runner_up:
        return ranked[0][1]
    return None
