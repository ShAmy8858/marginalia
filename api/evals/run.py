"""python -m evals.run: the 50-question evaluation behind the public evaluation page.

Retrieval mode needs no model key. It scores, for questions the handbook answers, whether a
passage from the right page is among the passages the model would see, and for every question
whether the confidence gate lets it through.

Full mode (the default when GROQ_API_KEY or GEMINI_API_KEY is set) also asks each question
through the real ask flow, then scores refusals, whether each kept sentence is supported by the
passage it cites, and whether the answer cites the right page and contains the expected fact.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import sys
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal
from uuid import UUID

from marginalia.answer.service import AskRequest, AskService
from marginalia.container import build_embedder, build_store
from marginalia.core.config import Settings, get_settings
from marginalia.core.logging import configure_logging
from marginalia.core.runtime import run
from marginalia.embed.base import Embedder
from marginalia.guard.support import support_ratio
from marginalia.llm.base import LLMProvider
from marginalia.llm.factory import build_llm
from marginalia.retrieve.retriever import Retriever
from marginalia.store.base import Store
from marginalia.store.types import CorpusScope

log = logging.getLogger("marginalia.evals")

HERE = Path(__file__).parent
QUESTIONS = HERE / "questions.jsonl"
BUSY_RETRIES = 3
BUSY_WAIT_SECONDS = 65.0


class ModelBusy(RuntimeError):
    """The model still refused after every retry: the free tier's quota is spent for now."""


DEFAULT_OUT = HERE.parent.parent / "web" / "src" / "content" / "eval-results.json"
# A kept sentence counts as supported when most of its content words are in what it cites.
SUPPORT_MIN = 0.5
SWEEP = [round(0.40 + step / 100, 2) for step in range(46)]

Mode = Literal["retrieval", "full"]


@dataclass(frozen=True, slots=True)
class EvalQuestion:
    id: str
    question: str
    expect: Literal["answer", "refuse"]
    urls: tuple[str, ...] = ()
    facts: tuple[str, ...] = ()
    why: str | None = None


@dataclass(slots=True)
class Result:
    id: str
    question: str
    expect: str
    best_similarity: float | None
    passed_gate: bool
    hit_rank: int | None = None
    outcome: str | None = None
    reason: str | None = None
    answer: str = ""
    sentences: int = 0
    supported: int = 0
    dropped: int = 0
    cites_expected: bool | None = None
    fact_found: bool | None = None
    model: str | None = None
    latency_ms: int | None = None
    notes: list[dict[str, Any]] = field(default_factory=list[dict[str, Any]])

    @property
    def correct(self) -> bool:
        if self.expect == "refuse":
            return self.outcome == "refused" if self.outcome else not self.passed_gate
        if self.outcome is None:
            return self.passed_gate and self.hit_rank is not None
        return self.outcome == "answered" and bool(self.cites_expected)


def load_questions(path: Path = QUESTIONS) -> list[EvalQuestion]:
    questions: list[EvalQuestion] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        raw = json.loads(line)
        questions.append(
            EvalQuestion(
                id=raw["id"],
                question=raw["question"],
                expect=raw["expect"],
                urls=tuple(raw.get("urls", ())),
                facts=tuple(raw.get("facts", ())),
                why=raw.get("why"),
            )
        )
    return questions


def page_url(url: str | None) -> str | None:
    """A cited section's page: the URL without its #anchor."""
    return url.split("#", 1)[0] if url else None


def _share(numerator: int, denominator: int) -> float | None:
    return round(numerator / denominator, 4) if denominator else None


async def evaluate_question(
    item: EvalQuestion,
    *,
    store: Store,
    retriever: Retriever,
    ask: AskService | None,
) -> Result:
    now = datetime.now(UTC)
    retrieval = await retriever.search(item.question, CorpusScope(), now)
    rank = next(
        (i for i, hit in enumerate(retrieval.passages, start=1) if page_url(hit.url) in item.urls),
        None,
    )
    result = Result(
        id=item.id,
        question=item.question,
        expect=item.expect,
        best_similarity=retrieval.best_similarity,
        passed_gate=retrieval.confident,
        hit_rank=rank if item.expect == "answer" else None,
    )
    if ask is None:
        return result

    texts: list[str] = []
    passages: dict[int, str] = {}
    urls: dict[int, str | None] = {}
    started = time.perf_counter()
    async for event in ask.ask(AskRequest(question=item.question, scope=CorpusScope())):
        data = event.data
        if event.name == "note":
            view = await store.passage(UUID(data["passageId"]), None, now)
            passages[data["n"]] = view.text if view else ""
            urls[data["n"]] = data.get("url")
            result.notes.append(
                {"n": data["n"], "url": data.get("url"), "headingPath": data["headingPath"]}
            )
        elif event.name == "sentence":
            texts.append(data["text"])
            cited = " ".join(passages.get(c["n"], "") for c in data["citations"])
            result.sentences += 1
            if support_ratio(data["text"], cited) >= SUPPORT_MIN:
                result.supported += 1
        elif event.name == "dropped":
            result.dropped = data["count"]
        elif event.name == "refusal":
            result.reason = data["reason"]
        elif event.name == "done":
            result.outcome = data["outcome"]
            result.model = data.get("model")
    result.latency_ms = round((time.perf_counter() - started) * 1000)
    result.answer = " ".join(texts)
    if item.expect == "answer" and result.outcome == "answered":
        result.cites_expected = any(page_url(url) in item.urls for url in urls.values())
        answer = result.answer.lower()
        result.fact_found = any(fact.lower() in answer for fact in item.facts)
    return result


