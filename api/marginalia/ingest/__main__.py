"""python -m marginalia.ingest: load the handbook (or a folder of Markdown), chunk, embed what
changed, and write it to Postgres, or to the local snapshot when DATABASE_URL is unset."""

from __future__ import annotations

import argparse
import json
import logging
import sys
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path

from marginalia.core.config import (
    HANDBOOK_PROJECT,
    HANDBOOK_REF,
    HANDBOOK_SECTIONS,
    get_settings,
)
from marginalia.core.logging import configure_logging
from marginalia.core.runtime import run
from marginalia.ingest.handbook import (
    ATTRIBUTION,
    CORPUS_NAME,
    CORPUS_URL,
    LICENCE,
    LICENCE_URL,
    SOURCE,
    download_section,
    folder_pages,
    iter_pages,
)
from marginalia.ingest.pipeline import IngestReport, ingest_documents

log = logging.getLogger("marginalia.ingest")


def _arguments(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="python -m marginalia.ingest", description=__doc__)
    parser.add_argument(
        "--sections",
        default=",".join(HANDBOOK_SECTIONS),
        help="Comma-separated handbook sections under content/handbook/",
    )
    parser.add_argument("--ref", default=HANDBOOK_REF, help="Handbook commit to read")
    parser.add_argument("--cache-dir", type=Path, default=Path("var/cache"))
    parser.add_argument(
        "--folder",
        type=Path,
        help="Ingest Markdown files from this folder instead (paths under content/handbook/)",
    )
    parser.add_argument("--no-prune", action="store_true", help="Keep pages no longer present")
    parser.add_argument("--manifest", type=Path, help="Write the corpus summary for the web app")
    return parser.parse_args(argv)


def _progress(done: int, total: int) -> None:
    log.info("embedding", extra={"done": done, "total": total})


def _write_manifest(path: Path, report: IngestReport, sections: list[str], ref: str) -> None:
    manifest = {
        "name": CORPUS_NAME,
        "url": CORPUS_URL,
        "licence": LICENCE,
        "licenceUrl": LICENCE_URL,
        "attribution": ATTRIBUTION,
        "sections": sections,
        "documents": report.documents,
        "passages": report.chunks,
        "ref": ref,
        "ingestedAt": datetime.now(UTC).date().isoformat(),
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")


async def _main(args: argparse.Namespace) -> IngestReport:
    from marginalia.container import build_embedder, build_store
    from marginalia.store.memory import MemoryStore

    settings = get_settings()
    sections = [s.strip() for s in args.sections.split(",") if s.strip()]
    if args.folder:
        pages = folder_pages(args.folder)
        sections = sorted({page.section for page in pages})
    else:
        pages = []
        for section in sections:
            archive = download_section(HANDBOOK_PROJECT, args.ref, section, args.cache_dir)
            pages.extend(iter_pages(archive, section))
    log.info("pages_loaded", extra={"pages": len(pages), "sections": sections})

    store = build_store(settings)
    embedder = build_embedder(settings)
    try:
        report = await ingest_documents(
            store,
            embedder,
            pages,
            source=SOURCE,
            ref=args.ref,
            sections=sections,
            prune=not args.no_prune,
            progress=_progress,
        )
        if isinstance(store, MemoryStore):
            store.save_snapshot(settings.snapshot_path)
    finally:
        await store.close()
    if args.manifest:
        _write_manifest(args.manifest, report, sections, args.ref)
    return report


def main(argv: list[str] | None = None) -> int:
    configure_logging(get_settings().log_level)
    report = run(_main(_arguments(argv)))
    log.info("ingest_finished", extra=asdict(report))
    print(
        f"{report.documents} documents, {report.chunks} passages "
        f"({report.embedded} embedded, {report.reused} reused), "
        f"{report.pruned} removed, {report.seconds} s"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
