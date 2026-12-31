"""Golden-set retrieval eval: v0.2 vector baseline vs hybrid+rerank."""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path
from typing import Any

from scada_rag.config import RagConfig, repo_root
from scada_rag.decline import should_decline
from scada_rag.eval_golden import GoldenTask, load_golden, validate_golden_set
from scada_rag.ingest import ingest
from scada_rag.retrieve import Hit, retrieve


def _relevant(task: GoldenTask, hit: Hit) -> bool:
    if task.relevant_chunk_ids and hit.chunk_id in task.relevant_chunk_ids:
        return True
    if task.relevant_sources and hit.source in task.relevant_sources:
        return True
    return False


def precision_at_k(task: GoldenTask, hits: list[Hit], k: int = 5) -> float:
    window = hits[:k]
    if not window:
        return 0.0
    return sum(1 for hit in window if _relevant(task, hit)) / len(window)


def recall_at_k(task: GoldenTask, hits: list[Hit], k: int = 5) -> float:
    relevant_ids = set(task.relevant_chunk_ids)
    if relevant_ids:
        found = {hit.chunk_id for hit in hits[:k] if hit.chunk_id in relevant_ids}
        return len(found) / len(relevant_ids)
    if not task.relevant_sources:
        return 0.0
    found_sources = {hit.source for hit in hits[:k] if hit.source in task.relevant_sources}
    return 1.0 if found_sources else 0.0


def citation_hit(task: GoldenTask, hits: list[Hit], k: int = 5) -> bool:
    window = hits[:k]
    if task.reference_citation_ids:
        ids = {hit.chunk_id for hit in window}
        if ids & set(task.reference_citation_ids):
            return True
    sources = {hit.source for hit in window}
    return bool(sources & set(task.relevant_sources))


