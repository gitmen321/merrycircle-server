# Cloudinary cover images

MerryCircle stores images in Cloudinary and cover metadata in its private
PostgreSQL schema. FastAPI authorizes uploads and verifies provider metadata;
image bytes go directly from the browser to Cloudinary.

## Configuration

The current curated assets use cloud `dsupae09p`, public IDs `photo0`–`photo3`,
version `1797764868`. Existing gathering references retain those IDs. Delivery
uses automatic quality/format and limited responsive widths. The original local
JPEGs remain in the repository for fixtures/reference, but are no longer emitted
into either frontend production bundle.

Configure these names privately in local settings or the hosting secret store; no templates are tracked:

```dotenv
CLOUDINARY_CLOUD_NAME=dsupae09p
CLOUDINARY_API_KEY=your_api_key
CLOUDINARY_API_SECRET=your_api_secret
CLOUDINARY_UPLOAD_PRESET=merrycircle_covers
CLOUDINARY_COVER_FOLDER=merrycircle/dev/covers
```

The old `CLOUDINARY_API` name is not used. Keep credentials in backend environment
variables; never commit `.env` or set frontend `VITE_` secret variables.

On Render, open **merrycircle-api → Environment**, add the five variables above,
and use `merrycircle/prod/covers` for `CLOUDINARY_COVER_FOLDER`. Save and redeploy.
The production fallback folder is also `merrycircle/prod/covers`. No Cloudinary
credentials are needed in Vercel. Curated images work without upload credentials;
if missing, upload requests return a clear 503 message while the illustration
picker remains available.

The preset must be **Signed**, with **Overwrite off**. Cloudinary credentials
and this preset were verified with read-only API calls. A real signed synthetic
upload and backend finalization also passed; the synthetic provider asset was
deleted afterward. The four curated images were not modified.

## Implementation

| File | Responsibility |
| --- | --- |
| `app/routes/media.py` | Thin upload-intent and finalization routes. |
| `app/schemas/media.py` | Strict request schema and generated response contract. |
| `app/services/media.py` | Identity/management checks, rate limits, idempotency, validation and metadata state. |
| `app/integrations/cloudinary.py` | Official pinned SDK, fixed upload parameters, provider lookup and delivery URLs. |
| `app/database/models.py` | `CoverAsset` metadata model. |
| `migrations/versions/0002_cover_assets.py` | Additive table, wider event cover reference, grants and RLS. |

`POST /api/v1/media/covers/upload-intents` requires a signed-in organizer or the
selected event's authorized manager, the existing CSRF/origin checks, and an
idempotency key. It returns a server-selected public ID, folder, signed parameters,
expiry, file restrictions and the Cloudinary upload URL. Request bodies cannot
override signing parameters. There is a limit of ten intent requests per user
per hour, including retries.

After direct upload, `POST /api/v1/media/covers/{asset_id}/complete` checks the
same owner and current event access. It retrieves metadata from Cloudinary rather
than trusting client URLs, validates the public ID, resource/delivery type, format,
single-image page count, dimensions (25 megapixels) and size (8 MB), and marks the
asset READY. Provider verification has a timeout and redacted failure messages.
Repeated successful finalization returns the same result without re-uploading.

Event create/update accepts builtins or a READY asset reference. A user cannot
attach another user's unattached photo or a cover bound to a different event.
An authorized event manager can retain/reselect that event's existing cover.
The read schema includes `cover_url`, `cover_srcset`, and
`cover_is_illustration`; uploaded photos are not labelled fictional illustrations.

The browser picker checks format/size, previews at 3:2 with existing focal controls,
shows progress, supports cancellation, and checks previous upload status before
retrying. It attaches a verified ID only after completion and retains the previous
cover on failure. Saving/continuing the wizard is disabled while upload runs.
Save the draft after uploading to persist it across reloads.

## Database deployment and checks

Migration `0002` has been applied to the existing MerryCircle cloud schema. Existing
events were preserved. Verified: RLS enabled on `cover_assets`, no SELECT grant
for `anon` or `authenticated`, and table access available to the restricted
`merrycircle_runtime` API role. Authorization remains in the custom FastAPI layer;
there is no Supabase Auth or public Data API access to this table.

The Supabase advisor connector required a connection `link_id` unavailable in the
session; the explicit database privilege/RLS checks above were run directly with
the existing restricted application/migration connections instead.

For another fresh environment, run the existing Alembic deployment workflow:

```powershell
cd E:\event_organizer\server
.\.venv\Scripts\python.exe -m alembic upgrade head
```

This uses the operator's cloud migration connection and never starts local
PostgreSQL. Downgrade is intentionally blocked because real events can reference
uploaded covers; use a reviewed forward migration.

## Testing and limits

`tests/test_media.py` covers fixed upload parameters, credential redaction,
ownership and invalid provider data. `tests/test_cloud_media.py` exercises intent
retries, completion, access checks, attachment and event reload in the isolated
`merrycircle_test` schema. `tests/test_cloudinary_live.py` is opt-in with
`LIVE_CLOUDINARY_SMOKE=true`; it uploads one synthetic image and deletes it, so it
is skipped in normal CI. It also requires the isolated cloud test configuration
and access to the frontend's reference JPEG fixture.

In `frontend`, `npm run test:mobile` includes device-file selection, draft
persistence, rejection, cancellation and retry browser tests with synthetic
provider responses. Real API secrets never enter those fixtures.

Uploads are limited to still JPEG, PNG and WebP. HEIC conversion is not implemented;
the picker asks the user to choose/convert to a supported format. Delivery preserves
the original proportions and uses CSS cropping/focal points rather than stretching.
Only public-appropriate cover photos should be uploaded.

Automatic removal of abandoned/replaced Cloudinary assets is deferred. Do not
bulk-delete the production folder: older bookings/events may still reference
those assets. Review staging uploads in `merrycircle/dev/covers` manually and
monitor Cloudinary Free-plan usage. Add a narrowly scoped cleanup job before
running a larger pilot. No paid add-ons or extra worker services were introduced.
