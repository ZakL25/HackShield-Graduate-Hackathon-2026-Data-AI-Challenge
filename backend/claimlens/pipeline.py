"""Run the specialists, validate their observations and publishable output."""

import argparse
from collections.abc import Callable
from dataclasses import asdict, dataclass
from pathlib import Path
from time import perf_counter

from .config import PipelineConfig, Settings, load_config
from .contracts import ContractCatalog
from .decision import Assessment, DecisionEngine
from .explain import explain
from .extensions.audio import LocalWhisper, analyze_audio
from .extensions.contract_rag import LocalBge
from .extensions.ocr import Tesseract, extract_pdf
from .extract import (
    TextPage,
    form_evidence,
    inventory_evidence,
    quote_evidence,
    source_for,
)
from .ingest import Catalog, ClaimBundle, StoredInput, validate_bundle
from .next_evidence import next_evidence
from .schemas import (
    AudioTranscript,
    ConsistencySummary,
    Decision,
    Evidence,
    EvidenceStore,
    ExtensionReport,
    FraudSummary,
    OcrPage,
    StageReport,
)
from .stability import critical_evidence
from .validation import validate_store
from .vision import Vision

EventSink = Callable[[str, str, float | None, str, list[str]], None]


@dataclass(frozen=True)
class Analysis:
    assessment: Assessment
    decision: Decision
    extensions: ExtensionReport


