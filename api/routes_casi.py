"""Routes of the opportunity-to-evaluation flow."""
from __future__ import annotations

from fastapi import APIRouter, File, Form, Request, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse
from pydantic import BaseModel

from . import concerns, esr_report
from .casi import Casi, framework_view
from .documents import topic_ids
from .documents import upload as uploads
from .documents.upload import MAX_UPLOAD
from .errors import ApiError, not_found

router = APIRouter(prefix="/api")


class ResolveIn(BaseModel):
    input: str
    refresh: bool = False


class RefreshIn(BaseModel):
    work_programme: str
    period: str


class JobIn(BaseModel):
    topic_id: str
    stage: str | None = None
    refresh: bool = False


class ReviewIn(BaseModel):
    name: str


class AspectsIn(BaseModel):
    criterion: str
    aspects: list[str]


class FallbackIn(BaseModel):
    reason: str = "chosen by the user"


class ApplicationIn(BaseModel):
    topic_id: str
    title: str = ""
    stage: str = "full"
    framework_id: str | None = None


class FrameworkChoiceIn(BaseModel):
    framework_id: str


class EvaluateIn(BaseModel):
    profile: str = "fake"
    scenario: str = "agree"
    acknowledge: bool = False
    confirm_public: bool = False
    proceed_anyway: bool = False


class MappingIn(BaseModel):
    template_section: str
    draft_block_index: int | None = None
    not_applicable: bool = False
    accepted_suggestion: bool = False


class MappingsIn(BaseModel):
    mappings: list[MappingIn]


class EicDetailsIn(BaseModel):
    organisations: int | None = None  # read from the PDF when not given
    public_text_confirmed: bool = False
    letter_ids: list[str] = []


class CheckOptionsIn(BaseModel):
    semantic_profile: str = ""  # only used when CASI_SEMANTIC_MATCH=1
    confirm_public: bool = False


def casi(request: Request) -> Casi:
    return request.app.state.casi


def read_upload(file: UploadFile) -> bytes:
    data = file.file.read(MAX_UPLOAD + 1)
    if len(data) > MAX_UPLOAD:
        raise ApiError(413, "too_large", "The file is larger than 25 MB.")
    return data


@router.post("/resolve")
def resolve(body: ResolveIn, request: Request):
    return casi(request).opportunities.resolve(body.input, body.refresh)


@router.post("/detect-ids")
def detect_ids(file: UploadFile = File(...)):
    """Call or Topic IDs written in a proposal file. The file is read and dropped."""
    data = read_upload(file)
    kind = uploads.sniff(data, file.filename or "")
    try:
        candidates = topic_ids.find(data, kind)
    except Exception as exc:  # no text is logged or returned, only that it could not be read
        raise ApiError(400, "unreadable_file",
                       "The file could not be read. Try saving it again as .docx.") from exc
    return {"candidates": candidates}


@router.post("/eic/read")
def read_eic_proposal(request: Request, file: UploadFile = File(...)):
    """Organisations and budget as written in an EIC proposal PDF."""
    return casi(request).read_proposal(read_upload(file))


@router.get("/runs/{run_id}/concerns")
def run_concerns(run_id: str, request: Request):
    return concerns.build(esr_report.assemble(casi(request).runner, run_id))


@router.get("/opportunities/facets")
def facets(request: Request):
    return casi(request).facets()


@router.get("/opportunities")
def opportunities(request: Request, cluster: str = "", call: str = "", destination: str = "",
                  action_type: str = "", status: str = "", q: str = "", page: int = 1, size: int = 25):
    return casi(request).search({"cluster": cluster, "call_id": call, "destination": destination,
                                 "action_type": action_type, "status": status, "q": q}, page, size)


@router.post("/opportunities/refresh")
def refresh(body: RefreshIn, request: Request):
    return casi(request).refresh(body.work_programme, body.period)


@router.get("/opportunities/{topic_id}")
def opportunity(topic_id: str, request: Request):
    return casi(request).opportunity(topic_id)


@router.post("/rules-jobs", status_code=202)
def start_job(body: JobIn, request: Request):
    return casi(request).frameworks.start(body.topic_id, body.stage, body.refresh)


@router.get("/rules-jobs/{job_id}")
def job(job_id: str, request: Request):
    return casi(request).frameworks.job(job_id)


@router.post("/frameworks/fallback", status_code=201)
def fallback(body: FallbackIn, request: Request):
    return framework_view(casi(request).frameworks.fallback(body.reason[:200]))


