"""Turn IBM inspection findings into site notes, so GET /site-notes/search
(pgvector RAG) can surface real, dated compliance signals next to the
synthetic field notes.

One note per inspection_findings row (loaded by scripts.load_ibm_data), text:

    [IBM 2024-11-28] Balaghat Manganese Mine (Bharveli) - violation, MCDR 2017 r.11(1): Development lagging ...

Embedded with the same service the site-notes route uses
(app.services.embedding.get_embedder). Rows whose mine has no Postgres site
(Tirodi, Sitapatore) are skipped: site_notes.site_id is NOT NULL.

Idempotent like scripts.seed_site_notes: matched on (site_id, exact text);
existing notes only get their embedding refreshed.

Run from oresight-backend/ (after scripts.load_ibm_data):
    python -m scripts.seed_ibm_site_notes
"""

from __future__ import annotations

import sys
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_ROOT))

from sqlalchemy import select  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from app.db import SessionLocal  # noqa: E402
from app.models import InspectionFinding, Mine, SiteNote  # noqa: E402
from app.services.embedding import get_embedder  # noqa: E402

NOTE_PREFIX = "[IBM "


def note_text(finding: InspectionFinding, mine: Mine) -> str:
    date = finding.inspection_date.isoformat() if finding.inspection_date else "date not reported"
    label = finding.finding_type + (f", {finding.rule}" if finding.rule else "")
    return f"[IBM {date}] {mine.mine_name} - {label}: {finding.text}"


def seed_ibm_site_notes(db: Session) -> dict[str, int]:
    embedder = get_embedder()
    created = refreshed = skipped = 0
    rows = db.execute(
        select(InspectionFinding, Mine)
        .join(Mine, Mine.mine_id == InspectionFinding.mine_id)
        .order_by(InspectionFinding.id)
    ).all()
    for finding, mine in rows:
        if mine.site_id is None:
            skipped += 1
            continue
        text = note_text(finding, mine)
        vec = embedder.embed(text)
        existing = db.scalar(
            select(SiteNote).where(SiteNote.site_id == mine.site_id, SiteNote.text == text)
        )
        if existing is not None:
            existing.embedding = vec
            refreshed += 1
        else:
            db.add(SiteNote(site_id=mine.site_id, text=text, embedding=vec))
            created += 1
    db.flush()
    return {"created": created, "refreshed": refreshed, "skipped_no_site": skipped}


def main() -> int:
    from app.config import get_settings
    from app.main import mask_db_url

    print(f"Target database: {mask_db_url(get_settings().DATABASE_URL)}")
    db = SessionLocal()
    try:
        r = seed_ibm_site_notes(db)
        db.commit()
    finally:
        db.close()
    print(
        f"IBM site notes: {r['created']} created, {r['refreshed']} embedding(s) refreshed, "
        f"{r['skipped_no_site']} skipped (mine has no site)"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
