import argparse
import sys
from pathlib import Path

from bursa_reverseindex.arrangement.builder import arrange
from bursa_reverseindex.config import (
    DEFAULT_OUTPUT,
    DEFAULT_REMOTE,
    DEFAULT_SOURCE,
    DEFAULT_WORK,
    REMOTE_HANDOVER_ITEMS,
    REMOTE_HTML,
    REMOTE_MIRROR,
    Settings,
    default_workers,
)
from bursa_reverseindex.resolution.pipeline import build_index, resolve
from bursa_reverseindex.resolution.validate import DEFAULT_SAMPLE, DEFAULT_SEED, validate
from bursa_reverseindex.system_calls import ocr, rsync


def parse_args(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="bursa_reverseindex", description="Arrange Bursa documents by company.")
    parser.add_argument("--source", type=Path, default=DEFAULT_SOURCE, help="folder holding mirror/, html/, handover/")
    parser.add_argument("--work", type=Path, default=DEFAULT_WORK, help="folder for indexes, text cache and reports")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT, help="folder that receives the arranged tree")
    parser.add_argument("--workers", type=int, default=default_workers())
    commands = parser.add_subparsers(dest="command", required=True)
    sync = commands.add_parser("sync", help="pull mirror, HTML pages and index files from the crawler server")
    sync.add_argument("--remote", default=DEFAULT_REMOTE)
    commands.add_parser("index", help="parse announcement pages and list the mirror")
    for name, help_text in (
        ("resolve", "name the company of every document and write the manifest"),
        ("validate", "measure text-based naming against documents whose company is known"),
        ("all", "index, resolve and arrange"),
    ):
        command = commands.add_parser(name, help=help_text)
        command.add_argument("--ocr", choices=("auto", "on", "off"), default="auto")
        if name == "validate":
            command.add_argument("--sample", type=int, default=DEFAULT_SAMPLE)
            command.add_argument("--seed", type=int, default=DEFAULT_SEED)
    commands.add_parser("arrange", help="build the hard-linked company tree from the manifest")
    return parser.parse_args(argv)


def wants_ocr(choice: str) -> bool:
    if choice == "off":
        return False
    if ocr.available():
        return True
    if choice == "on":
        raise SystemExit("OCR requested but neither rapidocr nor rapidocr_onnxruntime can be loaded")
    print("OCR engine not installed; scanned PDFs stay unread", file=sys.stderr)
    return False


def run_sync(settings: Settings, remote: str) -> int:
    codes = [rsync.pull(remote, item, settings.handover) for item in REMOTE_HANDOVER_ITEMS]
    codes.append(rsync.pull(remote, REMOTE_HTML, settings.html))
    codes.append(rsync.pull(remote, REMOTE_MIRROR, settings.mirror))
    return max(codes)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    settings = Settings(args.source, args.work, args.output, args.workers)
    if args.command == "sync":
        return run_sync(settings, args.remote)
    if args.command in ("index", "all"):
        print(build_index(settings))
    if args.command in ("resolve", "all"):
        print(resolve(settings, wants_ocr(args.ocr)))
    if args.command == "validate":
        print(validate(settings, wants_ocr(args.ocr), args.sample, args.seed))
    if args.command in ("arrange", "all"):
        print(arrange(settings.manifest_tsv, settings.mirror, settings.output).summary())
    return 0


if __name__ == "__main__":
    sys.exit(main())
