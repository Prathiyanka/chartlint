"""FastAPI application factory.

Run locally with: ``uv run uvicorn chartlint_api.main:app --reload``
"""

from typing import Literal, cast

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ValidationError

import chartlint
from chartlint.adapters import AdapterError, parse_vega_lite, to_vega_lite
from chartlint.analysis import RuleEngine, RuleError, describe_settings, run_pipeline
from chartlint_api.models import (
    AnalyzeRequest,
    AnalyzeResponse,
    ErrorDetail,
    ErrorResponse,
    RuleSummary,
)


class HealthResponse(BaseModel):
    status: str
    version: str


def _error(status: int, code: str, message: str, path: str = "") -> JSONResponse:
    detail = ErrorDetail(
        code=cast(Literal["unsupported", "invalid", "rule-error"], code),
        message=message,
        path=path,
    )
    return JSONResponse(status_code=status, content=ErrorResponse(detail=detail).model_dump())


def create_app(engine: RuleEngine | None = None) -> FastAPI:
    """Build the app. Rules are discovered once at startup and reused for every request."""
    rules = engine or RuleEngine()
    app = FastAPI(title="ChartLint API", version=chartlint.__version__)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["http://localhost:5173"],
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.exception_handler(RequestValidationError)
    async def request_shape_error(request: Request, exc: RequestValidationError) -> JSONResponse:
        """Malformed request bodies use the same error shape as everything else."""
        first = exc.errors()[0] if exc.errors() else {}
        loc = ".".join(str(p) for p in first.get("loc", ()) if p != "body")
        return _error(422, "invalid", str(first.get("msg", "invalid request")), loc)

    @app.get("/health", response_model=HealthResponse)
    def health() -> HealthResponse:
        return HealthResponse(status="ok", version=chartlint.__version__)

    @app.get("/rules", response_model=list[RuleSummary])
    def list_rules() -> list[RuleSummary]:
        return [
            RuleSummary(
                id=r.id,
                title=r.title,
                rationale=r.rationale,
                fixable=r.fixable,
                settings=list(describe_settings(r.settings_type)),
            )
            for r in rules.rules
        ]

    @app.post(
        "/analyze",
        response_model=AnalyzeResponse,
        responses={422: {"model": ErrorResponse}, 500: {"model": ErrorResponse}},
    )
    def analyze(request: AnalyzeRequest) -> AnalyzeResponse | JSONResponse:
        try:
            parsed = parse_vega_lite(request.vega_lite, max_rows=request.max_rows)
        except AdapterError as exc:
            return _error(422, exc.code, exc.message, exc.path)
        engine = rules
        for rule_id, override in request.settings.items():
            try:
                engine = engine.with_settings({rule_id: override})
            except ValidationError as exc:
                first = exc.errors()[0]
                loc = ".".join(str(p) for p in (rule_id, *first["loc"]))
                return _error(422, "invalid", str(first["msg"]), f"settings.{loc}")
            except ValueError as exc:
                return _error(422, "invalid", str(exc), f"settings.{rule_id}")
        try:
            report = run_pipeline(parsed.spec, engine=engine, notices=parsed.notices)
        except RuleError as exc:
            return _error(500, "rule-error", str(exc))
        return AnalyzeResponse(
            report=report,
            original_vega_lite=to_vega_lite(parsed.spec),
            corrected_vega_lite=to_vega_lite(report.corrected) if report.corrected else None,
        )

    return app


app = create_app()
