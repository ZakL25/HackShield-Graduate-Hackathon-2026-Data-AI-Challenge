"""Application orchestration, versioned sources and durable analysis runs."""

import asyncio
import base64
import json
import logging
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from datetime import datetime
from decimal import Decimal
from hashlib import sha256
from pathlib import Path
from threading import Lock
from time import perf_counter

from fastapi.concurrency import run_in_threadpool
from pydantic import ValidationError

from backend.claimlens.config import ROOT, PipelineConfig, RuleSet, Settings
from backend.claimlens.decision import DecisionEngine
from backend.claimlens.extensions.contract_rag import Citation, Clause
from backend.claimlens.extensions.decision_letter import (
    LetterInput,
    Reason,
    draft_letter,
)
from backend.claimlens.extensions.evidence import DependencyUnavailable
from backend.claimlens.extensions.review import (
    Correction,
    Intervention,
    Recalculated,
    ReviewConflict,
    ReviewService,
    Snapshot,
    review_queue,
)
from backend.claimlens.history import compare, history
from backend.claimlens.ingest import (
    Catalog,
    ClaimBundle,
    ClaimError,
    build_document,
    parse_declaration,
    validate_bundle,
)
from backend.claimlens.pipeline import Pipeline, finish_decision
from backend.claimlens.redteam import run_checks
from backend.claimlens.schemas import (
    BenchmarkResults,
    ClaimPage,
    DashboardSummary,
    DocumentAdded,
    DraftLetter,
    ErrorInfo,
    EvaluationResults,
    EvidenceGraph,
    EvidenceStore,
    Export,
    GraphEdge,
    GraphNode,
    MetamorphicResults,
    ProcessRequest,
    RedTeamResults,
    ReviewIntervention,
    ReviewQueue,
    ReviewRequest,
    SourceView,
    WhatIfRequest,
)
from backend.claimlens.validation import (
    CitationError,
    validate_citations,
    validate_store,
)
from backend.claimlens.vision import Vision
from backend.claimlens.whatif import simulate

from .routes import Upload
from .store import Store

LOGGER = logging.getLogger(__name__)


