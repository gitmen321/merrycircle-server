from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.database.connection import Base


def fk(table: str):
    return ForeignKey(f"merrycircle.{table}.id", ondelete="RESTRICT")


class Record:
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class User(Record, Base):
    __tablename__ = "users"
    email: Mapped[str] = mapped_column(String(254))
    display_name: Mapped[str] = mapped_column(String(80))
    password_hash: Mapped[str | None] = mapped_column(Text)
    email_verified: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    adult_attested: Mapped[bool] = mapped_column(Boolean, default=True)
    is_admin: Mapped[bool] = mapped_column(Boolean, default=False)
    suspended: Mapped[bool] = mapped_column(Boolean, default=False)
    seed_batch: Mapped[str | None] = mapped_column(String(64), index=True)
    admin_mfa_secret: Mapped[str | None] = mapped_column(Text)
    admin_mfa_pending_secret: Mapped[str | None] = mapped_column(Text)
    admin_mfa_last_step: Mapped[int] = mapped_column(default=-1, server_default="-1")
    admin_mfa_version: Mapped[int] = mapped_column(default=0, server_default="0")
    __table_args__ = (
        CheckConstraint("NOT is_admin OR password_hash IS NOT NULL", name="admin_password_required"),
        Index("users_realm_email", "is_admin", func.lower(email), unique=True),
        Index("one_administrator", "is_admin", unique=True, postgresql_where=text("is_admin=true")),
    )


class Session(Record, Base):
    __tablename__ = "sessions"
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    user_id: Mapped[UUID | None] = mapped_column(fk("users"), index=True)
    csrf_token: Mapped[str] = mapped_column(String(64))
    kind: Mapped[str] = mapped_column(String(12), default="web")
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    revoked: Mapped[bool] = mapped_column(Boolean, default=False)
    pending_invitation_id: Mapped[UUID | None] = mapped_column(fk("invitations"))
    mfa_version: Mapped[int | None] = mapped_column()
    google_nonce_hash: Mapped[str | None] = mapped_column(String(64))
    google_nonce_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    google_nonce_purpose: Mapped[str | None] = mapped_column(String(12))


class GoogleIdentity(Record, Base):
    __tablename__ = "google_identities"
    user_id: Mapped[UUID] = mapped_column(fk("users"), unique=True)
    subject: Mapped[str] = mapped_column(String(255), unique=True)


