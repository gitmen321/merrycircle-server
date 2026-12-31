from app.core.errors import require
from app.repositories.identity_helpers import IdentityHelpersRepository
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


async def organizer_view(repository, row):
    repository = IdentityHelpersRepository.coerce(repository)
    latest = await repository.latest_host_review(row)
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


async def org_access(repository, org_id, user, owner=False, lock=False):
    repository = IdentityHelpersRepository.coerce(repository)
    organization = await repository.organization_for_access(org_id, lock=lock)
    require(organization is not None)
    membership = await repository.membership_for_account(org_id, user)
    require(membership and (not owner or membership.role == "OWNER"))
    return organization, membership


async def org_view(repository, organization, membership):
    repository = IdentityHelpersRepository.coerce(repository)
    rows = (await repository.organization_members(organization)).all()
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
