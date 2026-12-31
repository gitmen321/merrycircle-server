from uuid import UUID

from app.core.config import settings
from app.core.errors import require
from app.database.models import Event, Report, User, Venue
from app.domain.query_inputs import validate_discovery_filters
from app.domain.rules import validate_event
from app.repositories.events import EventsRepository
from app.schemas.api import EventDraft, EventUpdate, ReportInput, Result
from app.services.base import BaseService
from app.services.media import authorize_cover
from app.services.shared import command, event_view, event_views, get_event, notify


async def organization_permission(repository, organization_id, user):
    repository = EventsRepository.coerce(repository)
    if organization_id:
        require(await repository.management_membership(organization_id, user))


class EventsService(BaseService):
    repository_type = EventsRepository
    repository: EventsRepository

    async def detail(self, event_id: UUID):
        repository = self.repository
        ctx = self.ctx
        return await event_view(repository, await get_event(repository, event_id, ctx.user), ctx.user)

    async def create_event(self, data: EventDraft, idempotency_key: str | None):
        repository = self.repository
        ctx = self.ctx
        user = ctx.authenticated()

        async def auth():
            await organization_permission(repository, data.organization_id, user)

        async def action():
            require(
                await self.repository.organizer_id_for_user(user),
                "ORGANIZER_PROFILE_REQUIRED",
                "Create your organizer profile first.",
                403,
            )
            await organization_permission(repository, data.organization_id, user)
            cover = await authorize_cover(repository, data.cover_asset_id, user)
            values = data.model_dump(exclude={"venue"})
            event = Event(owner_id=user.id, **values)
            venue = Venue(**data.venue.model_dump())
            validate_event(event, venue, await repository.now())
            repository.add(event)
            await repository.flush()
            if cover:
                cover.event_id = event.id
            venue.event_id = event.id
            repository.add(venue)
            await repository.flush()
            return {"id": str(event.id)}

        result = await command(
            repository, user, "create-event", idempotency_key, data.model_dump(mode="json"), auth, action
        )
        return await event_view(repository, await repository.get(Event, UUID(result["id"])), user)

    async def edit_event(self, event_id: UUID, data: EventUpdate, idempotency_key: str | None):
        repository = self.repository
        ctx = self.ctx
        user = ctx.authenticated()

        async def auth():
            await get_event(repository, event_id, user, management=True)

        async def action():
            event = await get_event(repository, event_id, user, management=True, lock=True)
            require(
                event.version == data.version,
                "STALE_VERSION",
                "Another edit was saved. Reload before saving.",
            )
            require(event.status in {"DRAFT", "PUBLISHED"}, "EVENT_READ_ONLY", "This event is read-only.")
            fields = data.model_dump(exclude_unset=True, exclude={"version", "venue"})
            # Nullable schedule fields support drafts; nonnullable fields must not be null.
            nullable = {
                "organization_id",
                "starts_at",
                "ends_at",
                "booking_deadline",
                "cancellation_deadline",
                "gift_opt_in_deadline",
                "planned_draw_time",
            }
            require(
                all(v is not None or k in nullable for k, v in fields.items()),
                "INVALID_FIELD",
                "A required field cannot be empty.",
                422,
            )
            if event.status != "DRAFT":
                require(
                    "organization_id" not in fields or fields["organization_id"] == event.organization_id,
                    "OWNERSHIP_FROZEN",
                    "Organization cannot change after publication.",
                )
                require(
                    "timezone" not in fields or fields["timezone"] == event.timezone,
                    "TIMEZONE_FROZEN",
                    "Time zone cannot change after publication.",
                )
            await organization_permission(
                repository, fields.get("organization_id", event.organization_id), user
            )
            cover = await authorize_cover(
                repository, fields.get("cover_asset_id", event.cover_asset_id), user, event.id
            )
            if cover:
                cover.event_id = event.id
            now = await repository.now()
            occupied = await self.repository.occupied_seat_count(event, now)
            require(
                fields.get("capacity", event.capacity) >= occupied,
                "CAPACITY_OCCUPIED",
                f"At least {occupied} seats are booked or held.",
            )
            if event.drawn_at:
                frozen = {
                    "gift_enabled",
                    "gift_budget_paise",
                    "gift_opt_in_deadline",
                    "planned_draw_time",
                    "gift_instructions",
                }
                require(
                    all(fields[k] == getattr(event, k) for k in frozen & fields.keys()),
                    "EXCHANGE_FROZEN",
                    "Completed gift draws cannot be changed.",
                )
            venue = await self.repository.venue_for_event(event)
            changed = any(k in fields and fields[k] != getattr(event, k) for k in {"starts_at", "ends_at"})
            if "venue" in data.model_fields_set:
                changed = changed or any(
                    value != getattr(venue, key) for key, value in data.venue.model_dump().items()
                )
            if (
                event.status == "PUBLISHED"
                and "starts_at" in fields
                and fields["starts_at"] != event.starts_at
            ):
                require(
                    fields["starts_at"] and fields["starts_at"] > now,
                    "INVALID_TIMING",
                    "A changed start must be in the future.",
                    422,
                )
            for key, value in fields.items():
                setattr(event, key, value)
            if "venue" in data.model_fields_set:
                for key, value in data.venue.model_dump().items():
                    setattr(venue, key, value)
            validate_event(event, venue, now, publish=event.status == "PUBLISHED")
            event.version += 1
            await repository.flush()
            if changed and event.status == "PUBLISHED":
                users = (await self.repository.confirmed_guest_ids(event)).all()
                for uid in users:
                    await notify(
                        repository,
                        uid,
                        "EVENT_CHANGED",
                        f"/events/{event.id}",
                        f"event-change:{event.id}:{event.version}:{uid}",
                    )
            return {"id": str(event.id)}

        result = await command(
            repository,
            user,
            f"edit-event:{event_id}",
            idempotency_key,
            data.model_dump(mode="json", exclude_unset=True),
            auth,
            action,
        )
        return await event_view(repository, await repository.get(Event, UUID(result["id"])), user)

    async def publish(self, event_id: UUID, idempotency_key: str | None):
        repository = self.repository
        ctx = self.ctx
        user = ctx.authenticated()

        async def auth():
            await get_event(repository, event_id, user, management=True)

        async def action():
            event = await get_event(repository, event_id, user, management=True, lock=True)
            require(
                event.status in {"DRAFT", "PUBLISHED"}, "EVENT_READ_ONLY", "This event cannot be published."
            )
            require(not event.suspended, "EVENT_SUSPENDED", "This event is suspended.")
            profile = await self.repository.organizer_for_event(event)
            owner = await repository.get(User, event.owner_id)
            require(not owner.suspended, "HOST_SUSPENDED", "Host access is suspended.")
            require(
                event.visibility != "PUBLIC"
                or not settings().public_review_required
                or profile.review_status == "VERIFIED",
                "PUBLISH_REVIEW_REQUIRED",
                "Public events require Demo verification.",
                403,
            )
            venue = await self.repository.venue_for_event(event)
            validate_event(event, venue, await repository.now(), publish=True, initial_publication=True)
            if event.status != "PUBLISHED":
                event.status = "PUBLISHED"
                event.version += 1
            return {"id": str(event.id)}

        await command(repository, user, f"publish:{event_id}", idempotency_key, {}, auth, action)
        return await event_view(repository, await repository.get(Event, event_id), user)

    async def report(self, event_id: UUID, data: ReportInput, idempotency_key: str | None):
        repository = self.repository
        ctx = self.ctx
        user = ctx.authenticated()

        async def auth():
            await get_event(repository, event_id, user)

        async def action():
            await get_event(repository, event_id, user)
            row = Report(event_id=event_id, reporter_id=user.id, **data.model_dump())
            repository.add(row)
            await repository.flush()
            return Result(id=row.id, status="RECEIVED")

        return await command(
            repository, user, f"report:{event_id}", idempotency_key, data.model_dump(), auth, action
        )

    async def discovery(
        self,
        city: str,
        category: str,
        theme: str,
        price: str,
        gift: bool,
        date_from: str,
        date_to: str,
        page: int,
        page_size: int,
        sort: str,
        pagination="offset",
        cursor=None,
        include_total=False,
    ):
        validate_discovery_filters(theme, sort, date_from, date_to)
        rows, metadata = await self.repository.discover_page(
            city,
            category,
            theme,
            price,
            gift,
            date_from,
            date_to,
            page,
            page_size,
            sort,
            pagination,
            cursor,
            include_total,
            actor_id=self.ctx.user.id if self.ctx.user else None,
            require_review=settings().public_review_required,
        )
        return {"items": await event_views(self.repository, rows, self.ctx.user), **metadata}

    async def host_events(
        self, page: int, page_size: int, pagination="offset", cursor=None, include_total=False
    ):
        user = self.ctx.authenticated()
        rows, metadata = await self.repository.hosted_page(
            page, page_size, pagination, cursor, include_total, actor_id=user.id
        )
        return {"items": await event_views(self.repository, rows, user), **metadata}
