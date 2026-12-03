import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def run(args):
    return subprocess.run(args, cwd=ROOT).returncode


def main():
    lint = run([sys.executable, "-m", "ruff", "check", "."])
    comments = run([sys.executable, str(ROOT / "tools" / "dune_comments.py"), "--commit"])
    tests = run([sys.executable, "-m", "unittest", "discover", "-s", "tests", "-t", "."])
    return 1 if lint or comments or tests else 0


if __name__ == "__main__":
    sys.exit(main())
