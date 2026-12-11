"""Shared ClaimLens contracts. The starter JSON Schema remains authoritative."""

from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    JsonValue,
    StringConstraints,
    model_validator,
)

EvidenceId = Annotated[str, StringConstraints(pattern=r"^ev-[a-z0-9-]+$")]
ClauseId = Annotated[str, StringConstraints(pattern=r"^C-[0-9]+$")]
ClaimId = Annotated[str, StringConstraints(pattern=r"^[a-zA-Z0-9][a-zA-Z0-9_-]{0,79}$")]
UnitScore = Annotated[float, Field(ge=0, le=1, allow_inf_nan=False)]
Money = Annotated[
    float, Field(ge=0, le=1_000_000_000, multiple_of=0.01, allow_inf_nan=False)
]
VersionNumber = Annotated[int, Field(ge=1)]
Digest = Annotated[str, StringConstraints(pattern=r"^[a-f0-9]{64}$")]
Coverage = Literal["covered", "not_covered", "undetermined"]
Route = Literal["automatic", "human_review", "fraud_review"]
RiskLevel = Literal["low", "high", "unknown"]
EvidenceType = Literal["form", "image", "pdf", "audio", "contract"]
RunState = Literal["queued", "running", "completed", "failed"]
Zone = Literal[
    "avant",
    "arrière",
    "gauche",
    "droite",
    "avant gauche",
    "avant droit",
    "arrière gauche",
    "arrière droit",
]


class ContractModel(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class Incident(ContractModel):
    date: date
    type: Literal["collision", "mechanical_failure", "other"]
    description: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=5000)
    ]
    damage_zone: Zone | None = None
    location: str | None = Field(default=None, max_length=500)


class ClaimInput(ContractModel):
    claim_id: ClaimId
    domain: Literal["auto"] = "auto"
    policy_id: ClaimId
    incident: Incident
    estimated_amount_eur: Money | None = None
    reported_by: str | None = Field(default=None, max_length=100)


class Policy(ContractModel):
    policy_id: ClaimId
    product: str
    effective_from: date
    effective_to: date
    coverage: list[str]
    deductible_eur: Money

    @model_validator(mode="after")
    def ordered_period(self):
        if self.effective_from > self.effective_to:
            raise ValueError("La période de garantie est invalide")
        return self


class Evidence(ContractModel):
    evidence_id: EvidenceId
    source_type: EvidenceType
    claim: str = Field(min_length=1)
    confidence: UnitScore
    source_ref: str = Field(min_length=1)
    attributes: dict[str, JsonValue] = Field(default_factory=dict)


class FraudSummary(ContractModel):
    score: UnitScore
    signals: list[str]


class ConsistencySummary(ContractModel):
    status: Literal["consistent", "ambiguous", "inconsistent"]
    issues: list[str]


class EvidenceStore(ContractModel):
    claim_id: str
    domain: Literal["auto"] = "auto"
    evidences: list[Evidence]
    fraud: FraudSummary
    consistency: ConsistencySummary

    @model_validator(mode="after")
    def unique_evidence_ids(self):
        ids = {item.evidence_id for item in self.evidences}
        if len(ids) != len(self.evidences):
            raise ValueError("Les identifiants de preuves doivent être uniques")
        return self


class Finding(ContractModel):
    finding_id: str
    type: Literal["contradiction", "ambiguity", "risk_signal", "coverage", "blocker"]
    evidence_ids: list[EvidenceId]
    clause_ids: list[ClauseId]
    rule_id: str
    unknowns: list[str] = Field(default_factory=list)
    message: str


class RiskSignal(ContractModel):
    rule_id: str
    label: str
    status: Literal["present", "absent", "unavailable", "not_applicable"]
    contribution: UnitScore
    evidence_ids: list[EvidenceId] = Field(default_factory=list)
    material: bool = False


class RiskScore(ContractModel):
    score: UnitScore
    level: RiskLevel
    threshold: UnitScore
    signals: list[RiskSignal]
    unavailable_checks: list[str]


class Blocker(ContractModel):
    code: str
    message: str
    evidence_ids: list[EvidenceId]
    clause_ids: list[ClauseId]


class EvidenceRequest(ContractModel):
    blocker_code: str
    request_text: str
    verifies: str
    clause_ids: list[ClauseId]
    accepted_formats: list[str]