class AdminRecoveryCode(Record, Base):
    __tablename__ = "admin_recovery_codes"
    user_id: Mapped[UUID] = mapped_column(fk("users"), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class RecoveryToken(Record, Base):
    __tablename__ = "recovery_tokens"
    user_id: Mapped[UUID] = mapped_column(fk("users"), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    used: Mapped[bool] = mapped_column(Boolean, default=False)


class Organizer(Record, Base):
    __tablename__ = "organizer_profiles"
    user_id: Mapped[UUID] = mapped_column(fk("users"), unique=True)
    city: Mapped[str] = mapped_column(String(100), default="")
    contact_email: Mapped[str] = mapped_column(String(254))
    description: Mapped[str] = mapped_column(Text, default="")
    website: Mapped[str | None] = mapped_column(String(500))
    review_status: Mapped[str] = mapped_column(String(16), default="UNVERIFIED")
    __table_args__ = (
        CheckConstraint(
            "review_status IN ('UNVERIFIED','PENDING','VERIFIED','REJECTED')", name="review_state"
        ),
    )


class CoverAsset(Record, Base):
    __tablename__ = "cover_assets"
    owner_id: Mapped[UUID] = mapped_column(fk("users"), index=True)
    event_id: Mapped[UUID | None] = mapped_column(fk("events"), index=True)
    public_id: Mapped[str] = mapped_column(String(200), unique=True)
    state: Mapped[str] = mapped_column(String(16), default="PENDING")
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    provider_version: Mapped[int | None] = mapped_column(Integer)
    width: Mapped[int | None] = mapped_column(Integer)
    height: Mapped[int | None] = mapped_column(Integer)
    bytes: Mapped[int | None] = mapped_column(Integer)
    format: Mapped[str | None] = mapped_column(String(12))
    __table_args__ = (CheckConstraint("state IN ('PENDING','READY')", name="state"),)


class Review(Record, Base):
    __tablename__ = "organizer_reviews"
    organizer_id: Mapped[UUID] = mapped_column(fk("organizer_profiles"), index=True)
    snapshot: Mapped[dict] = mapped_column(JSONB)
    state: Mapped[str] = mapped_column(String(16), default="PENDING")
    reviewer_id: Mapped[UUID | None] = mapped_column(fk("users"))
    reason: Mapped[str | None] = mapped_column(Text)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    __table_args__ = (
        Index("one_pending_review", "organizer_id", unique=True, postgresql_where=text("state='PENDING'")),
    )


class Organization(Record, Base):
    __tablename__ = "organizations"
    name: Mapped[str] = mapped_column(String(100))
    city: Mapped[str] = mapped_column(String(100), default="")
    description: Mapped[str] = mapped_column(Text, default="")
    creator_id: Mapped[UUID] = mapped_column(fk("users"))


class Membership(Record, Base):
    __tablename__ = "organization_memberships"
    organization_id: Mapped[UUID] = mapped_column(fk("organizations"), index=True)
    user_id: Mapped[UUID] = mapped_column(fk("users"), index=True)
    role: Mapped[str] = mapped_column(String(12), default="MEMBER")
    __table_args__ = (
        UniqueConstraint("organization_id", "user_id"),
        CheckConstraint("role IN ('OWNER','MANAGER','MEMBER')", name="role"),
    )


class Event(Record, Base):
    __tablename__ = "events"
    owner_id: Mapped[UUID] = mapped_column(fk("users"), index=True)
    organization_id: Mapped[UUID | None] = mapped_column(fk("organizations"), index=True)
    title: Mapped[str] = mapped_column(String(140), default="")
    description: Mapped[str] = mapped_column(Text, default="")
    category: Mapped[str] = mapped_column(String(40), default="custom")
    theme: Mapped[str] = mapped_column(String(16), default="custom", server_default="custom")
    cover_asset_id: Mapped[str] = mapped_column(String(64), default="photo0")
    focal_x: Mapped[float] = mapped_column(default=0.5)
    focal_y: Mapped[float] = mapped_column(default=0.5)
    status: Mapped[str] = mapped_column(String(16), default="DRAFT", index=True)
    suspended: Mapped[bool] = mapped_column(Boolean, default=False)
    visibility: Mapped[str] = mapped_column(String(16), default="PUBLIC", index=True)
    city: Mapped[str] = mapped_column(String(100), default="", index=True)
    timezone: Mapped[str] = mapped_column(String(64), default="Asia/Kolkata")
    starts_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True)
    ends_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    booking_deadline: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cancellation_deadline: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    capacity: Mapped[int] = mapped_column(Integer, default=20)
    ticket_price_paise: Mapped[int] = mapped_column(Integer, default=0)
    gift_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    gift_budget_paise: Mapped[int] = mapped_column(Integer, default=50000)
    gift_opt_in_deadline: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    planned_draw_time: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    gift_instructions: Mapped[str] = mapped_column(Text, default="")
    drawn_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    arrival_overview: Mapped[str] = mapped_column(Text, default="")
    greeter_label: Mapped[str] = mapped_column(String(100), default="")
    cancellation_reason: Mapped[str | None] = mapped_column(Text)
    version: Mapped[int] = mapped_column(Integer, default=1)
    seed_batch: Mapped[str | None] = mapped_column(String(64), index=True)
    __table_args__ = (
        CheckConstraint("capacity > 0", name="positive_capacity"),
        CheckConstraint("ticket_price_paise >= 0 AND gift_budget_paise >= 0", name="nonnegative_money"),
        CheckConstraint("theme IN ('christmas','new_year','coffee','custom')", name="theme"),
        CheckConstraint("status IN ('DRAFT','PUBLISHED','CANCELLED','COMPLETED')", name="state"),
        CheckConstraint("visibility IN ('PUBLIC','UNLISTED','INVITE_ONLY')", name="visibility"),
        CheckConstraint("focal_x BETWEEN 0 AND 1 AND focal_y BETWEEN 0 AND 1", name="focal"),
        CheckConstraint("starts_at < ends_at", name="time_order"),
        CheckConstraint("booking_deadline <= starts_at", name="booking_time"),
        CheckConstraint("cancellation_deadline <= starts_at", name="cancel_time"),
    )


class Venue(Record, Base):
    __tablename__ = "event_venues"
    event_id: Mapped[UUID] = mapped_column(fk("events"), unique=True)
    venue_type: Mapped[str] = mapped_column(String(20), default="BUSINESS_VENUE")
    name: Mapped[str] = mapped_column(String(120), default="")
    general_area: Mapped[str] = mapped_column(String(150), default="")
    address: Mapped[str] = mapped_column(Text, default="")
    description: Mapped[str] = mapped_column(Text, default="")
    arrival_instructions: Mapped[str] = mapped_column(Text, default="")
    accessibility: Mapped[str] = mapped_column(Text, default="")
    map_link: Mapped[str | None] = mapped_column(String(1000))
    permission_confirmed: Mapped[bool] = mapped_column(Boolean, default=False)
    __table_args__ = (
        CheckConstraint("venue_type IN ('PUBLIC_VENUE','BUSINESS_VENUE','PRIVATE_VENUE')", name="type"),
    )


class Invitation(Record, Base):
    __tablename__ = "invitations"
    event_id: Mapped[UUID] = mapped_column(fk("events"), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    revoked: Mapped[bool] = mapped_column(Boolean, default=False)
    __table_args__ = (UniqueConstraint("id", "event_id"),)


class Redemption(Record, Base):
    __tablename__ = "invitation_redemptions"
    invitation_id: Mapped[UUID] = mapped_column(fk("invitations"), unique=True)
    event_id: Mapped[UUID] = mapped_column(fk("events"), index=True)
    user_id: Mapped[UUID] = mapped_column(fk("users"), index=True)
    __table_args__ = (
        ForeignKeyConstraint(
            ["invitation_id", "event_id"], ["merrycircle.invitations.id", "merrycircle.invitations.event_id"]
        ),
    )


class Booking(Record, Base):
    __tablename__ = "bookings"
    event_id: Mapped[UUID] = mapped_column(fk("events"), index=True)
    user_id: Mapped[UUID] = mapped_column(fk("users"), index=True)
    state: Mapped[str] = mapped_column(String(16))
    hold_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True)
    ticket_paise: Mapped[int] = mapped_column(Integer)
    fee_paise: Mapped[int] = mapped_column(Integer, default=0)
    total_paise: Mapped[int] = mapped_column(Integer)
    currency: Mapped[str] = mapped_column(String(3), default="INR")
    display_reference: Mapped[str] = mapped_column(String(16))
    cancellation_reason: Mapped[str | None] = mapped_column(Text)
    __table_args__ = (
        UniqueConstraint("id", "event_id", "user_id"),
        UniqueConstraint("event_id", "display_reference"),
        CheckConstraint("state IN ('HELD','CONFIRMED','EXPIRED','CANCELLED')", name="state"),
        CheckConstraint("state <> 'HELD' OR hold_expires_at IS NOT NULL", name="held_expiry"),
        CheckConstraint(
            "ticket_paise >= 0 AND fee_paise >= 0 AND total_paise = ticket_paise + fee_paise", name="quote"
        ),
        Index(
            "one_active_booking",
            "event_id",
            "user_id",
            unique=True,
            postgresql_where=text("state IN ('HELD','CONFIRMED')"),
        ),
    )


class Payment(Record, Base):
    __tablename__ = "payment_attempts"
    booking_id: Mapped[UUID] = mapped_column(fk("bookings"), unique=True)
    reference: Mapped[str] = mapped_column(String(64), unique=True)
    amount_paise: Mapped[int] = mapped_column(Integer)
    currency: Mapped[str] = mapped_column(String(3), default="INR")
    status: Mapped[str] = mapped_column(String(16), default="PENDING")
    fee_paise: Mapped[int] = mapped_column(Integer, default=0)
    __table_args__ = (CheckConstraint("status IN ('PENDING','SUCCEEDED','FAILED','REFUNDED')", name="state"),)


class Refund(Record, Base):
    __tablename__ = "refunds"
    payment_id: Mapped[UUID] = mapped_column(fk("payment_attempts"), unique=True)
    amount_paise: Mapped[int] = mapped_column(Integer)
    reason: Mapped[str] = mapped_column(Text)


class Enrollment(Record, Base):
    __tablename__ = "gift_enrollments"
    event_id: Mapped[UUID] = mapped_column(fk("events"), index=True)
    user_id: Mapped[UUID] = mapped_column(fk("users"), index=True)
    booking_id: Mapped[UUID] = mapped_column(fk("bookings"))
    interests: Mapped[list] = mapped_column(JSONB, default=list)
    hint: Mapped[str] = mapped_column(String(500), default="")
    withdrawn: Mapped[bool] = mapped_column(Boolean, default=False)
    __table_args__ = (
        UniqueConstraint("event_id", "user_id"),
        UniqueConstraint("id", "event_id"),
        ForeignKeyConstraint(
            ["booking_id", "event_id", "user_id"],
            ["merrycircle.bookings.id", "merrycircle.bookings.event_id", "merrycircle.bookings.user_id"],
        ),
    )


class Assignment(Record, Base):
    __tablename__ = "gift_assignments"
    event_id: Mapped[UUID] = mapped_column(fk("events"), index=True)
    giver_id: Mapped[UUID] = mapped_column(fk("gift_enrollments"))
    recipient_id: Mapped[UUID] = mapped_column(fk("gift_enrollments"))
    recipient_snapshot: Mapped[dict] = mapped_column(JSONB)
    __table_args__ = (
        UniqueConstraint("event_id", "giver_id"),
        UniqueConstraint("event_id", "recipient_id"),
        CheckConstraint("giver_id <> recipient_id", name="no_self"),
        ForeignKeyConstraint(
            ["giver_id", "event_id"],
            ["merrycircle.gift_enrollments.id", "merrycircle.gift_enrollments.event_id"],
        ),
        ForeignKeyConstraint(
            ["recipient_id", "event_id"],
            ["merrycircle.gift_enrollments.id", "merrycircle.gift_enrollments.event_id"],
        ),
    )


class CheckIn(Record, Base):
    __tablename__ = "check_ins"
    booking_id: Mapped[UUID] = mapped_column(fk("bookings"), unique=True)
    actor_id: Mapped[UUID] = mapped_column(fk("users"))
    override_reason: Mapped[str | None] = mapped_column(Text)


class Notification(Record, Base):
    __tablename__ = "notifications"
    user_id: Mapped[UUID] = mapped_column(fk("users"), index=True)
    kind: Mapped[str] = mapped_column(String(50))
    message: Mapped[str] = mapped_column(String(300))
    href: Mapped[str] = mapped_column(String(200))
    dedupe_key: Mapped[str] = mapped_column(String(200), unique=True)
    read: Mapped[bool] = mapped_column(Boolean, default=False)


class Job(Record, Base):
    __tablename__ = "jobs"
    dedupe_key: Mapped[str] = mapped_column(String(200), unique=True)
    kind: Mapped[str] = mapped_column(String(40))
    payload: Mapped[dict] = mapped_column(JSONB)
    state: Mapped[str] = mapped_column(String(16), default="PENDING", index=True)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    available_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), index=True
    )
    lease_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error: Mapped[str | None] = mapped_column(String(80))


