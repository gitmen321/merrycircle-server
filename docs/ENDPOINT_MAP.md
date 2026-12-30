# Complete backend endpoint map

Generated from source without importing the application or connecting to PostgreSQL/Redis. All **64 method/path definitions** are cross-checked against `openapi.json`. Rebuild with `.\.venv\Scripts\python.exe scripts/export-endpoint-map.py`; add `--check` to verify without writing.

Route functions are the HTTP/controller layer. Service classes implement workflows and most database queries. There is no separate controller or repository folder. Database transactions come from `app/database/connection.py`; SQLAlchemy models are in `app/database/models.py`. A service's linked line is the place to begin following its query/helper calls.

`CTX` resolves the session/context but does not by itself require sign-in; a service may impose extra checks. `USER` requires a non-admin web identity; `ADMIN` requires an admin identity. The resolved dependency is shown even when a route imports USER/ADMIN under the local name CTX. Object ownership, invitation access and membership rules remain in services/helpers. A listed default success status does not exclude business errors; safe error responses are installed by `app/core/error_handlers.py`.

Request-body DTOs and response types are in `app/schemas/api.py`, `google_auth.py` or `media.py`; path/query/header validation is defined in the route signature. Some endpoints deliberately build explicit safe dictionaries rather than declaring a response model. Health readiness performs its small database check inside its handler; Google configuration reads settings inside its handler. FastAPI also exposes framework-generated `/docs`, `/redoc` and `/openapi.json`, outside this application-route inventory.

Admin directory routes are parameterized: `directory` is allowlisted in `app/services/admin.py` as users, organizers, organizations, events, bookings, reviews, reports, audit and jobs. For example, `GET /api/v1/admin/events` runs `directory_list()` below; it is not a separate events controller. Each action is also explicitly authorized/allowlisted by the service.

## admin.py

