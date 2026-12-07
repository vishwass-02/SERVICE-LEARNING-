"""Request/response models. Response shapes match frontend/src/services/types.ts."""
from uuid import UUID
from datetime import date, datetime, timedelta, timezone
from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator

CropId = Literal["tomato", "potato", "rice", "maize", "chilli"]
Lang = Literal["en", "kn", "hi"]


class Me(BaseModel):
    id: str
    full_name: str | None
    phone: str | None
    language: Lang
    is_admin: bool


class MeUpdate(BaseModel):
    full_name: str | None = Field(default=None, max_length=80)
    language: Lang | None = None


class FarmIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    latitude: float | None = Field(default=None, ge=-90, le=90)
    longitude: float | None = Field(default=None, ge=-180, le=180)
    district: str | None = Field(default=None, max_length=80)
    area_acres: float | None = Field(default=None, ge=0, le=100000)


class FarmUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=80)
    latitude: float | None = Field(default=None, ge=-90, le=90)
    longitude: float | None = Field(default=None, ge=-180, le=180)
    district: str | None = Field(default=None, max_length=80)
    area_acres: float | None = Field(default=None, ge=0, le=100000)


class Farm(FarmIn):
    id: str
    state: str | None
    created_at: datetime


class PlantIn(BaseModel):
    crop_id: CropId
    label: str = Field(min_length=1, max_length=60)
    planted_on: date | None = None
    farm_id: str | None = None

    @field_validator("planted_on")
    @classmethod
    def not_future(cls, v: date | None) -> date | None:
        if v and v > date.today():
            raise ValueError("planted_on cannot be in the future")
        return v


PlantStatus = Literal["not_checked", "healthy", "needs_attention", "improving", "stable", "worsening"]


class Plant(BaseModel):
    id: str
    crop_id: CropId
    label: str
    planted_on: date | None
    farm_id: str | None
    qr_token: str
    created_at: datetime
    archived_at: datetime | None = None
    status: PlantStatus | None = None
    change_pts: float | None = None
    last_scan_at: datetime | None = None
    last_disease_id: str | None = None
    last_severity_pct: float | None = None
    next_check_on: date | None = None


class PlantUpdate(BaseModel):
    label: str | None = Field(default=None, min_length=1, max_length=60)
    planted_on: date | None = None
    archived: bool | None = None


TreatmentCategory = Literal["cultural", "biological", "organic", "chemical", "other"]


class LogIn(BaseModel):
    kind: Literal["note", "treatment"] = "note"
    note: str | None = Field(default=None, max_length=500)
    treatment_category: TreatmentCategory | None = None
    product: str | None = Field(default=None, max_length=120)
    dose: str | None = Field(default=None, max_length=120)
    applied_on: date | None = None
    reassess_on: date | None = None
    client_id: UUID | None = None          # set by the phone; makes offline replays idempotent
    recorded_at: datetime | None = None    # when the farmer wrote it (offline records arrive later)

    @model_validator(mode="after")
    def check(self):
        now = datetime.now(timezone.utc)
        if self.recorded_at is not None:
            ra = self.recorded_at if self.recorded_at.tzinfo else self.recorded_at.replace(tzinfo=timezone.utc)
            if ra > now + timedelta(minutes=5) or ra < now - timedelta(days=30):
                raise ValueError("recorded_at must be within the last 30 days")
        ref_day = (self.recorded_at or now).date()
        if self.kind == "note" and not (self.note and self.note.strip()):
            raise ValueError("a note needs text")
        if self.kind == "treatment":
            if not self.treatment_category:
                raise ValueError("treatment_category is required for a treatment")
            if not ((self.product and self.product.strip()) or (self.note and self.note.strip())):
                raise ValueError("say what was applied (product or note)")
        if self.applied_on and self.applied_on > date.today():
            raise ValueError("applied_on cannot be in the future")
        if self.reassess_on and self.reassess_on < min(ref_day, date.today()):
            raise ValueError("reassess_on cannot be before the day it was recorded")
        return self


class HealthLog(BaseModel):
    id: str
    plant_id: str
    scan_id: str | None
    kind: Literal["note", "treatment", "scan"] = "note"
    note: str | None
    treatment_category: TreatmentCategory | None = None
    product: str | None = None
    dose: str | None = None
    applied_on: date | None = None
    reassess_on: date | None
    reassess_done_at: datetime | None = None
    created_at: datetime


class TrendPoint(BaseModel):
    scan_id: str
    captured_at: datetime
    status: str
    disease_id: str | None
    severity_pct: float | None


class PlantSummary(BaseModel):
    plant: Plant
    status: PlantStatus
    change_pts: float | None
    trend: list[TrendPoint]
    first_scan: dict | None        # {scan_id, captured_at, disease_id, severity_pct, image, overlay}
    latest_scan: dict | None
    treatments: list[HealthLog]
    next_check_on: date | None


class Reminder(BaseModel):
    log_id: str
    plant_id: str
    plant_label: str
    crop_id: CropId
    reassess_on: date
    overdue_days: int
    note: str | None


class PredictionOut(BaseModel):
    disease_id: str
    p: float


class Scan(BaseModel):
    id: str
    crop_id: CropId
    plant_id: str | None
    thumb: str | None
    status: Literal["completed", "uncertain", "pending_upload"]
    top_disease_id: str | None
    top_confidence: float | None
    predictions: list[PredictionOut]
    model_version: str | None
    is_demo: bool
    captured_at: datetime
    feedback: Literal["correct", "wrong"] | None
    severity_pct: float | None = None             # % of visible leaf area affected (segmentation model)
    severity_band: Literal["low", "moderate", "high"] | None = None
    severity_provisional: bool | None = None      # True = generic cut-offs, not validated for this disease
    severity_model: str | None = None
    severity_is_demo: bool | None = None
    overlay: str | None = None                    # signed URL of the lesion overlay image


class FeedbackIn(BaseModel):
    feedback: Literal["correct", "wrong"]


class DeviceRegisterIn(BaseModel):
    device_id: str = Field(pattern=r"^[A-Za-z0-9_\-]{3,40}$")
    farm_id: str


class DeviceRegistered(BaseModel):
    device_id: str
    farm_id: str
    device_token: str = Field(description="Shown once. Store it on the device; the server keeps only a hash.")


class SensorReadingIn(BaseModel):
    """SRS §6.3 payload. Ranges mirror the CHECK constraints in schema.sql."""
    device_id: str
    farm_id: str
    temperature_c: float | None = Field(default=None, ge=-20, le=60)
    humidity_pct: float | None = Field(default=None, ge=0, le=100)
    soil_moisture_pct: float | None = Field(default=None, ge=0, le=100)
    leaf_wetness: bool | None = None
    rainfall_mm: float | None = Field(default=None, ge=0, le=500)
    timestamp: datetime
    source: Literal["SIMULATED", "LIVE_SENSOR"]

    @field_validator("timestamp")
    @classmethod
    def tz_aware(cls, v: datetime) -> datetime:
        if v.tzinfo is None:
            raise ValueError("timestamp must include a timezone, e.g. 2026-11-24T04:10:00Z")
        return v
