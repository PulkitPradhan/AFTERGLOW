"""CLI entry point for AFTERGLOW."""

import sys


def main(argv: list[str] | None = None) -> int:
    _ = argv
    print("AFTERGLOW core runtime initialized (phases pending).", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