class ApplicationService:
    def __init__(self, settings: Settings, config: PipelineConfig):
        self.settings = settings
        self.config = config
        self.store = Store(settings.state_dir, config.sse_buffer_per_run)
        self.store.interrupt_stale_runs()
        self.catalog = Catalog(config)
        self.pipeline = Pipeline(settings, config, self.catalog)
        self._workers = ThreadPoolExecutor(
            max_workers=2, thread_name_prefix="claimlens"
        )
        self._redteam_lock = Lock()

    def close(self):
        self._workers.shutdown(wait=True)

    def official_cases(self):
        return self.catalog.cases()

    def create_claim(
        self, case_id: str | None, form: Upload | None, files: list[Upload]
    ):
        if case_id:
            return self.store.create(self.catalog.official(case_id))
        if form is None:
            raise ClaimError("invalid_import", "Une déclaration JSON est requise.")
        declaration = build_document(
            form.name,
            form.content,
            self.config,
            declaration=True,
            declared_mime=form.mime_type,
        )
        claim = parse_declaration(declaration.content)
        docs = [
            declaration,
            *(
                build_document(
                    file.name, file.content, self.config, declared_mime=file.mime_type
                )
                for file in files
            ),
        ]
        return self.store.create(
            validate_bundle(
                ClaimBundle(claim, self.catalog.policy(claim.policy_id), tuple(docs)),
                self.config,
            )
        )

    def list_claims(self, offset, limit, search, route):
        term = (search or "").strip().casefold()
        rows = [
            item
            for item in self.store.summaries()
            if (route is None or route == item.route)
            and (
                not term
                or term in item.claim_id.casefold()
                or term in (item.case_id or "").casefold()
            )
        ]
        return ClaimPage(
            items=rows[offset : offset + limit],
            total=len(rows),
            offset=offset,
            limit=limit,
        )

    def claim(self, identifier):
        return self.store.detail(identifier)

    def process(self, identifier: str, options: ProcessRequest):
        run = self.store.start(identifier)
        self._workers.submit(
            self._analyze, identifier, run.run_id, options.bypass_cache, None
        )
        return run

    def add_document(self, identifier: str, upload: Upload):
        item = build_document(
            upload.name, upload.content, self.config, declared_mime=upload.mime_type
        )
        run = self.store.start(
            identifier,
            item,
            (self.config.maximum_documents, self.config.maximum_claim_bytes),
        )
        self._workers.submit(
            self._analyze, identifier, run.run_id, False, item.document.document_id
        )
        return DocumentAdded(document=item.document, run=run)

    def _analyze(
        self, identifier: str, run_id: str, bypass: bool, addition: str | None
    ):
        started = perf_counter()
        try:
            self.store.mark_running(run_id)
            bundle = self.store.bundle(identifier)
            current = self.store.detail(identifier).version or 0
            result = self.pipeline.analyze(
                bundle,
                current + 1,
                bypass_cache=bypass,
                emit=lambda *event: self.store.event(run_id, *event),
            )
            trigger = (
                f"evidence_added:{addition}"
                if addition
                else "reprocess"
                if current
                else "initial"
            )
            hashes = {
                item.document.document_id: item.document.sha256
                for item in bundle.documents
            }
            self.store.publish(
                identifier,
                current,
                result.assessment.store,
                result.decision,
                result.extensions,
                self.pipeline.engine.rules.model_dump(mode="json"),
                hashes,
                trigger,
                run_id=run_id,
                elapsed_ms=(perf_counter() - started) * 1000,
            )
        except ClaimError as error:
            self.store.fail(
                run_id,
                ErrorInfo(code=error.code, message=str(error), details=error.details),
            )
        except Exception:
            LOGGER.exception("ClaimLens analysis failed for run %s", run_id)
            self.store.fail(
                run_id,
                ErrorInfo(
                    code="analysis_failed",
                    message="L’analyse a échoué avant publication.",
                ),
            )

    def run(self, identifier: str, run_id: str):
        return self.store.run(identifier, run_id)

    def events(self, identifier: str, run_id: str, after: int):
        self.store.run(identifier, run_id, after)
        return self._stream(identifier, run_id, after)

    async def _stream(self, identifier: str, run_id: str, after: int):
        last_seen = perf_counter()
        while True:
            run = await run_in_threadpool(self.store.run, identifier, run_id, after)
            for event in run.events:
                name = event.step if event.step in {"done", "failed"} else "stage"
                yield f"id: {event.sequence}\nevent: {name}\ndata: {event.model_dump_json()}\n\n"
                after = event.sequence
                last_seen = perf_counter()
            if run.status in {"completed", "failed"}:
                return
            if perf_counter() - last_seen >= 10:
                yield ": heartbeat\n\n"
                last_seen = perf_counter()
            await asyncio.sleep(0.25)

    def snapshot(self, identifier, version=None):
        snapshot = self.store.snapshot(identifier, version)
        self._validate_snapshot(snapshot)
        return snapshot

    @staticmethod
    def _validate_snapshot(snapshot):
        decision = snapshot.decision
        try:
            validate_citations(
                snapshot.evidence_snapshot, decision, decision.explanation
            )
        except CitationError as error:
            raise ClaimError(
                "invalid_published_citations",
                "Les citations de cette version ne peuvent pas être vérifiées.",
                500,
            ) from error

    def source(self, identifier: str, evidence_id: str, version: int | None):
        snapshot = self.snapshot(identifier, version)
        evidence = next(
            (
                entry
                for entry in snapshot.evidence_snapshot.evidences
                if entry.evidence_id == evidence_id
            ),
            None,
        )
        if evidence is None:
            raise ClaimError(
                "evidence_not_found",
                "Cette preuve est introuvable dans la version demandée.",
                404,
            )
        at = evidence.attributes
        fields = dict(
            evidence_id=evidence_id,
            version=snapshot.version,
            source_ref=evidence.source_ref,
            page=at.get("page"),
            start_seconds=at.get("start_seconds"),
            end_seconds=at.get("end_seconds"),
            limits=list(at.get("limits", [])),
        )
        text = (
            at.get("source_text")
            or at.get("clause_text")
            or at.get("text")
            or at.get("excerpt")
        )
        if at.get("policy"):
            text = json.dumps(at["policy"], ensure_ascii=False, indent=2)
        if not evidence.source_ref.startswith("document:"):
            return SourceView(
                **fields, mime_type="text/plain", text=text or evidence.claim
            )
        doc_id = evidence.source_ref.removeprefix("document:").split("#", 1)[0]
        if doc_id not in snapshot.document_hashes:
            raise ClaimError(
                "source_not_found",
                "La pièce source n’est pas incluse dans cette version.",
                404,
            )
        doc = self.store.document(identifier, doc_id)
        if sha256(doc.content).hexdigest() != snapshot.document_hashes[doc_id]:
            raise ClaimError(
                "source_integrity_error",
                "L’empreinte de la pièce source a changé.",
                409,
            )
        mime = doc.document.mime_type
        raster = None
        if mime in {"image/png", "image/jpeg"}:
            raster = doc.content
        elif mime == "image/svg+xml":
            try:
                raster = Vision.rasterize_svg(doc)
                mime = "image/png"
            except (DependencyUnavailable, ValueError, OSError):
                fields["limits"].append(
                    "Le raster de l’illustration n’est pas disponible."
                )
                mime = "text/plain"
        elif mime.startswith("audio/"):
            raster = doc.content
        return SourceView(
            **fields,
            document_id=doc_id,
            mime_type=mime,
            text=text or evidence.claim,
            content_base64=base64.b64encode(raster).decode("ascii")
            if raster is not None
            else None,
        )

    def graph(self, identifier: str, version: int | None):
        snapshot = self.snapshot(identifier, version)
        claim_node = f"claim:{identifier}"
        nodes = [GraphNode(id=claim_node, kind="claim", label=identifier)]
        edges = []

        def edge(source, target, relation):
            edges.append(
                GraphEdge(
                    id=f"{source}:{target}:{relation}",
                    source=source,
                    target=target,
                    relation=relation,
                )
            )

        clause_nodes = {}
        for entry in snapshot.evidence_snapshot.evidences:
            clause = entry.attributes.get("clause_id")
            nodes.append(
                GraphNode(
                    id=entry.evidence_id,
                    kind="clause" if clause else "evidence",
                    label=entry.claim,
                    evidence_id=entry.evidence_id,
                    clause_id=clause,
                )
            )
            edge(claim_node, entry.evidence_id, "contains")
            if clause:
                clause_nodes[clause] = entry.evidence_id
        for finding in snapshot.decision.findings:
            nodes.append(
                GraphNode(id=finding.finding_id, kind="finding", label=finding.message)
            )
            relation = (
                "contradicts"
                if finding.type == "contradiction"
                else "uncertain"
                if finding.type in {"blocker", "ambiguity"}
                else "supports"
            )
            for reference in finding.evidence_ids:
                edge(finding.finding_id, reference, relation)
            for clause in finding.clause_ids:
                edge(finding.finding_id, clause_nodes[clause], "clause")
        return EvidenceGraph(version=snapshot.version, nodes=nodes, edges=edges)

    def versions(self, identifier):
        return history(self.store.all_versions(identifier))

    def version_diff(self, identifier, old, new):
        return compare(self.snapshot(identifier, old), self.snapshot(identifier, new))

    def what_if(self, identifier: str, changes: WhatIfRequest):
        snapshot = self.snapshot(identifier, changes.base_version)
        try:
            return simulate(snapshot, changes)
        except (ValueError, TypeError) as error:
            raise ClaimError(
                "invalid_simulation",
                "La simulation ne permet pas de recalculer une décision valide.",
            ) from error

    def letter(self, identifier, version):
        snapshot = self.snapshot(identifier, version)
        decision = snapshot.decision
        clauses = {
            item.attributes["clause_id"]: Clause(
                item.attributes["clause_id"],
                item.claim,
                item.attributes["clause_text"],
                item.attributes["start_line"],
            )
            for item in snapshot.evidence_snapshot.evidences
            if item.attributes.get("kind") == "clause"
        }
        approved = {}
        reasons = []
        for item in decision.findings:
            citations = []
            for clause_id in item.clause_ids:
                clause = clauses[clause_id]
                citations.append(Citation(item.finding_id, clause_id, clause.text))
                approved[(item.finding_id, clause_id)] = frozenset({clause.text})
            reasons.append(
                Reason(
                    item.finding_id,
                    item.message,
                    tuple(item.evidence_ids),
                    tuple(citations),
                )
            )
        draft = draft_letter(
            LetterInput(
                identifier,
                snapshot.version,
                decision.coverage_decision,
                decision.route,
                tuple(reasons),
                Decimal(str(decision.eligible_amount_eur))
                if decision.eligible_amount_eur is not None
                else None,
                Decimal(str(decision.deductible_applied_eur))
                if decision.deductible_applied_eur is not None
                else None,
                tuple(item.request_text for item in decision.evidence_requests),
            ),
            evidence_ids=frozenset(
                item.evidence_id for item in snapshot.evidence_snapshot.evidences
            ),
            clauses=tuple(clauses.values()),
            approved_spans=approved,
        )
        return DraftLetter.model_validate(asdict(draft))

    def export(self, identifier):
        versions = self.store.all_versions(identifier)
        for snapshot in versions:
            self._validate_snapshot(snapshot)
        return Export(
            claim=self.claim(identifier), history=history(versions), versions=versions
        )

    def review_queue(self, route, offset, limit):
        rows = self.store.summaries()
        candidates = [
            Snapshot(item.claim_id, item.version, item.route, item.updated_at, {})
            for item in rows
            if item.version and item.route in {"human_review", "fraud_review"}
        ]
        order = [item.claim_id for item in review_queue(candidates, route)]
        by_id = {item.claim_id: item for item in rows}
        return ReviewQueue(
            items=[by_id[item] for item in order[offset : offset + limit]],
            total=len(order),
            offset=offset,
            limit=limit,
        )

    def correct(self, identifier: str, edits: ReviewRequest):
        baseline = self.snapshot(identifier)
        engine = DecisionEngine(RuleSet.model_validate(baseline.ruleset))

        def recompute(payload: dict):
            original = {
                item.evidence_id: item for item in baseline.evidence_snapshot.evidences
            }
            for item in payload["evidences"]:
                attributes = item.get("attributes", {})
                previous = original.get(attributes.get("supersedes"))
                if previous and previous.attributes.get("quote_id"):
                    attributes["quote_id"] = previous.attributes["quote_id"]
            corrected = EvidenceStore.model_validate(payload)
            validate_store(corrected)
            result = engine.evaluate(corrected)
            return Recalculated(
                result.store.model_dump(mode="json"),
                result.decision.model_dump(mode="json"),
            )

        def authorize_source(claim_id: str, ref: str) -> bool:
            if not ref.startswith("document:"):
                return False
            doc, locator_marker, _ = ref.removeprefix("document:").partition("#")
            return (
                claim_id == identifier
                and doc in baseline.document_hashes
                and (
                    not locator_marker
                    or any(
                        item.source_ref == ref
                        for item in baseline.evidence_snapshot.evidences
                    )
                )
            )

        repository = ReviewAdapter(self, baseline, engine)
        service = ReviewService(
            repository,
            recompute,
            authorize_source,
            {
                ("incident_date", "date"): ("value", "date"),
                ("declared_amount", "amount_eur"): ("value", "amount_eur"),
                ("declared_zone", "zone"): ("value", "zone"),
                ("quote_date", "date"): ("value", "date"),
                ("quote_amount", "amount_eur"): ("value", "amount_eur"),
                ("quote_zone", "zone"): ("value", "zone"),
            },
        )
        try:
            service.apply(
                identifier,
                edits.expected_version,
                self.settings.review_actor,
                tuple(Correction(**item.model_dump()) for item in edits.corrections),
            )
        except ReviewConflict as error:
            raise ClaimError("review_conflict", str(error), 409) from error
        except ClaimError:
            raise
        except (ValueError, TypeError) as error:
            raise ClaimError(
                "invalid_correction", "La correction ou son justificatif est invalide."
            ) from error
        return repository.published

    def dashboard_summary(self):
        rows = self.store.summaries()
        processed = [item for item in rows if item.version]
        total = len(processed)
        return DashboardSummary(
            processed=total,
            review_rate=sum(item.route != "automatic" for item in processed) / total
            if total
            else None,
            mean_risk=sum(item.observed_risk for item in processed) / total
            if total
            else None,
            mean_latency_ms=self.store.mean_latency(),
            mean_cost_eur=None,
            decisions=dict(Counter(item.coverage_decision for item in processed)),
            routes=dict(Counter(item.route for item in processed)),
            recent=rows[:8],
        )

    def run_redteam(self):
        with self._redteam_lock:
            result = run_checks(self.config)
            path = self.settings.state_dir / "redteam.json"
            pending = path.with_suffix(".tmp")
            pending.write_text(
                result.model_dump_json(indent=2) + "\n", encoding="utf-8"
            )
            pending.replace(path)
        return result

    def redteam_results(self):
        return self._artifact(
            self.settings.state_dir / "redteam.json", RedTeamResults
        ) or RedTeamResults(status="not_run", cases=[])

    def evaluation_results(self):
        metrics = self._artifact(ROOT / "results/metrics.json", BenchmarkResults)
        metamorphic = self._artifact(
            ROOT / "results/metamorphic.json", MetamorphicResults
        )
        return EvaluationResults(
            status="completed" if metrics or metamorphic else "not_run",
            metrics=metrics,
            metamorphic=metamorphic,
        )

    @staticmethod
    def _artifact(path: Path, model):
        if not path.is_file():
            return None
        try:
            return model.model_validate_json(path.read_bytes())
        except (OSError, ValidationError) as error:
            raise ClaimError(
                "invalid_evaluation_artifact",
                "Le résultat d’évaluation ne respecte pas le contrat.",
            ) from error