def summarize(results: list[Result], threshold: float, mode: Mode) -> dict[str, Any]:
    answerable = [r for r in results if r.expect == "answer"]
    unanswerable = [r for r in results if r.expect == "refuse"]
    metrics: dict[str, Any] = {
        "questions": len(results),
        "answerable": len(answerable),
        "unanswerable": len(unanswerable),
        "retrievalHitAt1": _share(sum(r.hit_rank == 1 for r in answerable), len(answerable)),
        "retrievalHitAt6": _share(sum(r.hit_rank is not None for r in answerable), len(answerable)),
        "gatePassedAnswerable": _share(sum(r.passed_gate for r in answerable), len(answerable)),
        "gateBlockedUnanswerable": _share(
            sum(not r.passed_gate for r in unanswerable), len(unanswerable)
        ),
        "correct": _share(sum(r.correct for r in results), len(results)),
    }
    if mode == "full":
        answered = [r for r in answerable if r.outcome == "answered"]
        sentences = sum(r.sentences for r in results)
        metrics |= {
            "correctRefusals": _share(
                sum(r.outcome == "refused" for r in unanswerable), len(unanswerable)
            ),
            "falseRefusals": _share(
                sum(r.outcome == "refused" for r in answerable), len(answerable)
            ),
            "citationSupport": _share(sum(r.supported for r in results), sentences),
            "citesExpectedPage": _share(
                sum(bool(r.cites_expected) for r in answered), len(answered)
            ),
            "factFound": _share(sum(bool(r.fact_found) for r in answered), len(answered)),
            "sentencesKept": sentences,
            "sentencesDropped": sum(r.dropped for r in results),
            "medianLatencyMs": _median([r.latency_ms for r in results if r.latency_ms]),
        }
    metrics["threshold"] = threshold
    return metrics


