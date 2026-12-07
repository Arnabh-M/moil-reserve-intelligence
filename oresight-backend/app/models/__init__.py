"""ORM models package — import every entity so Base.metadata is fully populated."""

from app.models.blast_event import BlastDelayReason, BlastEvent, BlastStatus
from app.models.equipment import Equipment, EquipmentStatus
from app.models.equipment_status_log import EquipmentStatusLog
from app.models.ibm import (
    IBM_PROVENANCE,
    InspectionFinding,
    Mine,
    MineAnnualProduction,
    MineEquipmentRoster,
    MineGradeProduction,
    MineOperations,
    MineReserve,
)
from app.models.production_record import ProductionRecord
from app.models.production_record_audit import ProductionRecordAudit
from app.models.reserve_zone import ReserveZone
from app.models.risk_event import RiskEvent, RiskSeverity
from app.models.shift_plan_entry import ShiftPlanEntry
from app.models.site import Site
from app.models.site_note import SiteNote
from app.models.weather_record import WeatherRecord

__all__ = [
    "BlastDelayReason",
    "BlastEvent",
    "BlastStatus",
    "Equipment",
    "EquipmentStatus",
    "EquipmentStatusLog",
    "IBM_PROVENANCE",
    "InspectionFinding",
    "Mine",
    "MineAnnualProduction",
    "MineEquipmentRoster",
    "MineGradeProduction",
    "MineOperations",
    "MineReserve",
    "ProductionRecord",
    "ProductionRecordAudit",
    "ReserveZone",
    "RiskEvent",
    "RiskSeverity",
    "ShiftPlanEntry",
    "Site",
    "SiteNote",
    "WeatherRecord",
]
