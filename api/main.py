"""FastAPI app: routes, CORS, startup. Run with: uvicorn api.main:app --port 8000"""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, JSONResponse, Response
from pydantic import BaseModel
from starlette.exceptions import HTTPException as StarletteHTTPException

from . import db
from . import profiles as profile_registry
from .casi import Casi
from .catalogue import Catalogue
from .compare import compare
from . import esr_report
from .errors import ApiError
from .improve import routes as improve_routes
from .routes_casi import router as casi_router
from .service import Service, Settings

log = logging.getLogger("casi")


class SectionIn(BaseModel):
    id: str
    title: str
    text: str


class CheckIn(BaseModel):
    sample_id: str | None = None
    sections: list[SectionIn] | None = None


class ProposalIn(CheckIn):
    title: str
    call_id: str
    topic_id: str
    destination_id: str


class VersionIn(BaseModel):
    sections: list[SectionIn]
    note: str | None = None


class RunIn(BaseModel):
    profile: str = "fake"
    scenario: str = "agree"
    source_run_id: str | None = None
    confirm_public: bool = False


def _sections(items: list[SectionIn] | None) -> list[dict] | None:
    return None if items is None else [s.model_dump() for s in items]


def _error(status: int, code: str, message: str) -> JSONResponse:
    return JSONResponse({"error": {"code": code, "message": message}}, status_code=status)


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings.from_env()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        try:
            catalogue = Catalogue()
        except Exception as exc:
            log.error("STARTUP FAILED: %s", exc)
            raise
        db.init(settings.db_path)
        stale = db.fail_stale_runs(settings.db_path)
        if stale:
            log.warning("marked %d unfinished run(s) as FAILED", stale)
        app.state.service = Service(settings, catalogue)
        app.state.casi = app.state.service.casi = Casi(app.state.service)
        yield
        for task in list(app.state.service.tasks):
            task.cancel()

    app = FastAPI(title="CASI demo API", lifespan=lifespan)

    @app.middleware("http")
    async def own_origin_only(request: Request, call_next):
        # CORS does not stop a foreign page from *sending* a form or body-less POST, so refuse it here
        origin = request.headers.get("origin")
        if (request.method not in ("GET", "HEAD", "OPTIONS") and origin
                and origin not in (settings.cors_origin, str(request.base_url).rstrip("/"))):
            return _error(403, "origin_not_allowed", f"Requests from {origin[:100]} are not accepted.")
        return await call_next(request)

    @app.middleware("http")
    async def no_tracebacks(request: Request, call_next):
        try:
            return await call_next(request)
        except Exception:
            log.exception("unhandled error on %s", request.url.path)
            return _error(500, "internal_error", "The server hit an unexpected error. See its log.")

    app.add_middleware(CORSMiddleware, allow_origins=[settings.cors_origin],
                       allow_methods=["*"], allow_headers=["*"])

    @app.exception_handler(ApiError)
    async def api_error(_: Request, exc: ApiError):
        return JSONResponse(exc.body(), status_code=exc.status)

    @app.exception_handler(RequestValidationError)
    async def bad_request(_: Request, exc: RequestValidationError):
        first = exc.errors()[0]
        where = ".".join(str(p) for p in first.get("loc", []) if p != "body")
        return _error(400, "invalid_request", f"{where}: {first.get('msg')}")

    @app.exception_handler(StarletteHTTPException)
    async def http_error(_: Request, exc: StarletteHTTPException):
        return _error(exc.status_code, "not_found" if exc.status_code == 404 else "http_error",
                      str(exc.detail))

    def service(request: Request) -> Service:
        return request.app.state.service

    @app.get("/api/health")
    def health():
        return {"ok": True}

    @app.get("/api/catalogue")
    def catalogue(request: Request):
        return service(request).catalogue.public()

    @app.get("/api/samples")
    def samples(request: Request):
        return service(request).samples()

    @app.get("/api/samples/{sample_id}")
    def sample(sample_id: str, request: Request):
        return service(request).sample(sample_id)

    @app.post("/api/packages/check")
    def check(body: CheckIn, request: Request):
        svc = service(request)
        if body.sample_id:
            data = svc.sample(body.sample_id)
        else:
            data = {"package_id": "check", "title": "Unsaved proposal", "subject": "Unsaved proposal",
                    "sections": _sections(body.sections) or [], "metadata": {}}
        return svc.check(svc.build_package(data))

    @app.post("/api/proposals", status_code=201)
    def create_proposal(body: ProposalIn, request: Request):
        return service(request).create_proposal(
            body.title, body.call_id, body.topic_id, body.destination_id,
            body.sample_id, _sections(body.sections))

    @app.get("/api/proposals")
    def proposals(request: Request):
        return service(request).proposals()

    @app.get("/api/proposals/{proposal_id}")
    def proposal(proposal_id: str, request: Request):
        return service(request).proposal(proposal_id)

    @app.post("/api/proposals/{proposal_id}/versions", status_code=201)
    def add_version(proposal_id: str, body: VersionIn, request: Request):
        return service(request).add_version(proposal_id, _sections(body.sections), body.note)

    @app.get("/api/profiles")
    def list_profiles():
        return profile_registry.listing()

    @app.get("/api/versions/{version_id}/replay-sources")
    def replay_sources(version_id: str, request: Request):
        return [{k: s[k] for k in ("source_run_id", "label")}
                for s in service(request).replay_sources(version_id)]

    # async: a run is started on the server's event loop
    @app.post("/api/versions/{version_id}/runs", status_code=202)
    async def start_run(version_id: str, body: RunIn, request: Request):
        return service(request).start_run(version_id, body.profile, body.scenario, body.source_run_id,
                                          body.confirm_public)

    @app.get("/api/runs/{run_id}")
    def run_status(run_id: str, request: Request):
        return service(request).run_status(run_id)

    @app.get("/api/runs/{run_id}/result")
    def run_result(run_id: str, request: Request):
        return service(request).run_result(run_id)

    @app.get("/api/runs/{run_id}/report", response_class=HTMLResponse)
    def report(run_id: str, request: Request):
        return HTMLResponse(service(request).report_html(run_id))

    def _esr(request: Request, run_id: str, download: str, extension: str, kind: str = "summary"):
        data = esr_report.assemble(service(request), run_id)
        model = esr_report.build_audit_model(data) if kind == "audit" else esr_report.build_model(data)
        headers = {"X-Content-Type-Options": "nosniff"}
        if download.lower() in ("1", "true", "yes"):
            name = esr_report.report_filename(model["proposal_title"], model["version"], extension, kind)
            headers["Content-Disposition"] = esr_report.content_disposition(name)
        return model, headers

    @app.get("/api/runs/{run_id}/esr", response_class=HTMLResponse)
    def esr_html(run_id: str, request: Request, download: str = ""):
        model, headers = _esr(request, run_id, download, "html")
        # the page has no scripts and loads nothing, so say so to the browser as well
        headers["Content-Security-Policy"] = "default-src 'none'; style-src 'unsafe-inline'"
        return HTMLResponse(esr_report.render_html(model), headers=headers)

    @app.get("/api/runs/{run_id}/esr.docx")
    def esr_docx(run_id: str, request: Request, download: str = ""):
        model, headers = _esr(request, run_id, download, "docx")
        return Response(esr_report.render_docx(model), headers=headers, media_type=(
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document"))

    @app.get("/api/runs/{run_id}/esr/audit", response_class=HTMLResponse)
    def esr_audit_html(run_id: str, request: Request, download: str = ""):
        model, headers = _esr(request, run_id, download, "html", "audit")
        headers["Content-Security-Policy"] = "default-src 'none'; style-src 'unsafe-inline'"
        return HTMLResponse(esr_report.render_html(model), headers=headers)

    @app.get("/api/runs/{run_id}/esr/audit.docx")
    def esr_audit_docx(run_id: str, request: Request, download: str = ""):
        model, headers = _esr(request, run_id, download, "docx", "audit")
        return Response(esr_report.render_docx(model), headers=headers, media_type=(
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document"))

    @app.get("/api/runs/{run_id}/verify")
    def verify(run_id: str, request: Request):
        return service(request).verify(run_id)

    @app.get("/api/compare")
    def compare_runs(a: str, b: str, request: Request):
        return compare(service(request), a, b)

    @app.post("/api/demo/load", status_code=201)
    async def load_demo(request: Request):
        return service(request).load_demo_pack()

    app.include_router(casi_router)
    improve_routes.register(app)
    return app


app = create_app()
