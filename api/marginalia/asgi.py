"""ASGI entry point: uvicorn marginalia.asgi:app"""

from marginalia.main import create_app

app = create_app()