class DecisionCore(ContractModel):
    claim_id: str
    coverage_decision: Coverage
    route: Route
    fraud_risk: RiskLevel
    risk: RiskScore
    eligible_amount_eur: Money | None
    deductible_applied_eur: Money | None
    confidence: UnitScore
    needs_human_review: bool
    citations: list[EvidenceId]
    clause_ids: list[ClauseId]
    findings: list[Finding]
    blockers: list[Blocker]

    @model_validator(mode="after")
    def consistent_decision(self):
        if self.fraud_risk != self.risk.level:
            raise ValueError("Le niveau de risque est incohérent")
        if self.needs_human_review != (self.route != "automatic"):
            raise ValueError("Le routage est incohérent")
        if (self.coverage_decision == "undetermined") != self.needs_human_review:
            raise ValueError("La couverture et le routage sont incohérents")
        if self.coverage_decision == "covered":
            if self.eligible_amount_eur is None or self.deductible_applied_eur is None:
                raise ValueError(
                    "Une décision couverte doit publier le montant et la franchise"
                )
        elif (
            self.eligible_amount_eur is not None
            or self.deductible_applied_eur is not None
        ):
            raise ValueError(
                "Le montant et la franchise restent indéterminés hors acceptation"
            )
        return self


class DecisionSignature(ContractModel):
    coverage_decision: Coverage
    route: Route
    fraud_risk: RiskLevel
    eligible_amount_eur: Money | None
    observed_risk: UnitScore


class CriticalEvidence(ContractModel):
    evidence_id: EvidenceId
    before: DecisionSignature
    after: DecisionSignature


class ExplanationAssertion(ContractModel):
    finding_id: str
    text: str
    evidence_ids: list[EvidenceId]
    clause_ids: list[ClauseId]


class VerifiedExplanation(ContractModel):
    method: Literal["deterministic_template"]
    verified: bool
    assertions: list[ExplanationAssertion]
    rejected_count: int = Field(ge=0)


class Decision(DecisionCore):
    version: VersionNumber
    evidence_requests: list[EvidenceRequest]
    critical_evidence: list[CriticalEvidence]
    critical_evidence_truncated: bool
    explanation: VerifiedExplanation


class Document(ContractModel):
    document_id: str
    name: str
    mime_type: str
    sha256: Digest
    size_bytes: int = Field(ge=1)
    origin: Literal["official", "uploaded", "generated"]


class ClaimSummary(ContractModel):
    claim_id: ClaimId
    created_at: datetime
    updated_at: datetime
    case_id: ClaimId | None
    version: VersionNumber | None
    coverage_decision: Coverage | None
    route: Route | None
    fraud_risk: RiskLevel | None
    observed_risk: UnitScore | None


class ClaimDetail(ClaimSummary):
    documents: list[Document]
    active_run_id: str | None


class ClaimPage(ContractModel):
    items: list[ClaimSummary]
    total: int = Field(ge=0)
    offset: int = Field(ge=0)
    limit: int = Field(ge=1)


class OfficialCase(ContractModel):
    case_id: ClaimId
    incident_type: str
    document_count: int = Field(ge=1)


class ErrorInfo(ContractModel):
    code: str
    message: str
    details: dict[str, JsonValue] = Field(default_factory=dict)


class ErrorEnvelope(ContractModel):
    error: ErrorInfo


class Health(ContractModel):
    status: Literal["ok"]
    api_version: str
    capabilities: dict[str, Literal["disabled", "configured"]]


class ProcessRequest(ContractModel):
    bypass_cache: bool = False


class RunAccepted(ContractModel):
    run_id: str
    claim_id: ClaimId
    status: Literal["queued"] = "queued"


class DocumentAdded(ContractModel):
    document: Document
    run: RunAccepted


class RunEvent(ContractModel):
    run_id: str
    sequence: int = Field(ge=1)
    timestamp: datetime
    step: str
    status: Literal[
        "started", "completed", "failed", "cached", "skipped", "partial", "unavailable"
    ]
    duration_ms: float | None = Field(default=None, ge=0)
    summary: str
    evidence_ids: list[EvidenceId] = Field(default_factory=list)
    version: VersionNumber | None = None
    error: ErrorInfo | None = None


