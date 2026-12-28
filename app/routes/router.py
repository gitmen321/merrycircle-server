from fastapi import APIRouter

from app.routes.admin import router as admin_router
from app.routes.auth import router as auth_router
from app.routes.bookings import router as bookings_router
from app.routes.events import router as events_router
from app.routes.gifts import router as gifts_router
from app.routes.google_auth import router as google_auth_router
from app.routes.health import router as health_router
from app.routes.invitations import router as invitations_router
from app.routes.media import router as media_router
from app.routes.notifications import router as notifications_router
from app.routes.organizations import router as organizations_router
from app.routes.organizers import router as organizers_router
from app.routes.users import router as users_router

router = APIRouter()
router.include_router(auth_router)
router.include_router(google_auth_router)
router.include_router(users_router)
router.include_router(organizers_router)
router.include_router(organizations_router)
router.include_router(events_router)
router.include_router(invitations_router)
router.include_router(media_router)
router.include_router(bookings_router)
router.include_router(gifts_router)
router.include_router(notifications_router)
router.include_router(admin_router)
router.include_router(health_router)
