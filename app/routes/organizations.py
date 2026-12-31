from fastapi import APIRouter, Header

from app.auth.dependencies import USER as CTX
from app.controllers.organizations import OrganizationsController
from app.database.connection import DB
from app.schemas.api import (
    MemberInput,
    MemberUpdate,
    OrganizationInput,
    OrganizationView,
    PageResponse,
)

router = APIRouter(prefix="/api/v1")


@router.get(
    "/organizations", response_model=PageResponse[OrganizationView], tags=["Identity and organizations"]
)
async def organizations(db: DB, ctx: CTX):
    return await OrganizationsController(db, ctx).organizations()


@router.post(
    "/organizations", status_code=201, response_model=OrganizationView, tags=["Identity and organizations"]
)
async def create_organization(
    data: OrganizationInput, db: DB, ctx: CTX, idempotency_key: str | None = Header(None)
):
    return await OrganizationsController(db, ctx).create_organization(
        data=data, idempotency_key=idempotency_key
    )


@router.get("/organizations/{org_id}", response_model=OrganizationView, tags=["Identity and organizations"])
async def organization_detail(org_id: str, db: DB, ctx: CTX):
    return await OrganizationsController(db, ctx).organization_detail(org_id=org_id)


@router.patch("/organizations/{org_id}", response_model=OrganizationView, tags=["Identity and organizations"])
async def update_organization(org_id: str, data: OrganizationInput, db: DB, ctx: CTX):
    return await OrganizationsController(db, ctx).update_organization(org_id=org_id, data=data)


@router.post(
    "/organizations/{org_id}/members",
    status_code=201,
    response_model=OrganizationView,
    tags=["Identity and organizations"],
)
async def add_member(
    org_id: str, data: MemberInput, db: DB, ctx: CTX, idempotency_key: str | None = Header(None)
):
    return await OrganizationsController(db, ctx).add_member(
        org_id=org_id, data=data, idempotency_key=idempotency_key
    )


@router.patch(
    "/organizations/{org_id}/members/{member_id}",
    response_model=OrganizationView,
    tags=["Identity and organizations"],
)
async def edit_member(
    org_id: str,
    member_id: str,
    data: MemberUpdate,
    db: DB,
    ctx: CTX,
    idempotency_key: str | None = Header(None),
):
    return await OrganizationsController(db, ctx).edit_member(
        org_id=org_id, member_id=member_id, data=data, idempotency_key=idempotency_key
    )


@router.delete(
    "/organizations/{org_id}/members/{member_id}", status_code=204, tags=["Identity and organizations"]
)
async def remove_member(org_id: str, member_id: str, db: DB, ctx: CTX):
    return await OrganizationsController(db, ctx).remove_member(org_id=org_id, member_id=member_id)
