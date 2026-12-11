"""SQLite state, immutable documents, runs and append-only decision versions."""

import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from backend.claimlens.history import digest_json, seal, snapshot_hash
from backend.claimlens.ingest import ClaimBundle, ClaimError, StoredInput
from backend.claimlens.schemas import (
    ClaimDetail,
    ClaimInput,
    ClaimSummary,
    Decision,
    DecisionVersion,
    Document,
    ErrorInfo,
    EvidenceStore,
    ExtensionReport,
    Policy,
    ReviewIntervention,
    RunAccepted,
    RunDetails,
    RunEvent,
)


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


_SCHEMA = """
CREATE TABLE IF NOT EXISTS claims (
    id TEXT PRIMARY KEY, case_id TEXT, form TEXT NOT NULL, policy TEXT NOT NULL,
    created TEXT NOT NULL, updated TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS documents (
    claim_id TEXT REFERENCES claims(id), id TEXT NOT NULL,
    position INTEGER NOT NULL, metadata TEXT NOT NULL, content BLOB NOT NULL,
    PRIMARY KEY (claim_id, id), UNIQUE (claim_id, position)
);
CREATE TABLE IF NOT EXISTS versions (
    claim_id TEXT REFERENCES claims(id), number INTEGER NOT NULL, snapshot TEXT NOT NULL,
    PRIMARY KEY (claim_id, number)
);
CREATE TABLE IF NOT EXISTS runs (
    id TEXT PRIMARY KEY, claim_id TEXT REFERENCES claims(id), created TEXT NOT NULL,
    status TEXT NOT NULL, version INTEGER, error TEXT, elapsed_ms REAL
);
CREATE UNIQUE INDEX IF NOT EXISTS one_active_run
ON runs(claim_id) WHERE status IN ('queued', 'running');
CREATE TABLE IF NOT EXISTS run_events (
    run_id TEXT REFERENCES runs(id), seq INTEGER NOT NULL, event TEXT NOT NULL, PRIMARY KEY (run_id, seq)
);
"""


