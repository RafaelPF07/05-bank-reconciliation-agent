"""Refuse to commit anything that looks like real financial data.

Run by .githooks/pre-commit (installed by setup.ps1 via `git config core.hooksPath .githooks`).
Run by hand: uv run python scripts/check_private_data.py --all

Blocks:
  - any path under data/private/ or named .env
  - statement/ledger file types (.csv .ofx .qfx .qif .xlsx .xls .xlsm .pdf) outside the
    allowlisted synthetic locations
  - file contents that look like UK sort code + account number, a GB IBAN, or a UTR
Override for a genuine false positive: add the path to ALLOWLIST below in its own commit
with a reason in docs/DECISIONS.md. Never use `git commit --no-verify` for data.
"""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

DATA_SUFFIXES = {".csv", ".ofx", ".qfx", ".qif", ".xlsx", ".xls", ".xlsm", ".pdf"}
SAFE_DIRS = ("tests/fixtures/", "data/synthetic/")
ALLOWLIST: set[str] = set()

PATTERNS = {
    "sort code + account number": re.compile(r"\b\d{2}-\d{2}-\d{2}\b\D{0,20}\b\d{8}\b"),
    "GB IBAN": re.compile(r"\bGB\d{2}\s?[A-Z]{4}(?:\s?\d){14}\b"),
    "UTR": re.compile(r"\bUTR\b\D{0,10}\d{10}\b", re.IGNORECASE),
}


def path_problems(path: str) -> list[str]:
    p = path.replace("\\", "/")
    if p in ALLOWLIST:
        return []
    probs = []
    if p.startswith("data/private/") or "/data/private/" in p:
        probs.append("path is under data/private/")
    name = Path(p).name
    if name == ".env" or (name.startswith(".env.") and name != ".env.example"):
        probs.append("environment file")
    if Path(p).suffix.lower() in DATA_SUFFIXES and not p.startswith(SAFE_DIRS):
        probs.append(f"data file type {Path(p).suffix} outside {', '.join(SAFE_DIRS)}")
    return probs


def content_problems(text: str) -> list[str]:
    return [label for label, rx in PATTERNS.items() if rx.search(text)]


def _staged() -> list[str]:
    out = subprocess.run(["git", "diff", "--cached", "--name-only", "--diff-filter=ACMR"],
                         capture_output=True, text=True, check=True).stdout
    return [line for line in out.splitlines() if line]


def _tracked() -> list[str]:
    out = subprocess.run(["git", "ls-files"], capture_output=True, text=True, check=True).stdout
    return [line for line in out.splitlines() if line]


def check(paths: list[str]) -> list[str]:
    errors = []
    for path in paths:
        for prob in path_problems(path):
            errors.append(f"{path}: {prob}")
        fp = Path(path)
        if fp.is_file() and fp.stat().st_size < 5_000_000 and path not in ALLOWLIST:
            try:
                text = fp.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            if path.replace("\\", "/") == "scripts/check_private_data.py":
                continue
            for prob in content_problems(text):
                errors.append(f"{path}: content looks like a {prob}")
    return errors


def main(argv: list[str]) -> int:
    paths = _tracked() if "--all" in argv else _staged()
    errors = check(paths)
    if errors:
        print("BLOCKED: possible real financial data in commit:", file=sys.stderr)
        for e in errors:
            print(f"  {e}", file=sys.stderr)
        print("Move real data to data/private/ (gitignored). See CLAUDE.md, safety section.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