def score_mode(
    tasks: list[GoldenTask],
    config: RagConfig,
    *,
    mode: str,
    k: int = 5,
) -> dict[str, Any]:
    answerable = [task for task in tasks if task.expected_behavior != "decline"]
    decline_tasks = [task for task in tasks if task.expected_behavior == "decline"]
    precisions: list[float] = []
    recalls: list[float] = []
    citations: list[bool] = []
    latencies: list[float] = []
    decline_tp = decline_fp = decline_fn = decline_tn = 0

    for task in tasks:
        started = time.perf_counter()
        hits = retrieve(task.query, config, top_k=k, mode=mode)
        latencies.append(time.perf_counter() - started)
        declined = False
        if mode == "hybrid":
            declined = should_decline(hits, threshold=config.decline_threshold).decline
        elif not hits:
            declined = True
        elif mode == "vector" and config.min_retrieve_score > 0:
            declined = all(hit.score < config.min_retrieve_score for hit in hits)

        if task.expected_behavior == "decline":
            if declined:
                decline_tp += 1
            else:
                decline_fn += 1
            continue
        if declined:
            decline_fp += 1
        else:
            decline_tn += 1
        precisions.append(precision_at_k(task, hits, k=k))
        recalls.append(recall_at_k(task, hits, k=k))
        citations.append(citation_hit(task, hits, k=k))

    def _mean(values: list[float]) -> float:
        return sum(values) / len(values) if values else 0.0

    latencies_sorted = sorted(latencies)
    p50 = latencies_sorted[len(latencies_sorted) // 2] if latencies_sorted else 0.0
    decline_precision = (
        decline_tp / (decline_tp + decline_fp) if (decline_tp + decline_fp) else 0.0
    )
    decline_recall = decline_tp / (decline_tp + decline_fn) if (decline_tp + decline_fn) else 0.0
    return {
        "mode": mode,
        "n_answerable": len(answerable),
        "n_decline": len(decline_tasks),
        "precision_at_5": _mean(precisions),
        "recall_at_5": _mean(recalls),
        "citation_accuracy": _mean([1.0 if item else 0.0 for item in citations]),
        "decline_precision": decline_precision,
        "decline_recall": decline_recall,
        "latency_p50_s": p50,
    }


def render_markdown(vector: dict[str, Any], hybrid: dict[str, Any], *, n_tasks: int) -> str:
    def pct(value: float) -> str:
        return f"{value:.1%}"

    lines = [
        "# Retrieval eval (Week 21)",
        "",
        f"Golden tasks: {n_tasks} from `evals/golden.jsonl`.",
        "v0.2 column is dense Chroma retrieval.",
        "Hybrid is BM25 + vector RRF, then cross-encoder rerank.",
        "",
        "| Metric | v0.2 vector | hybrid+rerank |",
        "| --- | --- | --- |",
        (
            f"| Context precision@5 | {pct(vector['precision_at_5'])} | "
            f"{pct(hybrid['precision_at_5'])} |"
        ),
        (
            f"| Context recall@5 | {pct(vector['recall_at_5'])} | "
            f"{pct(hybrid['recall_at_5'])} |"
        ),
        (
            f"| Citation accuracy | {pct(vector['citation_accuracy'])} | "
            f"{pct(hybrid['citation_accuracy'])} |"
        ),
        (
            f"| Decline precision | {pct(vector['decline_precision'])} | "
            f"{pct(hybrid['decline_precision'])} |"
        ),
        f"| Decline recall | {pct(vector['decline_recall'])} | {pct(hybrid['decline_recall'])} |",
        f"| Latency p50 (s) | {vector['latency_p50_s']:.3f} | {hybrid['latency_p50_s']:.3f} |",
        "",
    ]
    return "\n".join(lines)


def run_eval(config: RagConfig, tasks: list[GoldenTask], *, k: int = 5) -> dict[str, Any]:
    vector_cfg = RagConfig.load(
        embed_mode=config.embed_mode,
        persist_dir=config.persist_dir,
        kb_dir=config.kb_dir,
        retrieval_mode="vector",
        chunks_path=config.chunks_path,
        cache_dir=config.cache_dir,
        min_retrieve_score=config.min_retrieve_score,
        decline_threshold=config.decline_threshold,
        rerank_mode=config.rerank_mode,
    )
    hybrid_cfg = RagConfig.load(
        embed_mode=config.embed_mode,
        persist_dir=config.persist_dir,
        kb_dir=config.kb_dir,
        retrieval_mode="hybrid",
        chunks_path=config.chunks_path,
        cache_dir=config.cache_dir,
        decline_threshold=config.decline_threshold,
        rerank_mode=config.rerank_mode,
        rerank_model=config.rerank_model,
    )
    vector = score_mode(tasks, vector_cfg, mode="vector", k=k)
    hybrid = score_mode(tasks, hybrid_cfg, mode="hybrid", k=k)
    return {"n_tasks": len(tasks), "vector": vector, "hybrid": hybrid}


def check_smoke(report: dict[str, Any], baseline: dict[str, Any], *, margin: float) -> None:
    current = float(report["hybrid"]["precision_at_5"])
    floor = float(baseline["hybrid"]["precision_at_5"]) - margin
    if current + 1e-12 < floor:
        raise SystemExit(
            f"hybrid precision@5 {current:.3f} dropped more than {margin:.3f} "
            f"below baseline {baseline['hybrid']['precision_at_5']:.3f}"
        )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Golden-set retrieval eval")
    parser.add_argument("--config", type=Path, default=None)
    parser.add_argument("--golden", type=Path, default=None)
    parser.add_argument("--embed-mode", choices=["huggingface", "mock"], default=None)
    parser.add_argument("--persist-dir", type=Path, default=None)
    parser.add_argument("--skip-ingest", action="store_true")
    parser.add_argument("--smoke", action="store_true")
    parser.add_argument("--margin", type=float, default=0.05)
    parser.add_argument("--output", type=Path, default=None)
    parser.add_argument("--baseline", type=Path, default=None)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    config = RagConfig.load(
        path=args.config,
        embed_mode=args.embed_mode,
        persist_dir=args.persist_dir,
    )
    tasks = load_golden(args.golden)
    if not args.smoke:
        validate_golden_set(tasks)
    if not args.skip_ingest:
        ingest(config)
    report = run_eval(config, tasks)
    out = args.output or (repo_root() / "results" / "eval_retrieval_v021.md")
    out.write_text(
        render_markdown(report["vector"], report["hybrid"], n_tasks=report["n_tasks"]),
        encoding="utf-8",
    )
    print(f"Wrote {out}")
    baseline_path = args.baseline or (repo_root() / "results" / "baseline_week21.json")
    if args.smoke:
        if not baseline_path.is_file():
            raise SystemExit(f"Missing committed baseline {baseline_path}")
        check_smoke(
            report,
            json.loads(baseline_path.read_text(encoding="utf-8")),
            margin=args.margin,
        )
        print("Smoke check passed against committed baseline.")
        return 0
    baseline_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(f"Wrote {baseline_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
