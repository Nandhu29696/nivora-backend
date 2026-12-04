import uuid
from datetime import datetime, time
from typing import Any, Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

Priority = Literal["high", "normal", "low"]
ChannelName = Literal["push", "email", "whatsapp"]


class TaskCreate(BaseModel):
    title: str = Field(min_length=1, max_length=300)
    notes: str | None = Field(default=None, max_length=5000)
    due_at: AwareDatetime | None = None
    priority: Priority = "normal"


class TaskUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=300)
    notes: str | None = Field(default=None, max_length=5000)
    due_at: AwareDatetime | None = None
    priority: Priority | None = None
    done: bool | None = None


class TaskOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    title: str
    notes: str | None
    due_at: datetime | None
    priority: str
    status: str
    source_agent: str
    completed_at: datetime | None
    created_at: datetime
    # Tasks copied from Google Calendar: where it is and when it ends.
    external_source: str | None = None
    ends_at: datetime | None = None
    location: str | None = None


class TaskSummary(BaseModel):
    overdue: int
    today_open: int
    today_done: int
    upcoming: int
    someday: int


class RemindRequest(BaseModel):
    remind_at: AwareDatetime | None = None


class ApprovalOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    agent: str
    action_type: str
    level: str
    summary: str
    payload: dict[str, Any]
    payload_hash: str
    version: int
    status: str
    expires_at: datetime
    decided_at: datetime | None
    created_at: datetime


class ApproveRequest(BaseModel):
    payload_hash: str = Field(min_length=64, max_length=64)


class ApprovalEdit(BaseModel):
    payload: dict[str, Any]


class DecisionOut(BaseModel):
    approval: ApprovalOut
    execution_status: str | None = None
    result: dict[str, Any] = {}


class ReminderOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    task_id: uuid.UUID | None
    title: str
    remind_at: datetime
    status: str


class CalendarEventOut(BaseModel):
    id: str
    title: str
    start: str
    end: str
    all_day: bool
    location: str | None


class CalendarOut(BaseModel):
    # not_configured | not_connected | connected | needs_reauth | error
    status: str
    sync_to_tasks: bool
    synced_at: datetime | None
    timezone: str
    events: list[CalendarEventOut]
    # Your dated tasks in the range. Calendar copies are left out while the live events load.
    tasks: list[TaskOut]


class CalendarSettingsIn(BaseModel):
    sync_to_tasks: bool


class AgendaOut(BaseModel):
    date: str
    timezone: str
    overdue: list[TaskOut]
    today: list[TaskOut]
    reminders: list[ReminderOut]
    # not_configured | not_connected | connected | needs_reauth | error
    calendar_status: str
    events: list[CalendarEventOut]


class PreferencesOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    whatsapp_available: bool = False  # the server has WhatsApp credentials
    whatsapp_number: str | None = None  # masked
    whatsapp_verified: bool = False
    push_enabled: bool
    email_enabled: bool
    whatsapp_enabled: bool
    quiet_hours_enabled: bool
    quiet_start: time
    quiet_end: time
    routing: dict[str, list[ChannelName]]


class PreferencesUpdate(BaseModel):
    push_enabled: bool | None = None
    email_enabled: bool | None = None
    whatsapp_enabled: bool | None = None
    quiet_hours_enabled: bool | None = None
    quiet_start: time | None = None
    quiet_end: time | None = None
    routing: dict[str, list[ChannelName]] | None = None


class WhatsAppStart(BaseModel):
    phone: str = Field(min_length=8, max_length=24)


class WhatsAppVerify(BaseModel):
    code: str = Field(pattern=r"^\d{6}$")


class NotificationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    source_agent: str
    title: str
    body: str
    link: str | None = None
    channels: list[str]
    status: str
    held_for_quiet_hours: bool
    deliver_after: datetime
    results: dict[str, Any]
    created_at: datetime
    sent_at: datetime | None


class DeviceRegister(BaseModel):
    expo_push_token: str = Field(pattern=r"^(ExponentPushToken|ExpoPushToken)\[.+\]$",
                                 max_length=255)
    platform: Literal["android", "ios", "web"]


class MeUpdate(BaseModel):
    display_name: str | None = Field(default=None, min_length=1, max_length=200)
    timezone: str | None = Field(default=None, max_length=64)
    # Empty string clears it. Digits, spaces, dashes and a leading +.
    phone: str | None = Field(default=None, max_length=20, pattern=r"^(\+?[0-9][0-9 \-]{5,18})?$")
