import re
from collections import Counter, defaultdict
from collections.abc import Iterable

FILENAME_TOKEN = re.compile(r"[A-Z]+|\d+")
MIN_TOKEN_LENGTH = 3
MIN_OCCURRENCES = 2
MIN_PURITY = 0.9


def word_tokens(text: str) -> set[str]:
    words = [token for token in FILENAME_TOKEN.findall(text.upper()) if not token.isdigit()]
    tokens = {word for word in words if len(word) >= MIN_TOKEN_LENGTH}
    tokens.update(f"{first} {second}" for first, second in zip(words, words[1:]))
    return tokens


def filename_tokens(filename: str) -> set[str]:
    return word_tokens(filename.rsplit(".", 1)[0])


def learn_aliases(labelled: Iterable[tuple[str, str]]) -> dict[str, str]:
    counts: dict[str, Counter] = defaultdict(Counter)
    for filename, company in labelled:
        for token in filename_tokens(filename):
            counts[token][company] += 1
    aliases = {}
    for token, companies in counts.items():
        company, top = companies.most_common(1)[0]
        total = sum(companies.values())
        if total >= MIN_OCCURRENCES and top / total >= MIN_PURITY:
            aliases[token] = company
    return aliases


def alias_hits(filename: str, aliases: dict[str, str]) -> Counter:
    return Counter(aliases[token] for token in filename_tokens(filename) if token in aliases)


def aliased_companies(text: str, aliases: dict[str, str]) -> set[str]:
    return {aliases[token] for token in word_tokens(text) if token in aliases}
