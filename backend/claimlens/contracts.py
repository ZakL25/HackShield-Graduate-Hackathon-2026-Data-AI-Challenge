"""Index the original contract and project its policy facts as evidence."""

from .extensions.contract_rag import ContractIndex, LocalBge, split_clauses
from .schemas import ContractRetrieval, Evidence, Policy, RagHit


class ContractCatalog:
    def __init__(self, text: str, models: LocalBge | None = None):
        self.clauses = split_clauses(text)
        self.index = ContractIndex(
            self.clauses,
            embed=models.encode if models else None,
            rerank=models.rerank if models else None,
        )

    def search(self, incident_type: str) -> ContractRetrieval:
        queries = {
            "collision": "collision damage evidence effective dates deductible contradictions repair estimate",
            "mechanical_failure": "mechanical failure exclusion without an insured collision evidence for coverage",
        }
        result = self.index.search(
            queries.get(incident_type, "policy coverage evidence and exclusions")
        )
        return ContractRetrieval(
            mode=result.mode,
            hits=[
                RagHit(
                    clause_id=clause.clause_id,
                    rank=rank,
                    score=score,
                    score_type=result.score_type,
                )
                for rank, (clause, score) in enumerate(
                    zip(result.clauses, result.scores, strict=True), start=1
                )
            ],
            limits=list(result.limits),
        )

    def evidence(self, policy: Policy) -> list[Evidence]:
        items = [
            Evidence(
                evidence_id="ev-contract-policy",
                source_type="contract",
                confidence=1,
                source_ref=f"policy:{policy.policy_id}",
                claim=f"Conditions de la police synthétique {policy.policy_id}.",
                attributes={
                    "kind": "policy",
                    "extractor": "policy_catalog",
                    "policy": policy.model_dump(mode="json"),
                },
            )
        ]
        for clause in self.clauses:
            items.append(
                Evidence(
                    evidence_id="ev-contract-" + clause.clause_id.lower(),
                    source_type="contract",
                    confidence=1,
                    source_ref=f"contract:auto-policy-synthetic#{clause.clause_id}",
                    claim=clause.heading,
                    attributes={
                        "kind": "clause",
                        "clause_id": clause.clause_id,
                        "clause_text": clause.text,
                        "start_line": clause.start_line,
                        "extractor": "clause_parser",
                    },
                )
            )
        return items