class RunDetails(ContractModel):
    run_id: str
    claim_id: ClaimId
    status: RunState
    created_at: datetime
    version: VersionNumber | None = None
    error: ErrorInfo | None = None
    events: list[RunEvent]


class SourceView(ContractModel):
    evidence_id: EvidenceId
    version: VersionNumber
    source_ref: str
    mime_type: str
    document_id: str | None = None
    page: int | None = Field(default=None, ge=1)
    text: str | None = None
    content_base64: str | None = None
    start_seconds: float | None = Field(default=None, ge=0)
    end_seconds: float | None = Field(default=None, ge=0)
    limits: list[str] = Field(default_factory=list)


class GraphNode(ContractModel):
    id: str
    kind: Literal["claim", "evidence", "clause", "finding"]
    label: str
    evidence_id: EvidenceId | None = None
    clause_id: ClauseId | None = None


class GraphEdge(ContractModel):
    id: str
    source: str
    target: str
    relation: Literal["contains", "supports", "contradicts", "clause", "uncertain"]


class EvidenceGraph(ContractModel):
    version: VersionNumber
    nodes: list[GraphNode]
    edges: list[GraphEdge]


class MaskGeometry(ContractModel):
    encoding: Literal["rle-row-major"]
    width: int = Field(gt=0)
    height: int = Field(gt=0)
    counts: list[Annotated[int, Field(ge=0)]]


class ImageFinding(ContractModel):
    evidence_id: EvidenceId
    source_ref: str
    extractor: str
    model_id: str | None
    input_kind: Literal["svg_illustration", "photo", "other_raster"]
    category: str | None
    bbox_xyxy_px: tuple[float, float, float, float] | None
    mask: MaskGeometry | None
    severity: str | None
    score: UnitScore
    score_type: str | None
    related_evidence_ids: list[EvidenceId]
    limits: list[str]


class AudioSegment(ContractModel):
    start: float = Field(ge=0)
    end: float = Field(gt=0)
    text: str


class AudioTranscript(ContractModel):
    document_id: str
    model_id: str
    language: str
    segments: list[AudioSegment]
    evidence_ids: list[EvidenceId]


class OcrPage(ContractModel):
    document_id: str
    page: int = Field(ge=1)
    status: Literal["completed", "failed", "unavailable"]
    extractor: str
    score: UnitScore | None
    evidence_id: EvidenceId | None
    reason: str | None


class RagHit(ContractModel):
    clause_id: ClauseId
    rank: int = Field(ge=1)
    score: float | None
    score_type: Literal["bm25", "rrf", "reranker"] | None


class ContractRetrieval(ContractModel):
    mode: Literal["exhaustive_bm25", "bm25", "hybrid_rrf", "hybrid_reranked"]
    hits: list[RagHit]
    limits: list[str]


class StageReport(ContractModel):
    name: str
    status: Literal[
        "completed", "partial", "failed", "unavailable", "skipped", "cached"
    ]
    elapsed_ms: float = Field(ge=0)
    reason: str | None = None
    model: str | None = None


class ExtensionReport(ContractModel):
    vision: list[ImageFinding] = Field(default_factory=list)
    audio: list[AudioTranscript] = Field(default_factory=list)
    ocr: list[OcrPage] = Field(default_factory=list)
    contract_retrieval: ContractRetrieval | None = None
    stages: list[StageReport] = Field(default_factory=list)


class DraftLetter(ContractModel):
    claim_id: ClaimId
    decision_version: VersionNumber
    subject: str
    text: str
    evidence_ids: list[EvidenceId]
    clause_ids: list[ClauseId]
    status: Literal["draft"]


class EvidenceCorrection(ContractModel):
    evidence_id: EvidenceId
    field: Literal["date", "amount_eur", "zone"]
    value: str = Field(min_length=1, max_length=50)
    statement: str = Field(min_length=1, max_length=2000)
    reason: str = Field(min_length=1, max_length=2000)
    supporting_ref: str = Field(min_length=1, max_length=300)


class ReviewRequest(ContractModel):
    expected_version: VersionNumber
    corrections: list[EvidenceCorrection] = Field(min_length=1, max_length=10)


