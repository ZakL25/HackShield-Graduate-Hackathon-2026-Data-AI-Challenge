"""ClaimLens FastAPI entry point."""

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from backend.claimlens.config import Settings, load_config
from backend.claimlens.schemas import ClaimInput

from .errors import install_error_handlers
from .routes import router
from .service import ApplicationService


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings.from_env()
    config = load_config()

    @asynccontextmanager
    async def lifespan(application: FastAPI):
        application.state.service = ApplicationService(settings, config)
        try:
            yield
        finally:
            application.state.service.close()

    application = FastAPI(
        title="ClaimLens",
        version="1.0.0",
        description="Analyse traçable des sinistres automobiles.",
        lifespan=lifespan,
    )
    application.state.settings = settings
    application.state.config = config
    application.state.service = None
    application.add_middleware(
        CORSMiddleware,
        allow_origins=settings.allowed_origins,
        allow_methods=["GET", "POST", "OPTIONS"],
        allow_headers=["Content-Type", "Last-Event-ID"],
    )
    install_error_handlers(application)
    application.include_router(router)
    base_openapi = application.openapi

    def openapi():
        document = base_openapi()
        models = document["components"]["schemas"]
        declaration = ClaimInput.model_json_schema(
            ref_template="#/components/schemas/{model}"
        )
        for name, model in declaration.pop("$defs", {}).items():
            models.setdefault(name, model)
        models["ClaimInput"] = declaration
        return document

    application.openapi = openapi
    return application


app = create_app()
