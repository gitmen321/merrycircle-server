from datetime import datetime
from typing import Annotated, Generic, Literal, TypeVar
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

Theme = Literal["christmas", "new_year", "coffee", "custom"]
Visibility = Literal["PUBLIC", "UNLISTED", "INVITE_ONLY"]
Role = Literal["OWNER", "MANAGER", "MEMBER"]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Login(Input):
    email: EmailStr
    password: Annotated[str, Field(min_length=1, max_length=128)]


class AdminLogin(Login):
    otp_code: Annotated[str | None, Field(pattern=r"^[0-9]{6}$")] = None
    recovery_code: Annotated[str | None, Field(min_length=20, max_length=128)] = None


class Registration(Login):
    password: Annotated[str, Field(min_length=12, max_length=128)]
    display_name: Annotated[str, Field(min_length=1, max_length=80)]
    adult_attested: Literal[True]


class UserView(BaseModel):
    id: UUID
    display_name: str
    email: str
    email_verified: bool = False
    is_admin: bool
    suspended: bool


class SessionView(BaseModel):
    user: UserView | None
    csrf_token: str
    pending_invitation: bool = False


class ProfileUpdate(Input):
    display_name: Annotated[str, Field(min_length=1, max_length=80)]


class Recovery(Input):
    token: Annotated[str, Field(min_length=20, max_length=256)]
    password: Annotated[str, Field(min_length=12, max_length=128)]


class OrganizerInput(Input):
    city: Annotated[str, Field(min_length=1, max_length=100)]
    contact_email: EmailStr
    description: Annotated[str, Field(min_length=1, max_length=2000)]
    website: Annotated[str | None, Field(max_length=500)] = None

    @field_validator("website")
    @classmethod
    def public_url(cls, value):
        if value and not value.startswith(("https://", "http://")):
            raise ValueError("Use an http or https URL")
        return value or None


class OrganizerView(OrganizerInput):
    id: UUID
    user_id: UUID
    review_status: str
    review_reason: str | None = None


class OrganizationInput(Input):
    name: Annotated[str, Field(min_length=1, max_length=100)]
    city: Annotated[str, Field(max_length=100)] = ""
    description: Annotated[str, Field(max_length=2000)] = ""


class MemberInput(Input):
    email: EmailStr
    role: Role = "MEMBER"


class MemberUpdate(Input):
    role: Role


class VenueInput(Input):
    venue_type: Literal["PUBLIC_VENUE", "BUSINESS_VENUE", "PRIVATE_VENUE"] = "BUSINESS_VENUE"
    name: Annotated[str, Field(max_length=120)] = ""
    general_area: Annotated[str, Field(max_length=150)] = ""
    address: Annotated[str, Field(max_length=2000)] = ""
    description: Annotated[str, Field(max_length=2000)] = ""
    arrival_instructions: Annotated[str, Field(max_length=2000)] = ""
    accessibility: Annotated[str, Field(max_length=1000)] = ""
    map_link: Annotated[str | None, Field(max_length=1000)] = None
    permission_confirmed: bool = False

    @field_validator("map_link")
    @classmethod
    def safe_map(cls, value):
        if value and not value.startswith("https://"):
            raise ValueError("Map link must use https")
        return value or None


class EventDraft(Input):
    title: Annotated[str, Field(max_length=140)] = ""
    description: Annotated[str, Field(max_length=5000)] = ""
    category: Literal[
        "christmas",
        "new_year",
        "birthday",
        "coffee",
        "books",
        "games",
        "food",
        "alumni",
        "community",
        "celebration",
        "custom",
    ] = "custom"
    theme: Theme = "custom"
    organization_id: UUID | None = None
    cover_asset_id: Annotated[
        str, Field(pattern=r"^(photo[0-3]|[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})$")
    ] = "photo0"
    focal_x: Annotated[float, Field(ge=0, le=1)] = 0.5
    focal_y: Annotated[float, Field(ge=0, le=1)] = 0.5
    city: Annotated[str, Field(max_length=100)] = ""
    timezone: str = "Asia/Kolkata"
    starts_at: datetime | None = None
    ends_at: datetime | None = None
    booking_deadline: datetime | None = None
    cancellation_deadline: datetime | None = None
    capacity: Annotated[int, Field(ge=1, le=100000)] = 20
    ticket_price_paise: Annotated[int, Field(ge=0, le=100000000)] = 0
    visibility: Visibility = "PUBLIC"
    gift_enabled: bool = False
    gift_budget_paise: Annotated[int, Field(ge=0, le=10000000)] = 50000
    gift_opt_in_deadline: datetime | None = None
    planned_draw_time: datetime | None = None
    gift_instructions: Annotated[str, Field(max_length=2000)] = ""
    arrival_overview: Annotated[str, Field(max_length=1000)] = ""
    greeter_label: Annotated[str, Field(max_length=100)] = ""
    venue: VenueInput = Field(default_factory=VenueInput)

    @field_validator("timezone")
    @classmethod
    def iana(cls, value):
        try:
            ZoneInfo(value)
        except ZoneInfoNotFoundError as exc:
            raise ValueError("Use a valid IANA time zone") from exc
        return value

    @field_validator(
        "starts_at",
        "ends_at",
        "booking_deadline",
        "cancellation_deadline",
        "gift_opt_in_deadline",
        "planned_draw_time",
    )
    @classmethod
    def aware(cls, value):
        if value is not None and value.tzinfo is None:
            raise ValueError("A timezone offset is required")
        return value


