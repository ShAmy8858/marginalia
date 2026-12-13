"""Runs during a Vercel build, after the dependencies are installed (pyproject.toml,
[tool.vercel.scripts] build).

A production build applies the database migrations before the new code goes live, as the
Docker image does when it starts. Preview builds, such as Dependabot's pull requests, leave
the database alone. A migration that fails stops the deploy, so the old code keeps serving.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

API_DIR = Path(__file__).resolve().parent.parent


def main() -> int:
    target = os.environ.get("VERCEL_ENV", "")
    if target != "production":
        print(f"vercel build: VERCEL_ENV is {target or 'not set'}, so no migrations run")
        return 0

    from alembic import command
    from alembic.config import Config

    os.chdir(API_DIR)  # alembic.ini names the migrations folder relative to here
    command.upgrade(Config(str(API_DIR / "alembic.ini")), "head")
    print("vercel build: migrations applied")
    return 0


if __name__ == "__main__":
    sys.exit(main())