class Pipeline:
    def __init__(
        self,
        settings: Settings,
        config: PipelineConfig | None = None,
        catalog: Catalog | None = None,
    ):
        self.config = config or load_config()
        self.catalog = catalog or Catalog(self.config)
        models = (
            LocalBge(settings.bge_encoder, settings.bge_reranker or "", settings.device)
            if settings.bge_encoder
            else None
        )
        self.contract = ContractCatalog(self.catalog.contract_text(), models)
        self.vision = Vision(settings, self.config)
        self.ocr = (
            Tesseract(Path(settings.tesseract_dir)) if settings.tesseract_dir else None
        )
        self.whisper = (
            LocalWhisper(
                settings.whisper_model,
                settings.device,
                "int8" if settings.device == "cpu" else "float16",
                language=settings.whisper_language,
            )
            if settings.whisper_model
            else None
        )
        self.engine = DecisionEngine(self.config.rules)

    def analyze(
        self,
        bundle: ClaimBundle,
        version: int = 1,
        *,
        bypass_cache: bool = False,
        emit: EventSink | None = None,
    ) -> Analysis:
        notify = emit or (lambda *_: None)
        notify("ingestion", "started", None, "Validation du dossier", [])
        started = perf_counter()
        validate_bundle(bundle, self.config)
        form = next(
            doc
            for doc in bundle.documents
            if doc.document.mime_type == "application/json"
        )
        observations = form_evidence(bundle.claim, form)
        observations.append(inventory_evidence(form, bundle.documents))
        notify(
            "ingestion",
            "completed",
            (perf_counter() - started) * 1000,
            "Dossier validé",
            [item.evidence_id for item in observations],
        )
        report = ExtensionReport()

        def report_stage(stage: StageReport, items: list[Evidence] | None = None):
            report.stages.append(stage)
            notify(
                stage.name,
                stage.status,
                stage.elapsed_ms,
                stage.reason or stage.name,
                [item.evidence_id for item in items or []],
            )

        # Only the packaged synthetic catalogue provides a pre-verified quote.
        # Uploaded quotes cannot turn an unverified VLM location into a fact.
        catalog_quotes = (
            {
                doc.document.document_id: self._text(doc)
                for doc in bundle.documents
                if doc.document.mime_type == "text/plain"
                and doc.document.origin == "official"
            }
            if self.vision.vlm
            else {}
        )
        trusted_catalog_zones = tuple(
            item
            for entries, stage in catalog_quotes.values()
            if stage.status == "completed"
            for item in entries
            if item.attributes.get("kind") == "quote_zone"
        )
        for doc in bundle.documents:
            mime = doc.document.mime_type
            if mime.startswith("image/"):
                notify("vision", "started", None, "Analyse d’une image", [])
                result = self.vision.inspect(
                    doc, bypass_cache, trusted_catalog_zones=trusted_catalog_zones
                )
                observations.extend(result.evidence)
                report.vision.extend(result.reports)
                for stage in result.stages:
                    report_stage(
                        stage,
                        result.evidence
                        if stage.status in {"completed", "partial", "cached"}
                        else None,
                    )
            elif mime == "text/plain":
                entries, stage = catalog_quotes.get(
                    doc.document.document_id
                ) or self._text(doc)
                observations.extend(entries)
                report_stage(stage, entries)
            elif mime == "application/pdf":
                entries, stage, pages = self._pdf(doc)
                observations.extend(entries)
                report.ocr.extend(pages)
                report_stage(stage, entries)

        audio_files = [
            doc
            for doc in bundle.documents
            if doc.document.mime_type.startswith("audio/")
        ]
        if not audio_files:
            report_stage(
                StageReport(
                    name="whisper",
                    status="skipped",
                    elapsed_ms=0,
                    reason="Aucune déclaration audio facultative.",
                )
            )
        for doc in audio_files:
            entries, stage, transcript = self._audio(doc, bundle, observations)
            observations.extend(entries)
            if transcript:
                report.audio.append(transcript)
            report_stage(stage, entries)

        notify("contract_retrieval", "started", None, "Recherche des clauses", [])
        started = perf_counter()
        report.contract_retrieval = self.contract.search(bundle.claim.incident.type)
        clauses = self.contract.evidence(bundle.policy)
        observations.extend(clauses)
        report_stage(
            StageReport(
                name="contract_retrieval",
                status="completed",
                elapsed_ms=(perf_counter() - started) * 1000,
                reason=report.contract_retrieval.mode,
            ),
            clauses,
        )
        store = EvidenceStore(
            claim_id=bundle.claim.claim_id,
            evidences=observations,
            fraud=FraudSummary(score=0, signals=[]),
            consistency=ConsistencySummary(status="ambiguous", issues=[]),
        )
        notify(
            "arbitration", "started", None, "Contrôles et arbitrage déterministe", []
        )
        started = perf_counter()
        validate_store(store)
        assessment = self.engine.evaluate(store)
        decision = finish_decision(self.engine, assessment, version)
        validate_store(assessment.store)
        notify(
            "arbitration",
            "completed",
            (perf_counter() - started) * 1000,
            "Décision et citations vérifiées",
            decision.citations,
        )
        return Analysis(assessment, decision, report)

    @staticmethod
    def _text(doc: StoredInput) -> tuple[list[Evidence], StageReport]:
        started = perf_counter()
        try:
            try:
                text = doc.content.decode("utf-8-sig")
            except UnicodeDecodeError:
                text = doc.content.decode("cp1252")
            if "\x00" in text:
                raise ValueError("Devis TXT illisible.")
            entries, issue = quote_evidence(doc, [TextPage(text)])
        except (UnicodeError, ValueError):
            entries, issue = [], "Devis TXT illisible."
        return entries, StageReport(
            name="quote_text",
            status="partial"
            if issue and entries
            else "failed"
            if issue
            else "completed",
            elapsed_ms=(perf_counter() - started) * 1000,
            reason=issue,
        )

    def _pdf(self, doc: StoredInput):
        pdf = extract_pdf(source_for(doc), doc.content, self.ocr)
        entries = []
        quote_pages = []
        pages = []
        for page in pdf.pages:
            observed = Evidence.model_validate(page.evidence) if page.evidence else None
            if observed:
                entries.append(observed)
                quote_pages.append(
                    TextPage(
                        observed.attributes["text"],
                        page.number,
                        observed.attributes["extractor"],
                        observed.confidence,
                        observed.evidence_id,
                    )
                )
            pages.append(
                OcrPage(
                    document_id=doc.document.document_id,
                    page=page.number,
                    status=page.stage.status
                    if page.stage.status in {"completed", "failed", "unavailable"}
                    else "failed",
                    extractor=page.stage.name,
                    score=observed.confidence if observed else None,
                    evidence_id=observed.evidence_id if observed else None,
                    reason=page.stage.reason,
                )
            )
        quote, issue = quote_evidence(doc, quote_pages)
        stage = StageReport.model_validate(asdict(pdf.stage))
        if issue is not None and stage.status == "completed":
            stage = stage.model_copy(update={"status": "partial", "reason": issue})
        return entries + quote, stage, pages

    def _audio(
        self, doc: StoredInput, bundle: ClaimBundle, observations: list[Evidence]
    ):
        form = bundle.claim
        zones = sorted(
            {
                item.attributes["value"]
                for item in observations
                if item.attributes.get("kind") == "damage_observation"
                and item.attributes.get("visible")
                and item.attributes.get("value")
            }
        )
        references = {
            "incident_date": (form.incident.date.isoformat(),),
            "damage_zone": tuple(zones),
        }
        if form.estimated_amount_eur is not None:
            references["declared_amount_eur"] = (f"{form.estimated_amount_eur:.2f}",)
        if form.incident.damage_zone:
            references["damage_zone"] = tuple(
                sorted(set(zones) | {form.incident.damage_zone})
            )
        result = analyze_audio(source_for(doc), doc.content, self.whisper, references)
        by_field = {
            item.field: {
                "status": item.status,
                "audio_values": list(item.audio_values),
                "compared_values": list(item.compared_values),
            }
            for item in result.comparisons
        }
        evidence = []
        for item in result.evidence:
            values = dict(item)
            values["attributes"] = {
                **item["attributes"],
                "comparison": by_field.get(item["attributes"]["field"]),
            }
            evidence.append(Evidence.model_validate(values))
        transcript = None
        if result.transcript:
            transcript = AudioTranscript(
                document_id=doc.document.document_id,
                model_id=result.transcript.model,
                language=result.transcript.language,
                segments=[asdict(item) for item in result.transcript.segments],
                evidence_ids=[item.evidence_id for item in evidence],
            )
        return evidence, StageReport.model_validate(asdict(result.stage)), transcript


def finish_decision(
    engine: DecisionEngine, assessment: Assessment, version: int
) -> Decision:
    critical, truncated = critical_evidence(engine, assessment)
    return Decision(
        **assessment.decision.model_dump(),
        version=version,
        evidence_requests=next_evidence(assessment.decision.blockers),
        critical_evidence=critical,
        critical_evidence_truncated=truncated,
        explanation=explain(assessment.store, assessment.decision),
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("case_id")
    parser.add_argument("--evidence", type=Path)
    args = parser.parse_args()
    pipeline = Pipeline(Settings.from_env())
    result = pipeline.analyze(pipeline.catalog.official(args.case_id))
    if args.evidence:
        with args.evidence.open("x", encoding="utf-8") as target:
            target.write(result.assessment.store.model_dump_json(indent=2) + "\n")
    print(result.decision.model_dump_json(indent=2))


if __name__ == "__main__":
    main()