| Endpoint | Route function | Service function | Access dependency | Request body | Declared response / success status |
| --- | --- | --- | --- | --- | --- |
| `GET /api/v1/admin/statistics` | [`admin_statistics()`](../app/routes/admin.py#L21) | [`AdminService.admin_statistics()`](../app/services/admin.py#L77) | `ADMIN` | `Path/query/header inputs; see handler` | `StatisticsView` (200) |
| `GET /api/v1/admin/revenue` | [`admin_statistics()`](../app/routes/admin.py#L21) | [`AdminService.admin_statistics()`](../app/services/admin.py#L77) | `ADMIN` | `Path/query/header inputs; see handler` | `StatisticsView` (200) |
| `GET /api/v1/admin/{directory}` | [`directory_list()`](../app/routes/admin.py#L28) | [`AdminService.directory_list()`](../app/services/admin.py#L96) | `ADMIN` | `Path/query/header inputs; see handler` | `Handler return value / explicit Response` (200) |
| `GET /api/v1/admin/{directory}/{record_id}` | [`directory_detail()`](../app/routes/admin.py#L57) | [`AdminService.directory_detail()`](../app/services/admin.py#L190) | `ADMIN` | `Path/query/header inputs; see handler` | `Handler return value / explicit Response` (200) |
| `POST /api/v1/admin/reviews/{review_id}/decision` | [`review_decision()`](../app/routes/admin.py#L64) | [`AdminService.review_decision()`](../app/services/admin.py#L226) | `ADMIN` | `Decision` | `Result` (200) |
| `POST /api/v1/admin/{directory}/{record_id}/{action_name}` | [`moderate()`](../app/routes/admin.py#L77) | [`AdminService.moderate()`](../app/services/admin.py#L268) | `ADMIN` | `Reason` | `Result` (200) |

## auth.py

| Endpoint | Route function | Service function | Access dependency | Request body | Declared response / success status |
| --- | --- | --- | --- | --- | --- |
| `GET /api/v1/auth/session` | [`current_session()`](../app/routes/auth.py#L22) | [`AuthService.current_session()`](../app/services/auth.py#L19) | `CTX` | `Path/query/header inputs; see handler` | `SessionView` (200) |
| `GET /api/v1/admin/auth/session` | [`current_session()`](../app/routes/auth.py#L22) | [`AuthService.current_session()`](../app/services/auth.py#L19) | `CTX` | `Path/query/header inputs; see handler` | `SessionView` (200) |
| `POST /api/v1/auth/register` | [`register()`](../app/routes/auth.py#L29) | [`AuthService.register()`](../app/services/auth.py#L33) | `CTX` | `Registration` | `SessionView` (201) |
| `POST /api/v1/auth/login` | [`login()`](../app/routes/auth.py#L34) | [`AuthService.login()`](../app/services/auth.py#L63) | `CTX` | `Login` | `SessionView` (200) |
| `POST /api/v1/admin/auth/login` | [`admin_login()`](../app/routes/auth.py#L39) | [`AuthService.admin_login()`](../app/services/auth.py#L67) | `CTX` | `AdminLogin` | `SessionView` (200) |
| `POST /api/v1/auth/logout` | [`logout()`](../app/routes/auth.py#L45) | [`AuthService.logout()`](../app/services/auth.py#L120) | `CTX` | `Path/query/header inputs; see handler` | `Handler return value / explicit Response` (204) |
| `POST /api/v1/admin/auth/logout` | [`logout()`](../app/routes/auth.py#L45) | [`AuthService.logout()`](../app/services/auth.py#L120) | `CTX` | `Path/query/header inputs; see handler` | `Handler return value / explicit Response` (204) |
| `POST /api/v1/auth/recovery/complete` | [`complete_recovery()`](../app/routes/auth.py#L50) | [`AuthService.complete_recovery()`](../app/services/auth.py#L126) | `CTX` | `Recovery` | `Result` (200) |

## bookings.py

| Endpoint | Route function | Service function | Access dependency | Request body | Declared response / success status |
| --- | --- | --- | --- | --- | --- |
| `GET /api/v1/me/bookings` | [`my_bookings()`](../app/routes/bookings.py#L24) | [`BookingsService.my_bookings()`](../app/services/bookings.py#L56) | `USER` | `Path/query/header inputs; see handler` | `PageResponse[BookingView] \| CursorResponse[BookingView]` (200) |
| `GET /api/v1/bookings/{booking_id}` | [`booking_detail()`](../app/routes/bookings.py#L50) | [`BookingsService.booking_detail()`](../app/services/bookings.py#L93) | `USER` | `Path/query/header inputs; see handler` | `BookingView` (200) |
| `POST /api/v1/events/{event_id}/bookings` | [`reserve()`](../app/routes/bookings.py#L61) | [`BookingsService.reserve()`](../app/services/bookings.py#L99) | `USER` | `Path/query/header inputs; see handler` | `BookingView` (201) |
| `POST /api/v1/bookings/{booking_id}/simulated-checkout` | [`checkout()`](../app/routes/bookings.py#L71) | [`BookingsService.checkout()`](../app/services/bookings.py#L168) | `USER` | `Checkout` | `BookingView` (200) |
| `POST /api/v1/bookings/{booking_id}/cancel` | [`cancel_booking()`](../app/routes/bookings.py#L85) | [`BookingsService.cancel_booking()`](../app/services/bookings.py#L215) | `USER` | `Path/query/header inputs; see handler` | `BookingView` (200) |

## events.py

| Endpoint | Route function | Service function | Access dependency | Request body | Declared response / success status |
| --- | --- | --- | --- | --- | --- |
| `GET /api/v1/events` | [`discovery()`](../app/routes/events.py#L25) | [`EventsService.discovery()`](../app/services/events.py#L31) | `CTX` | `Path/query/header inputs; see handler` | `PageResponse[EventView] \| CursorResponse[EventView]` (200) |
| `GET /api/v1/events/{event_id}` | [`detail()`](../app/routes/events.py#L65) | [`EventsService.detail()`](../app/services/events.py#L196) | `CTX` | `Path/query/header inputs; see handler` | `EventView` (200) |
| `POST /api/v1/events/{event_id}/reports` | [`report()`](../app/routes/events.py#L72) | [`EventsService.report()`](../app/services/events.py#L399) | `USER` | `ReportInput` | `Result` (201) |

## gifts.py

| Endpoint | Route function | Service function | Access dependency | Request body | Declared response / success status |
| --- | --- | --- | --- | --- | --- |
| `GET /api/v1/events/{event_id}/gift-status` | [`gift_status()`](../app/routes/gifts.py#L14) | [`GiftsService.gift_status()`](../app/services/gifts.py#L16) | `USER` | `Path/query/header inputs; see handler` | `GiftStatusView` (200) |
| `PUT /api/v1/events/{event_id}/gift-enrollment` | [`enroll()`](../app/routes/gifts.py#L19) | [`GiftsService.enroll()`](../app/services/gifts.py#L62) | `USER` | `Preferences` | `Result` (200) |
| `DELETE /api/v1/events/{event_id}/gift-enrollment` | [`leave()`](../app/routes/gifts.py#L24) | [`GiftsService.leave()`](../app/services/gifts.py#L93) | `USER` | `Path/query/header inputs; see handler` | `Result` (200) |
| `GET /api/v1/events/{event_id}/my-recipient` | [`recipient()`](../app/routes/gifts.py#L29) | [`GiftsService.recipient()`](../app/services/gifts.py#L183) | `USER` | `Path/query/header inputs; see handler` | `RecipientView` (200) |
| `POST /api/v1/events/{event_id}/gift-withdrawal` | [`withdrawal()`](../app/routes/gifts.py#L34) | [`GiftsService.withdrawal()`](../app/services/gifts.py#L212) | `USER` | `Path/query/header inputs; see handler` | `Result` (200) |

## google_auth.py

| Endpoint | Route function | Service function | Access dependency | Request body | Declared response / success status |
| --- | --- | --- | --- | --- | --- |
| `GET /api/v1/auth/google/config` | [`config()`](../app/routes/google_auth.py#L21) | Inline handler (see source) | `CTX` | `Path/query/header inputs; see handler` | `GoogleConfig` (200) |
| `POST /api/v1/auth/google/challenge` | [`challenge()`](../app/routes/google_auth.py#L27) | [`GoogleAuthService.challenge()`](../app/services/google_auth.py#L48) | `CTX` | `GoogleChallengeInput` | `GoogleChallenge` (200) |
| `POST /api/v1/auth/google/login` | [`login()`](../app/routes/google_auth.py#L32) | [`GoogleAuthService.login()`](../app/services/google_auth.py#L82) | `CTX` | `GoogleLogin` | `SessionView` (200) |
| `GET /api/v1/auth/google/status` | [`status()`](../app/routes/google_auth.py#L37) | [`GoogleAuthService.status()`](../app/services/google_auth.py#L143) | `USER` | `Path/query/header inputs; see handler` | `GoogleStatus` (200) |
| `POST /api/v1/auth/google/link` | [`link()`](../app/routes/google_auth.py#L42) | [`GoogleAuthService.link()`](../app/services/google_auth.py#L150) | `USER` | `GoogleLink` | `SessionView` (200) |

## health.py

| Endpoint | Route function | Service function | Access dependency | Request body | Declared response / success status |
| --- | --- | --- | --- | --- | --- |
| `GET /health/live` | [`live()`](../app/routes/health.py#L40) | Inline handler (see source) | `None (health)` | `Path/query/header inputs; see handler` | `Handler return value / explicit Response` (200) |
| `GET /health/ready` | [`ready()`](../app/routes/health.py#L45) | Inline handler (see source) | `None (health)` | `Path/query/header inputs; see handler` | `Handler return value / explicit Response` (200) |

## invitations.py

| Endpoint | Route function | Service function | Access dependency | Request body | Declared response / success status |
| --- | --- | --- | --- | --- | --- |
| `POST /api/v1/invitations/context` | [`invitation_context()`](../app/routes/invitations.py#L15) | [`InvitationsService.invitation_context()`](../app/services/invitations.py#L122) | `CTX` | `TokenInput` | `Result` (200) |
| `POST /api/v1/invitations/redeem` | [`redeem_invitation()`](../app/routes/invitations.py#L20) | [`InvitationsService.redeem_invitation()`](../app/services/invitations.py#L135) | `USER` | `Path/query/header inputs; see handler` | `Result` (200) |

## media.py

| Endpoint | Route function | Service function | Access dependency | Request body | Declared response / success status |
| --- | --- | --- | --- | --- | --- |
| `POST /api/v1/media/covers/upload-intents` | [`create_intent()`](../app/routes/media.py#L14) | [`MediaService.create_intent()`](../app/services/media.py#L56) | `USER` | `CoverUploadInput` | `CoverUploadIntent` (201) |
| `POST /api/v1/media/covers/{asset_id}/complete` | [`complete()`](../app/routes/media.py#L22) | [`MediaService.complete()`](../app/services/media.py#L98) | `USER` | `Path/query/header inputs; see handler` | `CoverView` (200) |

## notifications.py

| Endpoint | Route function | Service function | Access dependency | Request body | Declared response / success status |
| --- | --- | --- | --- | --- | --- |
| `GET /api/v1/notifications` | [`notifications()`](../app/routes/notifications.py#L23) | [`NotificationsService.notifications()`](../app/services/notifications.py#L18) | `USER` | `Path/query/header inputs; see handler` | `PageResponse[NotificationView] \| CursorResponse[NotificationView]` (200) |
| `PATCH /api/v1/notifications/{notification_id}` | [`read_notification()`](../app/routes/notifications.py#L42) | [`NotificationsService.read_notification()`](../app/services/notifications.py#L44) | `USER` | `ReadInput` | `NotificationView` (200) |

## organizations.py

| Endpoint | Route function | Service function | Access dependency | Request body | Declared response / success status |
| --- | --- | --- | --- | --- | --- |
| `GET /api/v1/organizations` | [`organizations()`](../app/routes/organizations.py#L20) | [`OrganizationsService.organizations()`](../app/services/organizations.py#L12) | `USER` | `Path/query/header inputs; see handler` | `PageResponse[OrganizationView]` (200) |
| `POST /api/v1/organizations` | [`create_organization()`](../app/routes/organizations.py#L27) | [`OrganizationsService.create_organization()`](../app/services/organizations.py#L30) | `USER` | `OrganizationInput` | `OrganizationView` (201) |
| `GET /api/v1/organizations/{org_id}` | [`organization_detail()`](../app/routes/organizations.py#L34) | [`OrganizationsService.organization_detail()`](../app/services/organizations.py#L53) | `USER` | `Path/query/header inputs; see handler` | `OrganizationView` (200) |
| `PATCH /api/v1/organizations/{org_id}` | [`update_organization()`](../app/routes/organizations.py#L39) | [`OrganizationsService.update_organization()`](../app/services/organizations.py#L59) | `USER` | `OrganizationInput` | `OrganizationView` (200) |
| `POST /api/v1/organizations/{org_id}/members` | [`add_member()`](../app/routes/organizations.py#L49) | [`OrganizationsService.add_member()`](../app/services/organizations.py#L67) | `USER` | `MemberInput` | `OrganizationView` (201) |
| `PATCH /api/v1/organizations/{org_id}/members/{member_id}` | [`edit_member()`](../app/routes/organizations.py#L62) | [`OrganizationsService.edit_member()`](../app/services/organizations.py#L99) | `USER` | `MemberUpdate` | `OrganizationView` (200) |
| `DELETE /api/v1/organizations/{org_id}/members/{member_id}` | [`remove_member()`](../app/routes/organizations.py#L78) | [`OrganizationsService.remove_member()`](../app/services/organizations.py#L131) | `USER` | `Path/query/header inputs; see handler` | `Handler return value / explicit Response` (204) |

## organizers.py

| Endpoint | Route function | Service function | Access dependency | Request body | Declared response / success status |
| --- | --- | --- | --- | --- | --- |
| `GET /api/v1/me/organizer-profile` | [`my_organizer()`](../app/routes/organizers.py#L32) | [`OrganizersService.my_organizer()`](../app/services/organizers.py#L12) | `USER` | `Path/query/header inputs; see handler` | `OrganizerView \| None` (200) |
| `PUT /api/v1/me/organizer-profile` | [`save_organizer()`](../app/routes/organizers.py#L37) | [`OrganizersService.save_organizer()`](../app/services/organizers.py#L19) | `USER` | `OrganizerInput` | `OrganizerView` (200) |
| `POST /api/v1/me/organizer-reviews` | [`request_review()`](../app/routes/organizers.py#L44) | [`OrganizersService.request_review()`](../app/services/organizers.py#L42) | `USER` | `Path/query/header inputs; see handler` | `Result` (201) |
| `GET /api/v1/host/events` | [`host_events()`](../app/routes/organizers.py#L54) | [`EventsService.host_events()`](../app/services/events.py#L162) | `USER` | `Path/query/header inputs; see handler` | `PageResponse[EventView] \| CursorResponse[EventView]` (200) |
| `POST /api/v1/events` | [`create_event()`](../app/routes/organizers.py#L75) | [`EventsService.create_event()`](../app/services/events.py#L201) | `USER` | `EventDraft` | `EventView` (201) |
| `PATCH /api/v1/events/{event_id}` | [`edit_event()`](../app/routes/organizers.py#L85) | [`EventsService.edit_event()`](../app/services/events.py#L236) | `USER` | `EventUpdate` | `EventView` (200) |
| `POST /api/v1/events/{event_id}/publish` | [`publish()`](../app/routes/organizers.py#L99) | [`EventsService.publish()`](../app/services/events.py#L364) | `USER` | `Path/query/header inputs; see handler` | `EventView` (200) |
| `GET /api/v1/events/{event_id}/invitations` | [`invitations()`](../app/routes/organizers.py#L104) | [`InvitationsService.invitations()`](../app/services/invitations.py#L26) | `USER` | `Path/query/header inputs; see handler` | `Handler return value / explicit Response` (200) |
| `POST /api/v1/events/{event_id}/invitations` | [`create_invitation()`](../app/routes/organizers.py#L109) | [`InvitationsService.create_invitation()`](../app/services/invitations.py#L45) | `USER` | `InvitationInput` | `Handler return value / explicit Response` (201) |
| `DELETE /api/v1/invitations/{invitation_id}` | [`revoke_invitation()`](../app/routes/organizers.py#L118) | [`InvitationsService.revoke_invitation()`](../app/services/invitations.py#L102) | `USER` | `Path/query/header inputs; see handler` | `Handler return value / explicit Response` (204) |
| `POST /api/v1/events/{event_id}/cancel` | [`cancel_event()`](../app/routes/organizers.py#L123) | [`BookingsService.cancel_event()`](../app/services/bookings.py#L251) | `USER` | `Reason` | `Result` (200) |
| `GET /api/v1/events/{event_id}/attendees` | [`attendees()`](../app/routes/organizers.py#L136) | [`BookingsService.attendees()`](../app/services/bookings.py#L288) | `USER` | `Path/query/header inputs; see handler` | `PageResponse[AttendeeView] \| CursorResponse[AttendeeView]` (200) |
| `POST /api/v1/bookings/{booking_id}/check-in` | [`check_in()`](../app/routes/organizers.py#L161) | [`BookingsService.check_in()`](../app/services/bookings.py#L345) | `USER` | `CheckInInput` | `Result` (200) |
| `GET /api/v1/events/{event_id}/statistics` | [`event_statistics()`](../app/routes/organizers.py#L174) | [`BookingsService.event_statistics()`](../app/services/bookings.py#L402) | `USER` | `Path/query/header inputs; see handler` | `EventStatisticsView` (200) |
| `POST /api/v1/events/{event_id}/gift-draw` | [`draw()`](../app/routes/organizers.py#L179) | [`GiftsService.draw()`](../app/services/gifts.py#L107) | `USER` | `Path/query/header inputs; see handler` | `Result` (200) |

## users.py

| Endpoint | Route function | Service function | Access dependency | Request body | Declared response / success status |
| --- | --- | --- | --- | --- | --- |
| `GET /api/v1/me` | [`me()`](../app/routes/users.py#L15) | [`UsersService.me()`](../app/services/users.py#L9) | `USER` | `Path/query/header inputs; see handler` | `UserView` (200) |
| `PATCH /api/v1/me` | [`edit_me()`](../app/routes/users.py#L20) | [`UsersService.edit_me()`](../app/services/users.py#L13) | `USER` | `ProfileUpdate` | `UserView` (200) |