class ReviewAdapter:
    def __init__(self, service, baseline, engine):
        self.service = service
        self.baseline = baseline
        self.engine = engine
        self.published = None

    def current(self, claim_id: str) -> Snapshot:
        item = self.service.snapshot(claim_id)
        return Snapshot(
            claim_id,
            item.version,
            item.decision.route,
            item.timestamp,
            item.evidence_snapshot.model_dump(mode="json"),
        )

    def compare_and_publish_review(
        self,
        claim_id: str,
        expected_version: int,
        result: Recalculated,
        intervention: Intervention,
    ) -> Snapshot:
        if expected_version != self.baseline.version:
            raise ReviewConflict("La version du dossier a changé")
        assessed = self.engine.evaluate(
            EvidenceStore.model_validate(result.evidence_store)
        )
        decision = finish_decision(self.engine, assessed, expected_version + 1)
        event = ReviewIntervention(
            actor_id=intervention.actor_id,
            timestamp=datetime.fromisoformat(intervention.timestamp),
            from_version=intervention.from_version,
            replacements=list(intervention.replacements),
            corrections=[asdict(item) for item in intervention.corrections],
        )
        live_ids = {item.evidence_id for item in assessed.store.evidences}
        extensions = self.baseline.extensions.model_copy(
            update={
                "vision": [
                    item
                    for item in self.baseline.extensions.vision
                    if item.evidence_id in live_ids
                ],
                "audio": [
                    item.model_copy(
                        update={
                            "evidence_ids": [
                                eid for eid in item.evidence_ids if eid in live_ids
                            ]
                        }
                    )
                    for item in self.baseline.extensions.audio
                ],
                "ocr": [
                    item
                    for item in self.baseline.extensions.ocr
                    if item.evidence_id is None or item.evidence_id in live_ids
                ],
            }
        )
        self.published = self.service.store.publish(
            claim_id,
            expected_version,
            assessed.store,
            decision,
            extensions,
            self.baseline.ruleset,
            self.baseline.document_hashes,
            "human_correction",
            intervention=event,
        )
        return self.current(claim_id)