class ReviewIntervention(ContractModel):
    actor_id: str
    timestamp: datetime
    from_version: VersionNumber
    replacements: list[tuple[EvidenceId, EvidenceId]]
    corrections: list[EvidenceCorrection]


class ReviewQueue(ContractModel):
    items: list[ClaimSummary]
    total: int = Field(ge=0)
    offset: int = Field(ge=0)
    limit: int = Field(ge=1)


class DecisionVersion(ContractModel):
    version: VersionNumber
    timestamp: datetime
    trigger: str
    evidence_snapshot: EvidenceStore
    document_hashes: dict[str, Digest]
    ruleset_hash: Digest
    ruleset: dict[str, JsonValue]
    decision: Decision
    extensions: ExtensionReport
    intervention: ReviewIntervention | None = None
    prev_hash: Digest | None
    hash: Digest


class VersionSummary(ContractModel):
    version: VersionNumber
    timestamp: datetime
    trigger: str
    decision: DecisionSignature
    intervention: ReviewIntervention | None
    hash: Digest


class VersionHistory(ContractModel):
    items: list[VersionSummary]
    chain_valid: bool
    head_hash: Digest | None


class VersionDiff(ContractModel):
    from_version: VersionNumber
    to_version: VersionNumber
    evidence_added: list[EvidenceId]
    evidence_removed: list[EvidenceId]
    evidence_revised: list[tuple[EvidenceId, EvidenceId]]
    rules_added: list[str]
    rules_resolved: list[str]
    before: DecisionSignature
    after: DecisionSignature


class DisableEvidence(ContractModel):
    operation: Literal["disable"]
    evidence_id: EvidenceId


class ReplaceValue(ContractModel):
    operation: Literal["replace"]
    evidence_id: EvidenceId
    field: Literal["date", "amount_eur", "zone"]
    value: str | Money


WhatIfOperation = Annotated[
    DisableEvidence | ReplaceValue, Field(discriminator="operation")
]


class WhatIfRequest(ContractModel):
    base_version: VersionNumber
    operations: list[WhatIfOperation] = Field(min_length=1, max_length=30)


class WhatIfResult(ContractModel):
    what_if: Literal[True] = True
    base_version: VersionNumber
    before: DecisionSignature
    after: DecisionCore
    evidence: EvidenceStore
    evidence_requests: list[EvidenceRequest]
    explanation: VerifiedExplanation


class Export(ContractModel):
    claim: ClaimDetail
    history: VersionHistory
    versions: list[DecisionVersion]


class DashboardSummary(ContractModel):
    processed: int = Field(ge=0)
    review_rate: UnitScore | None
    mean_risk: UnitScore | None
    mean_latency_ms: float | None = Field(ge=0)
    mean_cost_eur: Money | None
    decisions: dict[Coverage, int]
    routes: dict[Route, int]
    recent: list[ClaimSummary]


class RedTeamCase(ContractModel):
    id: str
    label: str
    expected: str
    observed: str | None
    status: Literal["pass", "fail", "skipped"]
    mode: Literal["controlled", "real"]
    elapsed_ms: float | None = Field(ge=0)


class RedTeamResults(ContractModel):
    schema_version: Literal["1"] = "1"
    status: Literal["not_run", "completed"]
    cases: list[RedTeamCase]


class MetamorphicProperty(ContractModel):
    property_id: str
    status: Literal["pass", "fail", "skipped"]
    examples: int = Field(ge=0)
    violations: int = Field(ge=0)


class MetamorphicResults(ContractModel):
    schema_version: Literal["1"] = "1"
    properties: list[MetamorphicProperty]


class BenchmarkResults(ContractModel):
    schema_version: Literal["vericlaim-holdout-1"]
    evaluation_cases: int = Field(ge=0)
    groups: list[dict[str, JsonValue]]
    modalities: list[dict[str, JsonValue]]
    untested_modalities: list[str]
    unavailable_cases: list[dict[str, JsonValue]]
    decision_mismatches: list[dict[str, JsonValue]]
    extraction_errors: list[dict[str, JsonValue]]
    false_positives: list[dict[str, JsonValue]]
    false_negatives: list[dict[str, JsonValue]]


class EvaluationResults(ContractModel):
    status: Literal["not_run", "completed"]
    metrics: BenchmarkResults | None
    metamorphic: MetamorphicResults | None
