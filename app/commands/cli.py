"""Explicit local operator tools; never run automatically at API startup."""

import argparse
import asyncio
import json
import secrets
import sys
from datetime import timedelta
from pathlib import Path
from uuid import uuid4

from app.auth.passwords import digest, password_hash
from app.commands.demo import reset_batch, valid_batch
from app.core.config import settings
from app.database.connection import session_factory
from app.database.models import (
    Booking,
    Enrollment,
    Event,
    Membership,
    Organization,
    Organizer,
    RecoveryToken,
    Review,
    User,
    Venue,
)
from app.repositories.operators import OperatorRepository
from app.services.shared import reference


async def seed(batch):
    valid_batch(batch)
    if settings().environment != "development":
        raise SystemExit("Demo seeding is development-only")
    async with session_factory()() as db, db.begin():
        repository = OperatorRepository(db)
        if await repository.seed_batch_exists(batch):
            raise SystemExit("This seed batch exists. No data was changed.")
        now = await repository.now()
        credentials = {}
        accounts = []
        suffix = uuid4().hex[:6]
        for index in range(54):
            name = (
                "Demo guest"
                if index == 0
                else f"Demo host {index}"
                if index < 4
                else f"Demo guest {index - 3:02d}"
            )
            email = f"mc-{suffix}-{index:02d}@example.com"
            password = secrets.token_urlsafe(18)
            user = User(
                email=email,
                display_name=name,
                password_hash=await password_hash(password),
                is_admin=False,
                seed_batch=batch,
            )
            repository.add(user)
            accounts.append(user)
            credentials["guest0" if index == 0 else f"host{index}" if index < 4 else f"guest{index - 3}"] = {
                "email": email,
                "password": password,
            }
        await repository.flush()
        for i in range(1, 4):
            profile = Organizer(
                user_id=accounts[i].id,
                city="Kochi",
                contact_email=accounts[i].email,
                description="I host small gatherings with a friendly first hello.",
                review_status="PENDING" if i == 3 else "VERIFIED",
            )
            repository.add(profile)
            await repository.flush()
            repository.add(
                Review(
                    organizer_id=profile.id,
                    snapshot={
                        "display_name": accounts[i].display_name,
                        "city": "Kochi",
                        "description": profile.description,
                    },
                    state="PENDING" if i == 3 else "VERIFIED",
                    reviewer_id=None if i == 3 else accounts[0].id,
                    reason=None if i == 3 else "Synthetic demo approval",
                )
            )
        organization = Organization(
            name="Demo Table Club",
            city="Kochi",
            description="Fictional community for the pilot",
            creator_id=accounts[1].id,
        )
        repository.add(organization)
        await repository.flush()
        repository.add(Membership(organization_id=organization.id, user_id=accounts[1].id, role="OWNER"))
        repository.add(Membership(organization_id=organization.id, user_id=accounts[2].id, role="MANAGER"))
        templates = [
            ("Christmas Table", "christmas", "christmas", 10000, 50, "BUSINESS_VENUE", "PUBLIC", True),
            ("Midnight on the Roof", "new_year", "new_year", 25000, 24, "BUSINESS_VENUE", "PUBLIC", False),
            ("Sunday Coffee Club", "coffee", "coffee", 0, 5, "PUBLIC_VENUE", "PUBLIC", False),
            ("Letters & Lattes", "custom", "books", 0, 12, "PRIVATE_VENUE", "INVITE_ONLY", True),
        ]
        events = []
        for i, (title, theme, category, price, capacity, venue_type, visibility, gift) in enumerate(
            templates
        ):
            start = now + timedelta(days=7 + i, hours=2)
            event = Event(
                owner_id=accounts[1 if i != 3 else 2].id,
                organization_id=organization.id if i == 0 else None,
                title=title,
                description="A welcoming fictional gathering for the MerryCircle pilot. Share a table, a conversation, and a little possibility.",
                category=category,
                theme=theme,
                cover_asset_id=f"photo{[1, 2, 0, 3][i]}",
                city="Kochi",
                status="PUBLISHED",
                visibility=visibility,
                starts_at=start,
                ends_at=start + timedelta(hours=3),
                booking_deadline=start - timedelta(hours=1),
                cancellation_deadline=start,
                capacity=capacity,
                ticket_price_paise=price,
                gift_enabled=gift,
                gift_budget_paise=50000,
                gift_opt_in_deadline=now - timedelta(minutes=2) if i == 0 else start - timedelta(days=2),
                planned_draw_time=now - timedelta(minutes=1) if i == 0 else start - timedelta(days=2),
                gift_instructions="Bring a wrapped gift within the budget. Reveal yourself when you give it.",
                arrival_overview="The host welcomes you, shows you a seat, and starts with an easy introduction. Joining activities is optional.",
                greeter_label="Your host at the welcome desk",
                seed_batch=batch,
            )
            repository.add(event)
            await repository.flush()
            repository.add(
                Venue(
                    event_id=event.id,
                    venue_type=venue_type,
                    name="Fictional Garden House" if i == 3 else "Fictional Table Cafe",
                    general_area="Fort Kochi",
                    address="12 Example Lane, Kochi (fictional venue)",
                    arrival_instructions="Find the welcome desk inside the entrance.",
                    accessibility="Step-free fictional entrance",
                    permission_confirmed=True,
                )
            )
            events.append(str(event.id))
            for guest in accounts[4 : 9 if i == 2 else 8] if i in (0, 2) else []:
                booking = Booking(
                    event_id=event.id,
                    user_id=guest.id,
                    state="CONFIRMED",
                    ticket_paise=price,
                    fee_paise=0,
                    total_paise=price,
                    display_reference=reference(),
                )
                repository.add(booking)
                await repository.flush()
                if price:
                    from app.database.models import Payment

                    repository.add(
                        Payment(
                            booking_id=booking.id,
                            reference=secrets.token_hex(16),
                            amount_paise=price,
                            fee_paise=0,
                            status="SUCCEEDED",
                        )
                    )
                if gift:
                    repository.add(
                        Enrollment(
                            event_id=event.id,
                            user_id=guest.id,
                            booking_id=booking.id,
                            interests=["Books", "Coffee"],
                            hint="A small everyday surprise is lovely.",
                        )
                    )
        target = Path(".local") / f"demo-{batch}.json"
        target.parent.mkdir(exist_ok=True)
        target.write_text(
            json.dumps({"batch": batch, "accounts": credentials, "events": events}, indent=2),
            encoding="utf-8",
        )
    print(f"Seeded synthetic batch. Private credentials: {target}. Never commit or share this file publicly.")


