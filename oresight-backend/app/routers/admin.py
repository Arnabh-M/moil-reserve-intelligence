"""Admin/ops routes: observe the background scheduler, and trigger the demo date refresh."""

import hmac
from datetime import datetime

from fastapi import APIRouter, Header, HTTPException, Query
from pydantic import BaseModel

from app.config import get_settings
from app.schemas import JobStatusOut
from app.services.scheduler import get_jobs_status

router = APIRouter(prefix="/admin", tags=["admin"])


@router.get(
    "/jobs",
    response_model=list[JobStatusOut],
    summary="List background scheduler jobs and their status",
)
def list_jobs() -> list[JobStatusOut]:
    """Return each registered scheduler job's id, next run time, and last run
    status — proof the ingestion scheduler is alive during the demo.
    """
    return [JobStatusOut(**job) for job in get_jobs_status()]


class DemoRefreshOut(BaseModel):
    ok: bool
    exit_code: int | None
    ran_at: datetime
    error: str | None
    report: str


def _require_admin_token(token: str | None) -> None:
    expected = get_settings().ADMIN_TOKEN
    if not expected:
        # Not configured -> the route does not exist as far as callers are concerned.
        raise HTTPException(status_code=404, detail="Not Found")
    if not token or not hmac.compare_digest(token, expected):
        raise HTTPException(status_code=403, detail="Invalid or missing X-Admin-Token")


@router.post(
    "/refresh-demo-dates",
    response_model=DemoRefreshOut,
    summary="Shift the demo timeline so the newest data lands on yesterday (idempotent)",
)
def refresh_demo_dates_endpoint(
    dry_run: bool = Query(False, description="Report only; write nothing"),
    x_admin_token: str | None = Header(default=None),
) -> DemoRefreshOut:
    """Runs scripts/refresh_demo_dates.py in-process. Same-day re-runs are no-ops (offset 0).
    Requires ADMIN_TOKEN to be set on the server and sent as the X-Admin-Token header."""
    _require_admin_token(x_admin_token)
    from app.services.demo_refresh import refresh_demo_dates

    result = refresh_demo_dates(apply=not dry_run)
    if not result["ok"]:
        raise HTTPException(status_code=500, detail=result["error"] or f"refresh exited with code {result['exit_code']}")
    return DemoRefreshOut(**result)
