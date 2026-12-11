"""The stable HTTP surface shared by the backend and browser."""

from dataclasses import dataclass
from typing import Annotated, Literal

from fastapi import APIRouter, File, Form, Header, Query, Request, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import StreamingResponse

from backend.claimlens import schemas as s

from .errors import ApiError

ERRORS = {
    status: {"model": s.ErrorEnvelope, "description": description}
    for status, description in {
        400: "Malformed request",
        404: "Resource unavailable",
        409: "Conflicting versions or operations",
        413: "Upload exceeds the configured limits",
        422: "Invalid request or evidence",
        500: "Internal error",
        501: "Capability not implemented",
    }.items()
}
router = APIRouter(prefix="/api", responses=ERRORS)
Version = Annotated[int | None, Query(ge=1)]
Offset = Annotated[int, Query(ge=0)]
Limit = Annotated[int, Query(ge=1, le=100)]


@dataclass(frozen=True)
class Upload:
    name: str
    mime_type: str
    content: bytes


def service(request: Request):
    if request.app.state.service is None:
        raise ApiError(
            501, "not_implemented", "Cette capacité n’est pas encore disponible."
        )
    return request.app.state.service


async def read_upload(file: UploadFile, request: Request) -> Upload:
    limit = request.app.state.config.maximum_upload_bytes
    content = await file.read(limit + 1)
    if len(content) > limit:
        raise ApiError(
            413, "document_too_large", "Une pièce dépasse la taille autorisée."
        )
    return Upload(file.filename or "", file.content_type or "", content)


@router.get("/health", response_model=s.Health, tags=["System"])
def health(request: Request):
    return s.Health(
        status="ok",
        api_version="1.0.0",
        capabilities=request.app.state.settings.capabilities(),
    )


@router.get(
    "/claims/official-cases", response_model=list[s.OfficialCase], tags=["Claims"]
)
def official_cases(request: Request):
    return service(request).official_cases()


@router.get("/claims", response_model=s.ClaimPage, tags=["Claims"])
def claims(
    request: Request,
    offset: Offset = 0,
    limit: Limit = 20,
    search: Annotated[str | None, Query(max_length=100)] = None,
    route: s.Route | None = None,
):
    return service(request).list_claims(offset, limit, search, route)


@router.post("/claims", response_model=s.ClaimDetail, status_code=201, tags=["Claims"])
async def create_claim(
    request: Request,
    case_id: Annotated[s.ClaimId | None, Form()] = None,
    declaration: Annotated[UploadFile | None, File()] = None,
    files: Annotated[list[UploadFile] | None, File()] = None,
):
    handlers = service(request)
    if bool(case_id) == bool(declaration) or (case_id and files):
        raise ApiError(
            422,
            "invalid_import",
            "Fournissez soit un cas officiel, soit une déclaration et ses pièces.",
        )
    entries = files or []
    if len(entries) >= request.app.state.config.maximum_documents:
        raise ApiError(413, "too_many_documents", "Le dossier contient trop de pièces.")
    uploads = []
    total_bytes = 0
    for file in entries:
        upload = await read_upload(file, request)
        total_bytes += len(upload.content)
        if total_bytes > request.app.state.config.maximum_claim_bytes:
            raise ApiError(
                413, "claim_too_large", "Le dossier dépasse la taille autorisée."
            )
        uploads.append(upload)
    form = await read_upload(declaration, request) if declaration else None
    return await run_in_threadpool(handlers.create_claim, case_id, form, uploads)


@router.get("/claims/{id}", response_model=s.ClaimDetail, tags=["Claims"])
def claim(request: Request, id: s.ClaimId):
    return service(request).claim(id)


@router.post(
    "/claims/{id}/process",
    response_model=s.RunAccepted,
    status_code=202,
    tags=["Analysis"],
)
def process(request: Request, id: s.ClaimId, options: s.ProcessRequest | None = None):
    return service(request).process(id, options or s.ProcessRequest())


@router.get(
    "/claims/{id}/events",
    response_class=StreamingResponse,
    tags=["Analysis"],
    responses={
        200: {
            "description": "Named stage/done/failed events containing RunEvent JSON.",
            "content": {"text/event-stream": {"schema": {"type": "string"}}},
        }
    },
)
async def events(
    request: Request,
    id: s.ClaimId,
    run_id: str,
    last_event_id: Annotated[int | None, Header(alias="Last-Event-ID", ge=0)] = None,
):
    transport = service(request).events(id, run_id, last_event_id or 0)
    return StreamingResponse(
        transport,
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )


