"""Mirror the IBM real-data layer (Postgres, see scripts.load_ibm_data) into Neo4j.

Creates / refreshes, idempotently (MERGE on stable keys):

    (:Mine {mine_id, ibm_mine_code, ...})-[:PART_OF]->(:MineSite)
    (:InspectionFinding {finding_key, text, rule, finding_type,
                         inspection_date, source_url})-[:FLAGS]->(:Mine)
    (:Mine)-[:HAS_RESERVE {unfc_code, tonnes, as_on_date, ...}]->(:OreZone)

Site bridge: same rule as app/agents/_bridge.py. A mine's Postgres site
(mines.site_id) maps to the Neo4j MineSite id via pg_site_to_neo4j_id
(lower-cased district). A mine with no Postgres site (Tirodi, Sitapatore) gets
a Mine node and no PART_OF edge; it is logged.

HAS_RESERVE is only drawn to an OreZone that names the mine explicitly
(an OreZone node with a `mine_id` property equal to the Mine's). The seeded
OreZones (oz_bal_01 ...) are synthetic sub-zones per *site* with no mine
attached, and IBM reports reserves per *mine* with no zone, so today no
reserve row has a defensible zone: every one is skipped and logged. Guessing
"the site's first zone" would invent a geological link that no source states.

Synthetic graph content (seed_graph.cypher, scenarios) is never modified;
the only writes are to Mine / InspectionFinding nodes and the three edge types
above. Re-running after `scripts.load_graph --reset` restores them.

Run from oresight-backend/ (after scripts.load_ibm_data and scripts.load_graph):

    python -m scripts.sync_ibm_graph
"""

from __future__ import annotations

import hashlib
import logging
import sys
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_ROOT))

from sqlalchemy import select  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from app.agents._bridge import pg_site_to_neo4j_id  # noqa: E402
from app.db import SessionLocal  # noqa: E402
from app.models import InspectionFinding, Mine, MineReserve  # noqa: E402

logger = logging.getLogger("oresight.ibm_graph")

CONSTRAINTS = [
    "CREATE CONSTRAINT mine_mine_id IF NOT EXISTS FOR (n:Mine) REQUIRE n.mine_id IS UNIQUE",
    "CREATE CONSTRAINT inspection_finding_key IF NOT EXISTS "
    "FOR (n:InspectionFinding) REQUIRE n.finding_key IS UNIQUE",
]

UPSERT_MINES = """
UNWIND $rows AS r
MERGE (m:Mine {mine_id: r.mine_id})
SET m.ibm_mine_code = r.ibm_mine_code,
    m.name = r.mine_name,
    m.district = r.district,
    m.state = r.state,
    m.working_type = r.working_type,
    m.site_id = r.neo4j_site_id,
    m.source_url = r.source_url,
    m.provenance = r.provenance
"""

# Drop a PART_OF that no longer matches (mine reassigned or unassigned), then draw the current one.
DROP_STALE_PART_OF = """
UNWIND $rows AS r
MATCH (m:Mine {mine_id: r.mine_id})-[p:PART_OF]->(s:MineSite)
WHERE r.neo4j_site_id IS NULL OR s.id <> r.neo4j_site_id
DELETE p
"""

LINK_PART_OF = """
UNWIND $rows AS r
MATCH (m:Mine {mine_id: r.mine_id})
MATCH (s:MineSite {id: r.neo4j_site_id})
MERGE (m)-[:PART_OF]->(s)
RETURN r.mine_id AS mine_id
"""

UPSERT_FINDINGS = """
UNWIND $rows AS r
MATCH (m:Mine {mine_id: r.mine_id})
MERGE (f:InspectionFinding {finding_key: r.finding_key})
SET f.text = r.text,
    f.rule = r.rule,
    f.finding_type = r.finding_type,
    f.inspection_date = r.inspection_date,
    f.source_url = r.source_url,
    f.mine_id = r.mine_id,
    f.provenance = r.provenance
MERGE (f)-[:FLAGS]->(m)
RETURN count(f) AS n
"""

ZONES_WITH_MINE = "MATCH (z:OreZone) WHERE z.mine_id IS NOT NULL RETURN z.id AS zone_id, z.mine_id AS mine_id"

LINK_RESERVES = """
UNWIND $rows AS r
MATCH (m:Mine {mine_id: r.mine_id})
MATCH (z:OreZone {id: r.zone_id})
MERGE (m)-[h:HAS_RESERVE {reserve_key: r.reserve_key}]->(z)
SET h.unfc_code = r.unfc_code,
    h.category = r.category,
    h.tonnes = r.tonnes,
    h.as_on_date = r.as_on_date,
    h.source_url = r.source_url,
    h.provenance = r.provenance
RETURN count(h) AS n
"""


def finding_key(mine_id: str, source_url: str, text: str) -> str:
    """Stable id for an InspectionFinding node: survives a Postgres rebuild
    (unlike inspection_findings.id) because it hashes the natural key."""
    return hashlib.sha1(f"{mine_id}|{source_url}|{text}".encode("utf-8")).hexdigest()[:20]


def reserve_key(r: MineReserve) -> str:
    return hashlib.sha1(
        f"{r.mine_id}|{r.as_on_date.isoformat()}|{r.category}|{r.source_url}".encode("utf-8")
    ).hexdigest()[:20]


