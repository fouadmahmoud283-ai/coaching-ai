from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from .routers import health, chat, auth
from .core.config import settings
from .core.logging import setup_logging


def create_app() -> FastAPI:
    setup_logging()
    app = FastAPI(title=settings.app_name, debug=settings.debug)

    # CORS
    # In development allow all origins to avoid preflight issues. In production set
    # FRONTEND_ORIGIN env var to restrict origins.
    allow_all = False
    try:
        allow_all = str(settings.frontend_origin) == '*' or settings.debug
    except Exception:
        allow_all = True

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"] if allow_all else [str(settings.frontend_origin)],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # include routers
    app.include_router(health.router, prefix="/v1")
    app.include_router(auth.router, prefix="/v1/auth", tags=["auth"])
    app.include_router(chat.router, prefix="/v1")

    return app


app = create_app()
