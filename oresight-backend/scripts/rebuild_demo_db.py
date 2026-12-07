"""One command to rebuild the entire demo database (Postgres + Neo4j) from
scratch, in the correct order, with no ordering footguns.

Run from oresight-backend/, with the Docker stack up (Postgres :5432,
Neo4j :7687) — a genuinely empty DB is fine, so is an existing one:

    python -m scripts.rebuild_demo_db

THE CHAIN (each step is a separate subprocess so state never leaks between
them — the same way a human would run them one at a time):

  1. alembic upgrade head        schema
  2. app.seed_dev                synthetic sites / equipment / production /
                                 reserve_zones / risk_events. Creates a full
                                 15-unit *synthetic* fleet incl. "Haul Truck
                                 HT-302" and "Excavator EX-201", and the two
                                 hardcoded down-units + their risk_events.
  3. scripts.import_p2_data      replaces equipment + production for the 3
                                 sites with the REAL data. NOTE: this DELETEs
                                 every equipment row for those sites and
                                 reinserts only seed_graph.cypher's 15-unit
                                 roster (Excavator/Drill/Conveyor/Loader/
                                 Compressor per site) — so it wipes step 2's
                                 synthetic fleet, including Haul Truck HT-302.
  4. app.seed_dev  (AGAIN)       << deliberate. seed_dev is skip-if-exists on
                                 (name, site); the roster from step 3 uses
                                 different names, so this second run RESTORES
                                 the synthetic fleet + the 2 down-units that
                                 step 3 deleted, without touching the real
                                 roster. Without this, enrich_risk_event_5
                                 has no Haul Truck HT-302 to build its
                                 redeploy scenario around. reserve_zones
                                 already exist by now, so this pass does NOT
                                 re-touch confidence_score.
  5. scripts.import_prospectivity_scores
                                 << MUST run AFTER step 3. Overwrites each
                                 reserve_zones.confidence_score with the
                                 zone-averaged `ensemble_confidence_score`
                                 of the trained-model map layer (committed
                                 oresight-frontend/public/prospectivity/
                                 {site}.geojson, from prospectivity.
                                 classify_export) -- the SAME numbers the map
                                 heatmap draws. Step 3's
                                 _update_reserve_zone_stats sets
                                 confidence_score = confirmed/total over the
                                 3-6 nearest ground-truth points -- a
                                 sample-size artifact that can only be
                                 0.0/0.5/0.67/1.0 -- and it rewrites that
                                 column on EVERY run, so this step has to
                                 come after it or it gets clobbered. It also
                                 has to come before the scenario seeds so a
                                 demo always sees the continuous scores.
                                 Only confidence_score + last_updated change;
                                 grade/depth (still from the CSV, still
                                 correct) and geometry are untouched. Zones
                                 with no map cell inside their polygon get
                                 NULL and are named in a warning.
  6. scripts.load_graph --reset  wipe + reload Neo4j from seed_graph.cypher.
  7. scripts.seed_scenario_a     Balaghat rainfall -> dedicated neo4j causal
                                 chain (WeatherEvent->BlastPlan->OreZone->
                                 RiskEvent) with external_ref.
  8. scripts.seed_scenario_b     Nagpur Drill-down realignment: Drill NAG-1
                                 down, Excavator NAG-1 up, the "NAG-1 is
                                 down" risk event pointed at the Drill, and
                                 the Haul Truck HT-302 risk-event FK repaired.
  9. scripts.enrich_risk_event_5 Neo4j nodes/edges around risk_events.id=5
                                 (Haul Truck HT-302) for its redeploy
                                 scenario. Skips gracefully if step 4 was
                                 removed and HT-302 is absent.
 10. scripts.seed_site_notes    ~5 field notes per site + embeddings, so
                                 GET /site-notes/search returns real hits.
 11. scripts.seed_blast_events  data/blast_events.csv -> blast_events (the
                                 synthetic delayed-blast history). Needs the
                                 sites to exist (step 2); it is
                                 independent of the equipment backfill that
                                 follows. It feeds the shortfall
                                 model's blast_delay_days_lag, the model's
                                 highest-importance feature: without these rows
                                 that feature is empty at inference. Idempotent
                                 by its own notes tag; hand-entered rows are
                                 never touched. reserve_zone_id stays NULL (the
                                 CSV has no zone information).
 12. scripts.backfill_equipment_status_log
                                 data/equipment_downtime_log.csv -> the
                                 equipment_status_log downtime history that
                                 /equipment/metrics needs. Must run AFTER step 3
                                 (import_p2_data deletes those rows). Was a
                                 separate manual step until now.

 13. scripts.load_ibm_data      REAL data layer: data/ibm/*.csv (IBM MCDR inspection reports)
                                 -> mines, mine_annual_production, mine_reserves, ... Needs the
                                 sites (step 2). Writes only the IBM tables; idempotent.
 14. scripts.sync_ibm_graph     Mine / InspectionFinding nodes + PART_OF / FLAGS edges in Neo4j.
                                 Must run AFTER step 6 (load_graph --reset wipes them).
 15. scripts.seed_ibm_site_notes
                                 one "[IBM <date>] ..." site note per inspection finding, with
                                 embeddings, so RAG search returns real compliance signals.

 16. scripts.clean_test_residue removes risk events that tests or manual status toggling leave
                                 behind ("Smoke test failure" and equipment_flapping), so a pre-demo
                                 rebuild always ends clean.

After this, both of these return a "redeploy" option:
  GET /recommendations?risk_event_id=<Drill NAG-1 "is down" event>   -> Drill BHD-1
  GET /recommendations?risk_event_id=<Haul Truck HT-302 event>       -> Haul Truck HT-303
and GET /risk-events/<Balaghat rainfall event>/causal-graph returns graph_source="neo4j".
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parent.parent

# (label, argv) — argv is run as `python <argv...>` from BACKEND_ROOT.
STEPS: list[tuple[str, list[str]]] = [
    ("alembic upgrade head", ["-m", "alembic", "upgrade", "head"]),
    ("app.seed_dev  (pass 1 — synthetic fleet + risk events)", ["-m", "app.seed_dev"]),
    ("scripts.import_p2_data  (real roster; DELETES synthetic fleet)", ["-m", "scripts.import_p2_data"]),
    ("app.seed_dev  (pass 2 — RESTORE synthetic fleet dropped by import_p2_data)", ["-m", "app.seed_dev"]),
    (
        "scripts.import_prospectivity_scores  (trained-model map layer -> confidence_score; AFTER import_p2_data)",
        ["-m", "scripts.import_prospectivity_scores"],
    ),
    ("scripts.load_graph --reset  (wipe + reload Neo4j)", ["-m", "scripts.load_graph", "--reset"]),
    ("scripts.seed_scenario_a  (Balaghat rainfall causal chain)", ["-m", "scripts.seed_scenario_a"]),
    ("scripts.seed_scenario_b  (Nagpur Drill-down realignment + FK repair)", ["-m", "scripts.seed_scenario_b"]),
    ("scripts.enrich_risk_event_5  (Haul Truck HT-302 redeploy graph)", ["-m", "scripts.enrich_risk_event_5"]),
    ("scripts.seed_site_notes  (field notes + embeddings for RAG search)", ["-m", "scripts.seed_site_notes"]),
    (
        "scripts.seed_blast_events  (delayed-blast history -> blast_events; feeds blast_delay_days_lag)",
        ["-m", "scripts.seed_blast_events"],
    ),
    (
        "scripts.backfill_equipment_status_log  (downtime history -> equipment_status_log; AFTER import_p2_data)",
        ["-m", "scripts.backfill_equipment_status_log"],
    ),
    ("scripts.load_ibm_data  (REAL IBM MCDR data -> mines + 6 mine_* tables; idempotent)", ["-m", "scripts.load_ibm_data"]),
    ("scripts.sync_ibm_graph  (IBM mines + findings -> Neo4j; AFTER load_graph --reset)", ["-m", "scripts.sync_ibm_graph"]),
    ("scripts.seed_ibm_site_notes  (IBM findings -> site notes + embeddings)", ["-m", "scripts.seed_ibm_site_notes"]),
    ("scripts.clean_test_residue  (drop 'Smoke test failure' / flapping risk events left by tests)", ["-m", "scripts.clean_test_residue"]),
]


def main() -> int:
    print(f"Rebuilding demo DB — {len(STEPS)} steps, from {BACKEND_ROOT}\n")
    for i, (label, argv) in enumerate(STEPS, start=1):
        banner = f"[{i}/{len(STEPS)}] {label}"
        print("=" * len(banner))
        print(banner)
        print("=" * len(banner))
        result = subprocess.run([sys.executable, *argv], cwd=BACKEND_ROOT)
        if result.returncode != 0:
            print(f"\nFAILED at step {i} ({label}) — exit {result.returncode}. Stopping.")
            return result.returncode
        print()

    print("All steps completed. Demo DB rebuilt.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
