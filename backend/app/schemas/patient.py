"""Pydantic models for patient input validation and API responses."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field
from pydantic.alias_generators import to_camel

MIN_AGE, MAX_AGE = 1, 150
MAX_NAME_LENGTH = 100



class PatientCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    name: str = Field(min_length=1, max_length=MAX_NAME_LENGTH)
    age: int = Field(ge=MIN_AGE, le=MAX_AGE)
    doctor_id: str = Field(min_length=1)



class SegmentationMetrics(BaseModel):
    voxel_count: int | None = None
    volume_mm3: float | None = None


class PatientSummary(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)

    id: str
    name: str
    age: int
    date: str
    dicom_file: str = ""
    status: Literal["pending", "processing", "completed", "failed"]
    confidence: float = 0
    simulated: bool = False
    segmentation_error: str | None = None

    @classmethod
    def from_db(cls, patient: dict):
        metrics = patient.get("metrics") or {}
        return cls.model_validate({
            **patient,
            "metrics": metrics,
            "dicom_file": patient.get("filename") or "",
            "confidence": metrics.get("confidence", 0),
            "simulated": bool(metrics.get("simulated")),
        })

    def to_json(self) -> dict:
        return self.model_dump(by_alias=True)


class PatientDetail(PatientSummary):
    metrics: SegmentationMetrics = Field(default_factory=SegmentationMetrics)
