"""Request bodies for the JSON endpoints."""
from typing import Any, Dict, Optional

from pydantic import BaseModel, Field


class AnalyzeRequest(BaseModel):
    z_threshold: Optional[float] = Field(default=None, gt=0, le=10)
    use_isolation_forest: Optional[bool] = None
    state: Optional[str] = None
    force: bool = False


class CbamInputs(BaseModel):
    year: Optional[int] = Field(default=None, ge=2020, le=2100)
    default_tco2_per_t: Optional[float] = Field(default=None, ge=0, le=100)
    precursor_tco2_per_t: Optional[float] = Field(default=None, ge=0, le=100)
    ets_price_eur: Optional[float] = Field(default=None, ge=0, le=10000)
    eur_inr: Optional[float] = Field(default=None, gt=0, le=10000)


class SimulateRequest(BaseModel):
    state: Optional[str] = None
    shift_pct: float = Field(default=0.0, ge=0, le=100)
    pf_target: Optional[float] = Field(default=None, ge=0.90, le=0.99)
    dg_cut_pct: float = Field(default=0.0, ge=0, le=100)
    waste_recovery_pct: float = Field(default=0.0, ge=0, le=100)
    tariff_overrides: Optional[Dict[str, Any]] = None
    grid_ef: Optional[float] = Field(default=None, gt=0, le=2)
    cbam: Optional[CbamInputs] = None
    save: bool = False
    label: Optional[str] = Field(default=None, max_length=120)


class CopilotChatRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=1000)
    language: Optional[str] = Field(default=None, pattern="^(en|hinglish)$")