@router.get("/frameworks/{framework_id}")
def framework(framework_id: str, request: Request):
    return framework_view(casi(request).frameworks.get(framework_id))


@router.post("/frameworks/{framework_id}/verify")
def verify(framework_id: str, body: ReviewIn, request: Request):
    return framework_view(casi(request).frameworks.review(framework_id, "verified", body.name))


@router.post("/frameworks/{framework_id}/reject")
def reject(framework_id: str, body: ReviewIn, request: Request):
    return framework_view(casi(request).frameworks.review(framework_id, "rejected", body.name))


@router.post("/frameworks/{framework_id}/aspects")
def aspects(framework_id: str, body: AspectsIn, request: Request):
    return framework_view(casi(request).frameworks.set_aspects(framework_id, body.criterion, body.aspects))


@router.get("/sources/{sha}/pages/{number}")
def source_page(sha: str, number: int, request: Request):
    store = casi(request).sources
    if not store.get(sha):  # also keeps arbitrary strings out of file paths
        raise not_found("source", sha)
    page = next((p for p in store.pages(sha) if p["page"] == number), None)
    if not page:
        raise not_found("page", str(number))
    return {"page": number, "text": page["text"]}


@router.get("/sources/{sha}/file")
def source_file(sha: str, request: Request):
    found = casi(request).sources.get(sha)
    if not found:
        raise not_found("source", sha)
    return FileResponse(found["stored_path"], filename=f"{found['kind']}-{sha[:8]}{found['stored_path'][-4:]}")


@router.post("/sources/upload", status_code=201)
def upload_source(request: Request, kind: str = Form(...), topic_id: str = Form(...),
                  file: UploadFile = File(...)):
    return casi(request).upload_source(kind, topic_id, file.filename or "", read_upload(file))


@router.post("/applications", status_code=201)
def create(body: ApplicationIn, request: Request):
    return casi(request).create_proposal(body.topic_id, body.title, body.stage, body.framework_id)


@router.get("/proposals/{proposal_id}/workspace")
def workspace(proposal_id: str, request: Request):
    return casi(request).workspace(proposal_id)


@router.post("/proposals/{proposal_id}/framework")
def choose_framework(proposal_id: str, body: FrameworkChoiceIn, request: Request):
    return casi(request).set_framework(proposal_id, body.framework_id)


@router.post("/proposals/{proposal_id}/template", status_code=201)
def fetch_template(proposal_id: str, request: Request):
    return casi(request).fetch_template(proposal_id)


@router.get("/proposals/{proposal_id}/documents")
def documents(proposal_id: str, request: Request):
    return casi(request).documents(proposal_id)


@router.post("/proposals/{proposal_id}/documents", status_code=201)
def add_document(proposal_id: str, request: Request, role: str = Form(...), file: UploadFile = File(...)):
    return casi(request).add_document(proposal_id, role, file.filename or "", read_upload(file))


@router.post("/proposals/{proposal_id}/eic")
def eic_details(proposal_id: str, body: EicDetailsIn, request: Request):
    return casi(request).set_eic_details(proposal_id, body.organisations, body.public_text_confirmed,
                                         body.letter_ids)


@router.delete("/documents/{document_id}")
def delete_document(document_id: str, request: Request):
    return casi(request).delete_document(document_id)


@router.get("/documents/{document_id}/structure")
def document_structure(document_id: str, request: Request):
    return casi(request).document_structure(document_id)


@router.post("/proposals/{proposal_id}/check", status_code=201)
def compatibility(proposal_id: str, request: Request, body: CheckOptionsIn | None = None):
    options = body or CheckOptionsIn()
    return casi(request).run_compatibility(proposal_id, options.semantic_profile, options.confirm_public)


@router.get("/proposals/{proposal_id}/versions/{version_id}/headings")
def headings(proposal_id: str, version_id: str, request: Request):
    return casi(request).headings(proposal_id, version_id)


@router.put("/proposals/{proposal_id}/versions/{version_id}/mappings")
def mappings(proposal_id: str, version_id: str, body: MappingsIn, request: Request):
    return casi(request).set_mappings(proposal_id, version_id, [m.model_dump() for m in body.mappings])


# async: the run is started on the server's event loop
@router.post("/proposals/{proposal_id}/evaluate", status_code=202)
async def evaluate(proposal_id: str, body: EvaluateIn, request: Request):
    flow = casi(request)
    report = await run_in_threadpool(flow.run_compatibility, proposal_id)
    return flow.evaluate(proposal_id, body.profile, body.scenario, body.acknowledge, body.confirm_public, report,
                         body.proceed_anyway)