@router.get(
    "/claims/{id}/runs/{run_id}", response_model=s.RunDetails, tags=["Analysis"]
)
def run_status(request: Request, id: s.ClaimId, run_id: str):
    return service(request).run(id, run_id)


@router.get("/claims/{id}/evidence", response_model=s.EvidenceStore, tags=["Evidence"])
def evidence(request: Request, id: s.ClaimId, version: Version = None):
    return service(request).snapshot(id, version).evidence_snapshot


@router.get(
    "/claims/{id}/evidence/{eid}/source", response_model=s.SourceView, tags=["Evidence"]
)
def evidence_source(
    request: Request, id: s.ClaimId, eid: s.EvidenceId, version: Version = None
):
    return service(request).source(id, eid, version)


@router.get("/claims/{id}/decision", response_model=s.Decision, tags=["Decision"])
def decision(request: Request, id: s.ClaimId, version: Version = None):
    return service(request).snapshot(id, version).decision


@router.get("/claims/{id}/graph", response_model=s.EvidenceGraph, tags=["Evidence"])
def graph(request: Request, id: s.ClaimId, version: Version = None):
    return service(request).graph(id, version)


@router.get(
    "/claims/{id}/extensions", response_model=s.ExtensionReport, tags=["Evidence"]
)
def extensions(request: Request, id: s.ClaimId, version: Version = None):
    return service(request).snapshot(id, version).extensions


@router.post(
    "/claims/{id}/documents",
    response_model=s.DocumentAdded,
    status_code=202,
    tags=["Claims"],
)
async def add_document(
    request: Request, id: s.ClaimId, file: Annotated[UploadFile, File()]
):
    handlers = service(request)
    upload = await read_upload(file, request)
    return await run_in_threadpool(handlers.add_document, id, upload)


@router.get("/claims/{id}/versions", response_model=s.VersionHistory, tags=["Replay"])
def versions(request: Request, id: s.ClaimId):
    return service(request).versions(id)


@router.get("/claims/{id}/versions/diff", response_model=s.VersionDiff, tags=["Replay"])
def version_diff(
    request: Request,
    id: s.ClaimId,
    from_version: Annotated[int, Query(alias="from", ge=1)],
    to_version: Annotated[int, Query(alias="to", ge=1)],
):
    return service(request).version_diff(id, from_version, to_version)


@router.post("/claims/{id}/whatif", response_model=s.WhatIfResult, tags=["Decision"])
def what_if(request: Request, id: s.ClaimId, operations: s.WhatIfRequest):
    return service(request).what_if(id, operations)


@router.get("/claims/{id}/letter", response_model=s.DraftLetter, tags=["Decision"])
def letter(request: Request, id: s.ClaimId, version: Version = None):
    return service(request).letter(id, version)


@router.get("/claims/{id}/export", response_model=s.Export, tags=["Replay"])
def export(request: Request, id: s.ClaimId):
    return service(request).export(id)


@router.get("/review/queue", response_model=s.ReviewQueue, tags=["Review"])
def review_queue(
    request: Request,
    route: Literal["human_review", "fraud_review"] | None = None,
    offset: Offset = 0,
    limit: Limit = 20,
):
    return service(request).review_queue(route, offset, limit)


@router.post(
    "/claims/{id}/review/corrections",
    response_model=s.DecisionVersion,
    status_code=201,
    tags=["Review"],
)
def correct(request: Request, id: s.ClaimId, edits: s.ReviewRequest):
    return service(request).correct(id, edits)


@router.post("/redteam/run", response_model=s.RedTeamResults, tags=["Evaluation"])
def redteam_run(request: Request):
    return service(request).run_redteam()


@router.get("/redteam/results", response_model=s.RedTeamResults, tags=["Evaluation"])
def redteam_results(request: Request):
    return service(request).redteam_results()


@router.get(
    "/evaluation/results", response_model=s.EvaluationResults, tags=["Evaluation"]
)
def evaluation_results(request: Request):
    return service(request).evaluation_results()


@router.get("/dashboard/summary", response_model=s.DashboardSummary, tags=["Claims"])
def dashboard_summary(request: Request):
    return service(request).dashboard_summary()
