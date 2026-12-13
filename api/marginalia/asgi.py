"""ASGI entry point: uvicorn marginalia.asgi:app"""

import os

from marginalia.core.config import use_scratch_space

use_scratch_space(os.environ)

from marginalia.main import create_app  # noqa: E402 - HF_HOME must be set first

app = create_app()
