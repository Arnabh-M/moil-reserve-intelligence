"""Keep the demo timeline current without anyone running a script by hand.

The seeded demo data is a fixed slice of time, and every "last N days" view is anchored to the wall
clock, so the site drifts out of date (and eventually empty) as the calendar moves on. RUNBOOK's
"Before a demo" step fixed that manually with `scripts/refresh_demo_dates.py --apply`. This module runs
the very same code in-process:

  * daily, from the background scheduler (DEMO_AUTO_REFRESH=true);
  * once shortly after startup, so a Render instance that slept through midnight catches up on its
    first request instead of waiting for the next daily slot;
  * on demand via POST /admin/refresh-demo-dates (X-Admin-Token), which an external cron can also hit.

Same-day re-runs compute offset 0 and change nothing, and the script takes a Postgres advisory lock,
so overlapping triggers are harmless.
"""

from __future__ import annotations

import contextlib
import io
import logging
import threading
from datetime import datetime, timezone
from typing import Any

logger = logging.getLogger("oresight.demo_refresh")

# redirect_stdout is process-global; one refresh at a time inside this process (the advisory lock
# covers other processes).
_lock = threading.Lock()

last_result: dict[str, Any] = {"ran_at": None, "exit_code": None, "report": None, "error": None}


def refresh_demo_dates(*, apply: bool = True) -> dict[str, Any]:
    """Run scripts.refresh_demo_dates in-process. Never raises; returns {ok, exit_code, report, error}."""
    from scripts import refresh_demo_dates as script  # lazy: keeps app import light

    started = datetime.now(timezone.utc)
    buf = io.StringIO()
    exit_code: int | None = None
    error: str | None = None
    with _lock:
        try:
            with contextlib.redirect_stdout(buf):
                exit_code = script.run(apply=apply, close_driver=False)
        except Exception as exc:  # noqa: BLE001 - a failed refresh must never take the API down
            error = repr(exc)
            logger.exception("Demo date refresh failed")
    report = buf.getvalue()
    ok = error is None and exit_code == 0
    last_result.update(ran_at=started, exit_code=exit_code, report=report, error=error)
    summary = next((ln for ln in report.splitlines() if ln.startswith("today (UTC)")), "(no summary line)")
    if ok:
        logger.info("Demo date refresh (%s): %s", "apply" if apply else "dry-run", summary)
    else:
        logger.error("Demo date refresh did not complete (exit=%s, error=%s): %s", exit_code, error, summary)
    return {"ok": ok, "exit_code": exit_code, "ran_at": started, "report": report, "error": error}


def scheduled_refresh() -> None:
    """Scheduler entry point. Raises on failure so /admin/jobs records last_status=error."""
    result = refresh_demo_dates(apply=True)
    if not result["ok"]:
        raise RuntimeError(result["error"] or f"refresh exited with code {result['exit_code']}")
