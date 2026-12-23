"""Build the read-only SQLite history from the committed SCADA extract."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from scada_rag.history import build_history_db  # noqa: E402


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Build storage/history.sqlite")
    parser.add_argument("--scada-csv", type=Path, default=None)
    parser.add_argument("--db-path", type=Path, default=None)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    path = build_history_db(scada_csv=args.scada_csv, db_path=args.db_path)
    print(f"Wrote {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
