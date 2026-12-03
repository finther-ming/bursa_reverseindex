import re
from dataclasses import dataclass

LEGAL_SUFFIXES = ("BERHAD", "BHD", "SDN", "LIMITED", "LTD", "PLC")
NON_ALNUM = re.compile(r"[^A-Z0-9]+")
REIT_WORD = re.compile(r"\bREIT\b")
UNSAFE = re.compile(r'[\\/:*?"<>|\x00-\x1f]+')
TRAILING_BHD = re.compile(r"\bBHD\.?$")
WARRANT_NAME = re.compile(
    r"^(?P<code>[A-Z0-9][A-Z0-9&.']*(?:-[A-Z0-9]+)*)\s*:\s*(?P<body>.*?)\s*\((?P<issuer>[A-Z][A-Z0-9&. ]{0,15})\)\s*$"
)
WARRANT_WORDS = re.compile(r"\b(?:CW|PW|BW|CBBC|WARRANTS?|BASKET)\b")
WARRANT_CODE = re.compile(r"-C[A-Z0-9]{1,4}$")
FOLDER_LIMIT_BYTES = 120
FILENAME_LIMIT_BYTES = 200


@dataclass(frozen=True)
class Entity:
    kind: str
    folders: tuple[str, ...]


def normalize(text: str) -> str:
    words = NON_ALNUM.sub(" ", text.upper().replace("&", " AND "))
    return " ".join(REIT_WORD.sub("REAL ESTATE INVESTMENT TRUST", words).split())


def core(name: str) -> str:
    words = normalize(name).split()
    while words and words[-1] in LEGAL_SUFFIXES:
        words.pop()
    return " ".join(words)


def compact(text: str) -> str:
    return normalize(text).replace(" ", "")


def truncate_bytes(text: str, limit: int) -> str:
    encoded = text.encode("utf-8")
    if len(encoded) <= limit:
        return text
    return encoded[:limit].decode("utf-8", "ignore")


def safe_part(text: str, limit: int = FOLDER_LIMIT_BYTES) -> str:
    cleaned = " ".join(UNSAFE.sub("-", text).split()).strip(" .")
    cleaned = truncate_bytes(cleaned, limit).rstrip(" .")
    return cleaned or "_"


def safe_filename(name: str, limit: int = FILENAME_LIMIT_BYTES) -> str:
    cleaned = " ".join(UNSAFE.sub("-", name).split()).strip(" ")
    stem, dot, extension = cleaned.rpartition(".")
    if not dot or len(extension) > 8 or not stem:
        return safe_part(cleaned, limit)
    suffix = "." + extension
    room = limit - len(suffix.encode("utf-8"))
    return truncate_bytes(stem, room).rstrip(" .") + suffix


def display_name(name: str) -> str:
    text = " ".join(name.upper().split())
    return safe_part(TRAILING_BHD.sub("BERHAD", text))


def classify(name: str) -> Entity:
    text = " ".join(name.upper().split())
    match = WARRANT_NAME.match(text)
    hyphenated = WARRANT_CODE.search(match.group("code")) if match else None
    if match and (WARRANT_WORDS.search(match.group("body")) or hyphenated):
        issuer = safe_part(match.group("issuer"))
        return Entity("warrant", ("structured_warrants", issuer, safe_part(match.group("code"))))
    return Entity("company", ("companies", display_name(text)))