class Store:
    def __init__(self, directory: Path, buffer_size: int):
        directory.mkdir(parents=True, exist_ok=True)
        self.path = directory / "claimlens.sqlite3"
        self.buffer_size = buffer_size
        with self.connect(transaction=False) as connection:
            connection.execute("PRAGMA journal_mode=WAL")
            connection.executescript(_SCHEMA)

    @contextmanager
    def connect(self, *, write=False, transaction=True):
        connection = sqlite3.connect(self.path, timeout=10)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys=ON")
        try:
            if transaction:
                connection.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            yield connection
            connection.commit()
        except BaseException:
            connection.rollback()
            raise
        finally:
            connection.close()

    @staticmethod
    def _read_claim(db, identifier):
        row = db.execute("SELECT * FROM claims WHERE id=?", (identifier,)).fetchone()
        if row is None:
            raise ClaimError("claim_not_found", "Ce dossier est introuvable.", 404)
        return row

    @staticmethod
    def _document(db, claim_id: str, item: StoredInput):
        doc = item.document
        if db.execute(
            "SELECT 1 FROM documents WHERE claim_id=? AND id=?",
            (claim_id, doc.document_id),
        ).fetchone():
            raise ClaimError(
                "duplicate_document", "Cette pièce est déjà au dossier.", 409
            )
        position = db.execute(
            "SELECT COUNT(*) FROM documents WHERE claim_id=?", (claim_id,)
        ).fetchone()[0]
        db.execute(
            "INSERT INTO documents VALUES (?,?,?,?,?)",
            (claim_id, doc.document_id, position, doc.model_dump_json(), item.content),
        )

    def create(self, bundle: ClaimBundle) -> ClaimDetail:
        identifier = bundle.claim.claim_id
        now = utc_now().isoformat()
        with self.connect(write=True) as db:
            if db.execute("SELECT 1 FROM claims WHERE id=?", (identifier,)).fetchone():
                raise ClaimError(
                    "duplicate_claim",
                    "Un dossier portant cet identifiant existe déjà.",
                    409,
                )
            db.execute(
                "INSERT INTO claims VALUES (?,?,?,?,?,?)",
                (
                    identifier,
                    bundle.case_id,
                    bundle.claim.model_dump_json(),
                    bundle.policy.model_dump_json(),
                    now,
                    now,
                ),
            )
            for item in bundle.documents:
                self._document(db, identifier, item)
        return self.detail(identifier)

    def bundle(self, identifier) -> ClaimBundle:
        with self.connect() as db:
            row = self._read_claim(db, identifier)
            documents = tuple(
                StoredInput(
                    Document.model_validate_json(item["metadata"]), item["content"]
                )
                for item in db.execute(
                    "SELECT metadata,content FROM documents WHERE claim_id=? ORDER BY position",
                    (identifier,),
                )
            )
            return ClaimBundle(
                ClaimInput.model_validate_json(row["form"]),
                Policy.model_validate_json(row["policy"]),
                documents,
                row["case_id"],
            )

    def document(self, identifier: str, document_id: str) -> StoredInput:
        with self.connect() as db:
            row = db.execute(
                "SELECT metadata,content FROM documents WHERE claim_id=? AND id=?",
                (identifier, document_id),
            ).fetchone()
        if row is None:
            raise ClaimError(
                "document_not_found", "Cette source n’appartient pas au dossier.", 404
            )
        return StoredInput(
            Document.model_validate_json(row["metadata"]), row["content"]
        )

    @staticmethod
    def _recent_version(db, identifier):
        row = db.execute(
            "SELECT snapshot FROM versions WHERE claim_id=? ORDER BY number DESC LIMIT 1",
            (identifier,),
        ).fetchone()
        return DecisionVersion.model_validate_json(row[0]) if row else None

    def snapshot(self, identifier: str, version: int | None = None) -> DecisionVersion:
        with self.connect() as db:
            self._read_claim(db, identifier)
            if version is None:
                found = self._recent_version(db, identifier)
            else:
                row = db.execute(
                    "SELECT snapshot FROM versions WHERE claim_id=? AND number=?",
                    (identifier, version),
                ).fetchone()
                found = DecisionVersion.model_validate_json(row[0]) if row else None
        if found is None:
            raise ClaimError(
                "version_not_found", "Cette version n’est pas publiée.", 404
            )
        if snapshot_hash(found) != found.hash:
            raise ClaimError(
                "version_integrity_error",
                "Cette version ne correspond plus à son empreinte.",
                409,
            )
        return found

    @staticmethod
    def _summary(row, version: DecisionVersion | None) -> ClaimSummary:
        decision = version.decision if version else None
        return ClaimSummary(
            claim_id=row["id"],
            created_at=row["created"],
            updated_at=row["updated"],
            case_id=row["case_id"],
            version=decision.version if decision else None,
            coverage_decision=decision.coverage_decision if decision else None,
            route=decision.route if decision else None,
            fraud_risk=decision.fraud_risk if decision else None,
            observed_risk=decision.risk.score if decision else None,
        )

    def detail(self, identifier: str) -> ClaimDetail:
        with self.connect() as db:
            row = self._read_claim(db, identifier)
            version = self._recent_version(db, identifier)
            docs = [
                Document.model_validate_json(item[0])
                for item in db.execute(
                    "SELECT metadata FROM documents WHERE claim_id=? ORDER BY position",
                    (identifier,),
                )
            ]
            active = db.execute(
                "SELECT id FROM runs WHERE claim_id=? AND status IN ('queued','running')",
                (identifier,),
            ).fetchone()
            return ClaimDetail(
                **self._summary(row, version).model_dump(),
                documents=docs,
                active_run_id=active[0] if active else None,
            )

    def summaries(self) -> list[ClaimSummary]:
        with self.connect() as db:
            rows = db.execute(
                "SELECT c.*, v.snapshot FROM claims c LEFT JOIN versions v ON v.claim_id=c.id "
                "AND v.number=(SELECT MAX(number) FROM versions WHERE claim_id=c.id) ORDER BY c.updated DESC,c.id"
            )
            return [
                self._summary(
                    row,
                    DecisionVersion.model_validate_json(row["snapshot"])
                    if row["snapshot"]
                    else None,
                )
                for row in rows
            ]

    def all_versions(self, identifier: str) -> list[DecisionVersion]:
        with self.connect() as db:
            self._read_claim(db, identifier)
            return [
                DecisionVersion.model_validate_json(row[0])
                for row in db.execute(
                    "SELECT snapshot FROM versions WHERE claim_id=? ORDER BY number",
                    (identifier,),
                )
            ]

    @staticmethod
    def _assert_idle(db, identifier):
        if db.execute(
            "SELECT 1 FROM runs WHERE claim_id=? AND status IN ('queued','running')",
            (identifier,),
        ).fetchone():
            raise ClaimError(
                "run_conflict", "Une analyse est déjà active pour ce dossier.", 409
            )

    def start(
        self,
        identifier: str,
        new: StoredInput | None = None,
        limits: tuple[int, int] | None = None,
    ) -> RunAccepted:
        run_id = uuid4().hex
        with self.connect(write=True) as db:
            self._read_claim(db, identifier)
            self._assert_idle(db, identifier)
            if new:
                count, size = db.execute(
                    "SELECT COUNT(*), COALESCE(SUM(length(content)),0) FROM documents WHERE claim_id=?",
                    (identifier,),
                ).fetchone()
                if (
                    limits is None
                    or count >= limits[0]
                    or size + new.document.size_bytes > limits[1]
                ):
                    raise ClaimError(
                        "claim_too_large",
                        "Le dossier dépasse les limites de taille ou de pièces.",
                        413,
                    )
                self._document(db, identifier, new)
                db.execute(
                    "UPDATE claims SET updated=? WHERE id=?",
                    (utc_now().isoformat(), identifier),
                )
            db.execute(
                "INSERT INTO runs(id,claim_id,created,status) VALUES (?,?,?,'queued')",
                (run_id, identifier, utc_now().isoformat()),
            )
        return RunAccepted(run_id=run_id, claim_id=identifier)

    def mark_running(self, run_id: str) -> None:
        with self.connect(write=True) as db:
            db.execute(
                "UPDATE runs SET status='running' WHERE id=? AND status='queued'",
                (run_id,),
            )

    def _event(
        self,
        db,
        run_id,
        step,
        status,
        duration,
        summary,
        evidence_ids,
        version=None,
        error=None,
    ):
        last = db.execute(
            "SELECT COALESCE(MAX(seq),0) FROM run_events WHERE run_id=?", (run_id,)
        ).fetchone()[0]
        event = RunEvent(
            run_id=run_id,
            sequence=last + 1,
            timestamp=utc_now(),
            step=step,
            status=status,
            duration_ms=duration,
            summary=summary,
            evidence_ids=evidence_ids,
            version=version,
            error=error,
        )
        db.execute(
            "INSERT INTO run_events VALUES (?,?,?)",
            (run_id, event.sequence, event.model_dump_json()),
        )
        db.execute(
            "DELETE FROM run_events WHERE run_id=? AND seq<=?",
            (run_id, event.sequence - self.buffer_size),
        )

    def event(self, run_id, step, status, duration, summary, evidence_ids):
        with self.connect(write=True) as db:
            self._event(db, run_id, step, status, duration, summary, evidence_ids)

    def fail(self, run_id: str, error: ErrorInfo):
        with self.connect(write=True) as db:
            changed = db.execute(
                "UPDATE runs SET status='failed',error=? WHERE id=? AND status IN ('queued','running')",
                (error.model_dump_json(), run_id),
            ).rowcount
            if changed:
                self._event(
                    db, run_id, "failed", "failed", None, error.message, [], error=error
                )

    def interrupt_stale_runs(self):
        with self.connect() as db:
            run_ids = [
                item[0]
                for item in db.execute(
                    "SELECT id FROM runs WHERE status IN ('queued','running')"
                )
            ]
        for run_id in run_ids:
            self.fail(
                run_id,
                ErrorInfo(
                    code="run_interrupted",
                    message="Le service a redémarré pendant l’analyse.",
                ),
            )

    def run(self, identifier: str, run_id: str, after: int = 0) -> RunDetails:
        with self.connect() as db:
            row = db.execute(
                "SELECT * FROM runs WHERE claim_id=? AND id=?", (identifier, run_id)
            ).fetchone()
            if row is None:
                raise ClaimError(
                    "run_not_found",
                    "Cette analyse est introuvable pour le dossier.",
                    404,
                )
            events = [
                RunEvent.model_validate_json(item[0])
                for item in db.execute(
                    "SELECT event FROM run_events WHERE run_id=? AND seq>? ORDER BY seq",
                    (run_id, after),
                )
            ]
        return RunDetails(
            run_id=run_id,
            claim_id=identifier,
            status=row["status"],
            created_at=row["created"],
            version=row["version"],
            error=ErrorInfo.model_validate_json(row["error"]) if row["error"] else None,
            events=events,
        )

    def publish(
        self,
        identifier: str,
        expected_version: int,
        store: EvidenceStore,
        decision: Decision,
        extensions: ExtensionReport,
        ruleset: dict,
        document_hashes: dict[str, str],
        trigger: str,
        *,
        run_id: str | None = None,
        elapsed_ms: float | None = None,
        intervention: ReviewIntervention | None = None,
    ) -> DecisionVersion:
        with self.connect(write=True) as db:
            self._read_claim(db, identifier)
            if run_id:
                active = db.execute(
                    "SELECT 1 FROM runs WHERE id=? AND claim_id=? AND status='running'",
                    (run_id, identifier),
                ).fetchone()
                if not active:
                    raise ClaimError(
                        "run_conflict", "L’analyse n’est plus active.", 409
                    )
            else:
                self._assert_idle(db, identifier)
            previous = self._recent_version(db, identifier)
            if previous and snapshot_hash(previous) != previous.hash:
                raise ClaimError(
                    "version_integrity_error",
                    "La version courante ne correspond plus à son empreinte.",
                    409,
                )
            actual = previous.version if previous else 0
            if actual != expected_version or decision.version != actual + 1:
                raise ClaimError(
                    "version_conflict",
                    "La version du dossier a changé.",
                    409,
                    {"current_version": actual},
                )
            version = seal(
                version=actual + 1,
                timestamp=utc_now(),
                trigger=trigger,
                evidence_snapshot=store,
                document_hashes=document_hashes,
                ruleset_hash=digest_json(ruleset),
                ruleset=ruleset,
                decision=decision,
                extensions=extensions,
                intervention=intervention,
                prev_hash=previous.hash if previous else None,
            )
            db.execute(
                "INSERT INTO versions VALUES (?,?,?)",
                (identifier, version.version, version.model_dump_json()),
            )
            db.execute(
                "UPDATE claims SET updated=? WHERE id=?",
                (version.timestamp.isoformat(), identifier),
            )
            if run_id:
                db.execute(
                    "UPDATE runs SET status='completed',version=?,elapsed_ms=? WHERE id=?",
                    (version.version, elapsed_ms, run_id),
                )
                self._event(
                    db,
                    run_id,
                    "done",
                    "completed",
                    elapsed_ms,
                    "Version publiée",
                    decision.citations,
                    version=version.version,
                )
        return version

    def mean_latency(self) -> float | None:
        with self.connect() as db:
            return db.execute(
                "SELECT AVG(elapsed_ms) FROM runs WHERE status='completed'"
            ).fetchone()[0]
