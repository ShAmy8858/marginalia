"""Run the API locally: `python -m marginalia.serve [--port 8000]`.

Uvicorn's own command line works on Linux and macOS. On Windows, async psycopg needs a selector
event loop, which this entry point always uses. The container runs uvicorn directly.
"""

from __future__ import annotations

import argparse
import sys

import uvicorn

from marginalia.core.runtime import run


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m marginalia.serve", description=__doc__)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args(argv)
    config = uvicorn.Config(
        "marginalia.asgi:app", host=args.host, port=args.port, access_log=False, log_config=None
    )
    run(uvicorn.Server(config).serve())
    return 0


if __name__ == "__main__":
    sys.exit(main())
