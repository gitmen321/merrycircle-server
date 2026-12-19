from fastapi import APIRouter, Header, Request, Response
from sqlalchemy import select, update

from .db import clock
from .errors import require
from .models import Membership, Organization, Organizer, RecoveryToken, Review, Session, User
from .schemas import (
    Login,
    MemberInput,
    MemberUpdate,
    OrganizationInput,
    OrganizationView,
    OrganizerInput,
    OrganizerView,
    PageResponse,
    ProfileUpdate,
    Recovery,
    Registration,
    Result,
    SessionView,
    UserView,
)
from .security import CTX, DB, digest, new_session, password_hash, password_valid, rate_limit
from .services import command

router = APIRouter(prefix="/api/v1", tags=["Identity and organizations"])


def user_view(user):
    return UserView(
        id=user.id,
        display_name=user.display_name,
        email=user.email,
        is_admin=user.is_admin,
        suspended=user.suspended,
    )


@router.get("/auth/session", response_model=SessionView)
async def current_session(response: Response, db: DB, ctx: CTX):
    row = ctx.session or await new_session(db, response, ctx.kind)
    return SessionView(
        user=user_view(ctx.user) if ctx.user else None,
        csrf_token=row.csrf_token,
        pending_invitation=bool(row.pending_invitation_id),
    )


@router.post("/auth/register", response_model=SessionView, status_code=201)
async def register(data: Registration, request: Request, response: Response, db: DB, ctx: CTX):
    await rate_limit(f"registration:{request.client.host}", 5, 3600)
    require(
        not await db.scalar(select(User.id).where(User.email == str(data.email).lower())),
        "REGISTRATION_UNAVAILABLE",
        "This address cannot be registered. Try sign-in or recovery.",
        409,
    )
    user = User(
        email=str(data.email).lower(),
        display_name=data.display_name,
        password_hash=await password_hash(data.password),
        adult_attested=True,
    )
    db.add(user)
    await db.flush()
    row = await new_session(db, response, "web", user, ctx.session)
    return SessionView(
        user=user_view(user), csrf_token=row.csrf_token, pending_invitation=bool(row.pending_invitation_id)
    )


@router.post("/auth/login", response_model=SessionView)
@router.post("/admin/auth/login", response_model=SessionView)
async def login(data: Login, request: Request, response: Response, db: DB, ctx: CTX):
    await rate_limit(f"login-ip:{request.client.host}", 30, 900)
    user = await db.scalar(select(User).where(User.email == str(data.email).lower()))
    # Verify a real Argon2 hash even for unknown accounts to avoid a fast account oracle.
    stored = user.password_hash if user else await password_hash("unknown-account-dummy-password")
    valid = await password_valid(stored, data.password)
    if not (valid and user and not user.suspended and (ctx.kind != "admin" or user.is_admin)):
        await rate_limit(f"login-failure:{str(data.email).lower()}", 5, 900)
    require(
        valid and user and not user.suspended and (ctx.kind != "admin" or user.is_admin),
        "SIGN_IN_FAILED",
        "Check your email and password, or contact the pilot operator.",
        401,
    )
    row = await new_session(db, response, ctx.kind, user, ctx.session)
    return SessionView(
        user=user_view(user), csrf_token=row.csrf_token, pending_invitation=bool(row.pending_invitation_id)
    )


@router.post("/auth/logout", status_code=204)
async def logout(response: Response, db: DB, ctx: CTX):
    if ctx.session:
        ctx.session.revoked = True
    response.delete_cookie("mc_admin" if ctx.kind == "admin" else "mc_web", path="/api/v1")


