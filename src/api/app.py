"""
Punto de entrada de la Serving API en FastAPI (:5000).
Configura CORS, ciclo de vida de la cache analitica y respuestas de error RFC 7807 (Problem Details).
"""
from __future__ import annotations

import os
from contextlib import asynccontextmanager
from typing import Optional

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from src.api.dtos import ProblemDetailDTO
from src.api.exceptions import ApiProblemError
from src.api.repository import GoldAnalyticsRepository
from src.api.routers import router
from src.api.services import KpiService

PROBLEM_MEDIA_TYPE = "application/problem+json"


def create_app(repository: Optional[GoldAnalyticsRepository] = None) -> FastAPI:
    repo = repository or GoldAnalyticsRepository(refresh_interval_s=60.0)
    kpi_service = KpiService(repo)

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        skip_load = os.getenv("API_SKIP_STARTUP_LOAD", "").lower() in ("1", "true", "yes")
        if repository is None and not skip_load:
            repo.start_background_refresh()
        yield
        if repository is None and not skip_load:
            repo.stop_background_refresh()

    application = FastAPI(
        title="Retail KPIs API",
        version="1.0.0",
        description="Serving API sobre capa Gold de Snowflake implementando contracts/serving-api.yaml",
        lifespan=lifespan,
    )
    application.state.repository = repo
    application.state.kpi_service = kpi_service

    application.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=False,
        allow_methods=["GET", "OPTIONS"],
        allow_headers=["*"],
    )

    @application.exception_handler(ApiProblemError)
    async def handle_api_problem(_request: Request, exc: ApiProblemError) -> JSONResponse:
        dto = ProblemDetailDTO(
            type=exc.problem_type,
            title=exc.title,
            status=exc.status,
            detail=exc.detail,
        )
        return JSONResponse(
            status_code=exc.status,
            content=dto.model_dump(exclude_none=True),
            media_type=PROBLEM_MEDIA_TYPE,
        )

    @application.exception_handler(RequestValidationError)
    async def handle_validation_error(_request: Request, exc: RequestValidationError) -> JSONResponse:
        first_err = exc.errors()[0] if exc.errors() else {}
        loc = ".".join(str(x) for x in first_err.get("loc", ()))
        msg = first_err.get("msg", "Parametros de entrada invalidos")
        dto = ProblemDetailDTO(
            type="https://httpstatuses.com/400",
            title="Bad Request",
            status=400,
            detail=f"{loc}: {msg}" if loc else msg,
        )
        return JSONResponse(
            status_code=400,
            content=dto.model_dump(exclude_none=True),
            media_type=PROBLEM_MEDIA_TYPE,
        )

    @application.exception_handler(StarletteHTTPException)
    async def handle_http_exception(_request: Request, exc: StarletteHTTPException) -> JSONResponse:
        status_code = int(exc.status_code)
        dto = ProblemDetailDTO(
            type=f"https://httpstatuses.com/{status_code}",
            title="Not Found" if status_code == 404 else "HTTP Error",
            status=status_code,
            detail=str(exc.detail) if exc.detail else None,
        )
        return JSONResponse(
            status_code=status_code,
            content=dto.model_dump(exclude_none=True),
            media_type=PROBLEM_MEDIA_TYPE,
        )

    application.include_router(router)
    return application


app = create_app()

if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=5000, access_log=False)
