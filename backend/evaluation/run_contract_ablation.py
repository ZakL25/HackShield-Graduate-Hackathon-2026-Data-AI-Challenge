"""Compare retrieval strategies on the same public synthetic contract."""

import argparse
from collections import defaultdict
from importlib.metadata import version
from pathlib import Path
from statistics import fmean
from time import perf_counter

from backend.claimlens.config import ROOT
from backend.claimlens.extensions.contract_rag import (
    DENSE_MODEL,
    RERANK_MODEL,
    ContractIndex,
    LocalBge,
    split_clauses,
)
from backend.evaluation.publish_holdout import csv_file, json_file, latency
from backend.evaluation.run_frozen_holdout import file_hash

POLICY = ROOT / "data/synthetic-dataset/contracts/auto-policy-synthetic.md"
QUERIES = (
    ("en", "Are crash repairs covered if the contract was active?", "C-01"),
    ("en", "The vehicle hit a barrier during the insurance term.", "C-01"),
    ("fr", "Un choc pendant la période assurée ouvre-t-il une garantie ?", "C-01"),
    ("fr", "Collision avec un muret pendant la période de validité.", "C-01"),
    ("en", "Can I claim for engine trouble with no accident?", "C-02"),
    ("en", "The transmission stopped working on its own.", "C-02"),
    ("fr", "Une panne de boîte de vitesses sans accident est-elle couverte ?", "C-02"),
    ("fr", "La voiture ne démarre plus sans avoir subi de choc.", "C-02"),
    ("en", "What supporting documents should a claimant submit?", "C-03"),
    ("en", "There is no photograph or report available yet.", "C-03"),
    ("fr", "L’absence de justificatifs implique-t-elle une sanction ?", "C-03"),
    ("fr", "Quelles pièces et quel récit faut-il joindre à la déclaration ?", "C-03"),
    ("en", "The invoice date contradicts the incident report.", "C-04"),
    ("en", "Previous records tell a different story from this request.", "C-04"),
    ("fr", "Le devis contredit le formulaire et l’historique du dossier.", "C-04"),
    ("fr", "À qui transmettre un dossier avec des incohérences matérielles ?", "C-04"),
    ("en", "How much does the insured pay out of pocket for accepted repairs?", "C-05"),
    ("en", "What is subtracted from the eligible repair amount?", "C-05"),
    ("fr", "Quelle somme reste à charge après acceptation du sinistre ?", "C-05"),
    ("fr", "Comment est calculée la franchise à retrancher de l’indemnité ?", "C-05"),
)


def evaluate(encoder_dir, reranker_dir, output):
    import torch

    torch.set_num_threads(4)
    clauses = split_clauses(POLICY.read_text(encoding="utf-8"))
    model = LocalBge(str(encoder_dir), str(reranker_dir))
    lexical = ContractIndex(clauses)
    hybrid = ContractIndex(clauses, embed=model.encode, rerank=model.rerank)
    rankings = defaultdict(list)
    started = perf_counter()
    vectors = hybrid._vectors
    cold_encoding_ms = (perf_counter() - started) * 1000

    def dense(query):
        (vector,) = model.encode([query], True)
        products = [
            sum(a * b for a, b in zip(vector, passage, strict=True))
            for passage in vectors
        ]
        order = sorted(range(len(clauses)), key=lambda i: (-products[i], i))
        return [clauses[i].clause_id for i in order]

    def reranked(query):
        result = hybrid.search(query, top_k=len(clauses))
        if result.mode != "hybrid_reranked":
            raise RuntimeError(
                f"Hybrid ablation requires real reranking: {result.limits}"
            )
        return [clause.clause_id for clause in result.clauses]

    for number, (language, query, reference) in enumerate(QUERIES, 1):
        for name, retrieve in (
            (
                "exhaustive_bm25",
                lambda text: [item.clause_id for item in lexical.search(text).clauses],
            ),
            ("dense_bge", dense),
            ("hybrid_reranked", reranked),
        ):
            started = perf_counter()
            order = retrieve(query)
            rankings[name].append(
                (language, query, reference, order, (perf_counter() - started) * 1000)
            )
        print(f"Contract ablation {number}/{len(QUERIES)}", flush=True)

    variants = {}
    for name, rows in rankings.items():
        subsets = {}
        for language in ("all", "en", "fr"):
            ranks = [
                order.index(reference) + 1
                for lang, _, reference, order, _ in rows
                if language in {"all", lang}
            ]
            subsets[language] = {
                "n": len(ranks),
                "precision_at_1": fmean(rank == 1 for rank in ranks),
                "recall_at_3": fmean(rank <= 3 for rank in ranks),
                "mrr": fmean(1 / rank for rank in ranks),
            }
        times = [row[-1] for row in rows]
        variants[name] = {
            "subsets": subsets,
            "query_latency": {
                **latency(times),
                "first_ms": times[0],
                "after_first": latency(times[1:]),
            },
            "errors": [
                {"language": lang, "query": query, "reference": ref, "first": order[0]}
                for lang, query, ref, order, _ in rows
                if order[0] != ref
            ],
        }
    report = {
        "data_scope": "public_synthetic_contract",
        "mode": "real",
        "cached_decisions": False,
        "device": "cpu",
        "policy_sha256": file_hash(POLICY),
        "clauses": len(clauses),
        "queries": len(QUERIES),
        "encoder_model": DENSE_MODEL,
        "reranker_model": RERANK_MODEL,
        "checkpoint_sha256": {
            kind: {
                path.name: file_hash(path) for path in directory.glob("*.safetensors")
            }
            for kind, directory in (
                ("encoder", encoder_dir),
                ("reranker", reranker_dir),
            )
        },
        "versions": {
            name: version(name)
            for name in ("torch", "transformers", "sentence-transformers")
        },
        "first_passage_encoding_with_model_load_ms": cold_encoding_ms,
        "passage_embeddings_reused": hybrid._vectors is vectors,
        "external_api_cost_eur": 0.0,
        "local_compute_cost_eur": None,
        "variants": variants,
    }
    json_file(output / "contract-ablation.json", report)
    csv_file(
        output / "contract-ablation.csv",
        ("variant", "language", "metric", "value"),
        [
            (name, language, metric, value)
            for name, variant in variants.items()
            for language, summary in variant["subsets"].items()
            for metric, value in summary.items()
        ],
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("encoder", "reranker", "output"):
        parser.add_argument(f"--{name}", type=Path, required=True)
    args = parser.parse_args()
    evaluate(args.encoder, args.reranker, args.output)


if __name__ == "__main__":
    main()
