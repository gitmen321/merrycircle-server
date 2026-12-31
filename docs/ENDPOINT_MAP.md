# Complete backend endpoint map

Generated from source without starting the app or opening database connections. All **64 method/path definitions** match `openapi.json`. Run `python scripts/export-endpoint-map.py` to rebuild, or add `--check` to verify.

Follow each row from route -> controller -> service -> repository. Routes own FastAPI paths, typed input and dependencies. Controllers adapt cookies, headers, provider proofs and named inbound rate policies. Services enforce business rules and object-level authorization. Repositories contain SQLAlchemy queries, locks and paging. The request transaction is owned by `app/database/connection.py`, not by individual repositories.

The repository column names the primary persistence boundary. Services also use shared access/projection/idempotency helpers (`services/shared.py`, `identity_helpers.py`, `metrics.py`) and their repositories. Authentication helpers share the same transaction through `repositories/identity.py`; cookie handling is in `controllers/cookies.py`. All private/session responses preserve their existing safe response projections.

`CTX` resolves optional identity and enforces request security; `USER` additionally requires a web account and `ADMIN` requires the independent administrator realm. Services still check ownership and organization membership. Public health and Google configuration are intentionally available without sign-in. Generic read/action budgets are applied by the context dependency, and endpoint-specific policies by controllers. Safe exception rendering is centralized in `core/error_handlers.py`.

Admin directories are allowlisted in `repositories/admin.py`; actions are validated by `services/admin.py`. Body schemas live in `schemas/`; path/query/header schemas remain visible in routes. Framework-generated `/docs`, `/redoc`, `/openapi.json` are outside this inventory. See [the backend guide](BACKEND_GUIDE.md) and [architecture decision](architecture/LAYERING_DECISION.md).

## admin.py