def build_payload(db: Session) -> dict[str, list[dict]]:
    """Postgres rows -> plain dicts for the Cypher above. Pure read."""
    mines = []
    for m in db.scalars(select(Mine).order_by(Mine.mine_id)):
        mines.append({
            "mine_id": m.mine_id,
            "mine_name": m.mine_name,
            "ibm_mine_code": m.ibm_mine_code,
            "district": m.district,
            "state": m.state,
            "working_type": m.working_type,
            "neo4j_site_id": pg_site_to_neo4j_id(m.site) if m.site is not None else None,
            "source_url": m.latest_report_url,
            "provenance": m.provenance,
        })
    findings = [
        {
            "finding_key": finding_key(f.mine_id, f.source_url, f.text),
            "mine_id": f.mine_id,
            "text": f.text,
            "rule": f.rule,
            "finding_type": f.finding_type,
            "inspection_date": f.inspection_date,
            "source_url": f.source_url,
            "provenance": f.provenance,
        }
        for f in db.scalars(select(InspectionFinding).order_by(InspectionFinding.id))
    ]
    reserves = list(db.scalars(select(MineReserve).order_by(MineReserve.id)))
    return {"mines": mines, "findings": findings, "reserves": reserves}


def match_reserves(reserves: list[MineReserve], zones: list[dict]) -> tuple[list[dict], list[MineReserve]]:
    """Pair each reserve row with every OreZone that names its mine.
    Returns (edge rows, skipped reserve rows). No zone named -> skipped."""
    zones_by_mine: dict[str, list[str]] = {}
    for z in zones:
        zones_by_mine.setdefault(z["mine_id"], []).append(z["zone_id"])
    edges, skipped = [], []
    for r in reserves:
        zone_ids = zones_by_mine.get(r.mine_id, [])
        if not zone_ids:
            skipped.append(r)
            continue
        for zid in zone_ids:
            edges.append({
                "mine_id": r.mine_id,
                "zone_id": zid,
                "reserve_key": reserve_key(r),
                "unfc_code": r.unfc_code,
                "category": r.category,
                "tonnes": r.tonnes,
                "as_on_date": r.as_on_date,
                "source_url": r.source_url,
                "provenance": r.provenance,
            })
    return edges, skipped


def sync_ibm_graph(db: Session, driver) -> dict:
    payload = build_payload(db)
    mines = payload["mines"]
    report: dict = {"mines": len(mines), "part_of": 0, "findings": 0, "has_reserve": 0, "skipped": []}

    with driver.session() as session:
        for stmt in CONSTRAINTS:
            session.run(stmt)
        session.run(UPSERT_MINES, rows=mines)
        session.run(DROP_STALE_PART_OF, rows=mines)
        linkable = [m for m in mines if m["neo4j_site_id"]]
        linked = {row["mine_id"] for row in session.run(LINK_PART_OF, rows=linkable).data()}
        report["part_of"] = len(linked)
        for m in mines:
            if m["neo4j_site_id"] is None:
                report["skipped"].append(f"PART_OF {m['mine_id']}: no Postgres site (unassigned mine)")
            elif m["mine_id"] not in linked:
                report["skipped"].append(
                    f"PART_OF {m['mine_id']}: no MineSite {{id: {m['neo4j_site_id']!r}}} in Neo4j"
                )

        if payload["findings"]:
            report["findings"] = session.run(UPSERT_FINDINGS, rows=payload["findings"]).single()["n"]

        zones = session.run(ZONES_WITH_MINE).data()
        edges, skipped = match_reserves(payload["reserves"], zones)
        if edges:
            report["has_reserve"] = session.run(LINK_RESERVES, rows=edges).single()["n"]
        by_mine: dict[str, int] = {}
        for r in skipped:
            by_mine[r.mine_id] = by_mine.get(r.mine_id, 0) + 1
        for mine_id, n in sorted(by_mine.items()):
            report["skipped"].append(
                f"HAS_RESERVE {mine_id}: {n} reserve row(s) skipped - no OreZone names this mine"
            )

    for line in report["skipped"]:
        logger.info("skip: %s", line)
    return report


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    # Some Windows machines intercept TLS (antivirus / proxy) and Aura (neo4j+s://) then fails
    # certificate checks; use the OS trust store when available (same as scripts.refresh_demo_dates).
    try:  # pragma: no cover - environment specific
        import truststore

        truststore.inject_into_ssl()
    except Exception:  # noqa: BLE001
        pass
    from app.config import get_settings
    from app.graph_db import close_graph_driver, init_graph_driver
    from app.main import mask_db_url

    settings = get_settings()
    print(f"Reading Postgres: {mask_db_url(settings.DATABASE_URL)}")
    print(f"Writing Neo4j:    {settings.NEO4J_URI}")

    db = SessionLocal()
    driver = init_graph_driver()
    try:
        driver.verify_connectivity()
        report = sync_ibm_graph(db, driver)
    finally:
        db.close()
        close_graph_driver()

    print("IBM real-data layer synced to Neo4j")
    print(f"  Mine nodes            {report['mines']}")
    print(f"  PART_OF edges         {report['part_of']}")
    print(f"  InspectionFinding     {report['findings']}")
    print(f"  HAS_RESERVE edges     {report['has_reserve']}")
    print(f"  skipped (logged)      {len(report['skipped'])}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
