"""Portable Windows single-file EXE entry point for MCL10N Workbench."""

from __future__ import annotations

import socket
import sys

from mcl10n import __version__
from mcl10n.web_ui import run_server


def _find_free_port(preferred: int = 8765) -> int:
    for port in (preferred, 8766, 8767, 8768, 0):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            try:
                s.bind(("127.0.0.1", port))
                return int(s.getsockname()[1])
            except OSError:
                continue
    return preferred


def main() -> int:
    port = _find_free_port(8765)
    print(f"Starting MCL10N Portable Workbench v{__version__} on http://127.0.0.1:{port}/ ...")
    print("Close this window anytime to stop the local workbench cleanly.")
    run_server(host="127.0.0.1", port=port, open_browser=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