async def recover(email):
    async with session_factory()() as db, db.begin():
        repository = OperatorRepository(db)
        user = await repository.recovery_account(email)
        if not user:
            raise SystemExit("Account unavailable")
        token = secrets.token_urlsafe(32)
        repository.add(
            RecoveryToken(
                user_id=user.id,
                token_hash=digest(token),
                expires_at=await repository.now() + timedelta(minutes=15),
            )
        )
        path = Path(".local/recovery.txt")
        path.parent.mkdir(exist_ok=True)
        path.write_text(token, encoding="utf-8")
    print(
        "After checking the tester offline, share the code in .local/recovery.txt privately. It expires in 15 minutes."
    )


async def make_admin(email):
    from app.commands.admin_security import provision

    await provision(email)


def main():
    parser = argparse.ArgumentParser(description="MerryCircle local operator commands")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("seed").add_argument("--batch", required=True)
    sub.add_parser("reset-demo").add_argument("--batch", required=True)
    sub.add_parser("auth-preflight")
    for name in ["recover", "make-admin", "admin-mfa-setup", "admin-password-reset"]:
        sub.add_parser(name).add_argument("email")
    args = parser.parse_args()
    if args.command in {"auth-preflight", "admin-mfa-setup", "admin-password-reset"}:
        from app.commands.admin_security import preflight, reset_password, setup_mfa

        if sys.platform == "win32":
            asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
        asyncio.run(
            preflight()
            if args.command == "auth-preflight"
            else setup_mfa(args.email)
            if args.command == "admin-mfa-setup"
            else reset_password(args.email)
        )
        return
    if sys.platform == "win32":
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
    asyncio.run(
        seed(args.batch)
        if args.command == "seed"
        else reset_batch(args.batch)
        if args.command == "reset-demo"
        else recover(args.email)
        if args.command == "recover"
        else make_admin(args.email)
    )


if __name__ == "__main__":
    main()
