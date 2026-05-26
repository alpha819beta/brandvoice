"""CLI: `python -m brandvoice.eval`."""

from __future__ import annotations

import asyncio
import logging

from rich import print

from brandvoice.eval.runner import run_all

logging.basicConfig(level=logging.INFO, format="%(message)s")


def main() -> None:
    summary = asyncio.run(run_all())
    print(summary)


if __name__ == "__main__":
    main()