class EventUpdate(EventDraft):
    version: Annotated[int, Field(ge=1)]


class VenueView(BaseModel):
    venue_type: str
    general_area: str
    description: str
    name: str | None = None
    address: str | None = None
    arrival_instructions: str | None = None
    accessibility: str
    map_link: str | None = None
    address_hidden: bool
    permission_confirmed: bool | None = None


class EventView(BaseModel):
    id: UUID
    owner_id: UUID
    organization_id: UUID | None
    title: str
    description: str
    category: str
    theme: Theme
    cover_asset_id: str
    cover_url: str | None = None
    cover_srcset: str | None = None
    cover_is_illustration: bool = True
    focal_x: float
    focal_y: float
    city: str
    timezone: str
    starts_at: datetime | None
    ends_at: datetime | None
    booking_deadline: datetime | None
    cancellation_deadline: datetime | None
    status: str
    suspended: bool
    cancellation_reason: str | None = None
    visibility: str
    capacity: int
    available_seats: int
    confirmed_count: int
    ticket_price_paise: int
    platform_fee_bps: int
    gift_enabled: bool
    gift_budget_paise: int
    gift_opt_in_deadline: datetime | None
    planned_draw_time: datetime | None
    gift_instructions: str
    drawn_at: datetime | None
    arrival_overview: str
    greeter_label: str
    host_name: str
    host_description: str
    demo_verified: bool
    can_manage: bool
    version: int
    venue: VenueView
    server_time: datetime


class BookingView(BaseModel):
    id: UUID
    event_id: UUID
    user_id: UUID
    state: str
    hold_expires_at: datetime | None
    ticket_paise: int
    fee_paise: int
    total_paise: int
    currency: str
    display_reference: str
    created_at: datetime
    server_time: datetime
    checked_in: bool
    payment_status: str | None
    event: EventView


class Reason(Input):
    reason: Annotated[str, Field(min_length=1, max_length=1000)]


class Decision(Reason):
    decision: Literal["VERIFIED", "REJECTED"]


class Checkout(Input):
    outcome: Literal["SUCCESS", "FAILURE"]


class InvitationInput(Input):
    expires_at: datetime | None = None


class TokenInput(Input):
    token: Annotated[str, Field(min_length=20, max_length=256)]


class Preferences(Input):
    interests: Annotated[list[Annotated[str, Field(min_length=1, max_length=40)]], Field(max_length=12)] = []
    hint: Annotated[str, Field(max_length=500)] = ""


class CheckInInput(Input):
    override_reason: Annotated[str | None, Field(max_length=1000)] = None


class ReportInput(Input):
    category: Literal["venue", "description", "conduct", "other"]
    description: Annotated[str, Field(min_length=10, max_length=2000)]


class RecipientView(BaseModel):
    display_name: str
    interests: list[str]
    hint: str
    recipient_withdrawn: bool
    giver_withdrawn: bool
    gift_budget_paise: int


class Result(BaseModel):
    id: UUID | None = None
    status: str
    count: int | None = None
    already_completed: bool = False


class NotificationView(BaseModel):
    id: UUID
    kind: str
    message: str
    href: str
    read: bool
    created_at: datetime


class ReadInput(Input):
    read: bool = True


T = TypeVar("T")


class PageResponse(BaseModel, Generic[T]):
    items: list[T]
    total: int
    page: int
    page_size: int


class CursorResponse(BaseModel, Generic[T]):
    items: list[T]
    has_more: bool
    next_cursor: str | None = None
    page_size: int
    total: int | None = None


class MemberView(BaseModel):
    id: UUID
    user_id: UUID
    display_name: str
    role: Role


class OrganizationView(BaseModel):
    id: UUID
    name: str
    city: str
    description: str
    my_role: Role
    members: list[MemberView]


class AttendeeView(BaseModel):
    id: UUID
    display_name: str
    reference: str
    checked_in_at: datetime | None


class GiftStatusView(BaseModel):
    confirmed_seat: bool = False
    enabled: bool
    drawn_at: datetime | None
    eligible_count: int
    withdrawal_count: int
    enrolled: bool
    withdrawn: bool
    interests: list[str]
    hint: str
    deadline: datetime | None
    planned_draw_time: datetime | None
    server_time: datetime


class EventStatisticsView(BaseModel):
    created_events: int
    published_events: int
    suspended_events: int
    booking_attempts: int
    confirmed_bookings: int
    attendance: int
    gift_participants: int
    gross_ticket_value_paise: int
    refunds_paise: int
    platform_fees_paise: int
    event_creation_fees_paise: int
    organizer_proceeds_paise: int
    platform_revenue_paise: int
    simulated: Literal[True] = True


class StatisticsView(EventStatisticsView):
    registered_users: int
    organizer_profiles: int
    organizations: int
    organization_members: int
    pending_reviews: int
    reviewed_organizers: int
    open_reports: int
