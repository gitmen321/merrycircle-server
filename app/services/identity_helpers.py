from sqlalchemy import select

from app.core.errors import require
from app.database.models import Membership, Organization, Review, User
from app.schemas.api import OrganizerView, UserView


def user_view(user):
    return UserView(
        id=user.id,
        display_name=user.display_name,
        email=user.email,
        email_verified=user.email_verified,
        is_admin=user.is_admin,
        suspended=user.suspended,
    )


async def organizer_view(db, row):
    latest = await db.scalar(
        select(Review).where(Review.organizer_id == row.id).order_by(Review.created_at.desc()).limit(1)
    )
    return OrganizerView(
        id=row.id,
        user_id=row.user_id,
        city=row.city,
        contact_email=row.contact_email,
        description=row.description,
        website=row.website,
        review_status=row.review_status,
        review_reason=latest.reason if latest else None,
    )


async def org_access(db, org_id, user, owner=False, lock=False):
    stmt = select(Organization).where(Organization.id == org_id)
    organization = await db.scalar(
        stmt.with_for_update().execution_options(populate_existing=True) if lock else stmt
    )
    require(organization is not None)
    membership = await db.scalar(
        select(Membership).where(Membership.organization_id == org_id, Membership.user_id == user.id)
    )
    require(membership and (not owner or membership.role == "OWNER"))
    return organization, membership


async def org_view(db, organization, membership):
    rows = (
        await db.execute(
            select(Membership, User)
            .join(User, Membership.user_id == User.id)
            .where(Membership.organization_id == organization.id)
        )
    ).all()
    return {
        "id": str(organization.id),
        "name": organization.name,
        "city": organization.city,
        "description": organization.description,
        "my_role": membership.role,
        "members": [
            {"id": str(m.id), "user_id": str(u.id), "display_name": u.display_name, "role": m.role}
            for m, u in rows
        ],
    }
