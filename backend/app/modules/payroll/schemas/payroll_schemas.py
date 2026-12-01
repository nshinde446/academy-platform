"""Pydantic schemas for payroll month setup, the monthly report and the staff
ledger (§7/§11)."""

from __future__ import annotations

import uuid
from datetime import date, datetime

from pydantic import BaseModel, Field


# ── month setup ──────────────────────────────────────────────────────────────

class HolidayResponse(BaseModel):
    id: str
    holiday_date: date
    title: str
    kind: str
    credit_days: float


class HolidayCreate(BaseModel):
    model_config = {"extra": "forbid"}
    holiday_date: date
    title: str = Field(min_length=1, max_length=200)
    kind: str = Field(default="HOLIDAY", pattern="^(HOLIDAY|LEAVE)$")
    credit_days: float = Field(default=1.0, ge=0, le=1)


class MonthSettingsResponse(BaseModel):
    year: int
    month: int
    required_days: float
    lifecycle: str
    notes: str | None = None
    holidays: list[HolidayResponse] = []


class MonthSettingsUpsert(BaseModel):
    model_config = {"extra": "forbid"}
    required_days: float = Field(ge=0, le=31)
    notes: str | None = None
    # Required when editing a month that is already CLOSED/LOCKED (§1/§12).
    reason: str | None = None


class FreshStartRequest(BaseModel):
    model_config = {"extra": "forbid"}
    start_year: int
    start_month: int = Field(ge=1, le=12)
    reason: str = Field(min_length=1, max_length=500)


class FreshStartSummary(BaseModel):
    start_year: int
    start_month: int
    months_cleared: list[str]
    staff_reset: int
    requests_cancelled: int
    blocked_by: list[str]


class LifecycleAction(BaseModel):
    model_config = {"extra": "forbid"}
    # Reason is mandatory for reopen (§6); optional for close/lock.
    reason: str | None = None


# ── monthly report (§7) ──────────────────────────────────────────────────────

class ReportRow(BaseModel):
    staff_id: str
    emp_code: str
    name: str
    department: str
    required_days: float
    present_days: float
    half_days: int
    paid_leave_days: float
    net_days: float
    balance_in: float
    balance_out: float
    # Extra-days (off-day balance) movement this month = balance_out − balance_in
    # (client Point 1: Opening = balance_in, This month = balance_change,
    # Closing = balance_out).
    balance_change: float
    uncovered_days: float
    deferred_days: float
    late_fine_total: float


class ReportTotals(BaseModel):
    staff_count: int
    present_days: float
    uncovered_days: float
    late_fine_total: float


class ReportResponse(BaseModel):
    year: int
    month: int
    lifecycle: str  # OPEN (preview) | CLOSED | LOCKED | NOT_SET
    rows: list[ReportRow]
    totals: ReportTotals


# ── opening balances (client Point 1) ────────────────────────────────────────

class OpeningBalanceRow(BaseModel):
    staff_id: str
    emp_code: str
    name: str
    department: str
    opening_balance: float


class OpeningBalancesResponse(BaseModel):
    effective_year: int
    effective_month: int
    # True once a month is CLOSED/LOCKED — opening balances can no longer be set.
    locked: bool
    rows: list[OpeningBalanceRow]


class OpeningBalanceEntry(BaseModel):
    model_config = {"extra": "forbid"}
    staff_id: uuid.UUID
    balance: float = Field(ge=-366, le=366)


class OpeningBalancesUpdate(BaseModel):
    model_config = {"extra": "forbid"}
    effective_year: int = Field(ge=2000, le=2100)
    effective_month: int = Field(ge=1, le=12)
    entries: list[OpeningBalanceEntry]


class OpeningBalanceImportRow(BaseModel):
    staff_id: str
    emp_code: str
    name: str
    opening_balance: float


class OpeningBalanceImportResult(BaseModel):
    matched: list[OpeningBalanceImportRow]
    unmatched: list[str]


# ── staff ledger (§4/§11) ────────────────────────────────────────────────────

class LedgerRow(BaseModel):
    year: int
    month: int
    seq: int
    entry_type: str
    days: float
    running_balance: float
    note: str | None = None
    created_by: str | None = None
    created_at: datetime | None = None


class LedgerResponse(BaseModel):
    staff_id: str
    emp_code: str
    name: str
    current_balance: float
    rows: list[LedgerRow]


# ── extra-day requests (§5) ──────────────────────────────────────────────────

class ExtraDayRequestCreate(BaseModel):
    model_config = {"extra": "forbid"}
    staff_id: uuid.UUID
    source_year: int
    source_month: int = Field(ge=1, le=12)
    shortfall_days: float = Field(gt=0, le=31)
    note: str | None = None


class RequestDecision(BaseModel):
    model_config = {"extra": "forbid"}
    note: str | None = None


class ExtraDayRequestResponse(BaseModel):
    id: str
    staff_id: str
    source_year: int
    source_month: int
    target_year: int
    target_month: int
    shortfall_days: float
    request_status: str
    requested_by: str
    decided_by: str | None = None
    note: str | None = None


class RequestHistoryRow(BaseModel):
    from_status: str | None = None
    to_status: str
    changed_by: str | None = None
    note: str | None = None
    changed_at: datetime | None = None
