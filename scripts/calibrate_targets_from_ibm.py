"""
MOIL Reserve Intelligence -- compare each site's synthetic daily target with
real IBM annual output, and optionally adopt the real figure.

For every site in data/moil_sites.json this prints:

  * each of the site's mines (data/ibm/mines.csv) with its LATEST full-year
    actual ROM from data/ibm/annual_production.csv (partial years skipped),
  * the sum of those actuals / 365 (t/day), next to the site's `target_output`.

The mines' latest years differ (e.g. Kandri's latest public report is
2016-17), so the sum is a scale check, not one year's total; the per-mine
years are printed so that stays visible.

Default is report-only. `--apply` rewrites `target_output` in
data/moil_sites.json to the rounded IBM t/day and regenerates the byte-identical
copies (scripts.build_site_aois). A site with a mine that has no full-year
row is never rewritten.

It does NOT regenerate synthetic data and does NOT retrain any model: the
new targets take effect only when someone reruns generate_datasets.py /
the training pipeline on purpose. (No runtime code reads `target_output`
from this file; the API uses production_records.target_output.)

Run from the repo root:
    python -m scripts.calibrate_targets_from_ibm
    python -m scripts.calibrate_targets_from_ibm --apply
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))

from scripts.build_site_aois import CANONICAL, dump_canonical, verify, write_outputs  # noqa: E402

IBM_DIR = REPO_ROOT / "data" / "ibm"
DAYS = 365


def _read(name: str) -> list[dict]:
    with (IBM_DIR / name).open(newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def latest_full_year(production: list[dict], mine_id: str) -> dict | None:
    """The mine's most recent row that is a full year with an actual value."""
    rows = [
        r for r in production
        if r["mine_id"] == mine_id
        and r["partial_year"].strip().lower() != "true"
        and r["rom_actual_t"].strip() != ""
    ]
    return max(rows, key=lambda r: r["fiscal_year"]) if rows else None


def calibrate(doc: dict) -> list[dict]:
    mines = _read("mines.csv")
    production = _read("annual_production.csv")
    out = []
    for site in doc["sites"]:
        site_mines = [m for m in mines if m["site_id"] == site["key"]]
        parts, missing = [], []
        for m in site_mines:
            row = latest_full_year(production, m["mine_id"])
            if row is None:
                missing.append(m["mine_id"])
            else:
                parts.append({"mine_id": m["mine_id"], "fiscal_year": row["fiscal_year"],
                              "rom_actual_t": float(row["rom_actual_t"])})
        annual = sum(p["rom_actual_t"] for p in parts)
        out.append({
            "key": site["key"],
            "target_output": site["target_output"],
            "mines": parts,
            "missing": missing,
            "annual_t": annual,
            "ibm_t_per_day": annual / DAYS if parts else None,
        })
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--apply", action="store_true",
                        help="rewrite target_output in data/moil_sites.json (and its generated copies)")
    args = parser.parse_args()

    doc = json.loads(CANONICAL.read_text(encoding="utf-8"))
    results = calibrate(doc)

    print("Synthetic target_output vs real IBM output (latest full year per mine, / 365)\n")
    print(f"{'site':<10}{'target t/d':>11}{'IBM t/d':>10}{'IBM/target':>12}   mines (latest full year: actual t)")
    print("-" * 100)
    for r in results:
        ibm = r["ibm_t_per_day"]
        ratio = f"{ibm / r['target_output']:.2f}x" if ibm and r["target_output"] else "-"
        detail = ", ".join(f"{p['mine_id']} {p['fiscal_year']}: {p['rom_actual_t']:,.0f}" for p in r["mines"])
        if r["missing"]:
            detail += f"; NO full-year data: {', '.join(r['missing'])}"
        print(f"{r['key']:<10}{r['target_output']:>11}{(f'{ibm:,.0f}' if ibm else '-'):>10}{ratio:>12}   {detail}")
    print("\nMines' latest years differ; treat the IBM figure as a scale check, not one year's total.")

    if not args.apply:
        print("Report only. Re-run with --apply to write these into data/moil_sites.json.")
        return 0

    changed = []
    for r in results:
        if r["missing"] or r["ibm_t_per_day"] is None:
            print(f"  {r['key']}: skipped (a mine has no full-year IBM row)")
            continue
        new = int(round(r["ibm_t_per_day"]))
        site = next(s for s in doc["sites"] if s["key"] == r["key"])
        if site["target_output"] != new:
            changed.append(f"{r['key']}: {site['target_output']} -> {new}")
            site["target_output"] = new

    if not changed:
        print("\n--apply: nothing to change.")
        return 0

    raw = dump_canonical(doc)
    problems = verify(json.loads(raw))
    if problems:
        print("Refusing to write: " + "; ".join(problems))
        return 1
    CANONICAL.write_text(raw, encoding="utf-8", newline="\n")
    for path in write_outputs(raw, doc):
        print(f"wrote {path.relative_to(REPO_ROOT)}")
    print("\n--apply: " + "; ".join(changed))
    print("Synthetic datasets and models were NOT regenerated. Rerun generate_datasets.py / training yourself if wanted.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
