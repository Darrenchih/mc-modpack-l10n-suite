"""Module entrypoint: allows `python -m mcl10n ...`."""

from .cli import main

if __name__ == "__main__":
    raise SystemExit(main())
