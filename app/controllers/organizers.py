"""HTTP input/output adapter; business decisions stay in services."""

from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.context import Context
from app.repositories.bookings import BookingsRepository
from app.repositories.events import EventsRepository
from app.repositories.gifts import GiftsRepository
from app.repositories.invitations import InvitationsRepository
from app.repositories.organizers import OrganizersRepository
from app.schemas.api import (
    CheckInInput,
    EventDraft,
    EventUpdate,
    InvitationInput,
    OrganizerInput,
    Reason,
)
from app.services.bookings import BookingsService
from app.services.events import EventsService
from app.services.gifts import GiftsService
from app.services.invitations import InvitationsService
from app.services.organizers import OrganizersService


class OrganizersController:
    def __init__(self, db: AsyncSession, ctx: Context):
        self.ctx = ctx
        self.bookings_service = BookingsService(BookingsRepository(db), ctx)
        self.events_service = EventsService(EventsRepository(db), ctx)
        self.gifts_service = GiftsService(GiftsRepository(db), ctx)
        self.invitations_service = InvitationsService(InvitationsRepository(db), ctx)
        self.organizers_service = OrganizersService(OrganizersRepository(db), ctx)

    async def my_organizer(self):
        return await self.organizers_service.my_organizer()

    async def save_organizer(self, data: OrganizerInput):
        return await self.organizers_service.save_organizer(data=data)

    async def request_review(self, idempotency_key: str | None = None):
        return await self.organizers_service.request_review(idempotency_key=idempotency_key)

    async def host_events(
        self,
        page: int = 1,
        page_size: int = 20,
        pagination: str = "offset",
        cursor: str | None = None,
        include_total: bool = False,
    ):
        return await self.events_service.host_events(
            page=page, page_size=page_size, pagination=pagination, cursor=cursor, include_total=include_total
        )

    async def create_event(self, data: EventDraft, idempotency_key: str | None = None):
        return await self.events_service.create_event(data=data, idempotency_key=idempotency_key)

    async def edit_event(self, event_id: UUID, data: EventUpdate, idempotency_key: str | None = None):
        return await self.events_service.edit_event(
            event_id=event_id, data=data, idempotency_key=idempotency_key
        )

    async def publish(self, event_id: UUID, idempotency_key: str | None = None):
        return await self.events_service.publish(event_id=event_id, idempotency_key=idempotency_key)

    async def invitations(self, event_id: UUID):
        return await self.invitations_service.invitations(event_id=event_id)

    async def create_invitation(
        self, event_id: UUID, data: InvitationInput, idempotency_key: str | None = None
    ):
        return await self.invitations_service.create_invitation(
            event_id=event_id, data=data, idempotency_key=idempotency_key
        )

    async def revoke_invitation(self, invitation_id: UUID):
        return await self.invitations_service.revoke_invitation(invitation_id=invitation_id)

    async def cancel_event(self, event_id: UUID, data: Reason, idempotency_key: str | None = None):
        return await self.bookings_service.cancel_event(
            event_id=event_id, data=data, idempotency_key=idempotency_key
        )

    async def attendees(
        self,
        event_id: UUID,
        search: str = "",
        page: int = 1,
        page_size: int = 20,
        pagination: str = "offset",
        cursor: str | None = None,
        include_total: bool = False,
    ):
        return await self.bookings_service.attendees(
            event_id=event_id,
            search=search,
            page=page,
            page_size=page_size,
            pagination=pagination,
            cursor=cursor,
            include_total=include_total,
        )

    async def check_in(self, booking_id: UUID, data: CheckInInput, idempotency_key: str | None = None):
        return await self.bookings_service.check_in(
            booking_id=booking_id, data=data, idempotency_key=idempotency_key
        )

    async def event_statistics(self, event_id: UUID):
        return await self.bookings_service.event_statistics(event_id=event_id)

    async def draw(self, event_id: UUID, idempotency_key: str | None = None):
        return await self.gifts_service.draw(event_id=event_id, idempotency_key=idempotency_key)