class Report(Record, Base):
    __tablename__ = "event_reports"
    event_id: Mapped[UUID] = mapped_column(fk("events"), index=True)
    reporter_id: Mapped[UUID] = mapped_column(fk("users"))
    category: Mapped[str] = mapped_column(String(50))
    description: Mapped[str] = mapped_column(Text)
    state: Mapped[str] = mapped_column(String(16), default="OPEN")
    resolution: Mapped[str | None] = mapped_column(Text)


class Audit(Record, Base):
    __tablename__ = "audit_records"
    actor_id: Mapped[UUID] = mapped_column(fk("users"), index=True)
    action: Mapped[str] = mapped_column(String(60))
    target_id: Mapped[UUID] = mapped_column(index=True)
    reason: Mapped[str] = mapped_column(Text)


class Idempotency(Record, Base):
    __tablename__ = "idempotency_records"
    actor_id: Mapped[UUID] = mapped_column(fk("users"))
    operation: Mapped[str] = mapped_column(String(160))
    key_hash: Mapped[str] = mapped_column(String(64))
    fingerprint: Mapped[str] = mapped_column(String(64))
    result: Mapped[dict | None] = mapped_column(JSONB)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    __table_args__ = (UniqueConstraint("actor_id", "operation", "key_hash"),)


class RateBucket(Base):
    __tablename__ = "rate_limit_buckets"
    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    bucket: Mapped[int] = mapped_column(primary_key=True)
    count: Mapped[int] = mapped_column(default=1)


