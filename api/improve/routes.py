"""HTTP routes of the Improve step. Added to the existing app; the Origin check there covers them."""
from __future__ import annotations

from fastapi import FastAPI, Request
from fastapi.responses import Response
from pydantic import BaseModel, Field

from ..errors import ApiError
from ..programmes import registry as eic_registry
from . import render, store, suggest

DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


class ItemIn(BaseModel):
    status: str
    note: str | None = Field(default=None, max_length=2000)


class SuggestIn(BaseModel):
    profile: str = "fake"
    confirm_public: bool = False


def register(app: FastAPI) -> None:
    def service(request: Request):
        found = request.app.state.service
        run_id = request.path_params.get("run_id")
        if run_id and found.casi:
            context = found.casi.context(found.run_row(run_id)["proposal_id"])
            if context and eic_registry.is_eic(context["topic_id"]):
                raise ApiError(409, "unsupported_call", "The improve step is not available for EIC proposals yet.")
        return found

    @app.get("/api/runs/{run_id}/improve")
    def improve(run_id: str, request: Request):
        return store.get_plan(service(request), run_id)

    @app.put("/api/runs/{run_id}/improve/items/{item_id}")
    def set_item(run_id: str, item_id: str, body: ItemIn, request: Request):
        return store.set_item(service(request), run_id, item_id, body.status, body.note)

    @app.post("/api/runs/{run_id}/improve/items/{item_id}/suggest")
    def suggest_wording(run_id: str, item_id: str, body: SuggestIn, request: Request):
        return suggest.suggest(service(request), run_id, item_id, body.profile, body.confirm_public,
                               provider=getattr(request.app.state, "improve_provider", None))

    def download(request: Request, run_id: str, flag: str, extension: str) -> Response:
        plan = store.get_plan(service(request), run_id)
        body = render.to_docx(plan) if extension == "docx" else render.to_markdown(plan).encode("utf-8")
        media = DOCX if extension == "docx" else "text/markdown; charset=utf-8"
        headers = {"X-Content-Type-Options": "nosniff"}
        if flag.lower() in ("1", "true", "yes"):
            headers["Content-Disposition"] = render.content_disposition(render.filename(plan, extension))
        return Response(body, media_type=media, headers=headers)

    @app.get("/api/runs/{run_id}/improve.docx")
    def improve_docx(run_id: str, request: Request):
        return download(request, run_id, request.query_params.get("download", ""), "docx")

    @app.get("/api/runs/{run_id}/improve.md")
    def improve_md(run_id: str, request: Request):
        return download(request, run_id, request.query_params.get("download", ""), "md")
