"""Operator-only administrator lifecycle; no HTTP enrollment or privilege creation."""

import getpass
import json
import secrets

import pyotp
from sqlalchemy import delete, func, select, update

from app.auth.accounts import distinct_password, lock_email
from app.auth.mfa import encrypt_secret, matching_step
from app.auth.passwords import digest, password_hash
from app.database.connection import clock, session_factory
from app.database.models import AdminRecoveryCode, Audit, Booking, Event, Membership, Organizer, Session, User


async def preflight():
    async with session_factory()() as db:
        admins = (await db.execute(select(User.id, User.email).where(User.is_admin.is_(True)))).all()
        duplicates = (
            await db.execute(
                select(User.is_admin, func.lower(User.email), func.count())
                .group_by(User.is_admin, func.lower(User.email))
                .having(func.count() > 1)
            )
        ).all()
        print(f"Administrator count: {len(admins)}; duplicate realm/email groups: {len(duplicates)}")
        for uid, email in admins:
            counts = {}
            for label, model, column in (
                ("events", Event, Event.owner_id),
                ("bookings", Booking, Booking.user_id),
                ("memberships", Membership, Membership.user_id),
                ("organizer_profiles", Organizer, Organizer.user_id),
            ):
                counts[label] = await db.scalar(select(func.count()).select_from(model).where(column == uid))
            # Explicit private operator output, never application logs.
            print(json.dumps({"administrator_id": str(uid), "email": email, "attached_user_records": counts}))
        if len(admins) > 1 or duplicates:
            raise SystemExit(
                "Preflight blocked: owner must explicitly resolve accounts before migration. No records changed."
            )


async def administrator(db, email):
    user = await db.scalar(
        select(User)
        .where(func.lower(User.email) == email.lower(), User.is_admin.is_(True))
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if user is None or user.suspended:
        raise SystemExit("Administrator unavailable")
    return user


async def provision(email):
    password = getpass.getpass("New administrator password (12+ characters): ")
    if len(password) < 12 or len(password) > 128 or password != getpass.getpass("Confirm password: "):
        raise SystemExit("Passwords must match and contain 12-128 characters")
    async with session_factory()() as db, db.begin():
        await lock_email(db, email.lower())
        if await db.scalar(select(User.id).where(User.is_admin.is_(True))):
            raise SystemExit("An administrator already exists. No account was promoted or changed.")
        await distinct_password(db, email.lower(), password, admin=True)
        db.add(
            User(
                email=email.lower(),
                display_name="Administrator",
                password_hash=await password_hash(password),
                is_admin=True,
            )
        )
    print("Independent administrator created. Complete admin-mfa-setup before signing in.")


async def setup_mfa(email):
    secret = pyotp.random_base32()
    encrypted = encrypt_secret(secret)  # Fail before changing anything if no encryption key exists.
    async with session_factory()() as db, db.begin():
        user = await administrator(db, email)
        if (
            user.admin_mfa_secret
            and input("Replace existing MFA and revoke all admin sessions? Type REPLACE: ") != "REPLACE"
        ):
            raise SystemExit("Cancelled")
        user.admin_mfa_pending_secret = encrypted
    print("PRIVATE: add this setup key to your authenticator app; do not paste it into chat or logs:")
    print(secret)
    print(pyotp.TOTP(secret).provisioning_uri(name=email, issuer_name="MerryCircle Admin"))
    code = getpass.getpass("Current six-digit authenticator code: ")
    codes = [secrets.token_urlsafe(24) for _ in range(10)]
    async with session_factory()() as db, db.begin():
        user = await administrator(db, email)
        step = matching_step(secret, code, await clock(db))
        if step is None or user.admin_mfa_pending_secret != encrypted:
            raise SystemExit(
                "Invalid code or superseded enrollment. Active credentials were not changed; restart setup."
            )
        user.admin_mfa_secret, user.admin_mfa_pending_secret = encrypted, None
        user.admin_mfa_last_step = step
        user.admin_mfa_version += 1
        db.add(
            Audit(
                actor_id=user.id,
                action="ADMIN_MFA_ENROLLED",
                target_id=user.id,
                reason="Operator enrollment confirmed",
            )
        )
        await db.execute(delete(AdminRecoveryCode).where(AdminRecoveryCode.user_id == user.id))
        db.add_all(AdminRecoveryCode(user_id=user.id, token_hash=digest(value)) for value in codes)
        await db.execute(update(Session).where(Session.user_id == user.id).values(revoked=True))
    print("MFA enabled. Save these single-use recovery codes privately; they will not be shown again:")
    print("\n".join(codes))
    print("Wait for the next authenticator code before signing in. Password and email are unchanged.")


async def reset_password(email):
    password = getpass.getpass("New administrator password (12+ characters): ")
    if not 12 <= len(password) <= 128 or password != getpass.getpass("Confirm password: "):
        raise SystemExit("Passwords must match and contain 12-128 characters")
    async with session_factory()() as db, db.begin():
        await lock_email(db, email.lower())
        user = await administrator(db, email)
        await distinct_password(db, email.lower(), password, admin=True)
        user.password_hash = await password_hash(password)
        db.add(
            Audit(
                actor_id=user.id,
                action="ADMIN_PASSWORD_RESET",
                target_id=user.id,
                reason="Operator credential reset",
            )
        )
        await db.execute(update(Session).where(Session.user_id == user.id).values(revoked=True))
    print("Administrator password reset and sessions revoked. MFA is still required.")