# Keep metadata and the performance migration aligned for isolated test schemas.
Index("events_admin_order", Event.created_at, Event.id)
Index("events_status_order", Event.status, Event.created_at, Event.id)
Index("events_host_order", Event.owner_id, Event.created_at, Event.id)
Index("events_organization_order", Event.organization_id, Event.created_at, Event.id)
Index(
    "events_public_discovery",
    Event.starts_at,
    Event.id,
    postgresql_where=text("status='PUBLISHED' AND visibility='PUBLIC' AND suspended=false"),
)
Index(
    "events_public_city",
    func.lower(Event.city),
    Event.starts_at,
    Event.id,
    postgresql_where=text("status='PUBLISHED' AND visibility='PUBLIC' AND suspended=false"),
)
Index("bookings_event_state", Booking.event_id, Booking.state, Booking.hold_expires_at)
Index("bookings_user_order", Booking.user_id, Booking.created_at, Booking.id)
Index("notifications_user_order", Notification.user_id, Notification.created_at, Notification.id)
Index("users_admin_order", User.created_at, User.id)
Index("bookings_admin_order", Booking.created_at, Booking.id)
Index("reviews_state_order", Review.state, Review.created_at, Review.id)
Index(
    "bookings_attendee_order",
    Booking.event_id,
    Booking.created_at,
    Booking.id,
    postgresql_where=text("state='CONFIRMED'"),
)