def _median(values: list[int]) -> int | None:
    if not values:
        return None
    ordered = sorted(values)
    return ordered[len(ordered) // 2]


def sweep(results: list[Result]) -> list[dict[str, Any]]:
    """For each candidate threshold: answerable questions let through, unanswerable stopped."""
    rows: list[dict[str, Any]] = []
    for threshold in SWEEP:
        through = sum(
            r.best_similarity is not None and r.best_similarity >= threshold
            for r in results
            if r.expect == "answer"
        )
        stopped = sum(
            r.best_similarity is None or r.best_similarity < threshold
            for r in results
            if r.expect == "refuse"
        )
        rows.append(
            {"threshold": threshold, "answerablePassed": through, "unanswerableStopped": stopped}
        )
    return rows


def _question_out(result: Result) -> dict[str, Any]:
    return {
        "id": result.id,
        "question": result.question,
        "expect": result.expect,
        "bestSimilarity": None
        if result.best_similarity is None
        else round(result.best_similarity, 4),
        "passedGate": result.passed_gate,
        "hitRank": result.hit_rank,
        "outcome": result.outcome,
        "reason": result.reason,
        "answer": result.answer or None,
        "sentences": result.sentences,
        "supported": result.supported,
        "dropped": result.dropped,
        "citesExpectedPage": result.cites_expected,
        "factFound": result.fact_found,
        "correct": result.correct,
        "model": result.model,
        "notes": result.notes,
    }


async def evaluate(
    questions: list[EvalQuestion],
    *,
    settings: Settings,
    store: Store,
    embedder: Embedder,
    llm: LLMProvider | None,
    mode: Mode,
    pause_seconds: float = 0.0,
) -> dict[str, Any]:
    retriever = Retriever(
        store,
        embedder,
        candidates=settings.retrieval_candidates,
        keep=settings.passages_in_prompt,
        rrf_k=settings.rrf_k,
        min_similarity=settings.min_similarity,
    )
    ask = AskService(store, retriever, llm, record_questions=False) if mode == "full" else None
    results: list[Result] = []
    for item in questions:
        if mode == "full" and pause_seconds and results and results[-1].passed_gate:
            # Only a question that passed the gate called the model. Groq's free tier allows
            # 8,000 tokens a minute, about two answers, so waiting keeps the run on one model
            # instead of falling back to Gemini partway through.
            await asyncio.sleep(pause_seconds)
        result = await evaluate_question(item, store=store, retriever=retriever, ask=ask)
        for _ in range(BUSY_RETRIES):
            if result.reason != "model_unavailable":
                break
            # The free tier said no for now (requests or tokens a minute). Wait and ask again
            # rather than score an answer the model never had the chance to give.
            await asyncio.sleep(BUSY_WAIT_SECONDS)
            result = await evaluate_question(item, store=store, retriever=retriever, ask=ask)
        if result.reason == "model_unavailable":
            # Scoring it would publish a refusal the model never made. Stop the whole run: once
            # the quota is spent, every later question would end the same way.
            raise ModelBusy(
                f"{item.id}: the model was still unavailable after {BUSY_RETRIES} more tries"
            )
        results.append(result)
        log.info(
            "eval_question",
            extra={
                "id": item.id,
                "similarity": result.best_similarity,
                "rank": result.hit_rank,
                "outcome": result.outcome,
                "correct": result.correct,
            },
        )

    run_info = await store.latest_corpus_run()
    documents, passages = await store.corpus_counts()
    models = sorted({r.model for r in results if r.model})
    model = models[0] if len(models) == 1 else (" and ".join(models) if models else None)
    return {
        "generatedAt": datetime.now(UTC).isoformat(timespec="seconds"),
        "mode": mode,
        "model": model,
        "embeddingModel": embedder.name,
        "supportMin": SUPPORT_MIN,
        "corpus": {
            "ref": run_info.ref if run_info else None,
            "documents": documents,
            "passages": passages,
        },
        "metrics": summarize(results, settings.min_similarity, mode),
        "sweep": sweep(results),
        "questions": [_question_out(r) for r in results],
    }


def _arguments(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="python -m evals.run", description=__doc__)
    parser.add_argument("--mode", choices=["retrieval", "full", "auto"], default="auto")
    parser.add_argument("--questions", type=Path, default=QUESTIONS)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    parser.add_argument(
        "--pause", type=float, default=30.0, help="Seconds to wait after each model call"
    )
    parser.add_argument("--min-similarity", type=float, help="Override the confidence gate")
    parser.add_argument("--fail-under-hit", type=float, help="Exit 1 if hit@6 is lower")
    parser.add_argument("--fail-under-refusals", type=float, help="Exit 1 if refusals are lower")
    parser.add_argument("--fail-under-support", type=float, help="Exit 1 if support is lower")
    return parser.parse_args(argv)


def _failures(metrics: dict[str, Any], args: argparse.Namespace) -> list[str]:
    refusals = metrics.get("correctRefusals", metrics["gateBlockedUnanswerable"])
    checks = [
        ("retrievalHitAt6", metrics["retrievalHitAt6"], args.fail_under_hit),
        ("refusals", refusals, args.fail_under_refusals),
        ("citationSupport", metrics.get("citationSupport"), args.fail_under_support),
    ]
    return [
        f"{name} {value} < {floor}"
        for name, value, floor in checks
        if floor is not None and value is not None and value < floor
    ]


async def _main(args: argparse.Namespace) -> int:
    settings = get_settings()
    if args.min_similarity is not None:
        settings = settings.model_copy(update={"min_similarity": args.min_similarity})
    if settings.groq_api_key is not None and args.mode != "retrieval":
        # Measure the primary model alone. With the fallback on, a rate-limited question would
        # be answered by Gemini and the published score would mix two models.
        settings = settings.model_copy(update={"gemini_api_key": None})
    llm = build_llm(settings)
    mode: Mode = args.mode if args.mode != "auto" else ("full" if llm else "retrieval")
    if mode == "full" and llm is None:
        print("Full mode needs GROQ_API_KEY or GEMINI_API_KEY.", file=sys.stderr)
        return 2
    store = build_store(settings)
    try:
        questions = load_questions(args.questions)
        report = await evaluate(
            questions,
            settings=settings,
            store=store,
            embedder=build_embedder(settings),
            llm=llm,
            mode=mode,
            pause_seconds=args.pause,
        )
    except ModelBusy as busy:
        print(
            f"Stopped without writing results. {busy}; the free quota is probably spent. "
            "Run it again once the quota resets.",
            file=sys.stderr,
        )
        return 3
    finally:
        await store.close()

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    metrics = report["metrics"]
    print(json.dumps(metrics, indent=2))
    print(f"Wrote {args.out}")
    failures = _failures(metrics, args)
    for failure in failures:
        print(f"Below the floor: {failure}", file=sys.stderr)
    return 1 if failures else 0


def main(argv: list[str] | None = None) -> int:
    configure_logging(get_settings().log_level)
    return run(_main(_arguments(argv)))


if __name__ == "__main__":
    raise SystemExit(main())