| Endpoint | Route | Controller | Service methods | Repository | Access | Input | Response / status |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `GET /api/v1/admin/statistics` | [`admin_statistics()`](../app/routes/admin.py#L21) | [`AdminController.admin_statistics()`](../app/controllers/admin.py#L19) | [`AdminService.admin_statistics()`](../app/services/admin.py#L61) | [`AdminRepository`](../app/repositories/admin.py#L36) | `ADMIN` | `Path/query/header inputs` | `StatisticsView` (200) |
| `GET /api/v1/admin/revenue` | [`admin_statistics()`](../app/routes/admin.py#L21) | [`AdminController.admin_statistics()`](../app/controllers/admin.py#L19) | [`AdminService.admin_statistics()`](../app/services/admin.py#L61) | [`AdminRepository`](../app/repositories/admin.py#L36) | `ADMIN` | `Path/query/header inputs` | `StatisticsView` (200) |
| `GET /api/v1/admin/{directory}` | [`directory_list()`](../app/routes/admin.py#L28) | [`AdminController.directory_list()`](../app/controllers/admin.py#L24) | [`AdminService.directory_list()`](../app/services/admin.py#L216) | [`AdminRepository`](../app/repositories/admin.py#L36) | `ADMIN` | `Path/query/header inputs` | `Safe explicit result/Response` (200) |
| `GET /api/v1/admin/{directory}/{record_id}` | [`directory_detail()`](../app/routes/admin.py#L57) | [`AdminController.directory_detail()`](../app/controllers/admin.py#L50) | [`AdminService.directory_detail()`](../app/services/admin.py#L80) | [`AdminRepository`](../app/repositories/admin.py#L36) | `ADMIN` | `Path/query/header inputs` | `Safe explicit result/Response` (200) |
| `POST /api/v1/admin/reviews/{review_id}/decision` | [`review_decision()`](../app/routes/admin.py#L64) | [`AdminController.review_decision()`](../app/controllers/admin.py#L53) | [`AdminService.review_decision()`](../app/services/admin.py#L112) | [`AdminRepository`](../app/repositories/admin.py#L36) | `ADMIN` | `Decision` | `Result` (200) |
| `POST /api/v1/admin/{directory}/{record_id}/{action_name}` | [`moderate()`](../app/routes/admin.py#L77) | [`AdminController.moderate()`](../app/controllers/admin.py#L58) | [`AdminService.moderate()`](../app/services/admin.py#L149) | [`AdminRepository`](../app/repositories/admin.py#L36) | `ADMIN` | `Reason` | `Result` (200) |

## auth.py

| Endpoint | Route | Controller | Service methods | Repository | Access | Input | Response / status |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `GET /api/v1/auth/session` | [`current_session()`](../app/routes/auth.py#L20) | [`AuthController.current_session()`](../app/controllers/auth.py#L20) | [`AuthService.current_session()`](../app/services/auth.py#L18) | [`AuthRepository`](../app/repositories/auth.py#L10) | `CTX` | `Path/query/header inputs` | `SessionView` (200) |
| `GET /api/v1/admin/auth/session` | [`current_session()`](../app/routes/auth.py#L20) | [`AuthController.current_session()`](../app/controllers/auth.py#L20) | [`AuthService.current_session()`](../app/services/auth.py#L18) | [`AuthRepository`](../app/repositories/auth.py#L10) | `CTX` | `Path/query/header inputs` | `SessionView` (200) |
| `POST /api/v1/auth/register` | [`register()`](../app/routes/auth.py#L27) | [`AuthController.register()`](../app/controllers/auth.py#L27) | [`AuthService.register()`](../app/services/auth.py#L36) | [`AuthRepository`](../app/repositories/auth.py#L10) | `CTX` | `Registration` | `SessionView` (201) |
| `POST /api/v1/auth/login` | [`login()`](../app/routes/auth.py#L32) | [`AuthController.login()`](../app/controllers/auth.py#L33) | [`AuthService.authenticate_password()`](../app/services/auth.py#L67)<br/>[`AuthService.complete_login()`](../app/services/auth.py#L99) | [`AuthRepository`](../app/repositories/auth.py#L10) | `CTX` | `Login` | `SessionView` (200) |
| `POST /api/v1/admin/auth/login` | [`admin_login()`](../app/routes/auth.py#L37) | [`AuthController.admin_login()`](../app/controllers/auth.py#L40) | [`AuthService.authenticate_password()`](../app/services/auth.py#L67)<br/>[`AuthService.complete_login()`](../app/services/auth.py#L99) | [`AuthRepository`](../app/repositories/auth.py#L10) | `CTX` | `AdminLogin` | `SessionView` (200) |
| `POST /api/v1/auth/logout` | [`logout()`](../app/routes/auth.py#L43) | [`AuthController.logout()`](../app/controllers/auth.py#L48) | [`AuthService.logout()`](../app/services/auth.py#L120) | [`AuthRepository`](../app/repositories/auth.py#L10) | `CTX` | `Path/query/header inputs` | `Safe explicit result/Response` (204) |
| `POST /api/v1/admin/auth/logout` | [`logout()`](../app/routes/auth.py#L43) | [`AuthController.logout()`](../app/controllers/auth.py#L48) | [`AuthService.logout()`](../app/services/auth.py#L120) | [`AuthRepository`](../app/repositories/auth.py#L10) | `CTX` | `Path/query/header inputs` | `Safe explicit result/Response` (204) |
| `POST /api/v1/auth/recovery/complete` | [`complete_recovery()`](../app/routes/auth.py#L48) | [`AuthController.complete_recovery()`](../app/controllers/auth.py#L52) | [`AuthService.complete_recovery()`](../app/services/auth.py#L125) | [`AuthRepository`](../app/repositories/auth.py#L10) | `CTX` | `Recovery` | `Result` (200) |

## bookings.py

| Endpoint | Route | Controller | Service methods | Repository | Access | Input | Response / status |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `GET /api/v1/me/bookings` | [`my_bookings()`](../app/routes/bookings.py#L24) | [`BookingsController.my_bookings()`](../app/controllers/bookings.py#L18) | [`BookingsService.my_bookings()`](../app/services/bookings.py#L283) | [`BookingsRepository`](../app/repositories/bookings.py#L14) | `USER` | `Path/query/header inputs` | `PageResponse[BookingView] \| CursorResponse[BookingView]` (200) |
| `GET /api/v1/bookings/{booking_id}` | [`booking_detail()`](../app/routes/bookings.py#L50) | [`BookingsController.booking_detail()`](../app/controllers/bookings.py#L36) | [`BookingsService.booking_detail()`](../app/services/bookings.py#L51) | [`BookingsRepository`](../app/repositories/bookings.py#L14) | `USER` | `Path/query/header inputs` | `BookingView` (200) |
| `POST /api/v1/events/{event_id}/bookings` | [`reserve()`](../app/routes/bookings.py#L61) | [`BookingsController.reserve()`](../app/controllers/bookings.py#L39) | [`BookingsService.reserve()`](../app/services/bookings.py#L57) | [`BookingsRepository`](../app/repositories/bookings.py#L14) | `USER` | `Path/query/header inputs` | `BookingView` (201) |
| `POST /api/v1/bookings/{booking_id}/simulated-checkout` | [`checkout()`](../app/routes/bookings.py#L71) | [`BookingsController.checkout()`](../app/controllers/bookings.py#L42) | [`BookingsService.checkout()`](../app/services/bookings.py#L120) | [`BookingsRepository`](../app/repositories/bookings.py#L14) | `USER` | `Checkout` | `BookingView` (200) |
| `POST /api/v1/bookings/{booking_id}/cancel` | [`cancel_booking()`](../app/routes/bookings.py#L85) | [`BookingsController.cancel_booking()`](../app/controllers/bookings.py#L47) | [`BookingsService.cancel_booking()`](../app/services/bookings.py#L161) | [`BookingsRepository`](../app/repositories/bookings.py#L14) | `USER` | `Path/query/header inputs` | `BookingView` (200) |

## events.py

| Endpoint | Route | Controller | Service methods | Repository | Access | Input | Response / status |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `GET /api/v1/events` | [`discovery()`](../app/routes/events.py#L25) | [`EventsController.discovery()`](../app/controllers/events.py#L18) | [`EventsService.discovery()`](../app/services/events.py#L239) | [`EventsRepository`](../app/repositories/events.py#L14) | `CTX` | `Path/query/header inputs` | `PageResponse[EventView] \| CursorResponse[EventView]` (200) |
| `GET /api/v1/events/{event_id}` | [`detail()`](../app/routes/events.py#L65) | [`EventsController.detail()`](../app/controllers/events.py#L50) | [`EventsService.detail()`](../app/services/events.py#L25) | [`EventsRepository`](../app/repositories/events.py#L14) | `CTX` | `Path/query/header inputs` | `EventView` (200) |
| `POST /api/v1/events/{event_id}/reports` | [`report()`](../app/routes/events.py#L72) | [`EventsController.report()`](../app/controllers/events.py#L53) | [`EventsService.report()`](../app/services/events.py#L220) | [`EventsRepository`](../app/repositories/events.py#L14) | `USER` | `ReportInput` | `Result` (201) |

## gifts.py

| Endpoint | Route | Controller | Service methods | Repository | Access | Input | Response / status |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `GET /api/v1/events/{event_id}/gift-status` | [`gift_status()`](../app/routes/gifts.py#L14) | [`GiftsController.gift_status()`](../app/controllers/gifts.py#L19) | [`GiftsService.gift_status()`](../app/services/gifts.py#L16) | [`GiftsRepository`](../app/repositories/gifts.py#L9) | `USER` | `Path/query/header inputs` | `GiftStatusView` (200) |
| `PUT /api/v1/events/{event_id}/gift-enrollment` | [`enroll()`](../app/routes/gifts.py#L19) | [`GiftsController.enroll()`](../app/controllers/gifts.py#L23) | [`GiftsService.enroll()`](../app/services/gifts.py#L40) | [`GiftsRepository`](../app/repositories/gifts.py#L9) | `USER` | `Preferences` | `Result` (200) |
| `DELETE /api/v1/events/{event_id}/gift-enrollment` | [`leave()`](../app/routes/gifts.py#L24) | [`GiftsController.leave()`](../app/controllers/gifts.py#L26) | [`GiftsService.leave()`](../app/services/gifts.py#L65) | [`GiftsRepository`](../app/repositories/gifts.py#L9) | `USER` | `Path/query/header inputs` | `Result` (200) |
| `GET /api/v1/events/{event_id}/my-recipient` | [`recipient()`](../app/routes/gifts.py#L29) | [`GiftsController.recipient()`](../app/controllers/gifts.py#L29) | [`GiftsService.recipient()`](../app/services/gifts.py#L142) | [`GiftsRepository`](../app/repositories/gifts.py#L9) | `USER` | `Path/query/header inputs` | `RecipientView` (200) |
| `POST /api/v1/events/{event_id}/gift-withdrawal` | [`withdrawal()`](../app/routes/gifts.py#L34) | [`GiftsController.withdrawal()`](../app/controllers/gifts.py#L34) | [`GiftsService.withdrawal()`](../app/services/gifts.py#L165) | [`GiftsRepository`](../app/repositories/gifts.py#L9) | `USER` | `Path/query/header inputs` | `Result` (200) |

## google_auth.py

| Endpoint | Route | Controller | Service methods | Repository | Access | Input | Response / status |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `GET /api/v1/auth/google/config` | [`config()`](../app/routes/google_auth.py#L20) | [`GoogleAuthController.config()`](../app/controllers/google_auth.py#L23) | Read-only configuration/probe | None | `CTX` | `Path/query/header inputs` | `GoogleConfig` (200) |
| `POST /api/v1/auth/google/challenge` | [`challenge()`](../app/routes/google_auth.py#L25) | [`GoogleAuthController.challenge()`](../app/controllers/google_auth.py#L27) | [`GoogleAuthService.validate_challenge()`](../app/services/google_auth.py#L41)<br/>[`GoogleAuthService.challenge()`](../app/services/google_auth.py#L53) | [`GoogleAuthRepository`](../app/repositories/google_auth.py#L9) | `CTX` | `GoogleChallengeInput` | `GoogleChallenge` (200) |
| `POST /api/v1/auth/google/login` | [`login()`](../app/routes/google_auth.py#L30) | [`GoogleAuthController.login()`](../app/controllers/google_auth.py#L32) | [`GoogleAuthService.validate_login()`](../app/services/google_auth.py#L77)<br/>[`GoogleAuthService.login()`](../app/services/google_auth.py#L83) | [`GoogleAuthRepository`](../app/repositories/google_auth.py#L9) | `CTX` | `GoogleLogin` | `SessionView` (200) |
| `GET /api/v1/auth/google/status` | [`status()`](../app/routes/google_auth.py#L35) | [`GoogleAuthController.status()`](../app/controllers/google_auth.py#L42) | [`GoogleAuthService.status()`](../app/services/google_auth.py#L133) | [`GoogleAuthRepository`](../app/repositories/google_auth.py#L9) | `USER` | `Path/query/header inputs` | `GoogleStatus` (200) |
| `POST /api/v1/auth/google/link` | [`link()`](../app/routes/google_auth.py#L40) | [`GoogleAuthController.link()`](../app/controllers/google_auth.py#L45) | [`GoogleAuthService.enabled()`](../app/services/google_auth.py#L22)<br/>[`GoogleAuthService.confirm_link_password()`](../app/services/google_auth.py#L138)<br/>[`GoogleAuthService.link()`](../app/services/google_auth.py#L147) | [`GoogleAuthRepository`](../app/repositories/google_auth.py#L9) | `USER` | `GoogleLink` | `SessionView` (200) |

## health.py

| Endpoint | Route | Controller | Service methods | Repository | Access | Input | Response / status |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `GET /health/live` | [`live()`](../app/routes/health.py#L10) | [`HealthController.live()`](../app/controllers/health.py#L11) | Read-only configuration/probe | None | `None (health/config)` | `Path/query/header inputs` | `Safe explicit result/Response` (200) |
| `GET /health/ready` | [`ready()`](../app/routes/health.py#L15) | [`HealthController.ready()`](../app/controllers/health.py#L15) | [`HealthService.is_ready()`](../app/services/health.py#L40) | [`HealthRepository`](../app/repositories/health.py#L8) | `None (health/config)` | `Path/query/header inputs` | `Safe explicit result/Response` (200) |

## invitations.py

| Endpoint | Route | Controller | Service methods | Repository | Access | Input | Response / status |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `POST /api/v1/invitations/context` | [`invitation_context()`](../app/routes/invitations.py#L15) | [`InvitationsController.invitation_context()`](../app/controllers/invitations.py#L16) | [`InvitationsService.invitation_context()`](../app/services/invitations.py#L110) | [`InvitationsRepository`](../app/repositories/invitations.py#L10) | `CTX` | `TokenInput` | `Result` (200) |
| `POST /api/v1/invitations/redeem` | [`redeem_invitation()`](../app/routes/invitations.py#L20) | [`InvitationsController.redeem_invitation()`](../app/controllers/invitations.py#L19) | [`InvitationsService.redeem_invitation()`](../app/services/invitations.py#L123) | [`InvitationsRepository`](../app/repositories/invitations.py#L10) | `USER` | `Path/query/header inputs` | `Result` (200) |

## media.py

| Endpoint | Route | Controller | Service methods | Repository | Access | Input | Response / status |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `POST /api/v1/media/covers/upload-intents` | [`create_intent()`](../app/routes/media.py#L14) | [`MediaController.create_intent()`](../app/controllers/media.py#L20) | [`MediaService.prepare_intent()`](../app/services/media.py#L57)<br/>[`MediaService.create_intent()`](../app/services/media.py#L62) | [`MediaRepository`](../app/repositories/media.py#L11) | `USER` | `CoverUploadInput` | `CoverUploadIntent` (201) |
| `POST /api/v1/media/covers/{asset_id}/complete` | [`complete()`](../app/routes/media.py#L23) | [`MediaController.complete()`](../app/controllers/media.py#L28) | [`MediaService.prepare_completion()`](../app/services/media.py#L107)<br/>[`MediaService.complete()`](../app/services/media.py#L122) | [`MediaRepository`](../app/repositories/media.py#L11) | `USER` | `Path/query/header inputs` | `CoverView` (200) |

## notifications.py

| Endpoint | Route | Controller | Service methods | Repository | Access | Input | Response / status |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `GET /api/v1/notifications` | [`notifications()`](../app/routes/notifications.py#L23) | [`NotificationsController.notifications()`](../app/controllers/notifications.py#L18) | [`NotificationsService.notifications()`](../app/services/notifications.py#L28) | [`NotificationsRepository`](../app/repositories/notifications.py#L10) | `USER` | `Path/query/header inputs` | `PageResponse[NotificationView] \| CursorResponse[NotificationView]` (200) |
| `PATCH /api/v1/notifications/{notification_id}` | [`read_notification()`](../app/routes/notifications.py#L42) | [`NotificationsController.read_notification()`](../app/controllers/notifications.py#L30) | [`NotificationsService.read_notification()`](../app/services/notifications.py#L19) | [`NotificationsRepository`](../app/repositories/notifications.py#L10) | `USER` | `ReadInput` | `NotificationView` (200) |

## organizations.py

| Endpoint | Route | Controller | Service methods | Repository | Access | Input | Response / status |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `GET /api/v1/organizations` | [`organizations()`](../app/routes/organizations.py#L20) | [`OrganizationsController.organizations()`](../app/controllers/organizations.py#L16) | [`OrganizationsService.organizations()`](../app/services/organizations.py#L14) | [`OrganizationsRepository`](../app/repositories/organizations.py#L9) | `USER` | `Path/query/header inputs` | `PageResponse[OrganizationView]` (200) |
| `POST /api/v1/organizations` | [`create_organization()`](../app/routes/organizations.py#L27) | [`OrganizationsController.create_organization()`](../app/controllers/organizations.py#L19) | [`OrganizationsService.create_organization()`](../app/services/organizations.py#L26) | [`OrganizationsRepository`](../app/repositories/organizations.py#L9) | `USER` | `OrganizationInput` | `OrganizationView` (201) |
| `GET /api/v1/organizations/{org_id}` | [`organization_detail()`](../app/routes/organizations.py#L36) | [`OrganizationsController.organization_detail()`](../app/controllers/organizations.py#L24) | [`OrganizationsService.organization_detail()`](../app/services/organizations.py#L49) | [`OrganizationsRepository`](../app/repositories/organizations.py#L9) | `USER` | `Path/query/header inputs` | `OrganizationView` (200) |
| `PATCH /api/v1/organizations/{org_id}` | [`update_organization()`](../app/routes/organizations.py#L41) | [`OrganizationsController.update_organization()`](../app/controllers/organizations.py#L27) | [`OrganizationsService.update_organization()`](../app/services/organizations.py#L55) | [`OrganizationsRepository`](../app/repositories/organizations.py#L9) | `USER` | `OrganizationInput` | `OrganizationView` (200) |
| `POST /api/v1/organizations/{org_id}/members` | [`add_member()`](../app/routes/organizations.py#L51) | [`OrganizationsController.add_member()`](../app/controllers/organizations.py#L30) | [`OrganizationsService.add_member()`](../app/services/organizations.py#L63) | [`OrganizationsRepository`](../app/repositories/organizations.py#L9) | `USER` | `MemberInput` | `OrganizationView` (201) |
| `PATCH /api/v1/organizations/{org_id}/members/{member_id}` | [`edit_member()`](../app/routes/organizations.py#L64) | [`OrganizationsController.edit_member()`](../app/controllers/organizations.py#L35) | [`OrganizationsService.edit_member()`](../app/services/organizations.py#L93) | [`OrganizationsRepository`](../app/repositories/organizations.py#L9) | `USER` | `MemberUpdate` | `OrganizationView` (200) |
| `DELETE /api/v1/organizations/{org_id}/members/{member_id}` | [`remove_member()`](../app/routes/organizations.py#L80) | [`OrganizationsController.remove_member()`](../app/controllers/organizations.py#L42) | [`OrganizationsService.remove_member()`](../app/services/organizations.py#L127) | [`OrganizationsRepository`](../app/repositories/organizations.py#L9) | `USER` | `Path/query/header inputs` | `Safe explicit result/Response` (204) |

## organizers.py

| Endpoint | Route | Controller | Service methods | Repository | Access | Input | Response / status |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `GET /api/v1/me/organizer-profile` | [`my_organizer()`](../app/routes/organizers.py#L28) | [`OrganizersController.my_organizer()`](../app/controllers/organizers.py#L37) | [`OrganizersService.my_organizer()`](../app/services/organizers.py#L14) | [`OrganizersRepository`](../app/repositories/organizers.py#L9) | `USER` | `Path/query/header inputs` | `OrganizerView \| None` (200) |
| `PUT /api/v1/me/organizer-profile` | [`save_organizer()`](../app/routes/organizers.py#L33) | [`OrganizersController.save_organizer()`](../app/controllers/organizers.py#L40) | [`OrganizersService.save_organizer()`](../app/services/organizers.py#L21) | [`OrganizersRepository`](../app/repositories/organizers.py#L9) | `USER` | `OrganizerInput` | `OrganizerView` (200) |
| `POST /api/v1/me/organizer-reviews` | [`request_review()`](../app/routes/organizers.py#L40) | [`OrganizersController.request_review()`](../app/controllers/organizers.py#L43) | [`OrganizersService.request_review()`](../app/services/organizers.py#L42) | [`OrganizersRepository`](../app/repositories/organizers.py#L9) | `USER` | `Path/query/header inputs` | `Result` (201) |
| `GET /api/v1/host/events` | [`host_events()`](../app/routes/organizers.py#L50) | [`OrganizersController.host_events()`](../app/controllers/organizers.py#L46) | [`EventsService.host_events()`](../app/services/events.py#L275) | [`EventsRepository`](../app/repositories/events.py#L14) | `USER` | `Path/query/header inputs` | `PageResponse[EventView] \| CursorResponse[EventView]` (200) |
| `POST /api/v1/events` | [`create_event()`](../app/routes/organizers.py#L71) | [`OrganizersController.create_event()`](../app/controllers/organizers.py#L58) | [`EventsService.create_event()`](../app/services/events.py#L30) | [`EventsRepository`](../app/repositories/events.py#L14) | `USER` | `EventDraft` | `EventView` (201) |
| `PATCH /api/v1/events/{event_id}` | [`edit_event()`](../app/routes/organizers.py#L81) | [`OrganizersController.edit_event()`](../app/controllers/organizers.py#L61) | [`EventsService.edit_event()`](../app/services/events.py#L65) | [`EventsRepository`](../app/repositories/events.py#L14) | `USER` | `EventUpdate` | `EventView` (200) |
| `POST /api/v1/events/{event_id}/publish` | [`publish()`](../app/routes/organizers.py#L95) | [`OrganizersController.publish()`](../app/controllers/organizers.py#L66) | [`EventsService.publish()`](../app/services/events.py#L185) | [`EventsRepository`](../app/repositories/events.py#L14) | `USER` | `Path/query/header inputs` | `EventView` (200) |
| `GET /api/v1/events/{event_id}/invitations` | [`invitations()`](../app/routes/organizers.py#L100) | [`OrganizersController.invitations()`](../app/controllers/organizers.py#L69) | [`InvitationsService.invitations()`](../app/services/invitations.py#L26) | [`InvitationsRepository`](../app/repositories/invitations.py#L10) | `USER` | `Path/query/header inputs` | `Safe explicit result/Response` (200) |
| `POST /api/v1/events/{event_id}/invitations` | [`create_invitation()`](../app/routes/organizers.py#L105) | [`OrganizersController.create_invitation()`](../app/controllers/organizers.py#L72) | [`InvitationsService.create_invitation()`](../app/services/invitations.py#L38) | [`InvitationsRepository`](../app/repositories/invitations.py#L10) | `USER` | `InvitationInput` | `Safe explicit result/Response` (201) |
| `DELETE /api/v1/invitations/{invitation_id}` | [`revoke_invitation()`](../app/routes/organizers.py#L114) | [`OrganizersController.revoke_invitation()`](../app/controllers/organizers.py#L79) | [`InvitationsService.revoke_invitation()`](../app/services/invitations.py#L95) | [`InvitationsRepository`](../app/repositories/invitations.py#L10) | `USER` | `Path/query/header inputs` | `Safe explicit result/Response` (204) |
| `POST /api/v1/events/{event_id}/cancel` | [`cancel_event()`](../app/routes/organizers.py#L119) | [`OrganizersController.cancel_event()`](../app/controllers/organizers.py#L82) | [`BookingsService.cancel_event()`](../app/services/bookings.py#L194) | [`BookingsRepository`](../app/repositories/bookings.py#L14) | `USER` | `Reason` | `Result` (200) |
| `GET /api/v1/events/{event_id}/attendees` | [`attendees()`](../app/routes/organizers.py#L132) | [`OrganizersController.attendees()`](../app/controllers/organizers.py#L87) | [`BookingsService.attendees()`](../app/services/bookings.py#L298) | [`BookingsRepository`](../app/repositories/bookings.py#L14) | `USER` | `Path/query/header inputs` | `PageResponse[AttendeeView] \| CursorResponse[AttendeeView]` (200) |
| `POST /api/v1/bookings/{booking_id}/check-in` | [`check_in()`](../app/routes/organizers.py#L157) | [`OrganizersController.check_in()`](../app/controllers/organizers.py#L107) | [`BookingsService.check_in()`](../app/services/bookings.py#L223) | [`BookingsRepository`](../app/repositories/bookings.py#L14) | `USER` | `CheckInInput` | `Result` (200) |
| `GET /api/v1/events/{event_id}/statistics` | [`event_statistics()`](../app/routes/organizers.py#L170) | [`OrganizersController.event_statistics()`](../app/controllers/organizers.py#L112) | [`BookingsService.event_statistics()`](../app/services/bookings.py#L275) | [`BookingsRepository`](../app/repositories/bookings.py#L14) | `USER` | `Path/query/header inputs` | `EventStatisticsView` (200) |
| `POST /api/v1/events/{event_id}/gift-draw` | [`draw()`](../app/routes/organizers.py#L175) | [`OrganizersController.draw()`](../app/controllers/organizers.py#L115) | [`GiftsService.draw()`](../app/services/gifts.py#L79) | [`GiftsRepository`](../app/repositories/gifts.py#L9) | `USER` | `Path/query/header inputs` | `Result` (200) |

## users.py

| Endpoint | Route | Controller | Service methods | Repository | Access | Input | Response / status |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `GET /api/v1/me` | [`me()`](../app/routes/users.py#L15) | [`UsersController.me()`](../app/controllers/users.py#L16) | [`UsersService.me()`](../app/services/users.py#L9) | [`BaseRepository`](../app/repositories/base.py#L10) | `USER` | `Path/query/header inputs` | `UserView` (200) |
| `PATCH /api/v1/me` | [`edit_me()`](../app/routes/users.py#L20) | [`UsersController.edit_me()`](../app/controllers/users.py#L19) | [`UsersService.edit_me()`](../app/services/users.py#L13) | [`BaseRepository`](../app/repositories/base.py#L10) | `USER` | `ProfileUpdate` | `UserView` (200) |