@router.post("/auth/recovery/complete", response_model=Result)
async def complete_recovery(data: Recovery, db: DB, ctx: CTX):
    await rate_limit(f"recovery:{digest(data.token)}", 5, 1800)
    token = await db.scalar(
        select(RecoveryToken)
        .where(RecoveryToken.token_hash == digest(data.token))
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    now = await clock(db)
    require(
        token and not token.used and token.expires_at > now,
        "RECOVERY_INVALID",
        "This recovery code is invalid or expired.",
        422,
    )
    user = await db.get(User, token.user_id)
    require(not user.suspended, "ACCOUNT_SUSPENDED", "Contact the pilot operator.", 403)
    user.password_hash = await password_hash(data.password)
    token.used = True
    await db.execute(update(Session).where(Session.user_id == user.id).values(revoked=True))
    return Result(status="PASSWORD_RESET")


@router.get("/me", response_model=UserView)
async def me(ctx: CTX):
    return user_view(ctx.authenticated())


@router.patch("/me", response_model=UserView)
async def edit_me(data: ProfileUpdate, ctx: CTX):
    user = ctx.authenticated()
    user.display_name = data.display_name
    return user_view(user)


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


@router.get("/me/organizer-profile", response_model=OrganizerView | None)
async def my_organizer(db: DB, ctx: CTX):
    user = ctx.authenticated()
    row = await db.scalar(select(Organizer).where(Organizer.user_id == user.id))
    return await organizer_view(db, row) if row else None


@router.put("/me/organizer-profile", response_model=OrganizerView)
async def save_organizer(data: OrganizerInput, db: DB, ctx: CTX):
    user = ctx.authenticated()
    # User row serializes first-time profile creation and subsequent review submission.
    await db.scalar(
        select(User).where(User.id == user.id).with_for_update().execution_options(populate_existing=True)
    )
    row = await db.scalar(select(Organizer).where(Organizer.user_id == user.id))
    if row is None:
        row = Organizer(user_id=user.id, **data.model_dump(mode="json"))
        db.add(row)
    else:
        require(
            row.review_status != "PENDING", "REVIEW_PENDING", "Wait for the current review before editing."
        )
        for key, value in data.model_dump(mode="json").items():
            setattr(row, key, value)
    await db.flush()
    return await organizer_view(db, row)


@router.post("/me/organizer-reviews", response_model=Result, status_code=201)
async def request_review(db: DB, ctx: CTX, idempotency_key: str | None = Header(None)):
    user = ctx.authenticated()

    async def auth():
        ctx.authenticated()

    async def action():
        await db.scalar(
            select(User).where(User.id == user.id).with_for_update().execution_options(populate_existing=True)
        )
        row = await db.scalar(
            select(Organizer)
            .where(Organizer.user_id == user.id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        require(row is not None)
        require(
            row.review_status not in ("PENDING", "VERIFIED"),
            "REVIEW_ALREADY_ACTIVE",
            "A review is pending or already approved.",
        )
        review = Review(
            organizer_id=row.id,
            snapshot={
                "display_name": user.display_name,
                "city": row.city,
                "contact_email": row.contact_email,
                "description": row.description,
                "website": row.website,
            },
        )
        row.review_status = "PENDING"
        db.add(review)
        await db.flush()
        return Result(id=review.id, status="PENDING")

    result = await command(db, user, "organizer-review", idempotency_key, {}, auth, action)
    return result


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


@router.get("/organizations", response_model=PageResponse[OrganizationView])
async def organizations(db: DB, ctx: CTX):
    user = ctx.authenticated()
    rows = (
        await db.execute(
            select(Organization, Membership)
            .join(Membership, Organization.id == Membership.organization_id)
            .where(Membership.user_id == user.id)
        )
    ).all()
    return {
        "items": [await org_view(db, o, m) for o, m in rows],
        "total": len(rows),
        "page": 1,
        "page_size": len(rows),
    }


@router.post("/organizations", status_code=201, response_model=OrganizationView)
async def create_organization(
    data: OrganizationInput, db: DB, ctx: CTX, idempotency_key: str | None = Header(None)
):
    user = ctx.authenticated()

    async def auth():
        ctx.authenticated()

    async def action():
        organization = Organization(creator_id=user.id, **data.model_dump())
        db.add(organization)
        await db.flush()
        membership = Membership(organization_id=organization.id, user_id=user.id, role="OWNER")
        db.add(membership)
        await db.flush()
        return {"id": str(organization.id)}

    result = await command(db, user, "create-organization", idempotency_key, data.model_dump(), auth, action)
    o, m = await org_access(db, result["id"], user)
    return await org_view(db, o, m)


@router.get("/organizations/{org_id}", response_model=OrganizationView)
async def organization_detail(org_id: str, db: DB, ctx: CTX):
    o, m = await org_access(db, org_id, ctx.authenticated())
    return await org_view(db, o, m)


@router.patch("/organizations/{org_id}", response_model=OrganizationView)
async def update_organization(org_id: str, data: OrganizationInput, db: DB, ctx: CTX):
    o, m = await org_access(db, org_id, ctx.authenticated(), owner=True, lock=True)
    for key, value in data.model_dump().items():
        setattr(o, key, value)
    return await org_view(db, o, m)


@router.post("/organizations/{org_id}/members", status_code=201, response_model=OrganizationView)
async def add_member(
    org_id: str, data: MemberInput, db: DB, ctx: CTX, idempotency_key: str | None = Header(None)
):
    user = ctx.authenticated()

    async def auth():
        await org_access(db, org_id, user, owner=True)

    async def action():
        o, m = await org_access(db, org_id, ctx.authenticated(), owner=True, lock=True)
        target = await db.scalar(
            select(User).where(User.email == str(data.email).lower(), User.suspended.is_(False))
        )
        require(target, "MEMBER_UNAVAILABLE", "This account cannot be added.", 422)
        existing = await db.scalar(
            select(Membership).where(Membership.organization_id == o.id, Membership.user_id == target.id)
        )
        if existing:
            require(
                existing.role == data.role,
                "MEMBER_EXISTS",
                "This member already belongs. Edit their role instead.",
            )
        else:
            db.add(Membership(organization_id=o.id, user_id=target.id, role=data.role))
            await db.flush()
        return {"id": str(o.id)}

    await command(db, user, f"add-member:{org_id}", idempotency_key, data.model_dump(), auth, action)
    o, m = await org_access(db, org_id, user)
    return await org_view(db, o, m)


@router.patch("/organizations/{org_id}/members/{member_id}", response_model=OrganizationView)
async def edit_member(
    org_id: str,
    member_id: str,
    data: MemberUpdate,
    db: DB,
    ctx: CTX,
    idempotency_key: str | None = Header(None),
):
    user = ctx.authenticated()

    async def auth():
        await org_access(db, org_id, user, owner=True)

    async def action():
        o, m = await org_access(db, org_id, ctx.authenticated(), owner=True, lock=True)
        target = await db.get(Membership, member_id)
        require(target and target.organization_id == o.id)
        owners = (
            await db.scalars(
                select(Membership).where(Membership.organization_id == o.id, Membership.role == "OWNER")
            )
        ).all()
        require(
            not (target.role == "OWNER" and data.role != "OWNER" and len(owners) == 1),
            "LAST_OWNER",
            "Transfer ownership before removing the last owner.",
        )
        target.role = data.role
        await db.flush()
        return {"id": str(o.id)}

    await command(
        db, user, f"edit-member:{org_id}:{member_id}", idempotency_key, data.model_dump(), auth, action
    )
    o, m = await org_access(db, org_id, user)
    return await org_view(db, o, m)


@router.delete("/organizations/{org_id}/members/{member_id}", status_code=204)
async def remove_member(org_id: str, member_id: str, db: DB, ctx: CTX):
    o, _ = await org_access(db, org_id, ctx.authenticated(), owner=True, lock=True)
    target = await db.get(Membership, member_id)
    require(target and target.organization_id == o.id)
    owners = (
        await db.scalars(
            select(Membership).where(Membership.organization_id == o.id, Membership.role == "OWNER")
        )
    ).all()
    require(target.role != "OWNER" or len(owners) > 1, "LAST_OWNER", "Transfer ownership first.")
    await db.delete(target)
