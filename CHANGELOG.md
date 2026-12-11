# Changelog

## [Unreleased]

## [0.52.0] - 2026-12-11

- Add optional NATS library search and durable confirmed FIFO checkout, exact-price expiring quotes, replay-safe payment handling, queue evidence and operator reconciliation.

### Added

- Freeze the strict version-1 Webqueue live-user response and a typed client
  method for live admin authorization.

### Changed

- Require current, scoped API-Gateway live-user confirmation before rank ≥ 3
  admin routes, hidden catalog data, or rendered privilege UI is served.
  Successful grants use a positive cache bounded to 30 seconds; offline,
  malformed, mismatched, demoted, or failed lookups fail closed without stale
  fallback while ordinary signed-in catalog access remains available.
- Default new Webqueue sessions to 720 hours and align JWT expiry with cookie
  `Max-Age`. Existing cookies retain their original JWT expiry, and prior
  signing keys remain verification-only.

## [0.51.2] - 2026-10-21

### Changed

- **Disable presence-based AFK and leave refunds by default (`presence_refund`).**
  Default `enabled`, `on_leave`, and `on_afk` to `false` and raise the default
  `grace_seconds` from `60.0` to `600.0` in `PresenceRefundConfig` and
  `config.example.json`. CyTube's `meta.afk` reflects chat inactivity rather
  than whether a viewer is actively watching or using the webqueue UI, which
  caused `on_afk` with a 60-second grace window to cancel and refund paid queue
  items for quiet viewers still present in the room.
- **Independent grace periods and idle-monitor guard in `PresenceRefundMonitor`.**
  Added optional `leave_grace_seconds` and `afk_grace_seconds` overrides on
  `PresenceRefundConfig`, reset the per-owner grace clock when a tracked reason
  switches between `owner_afk` and `owner_left`, and skip starting or polling
  `PresenceRefundMonitor` when both `on_leave` and `on_afk` are `false`.

## [0.51.1] - 2026-10-18

### Fixed

- **Schedule fire failure when displacing paid queue items on PostgreSQL.** When a
  schedule fired with paid items present in the queue, `fire_schedule()` invoked
  `refund_item()`, which used an invalid direct `db._fetch_one()` query with
  SQLite-style `?` parameter syntax on PostgreSQL. This crashed with
  `asyncpg.exceptions.PostgresSyntaxError: syntax error at end of input`, aborting
  the entire schedule fire before queue clearing, playlist loading, or recurring
  rescheduling could take place. Implemented `get_spend_request(request_id)` on
  `_queue.py` and `_pg_queue_db.py`, updated `refund_item()` to call it via the
  `Database` domain facade, and wrapped the displaced refund loops in `fire_schedule`
  and `clear_queue` with error handling so a single failed refund never bricks the
  entire automated schedule load.
- **MediaCMS upload write timeout on large media.** Increased the upload POST
  timeout from `(30, 600)` to `(1800, 1800)`. In `requests`/`urllib3`,
  `connect_timeout` sets the socket timeout for both initial connection and
  request body transmission (`sendall`); a 30-second socket timeout was prematurely
  aborting multi-gigabyte video uploads (like feature-length movies) with
  `('Connection aborted.', TimeoutError('The write operation timed out'))`.
- **Accurate upload error classification.** Errors in `upload_to_mediacms` are now
  classified accurately (e.g. `upload timed out`, `response timed out`,
  `connection broken during response`) rather than assuming all drops are
  broken-response `IncompleteRead` errors.
- **URL normalization and robust duplicate recovery.** Added `normalize_source_url`
  to strip whitespace, trailing `?`, and trailing `#` on source URLs entering the
  queue or fetch pipeline. Enhanced `check_media_already_imported` to check
  normalized URL forms, match video IDs in descriptions (e.g. Tubi numeric IDs on
  the `Original URL:` line), and match titles ignoring release year suffixes
  (`(YYYY)`), preventing false duplicate-detection misses and post-timeout recovery
  failures caused by trailing query marks or formatting variations.

## [0.51.0] - 2026-10-05

### Added

- **MOTD templates.** Admins can create, edit, preview, and save any number of
  named MOTD templates with full revision history (append-only; restore
  re-saves an old revision). Templates are sandboxed Jinja
  (`ImmutableSandboxedEnvironment`, no filesystem access) with a documented
  context. **Masters** are whole MOTDs and must contain the movie grid
  (`{{ movie_grid() }}`). **Fragments** fill named zones in a master via
  `{{ zone("name") }}` and `{% if zone_active("name") %}`. A second admin's
  stale save is refused with 409. See `docs/MOTD_TEMPLATES_SPEC.md`.
- **MOTD schedules.** Masters and zone fragments are scheduled independently,
  as one-off windows or recurring windows (weekly hours or a raw RRULE).
  Windows are entered in `America/New_York`, stay on the wall clock across
  DST, and are stored in UTC. Overlaps resolve by priority, then the narrower
  window. A 30-day timeline warns about fragments hidden by a master without
  their zone, and about schedules that are always outranked.
- **Automatic transitions** (`motd.automation_enabled`, **off by default**).
  The setting is editable from the MOTD History tab; changes apply immediately
  and are persisted back to the service config file. A reconcile loop checks
  every `motd.reconcile_interval_seconds` and on startup whether the scheduled
  composition differs from the last publication. When it does, the loop runs
  the normal `motd_publish` job, keeping whichever weekend is live.
- **Media library** at `/admin/media`. Upload GIF/PNG/JPEG/WebP (animated
  included) and get a permanent `https://queue.dropsugar.co/media/<slug>.<ext>`
  link plus a `{{ media_url("slug") }}` template snippet. Type is detected
  from file bytes. Images are decoded under pixel/frame limits and re-encoded
  so EXIF/XMP/comments are stripped, while frames, durations, and loop count
  are preserved. Slugs are never reused. Deleting is blocked while a current
  template references the file. Deleted files move out of the public mount.
- **Admin audit trail** (`/admin/audit`) for template, schedule, media, and
  automation changes, with **30-day retention**. A daily
  `motd_retention_prune` job also prunes publication history and MOTD backups.
- Admin MOTD page tabs: Templates (editor with live sandboxed preview, "as of"
  time travel, host master for fragments, media picker), Schedule, History
  (publications, automation toggle, audit).

### Changed

- **Templates are now the source of truth for the channel MOTD.** Publishing
  backs up the live MOTD to `motd.output_dir/backups/` and then replaces the
  whole document with the scheduled composition. This supersedes the 0.50.4
  selective slot merge; hand edits made in CyTube's MOTD editor will be
  overwritten. Rendered documents still carry the slot markers, so rolling
  back to 0.50.6 stays safe. On first start the default master
  `channel-z-weekend` is seeded from the built-in layout, with a `promo` zone.
- Publishing fails closed when the rendered MOTD exceeds 20000 UTF-16 code
  units (`motd.max_html_chars`). CyTube silently truncates above that length,
  and emoji count double.
- `GET /admin/motd/render` returns the composed render, with character count,
  lint warnings, and composition. It no longer merges with the live MOTD, and
  a template error is now 422 instead of 409/503.
- Job results report `html_chars` (UTF-16 units) instead of `html_bytes`.

### Upgrade notes

- **PostgreSQL:** apply `kryten_webqueue/catalog/db/sql/002_motd_templates_media.sql`
  before starting 0.51.0. SQLite layouts migrate automatically (v31).
- Before enabling automation, preview and manually publish the seeded master.
  Port any live-only hand edits into it first, because they are replaced.
- The reverse proxy needs `/media/` passed through to the app (see
  `deploy/nginx-queue.conf`). The existing catch-all already does this.

## [0.50.7] - 2026-10-04

### Fixed

- Giphy share-page URLs now resolve to the primary media asset matching the
  Giphy ID, with the source page sent as `Referer`. The rehoster validates
  GIF/PNG/JPEG/WebP signatures before saving or updating CyTube, so HTTP 200
  HTML pages can no longer be published under image extensions. Unsupported
  HTML sources fail without changing the channel URL.

## [0.50.6] - 2026-10-03

### Fixed

- Drain MOTD builder progress callbacks before finalizing the publish job.
  Late progress writes could otherwise overwrite a completed job's final
  summary, including its published status. Covered by a delayed-callback
  regression and discovered during live Admin-job verification.

## [0.50.5] - 2026-10-03

### Fixed

- Normalize the next scheduled event's native PostgreSQL timestamp to an ISO
  string in MOTD job results. A successful channel update could otherwise be
  reported as failed when serializing its result to JSON. Discovered during
  live verification of the selective MOTD publisher.

## [0.50.4] - 2026-10-03

### Fixed

- MOTD publishing now updates movie boxes by matching
  `data-kryten-motd-slot` attributes on each anchor and image instead of
  replacing the entire live document. Only `href`/`title` on the anchor and
  `src`/`alt` on the image are managed; banner art, headings, footer text,
  styling, and other manually edited HTML are preserved. The live MOTD is
  fetched after building the new lineup, and the Admin render preview uses
  the same merge as publishing.
- Existing unmarked poster grids gain stable markers only when their
  structure exactly matches the configured layout. Missing, duplicate,
  mismatched, or ambiguous markers stop publishing rather than triggering a
  destructive fallback. No NATS, KV, or configuration schema changes are
  required; eight-box and other configured layouts are supported.

## [0.50.3] - 2026-10-03

### Fixed

- **Rehost Emotes no longer wipes newly added channel emotes.** Since 0.50.0 the
  job replaced CyTube's entire emote list with a manifest built from image files
  on disk, both before and after each run (`emote_rehost.sync_disk_manifest`,
  default `true`). Any emote not yet rehosted (i.e. every new one) was
  deleted before the job could see it, and the channel was reset to the last
  on-disk state. The scheduled 24h run did the same thing. The live channel list
  is now the source of truth: emotes are only updated one at a time. The
  `emotes.json` manifest is still written as a restore artifact, but it is no
  longer pushed, and failure to build it no longer aborts the job.
- A permanently unavailable source image (404/410/etc.) no longer pushes a
  broken `.../<name>DEAD` URL to CyTube; the emote is left untouched and
  reported as failed.

### Deprecated

- `emote_rehost.sync_disk_manifest` is ignored (logs a warning when `true`) and
  removed from `config.example.json`. The `manifest_pushed` result field is gone.

### Known Issues (Deferred)

- Rehosting names that normalize to the same filename (such as `#foo_bar` and
  `#foobar`) can overwrite another emote's image. Resolve filename collisions
  in the next rehosting maintenance round without changing channel names.
- The disk manifest includes only GIF/WebP files, while downloads also support
  PNG/JPEG. Extend export coverage in the next maintenance round so a manual
  restore does not omit these formats. Neither issue explains the reported
  `#leathertowel` example; its disappearance time was not established by the
  available production logs or backups.

## [0.50.2] - 2026-09-28

### Fixed

- **Saving a MOTD slot override with custom art no longer fails with an opaque
  500.** `motd.poster_dir` still pointed at the pre-container MediaCMS path
  (`/home/mediacms.io/mediacms/static/motd_boxes`), which does not exist inside
  the container and cannot be created by the non-root runtime user, so the
  upload endpoint raised a bare `PermissionError` for every attempt. The
  defaults now live on the service's own persistent volume
  (`/var/lib/kryten-webqueue/...`), and an unusable directory is reported as a
  clear, actionable error naming the config key and a valid location rather than
  a traceback. URL-only overrides (the `PUT` path) were never affected — they
  touch no filesystem — which is why the failure looked intermittent.
- **MOTD poster art is now actually served.** The app mounts `motd.poster_dir`
  at `/motd/boxes` and `motd.poster_base_url` points at it, mirroring how
  rehosted emotes are served from the same volume. Previously the base URL
  pointed at the MediaCMS frontend's `/static/motd_boxes/`, which this service
  stopped sharing a filesystem with during the Podman move — art written by the
  app was never publicly reachable, so posters would have rendered broken even
  once saving worked. The reverse-proxy config documents and proxies the path.
- **The `motd_posters` job no longer carries its own stale copy of the
  pre-container paths** (it hardcoded both `poster_dir` and
  `poster_base_url`); it now uses the shared `ensure_poster_dir` helper and
  fails with the same actionable message as the admin upload.
- **The scheduled `motd_publish` job reports directory problems actionably**
  instead of failing with a raw errno, and its `output_dir` now defaults onto
  the persistent volume so the generated snippet survives a container recreate.

### Added

- Route-level tests for the admin MOTD override endpoints (save by URL, art
  upload, clear, week scoping, auth/validation), which previously covered only
  the database layer and never exercised the HTTP surface the panel calls.
- Static-serving contract tests pinning the mount path, the
  `poster_base_url`-matches-the-mount invariant, that the reverse proxy does not
  shadow the art with a local alias, and that no directory listing is exposed.

## [0.50.1] - 2026-09-25

### Fixed

- **Promo insertion now fails closed if api-gate accepts an add but does not
  return its CyTube UID.** The item cannot be tracked in the queue shadow, so
  retrying used to enqueue another promo on every poll. Further promo inserts
  are now blocked for that process, preserving the next non-promo item.
- **Disabling promos in the admin panel now takes effect immediately even when
  config persistence fails.** The response clearly marks the change as
  non-persistent so an operator can fix the mount and make it durable.
- **Podman config persistence:** the Quadlet now mounts the configuration
  directory instead of a read-only single-file bind mount, allowing the atomic
  rename used to save admin edits. Config writes also use unique same-directory
  temporary files to avoid concurrent-save collisions.

## [0.50.0] - 2026-09-24

### Added

- **Persistent emote rehosting:** channel emotes are downloaded to the
  persistent media volume, served through `/emotes/images`, and can be restored
  from a disk-derived manifest after migration. Includes asset-migration and
  api-gate health-check utilities.
- **Catalog recovery utility** for restoring the catalog domain from a
  monolithic SQLite backup without overwriting live queue, jobs, or user data.

### Fixed

- **Catalog browsing no longer returns 500 when Postgres supplies a native
  `played_at` timestamp.** The admin “Clear played” control now compares
  SQLite text and Postgres `datetime` values through a storage-neutral helper.

## [0.49.4] - 2026-09-24

### Fixed

- **Postgres queue polls no longer fail during WebSocket broadcast.** Database
  timestamps are native `datetime` objects under Postgres; the WebSocket
  transport now JSON-encodes them before broadcasting queue state.

## [0.49.3] - 2026-09-24

### Fixed

- **Tubi downloads no longer fail with `KeyError(video_id)`.** The embedded
  yt-dlp wrapper now sends Tubi the generic `Mozilla/5.0` User-Agent that
  returns the complete video payload. It is configured before yt-dlp constructs
  request handlers and never overrides an explicitly supplied User-Agent.

## [0.49.0] - 2026-09-23

### Added

- **Postgres repository port complete (Sortie 2/3)**: all ~140 SQLite domain methods
  across `catalog`/`queue`/`jobs`/`users` are now implemented for the `asyncpg`/Postgres
  backend (`_pg_catalog_db.py`, `_pg_queue_db.py`, `_pg_jobs_db.py`, `_pg_users_db.py`),
  wired into `Database.__init__` for `database.backend == "postgres"`. `search()`/
  `search_count()` use a hybrid `tsvector` + `pg_trgm` two-CTE query in place of SQLite's
  FTS5. Live-tested end-to-end against a disposable `webqueue_test` database on
  `chandra-1` (`tests/test_postgres_domain_crud.py`).

### Fixed

- **`Database` facade never dispatched cross-domain orchestration methods (`browse`,
  `search`, `get_item`, `is_restricted`, etc.) for the Postgres backend** — these all
  checked `layout == "partitioned"` only, never `backend == "postgres"`, so a Postgres
  `Database` would silently fall through to the SQLite-monolith code path. Introduced
  `Database._domain_dispatch` (`layout == "partitioned" or backend == "postgres"`) and
  updated every dispatch check to use it.
- **`rotate_playlist_item_to_bottom` silently failed on every real play completion** in
  both partitioned SQLite and Postgres: it queried a bare `catalog` table from within the
  `queue`-only connection/schema, which doesn't exist there (`OperationalError`/
  `UndefinedTableError`), swallowed by a bare `except Exception` in
  `queue/completion.py`. Added an `is_partitioned` flag to skip the same-connection
  lookup, and a `Database.rotate_playlist_item_to_bottom` facade override that resolves
  `friendly_token -> manifest_url` via the `catalog` domain first, mirroring the existing
  `_get_reserved_tokens()` pattern.

## [0.48.1] - 2026-09-23

### Fixed

- **Production 500 on `/catalog/browse` in partitioned SQLite mode**: `get_tags()` (facet
  counts) unconditionally ran the monolith reserved-item exclusion subquery referencing
  `saved_playlist_items`/`saved_playlists`, tables that live in `queue.sqlite3`, not
  `catalog.sqlite3`. Every browse/search page load crashed with
  `sqlite3.OperationalError: no such table: saved_playlist_items` once the site was
  cut over to `layout="partitioned"`. `get_tags` now accepts `exclude_tokens`/
  `is_partitioned`, and the `Database` facade resolves reserved/blackout exclusions via
  the `queue` domain before calling it, matching the existing `browse`/`search` pattern.
- **Reserved-item exclusion leak in partitioned mode**: `queue.get_reserved_media_ids()`
  returns raw `media_id` values, which are usually CyTube manifest URLs, not bare
  `friendly_token`s. `browse`, `browse_count`, `search`, and `search_count` were comparing
  these raw values directly against `catalog.friendly_token`, so immutable/promo-pool
  items whose playlist entry stored a manifest URL were **not excluded** from public
  results. Added `catalog.resolve_friendly_tokens()` to resolve either shape back to
  `friendly_token`, and all four call sites now use it via a shared
  `Database._get_reserved_tokens()` helper.

## [0.48.0] - 2026-09-23

### Added

- **PostgreSQL & Chandra-1 Podman Migration Foundations (`postgres-migration`)**:
  - Added PostgreSQL backend support and configuration in `kryten_webqueue/config.py` with `PostgresConfig` and `DatabaseConfig(backend="sqlite"|"postgres")`.
  - Added SQLAlchemy 2.0 async engine and session factory builder in `kryten_webqueue/catalog/db/engine.py` (`create_pg_engine`) utilizing `asyncpg` with connection pooling (`pool_size=10`, `max_overflow=20`, `pool_pre_ping=True`).
  - Added schema DDL `kryten_webqueue/catalog/db/sql/001_initial_schema.sql` defining 40 tables across 5 logical schemas (`catalog`, `queue`, `jobs`, `users`, `tmdb`), English `tsvector` generated search vector, and `pg_trgm` fuzzy trigram matching.
  - Implemented automated 30-day job run log pruning task (`job_log_prune_job`) in `kryten_webqueue/jobs/tasks.py` and `kryten_webqueue/catalog/db/_jobs_db.py` with strict exemptions for financial, chat, feedback, and audit history.
  - Implemented one-shot ETL streaming script `kryten_webqueue/migrate_sqlite_to_pg.py` (`kryten-webqueue-migrate-pg`) with batched row streaming, identity sequence synchronization (`setval`), type normalization, and verification reporting.
  - Added rootful Podman Quadlet specifications (`deploy/podman/webqueue/webqueue.network` and `webqueue-app.container`) and Containerfile for deployment on `chandra-1`.
  - Added comprehensive operational cutover runbook `docs/postgres-cutover.md`.

## [0.47.0] - 2026-09-23

### Added

- **SQLite Domain Partitioning (`sqlite-domain-separation`)**:
  - Split database architecture isolating heavy background write jobs from real-time pollers across 4 discrete SQLite databases:
    - `catalog.sqlite3` — Catalog items, FTS5 index, categories, tags, people, studios, enrichment state, MOTD overrides.
    - `queue.sqlite3` — Queue shadow, spend requests, queue history, saved playlists, schedules, play completions, blackouts.
    - `jobs.sqlite3` — Background job runs, per-line job run logs, schedules, and fetch queue.
    - `users.sqlite3` — OTPs, device link codes, device API keys, watchlists, feedback, title suggestions.
  - Multi-database connection facade (`Database`) managing domain sub-connections (`self.catalog`, `self.queue`, `self.jobs`, `self.users`) with independent WAL, checkpoints, and busy timeouts.
  - Configurable `DatabaseConfig` supporting `layout="monolith"` and `layout="partitioned"` with safe path resolution and guards against accidental silent bypass of existing monolith databases.
  - Automated database migration ETL script `scripts/split_databases.py` (`kryten-webqueue-split-db`) with checkpoint-safe reading, foreign key verification, and deterministic SHA-256 data parity validation.
  - Concurrency stress test suite (`tests/test_concurrency_split.py`) verifying zero cross-domain lock contention between high-frequency queue polling, burst job logging, and web browse requests.

### Changed

- Decoupled cross-domain SQL queries:
  - User watchlist ("My List") queries `users.sqlite3` for ordered tokens and hydrates item metadata from `catalog.sqlite3`.
  - Recently-played hiding and weekend blackout exclusions resolved across domain boundaries without cross-file SQL joins.
  - Promo-pool hide state purge orchestrated across `queue.sqlite3` and `catalog.sqlite3`.

## [0.46.1] - 2026-09-10

### Changed

- **The grid is an even split again** (6/6 for a 12-slot Friday+Saturday
  weekend). The 5/7 shape 0.46.0 inferred from the live MOTD was an artifact of
  a markup bug: with the `<a>` tags left unclosed, the blank line after the
  fifth poster looks like a night break but isn't, and most screen widths hide
  the resulting reflow. The generated snippet closes its tags, so it renders the
  intended 6/6.
- A night with more scheduled titles than grid positions now records a warning
  (job result, admin panel, and log) instead of silently dropping the extras.

## [0.46.0] - 2026-09-10

### Changed

- **MOTD template rebuilt from the live hand-built MOTD** (pulled from the
  channel via api-gate) rather than the older copy in kryten-llm. Banner image,
  headline, and both footer lines now match the real markup verbatim — including
  the "Our Webqueue app is in open beta!" footer text that the earlier default
  dropped. The generated snippet diffs clean against the live one apart from
  properly closed `<a>` tags and `title`/`alt` attributes.
- **Grid shape follows the schedule.** A 5/7 weekend now renders 5/7 instead of
  being forced into an even 6/6, matching how the MOTD is actually built. A
  night is never truncated, so an over-full weekend shows every scheduled movie;
  `motd.slots` is a target the grid is only padded *up* to when the weekend is
  still thin.
  (Reverted in 0.46.1 — the 5/7 reading was a markup artifact.)
- **Sunday is excluded.** New `motd.nights` (default `[1, 2]`) controls which
  nights the grid covers; Sunday has no schedule yet, so its workbook titles are
  parsed but ignored. Add `3` once the scheduled-playlists feature fills that
  slot.
- **The next-event line stays hidden.** It is still carried in the render
  context, but is only emitted when `motd.show_next_event` is true (default
  false), so the published MOTD matches the hand-built one until the feature is
  deliberately debuted.

## [0.45.1] - 2026-09-10

### Fixed

- **MOTD mystery boxes now use the branded placeholder art** the catalog browse
  view already draws from (`placeholder_dir`, served under `/images`), picking a
  different tape per slot the way browse varies it per tile. The 0.45.0 default
  pointed at a `motd_boxes/mystery-box.jpg` that doesn't exist, so every
  unresolved slot would have rendered a broken image. New
  `motd.mystery_box_base_url` absolutizes those URLs for CyTube, which renders
  the MOTD off-site; `motd.mystery_box_url` is now an empty-by-default fallback
  used only when no branded placeholders are installed.

## [0.45.0] - 2026-09-10

### Added

- **`motd_publish` job** — builds the weekend poster grid from the schedule
  workbook and sets the channel Message of the Day through api-gate's
  `PUT /admin/motd`. Each curator title (`Title (YYYY)`) is resolved to an IMDb
  tt# and poster art; positions with no title yet, or a title that can't be
  verified, render as **mystery boxes** so the grid is always complete and
  self-heals on the next run once the title is fixed. A missing or unreadable
  workbook degrades to an all-mystery grid rather than failing the run.
- **Per-week MOTD slot overrides** (migration **v30**, `motd_overrides`). An
  admin can pin a hand-picked title, curator-supplied art, or a non-IMDb link
  for any grid position; overrides always beat the lookup and retire on their
  own when the workbook week rolls over. New admin API under `/admin/motd`:
  `GET` (preview the resolved grid + live MOTD), `GET /render`,
  `PUT`/`DELETE /overrides/{slot_key}`, `POST /overrides/{slot_key}/art`
  (alternate-art upload), and `POST /publish`.
- **Admin MOTD page** at `/admin/motd` (linked from the admin nav): shows the
  resolved grid night by night with a resolved/override/mystery badge per slot,
  an override editor (title, link, poster URL, or an art upload), an
  HTML preview, the currently-live MOTD, and a one-click publish.
- **Early debut.** The workbook sheet rolls forward on Monday; `week=next`
  (job param and admin query string) publishes the coming weekend's grid on
  Sunday, while weekend traffic is still watching.
- **`fetchurls` now chains `motd_publish`** (new `publish_motd` param, on by
  default) — a curator's corrected title re-publishes the MOTD in the same
  pass. Best-effort: a MOTD failure never fails URL resolution.
- **Next-event context.** The rendered snippet carries the next armed playlist
  schedule (`label`, `starts_in`), laying the groundwork for swapping the MOTD
  on each scheduled playlist fire.
- `ApiGateClient.set_motd()`; `MOTDConfig` gained `template`, `slots`,
  `banner_url`, `headline`, `showtime`, `mystery_box_url`, `mystery_box_href`,
  `links`, and `upload_max_bytes` (see `config.example.json`).

### Security

- The MOTD template renders with Jinja autoescape on and a `safe_url` filter
  that rejects any non-`http(s)` URL, so untrusted curator titles and override
  links can't inject markup or `javascript:` URLs into the channel MOTD. Slot
  keys are regex-validated and art uploads are restricted by content type and
  size.

## [0.44.7] - 2026-08-31

### Fixed

- **SQLite WAL corruption mitigation.** The catalog DB connection now sets
  `synchronous=NORMAL` (safe in WAL mode), `busy_timeout=5000` (retry on
  lock contention instead of failing immediately), `wal_autocheckpoint=100`
  (checkpoint every 100 pages instead of the 1000-page default, keeping the
  WAL small), and runs a passive checkpoint on every connect to drain any
  stale frames left by an unclean previous run.
- **`delete_stale_catalog_items` rewritten to use subqueries.** Previously
  built a potentially huge `IN (?, ?, …)` parameter list (one bind for every
  stale token) before issuing two separate bulk DELETEs. Now uses correlated
  subqueries instead, eliminating the SELECT round-trip and the large
  parameter list, reducing per-sync WAL pressure.

## [0.44.6] - 2026-08-30

### Fixed

- **Tubi (AES-128 HLS) downloads no longer fail ffprobe validation.** When
  `ffprobe` exits non-zero but writes nothing to stderr — the common outcome
  for TS/HLS-merged containers like Tubi movies — the pre-upload check now
  treats it as a soft skip (same behaviour as when `ffprobe` is absent) rather
  than a hard failure. A real error (non-empty stderr) still fails fast. All
  error messages now include the filename so the admin job history is
  actionable.

## [0.44.5] - 2026-08-30

### Fixed

- **Queue pricing degrades gracefully when economy is unreachable.** The
  pay-to-play cost preview (used by `POST /queue/add`, `/queue/playnext`, and
  `GET /queue/preview`) is proxied through kryten-api-gate to kryten-economy.
  When economy was down the proxy returned a 5xx and webqueue surfaced an
  unhandled **HTTP 500**. Those calls now go through `_queue_preview_or_503`,
  which maps upstream 5xx and transport errors to a clean **HTTP 503**
  ("Pricing is temporarily unavailable. Please try again in a moment.").

## [0.44.4] - 2026-08-30

### Added

- **Pre-upload video validation.** After download and before uploading to
  MediaCMS, the fetcher now runs `ffprobe` on the file and rejects it if it has
  no video stream or zero duration. MediaCMS deletes any upload it can't identify
  as video (its `media_init` removes the original when `ffprobe` fails), which
  otherwise showed up as a successful `201` followed by a silently vanished item.
  A bad download now fails fast with a clear reason instead. If `ffprobe` is
  unavailable the check is skipped (non-fatal).

## [0.44.3] - 2026-08-29

### Fixed

- **Tubi (and other AES-128 HLS) downloads no longer crash ffmpeg.** Added
  `pycryptodomex` so yt-dlp decrypts AES-128-encrypted HLS streams **in-process**.
  Without it, yt-dlp logged `The stream has AES-128 encryption and pycryptodomex
  is not available; extraction will be delegated to ffmpeg`, and the static ffmpeg
  build then segfaulted (`ffmpeg exited with code -11`), failing the download.
  This is a separate failure mode from the source-throttling read-timeouts
  addressed in 0.44.2.

## [0.44.2] - 2026-08-29

### Changed

- **Gentler source fetching (fixes intermittent Tubi "Read timed out").** Every
  yt-dlp call now flows through a socket-timeout **floor of 60s** (raising
  over-aggressive per-call values like 10s), paces data-extraction HTTP requests
  (`sleep_interval_requests = 1s`), and retries a failed webpage/m3u8 extraction
  step (`extractor_retries = 5`). Sources like Tubi soft-throttle bursts of
  requests, which surfaced as `HTTPSConnectionPool(host='tubitv.com'): Read timed
  out` and cascading "Requested format is not available" errors; these defaults
  make the downloader slower-but-steadier and far less likely to trip throttling.
  Applied centrally in the vendored downloader's `YoutubeDL` wrapper.

## [0.44.1] - 2026-08-27

### Fixed

- **Static assets are now cache-busted by version.** JS/CSS includes gained a
  `?v={app_version}` query string, so browsers fetch fresh assets after every
  release instead of serving a stale cached copy. This fixes the admin Download
  Queue rendering as empty immediately after the 0.44.0 upgrade: the new endpoint
  returns `{items, …}` but a cached pre-0.44.0 `admin.js` read the response as a
  bare array, so `.length` was `undefined` and it showed "Queue is empty."

## [0.44.0]

### Added

- **Admin Jobs tab: full-text run logs + humanized summaries.** Every background
  job run now captures the Python log records it emits (scoped to that run via a
  `contextvars` filter, so concurrent jobs and web requests don't bleed in) into
  a new uncapped `job_run_logs` table (schema **v29**, forward-only migration —
  kept as a separate table rather than a `job_runs` column so it ports cleanly to
  Postgres). The run-detail modal now renders the JSON summary as **humanized,
  labelled rows** (friendly `Snake Case → Title Case` labels, `Yes/No` for
  booleans, thousands separators) instead of a raw blob, and shows the **full log**
  beneath it. Both the JSON summary and the full-text log are **downloadable** per
  run (`GET /admin/jobs/runs/{id}/detail/download` and `.../log/download`) for
  offline study.
- **Per-job run selector.** Each job row's "Last Run" text is replaced by a
  dropdown of that job's recent runs (by start time) and a clickable status cell
  (`completed` / `failed` / …) sitting just before the action buttons; picking a
  run and clicking its status opens that run's summary + log.
- **Download queue pagination + 24h success expiry.** The download-queue list is
  paginated at **20 items/page**, and successful (`done`) downloads finished more
  than **24h ago are hidden** to keep the list manageable. Failures and
  pending/running items are always shown regardless of age. This is a
  **visibility filter only** — no rows are ever deleted, so the audit trail is
  preserved (`GET /admin/jobs/fetch-queue` now returns
  `{items, total, page, pages, limit}`).

- **Failed MediaCMS uploads are re-queued instead of lost.** When a fetch-queue
  item's upload fails with a broken connection (`IncompleteRead`), the drain now
  re-queues it to the **back** of the queue for another attempt (up to
  **3 attempts** total) rather than marking it `failed` on the first hit. The
  retry runs *after* everything else currently pending, and the existing
  inter-item cooldown naturally spaces it out. Only the **upload stage** is
  retried — download/validation failures still fail immediately (they need
  case-by-case handling). A new `fetch_queue.attempts` column (schema **v28**,
  forward-only migration) tracks attempts; the last failure is recorded as
  `failed` with an "after N attempts" note.

### Fixed

- **MediaCMS upload no longer fails hard on a broken response.** The final upload
  POST previously had **no timeout** and no handling for a dropped connection, so
  a truncated response (`Connection broken: IncompleteRead(...)` — MediaCMS
  serializes a large media object into the response *after* accepting the file)
  surfaced as a permanent `Failed to upload to MediaCMS` even though the item had
  usually already been created server-side. The POST now uses a `(connect, read)`
  timeout of `(30, 600)`, and on a connection-broken/`IncompleteRead`/timeout it
  attempts to **recover the just-created item** by its "Original URL" description
  marker (applying tags to it) rather than blindly re-POSTing and creating a
  duplicate. If it can't be recovered yet (e.g. search-index lag) it raises a
  distinct, retryable error — the next attempt's up-front duplicate check skips it
  if it did land.

## [0.43.0] - 2026-08-24

### Added

- **Fetch-queue drain cooldown (anti-bot pacing).** The **Fetch Queue — Process**
  job now waits a randomized cooldown *between* items instead of downloading
  back-to-back, so it stops tripping the source's bot detection (the MediaCMS
  encoder is the real bottleneck anyway). The wait is drawn uniformly from
  `cooldown_mean_minutes ± cooldown_jitter_minutes` (default **42 ± 8 min**).
  New optional `fetch_queue` config block: `cooldown_mean_minutes`,
  `cooldown_jitter_minutes`, `cooldown_enabled`. Settings are **re-read from the
  config file before every wait**, so editing the config retunes a *running*
  drain — no restart needed. A `cooldown` progress heartbeat exposes the
  remaining wait to the admin UI.

### Changed

- **Interrupted fetch-queue downloads now resume.** On startup any item left
  `running` by a crash/restart is reset to `pending`, and the drain auto-starts
  if anything is pending — so a download cut off mid-flight is re-attempted
  without an admin re-triggering it. A drain cancelled by shutdown re-queues its
  in-flight item (rather than marking it `failed`) for the same reason. Retries
  re-download the whole file; a leftover yt-dlp `.part` file may let yt-dlp
  resume where it left off.

## [0.42.0] - 2026-08-24

### Added

- **Public API for third-party client apps (Smart TV / tablet device linking).**
  A new key-authenticated API under `/api/public/v1` exposes the live channel
  state so an external application can render the equivalent of the `/queue`
  page. See [docs/PUBLIC_API.md](docs/PUBLIC_API.md) for the full contract and a
  developer's guide.
  - **Device linking flow.** A logged-in user visits **`/link`** ("Link a
    Device", also reachable from the account/Z-coin dashboard), names the
    device, and receives a **5-character, single-use, uppercase-alphanumeric
    one-time pad** (10-minute TTL, unambiguous alphabet). The device redeems it
    at **`POST /api/public/v1/link`** and receives a long-lived API key
    (`Authorization: Bearer <key>`). The pad is destroyed on redemption (one key
    per pad); a user may link multiple devices, each with its own named key.
  - **Data endpoints (Bearer key required):** `GET /api/public/v1/current`
    (now playing — title, synopsis, total/elapsed/remaining time),
    `GET /api/public/v1/queue` (ordered queue with predicted start times), and
    `GET /api/public/v1/events` (upcoming enabled scheduled playlists).
  - **Device management.** `GET/POST/DELETE /user/devices*` (session-cookie) back
    a dashboard list where users name, view, and **revoke** linked devices. Keys
    are stored only as a SHA-256 hash plus a non-secret display prefix; the
    plaintext key is returned exactly once at redemption and never again.
  - **Revoke-on-ban.** Issuing a `ban` through the webqueue admin moderation UI
    now also revokes that user's device keys. A scheduled
    **`device_key_ban_reconcile`** job additionally reconciles key holders
    against kryten-moderator's authoritative ban list (via api-gate,
    case-insensitive) to cover bans issued directly in CyTube or by the
    moderator service. It is seeded to run every 15 minutes by default
    (adjustable/disable-able via the admin job scheduler; deactivate rather than
    delete, as a deleted schedule is re-seeded on startup).
  - **Abuse protection.** Per-user throttling on pad generation and per-IP
    throttling on the redemption endpoint; strict code-format validation.
  - New DB migration **v27** (`device_link_codes`, `device_api_keys`).

## [0.41.0] - 2026-08-24

### Fixed

- **Reserved (immutable / promo-pool) items were leaking into the public
  catalog.** The browse/search/`get_item`/`is_restricted`/tag filters excluded
  reserved items by comparing `catalog.friendly_token` against
  `saved_playlist_items.media_id` — but `media_id` stores the CyTube **manifest
  URL** (e.g. `.../api/v1/media/cytube/<token>.json?format=json`), never the bare
  token, so the `NOT IN` never matched and **every** item in Friday Night /
  Saturday / promo pools stayed visible and pay-queueable. All six filter sites
  now resolve `media_id` (manifest URL *or* legacy bare token) back to a
  friendly_token via the catalog before excluding. This restores the intended
  "reserved items are hidden from browse/search and rejected by pay-to-play"
  behaviour.

### Added

- **Weekend blackout window (hides upcoming-weekend items until they've aired).**
  Items scheduled on an upcoming weekend sheet must not appear in the catalog —
  but only the *next* weekend is ever materialised as an immutable playlist, so
  films on later weekends (or added directly to column F) had nothing hiding
  them. A new `catalog_blackouts` table (migration v26) hides a rehosted item
  from regular users until the end of the **following** weekend, keeping replays
  hidden through that week. Keyed on the bare `friendly_token`.
  - New standalone **`catalog_blackout`** maintenance job scans the workbook's
    current/future weekend sheets (columns **E** and **F**) for dropsugar URLs,
    resolves them to friendly_tokens, and blacks each out. It downloads nothing;
    it reuses the fetchurls SharePoint/local workbook source. Runnable from the
    admin Jobs tab and schedulable via cron.
  - Blacked-out items are hidden from browse, search, `get_item`, pay-to-play,
    and the item detail page for regular users. **Admins** still see them (with
    "Show hidden items" on), visually **dimmed** with a `BLACKOUT` badge, and can
    queue them manually (`/admin/queue/add` bypasses the visibility filters).

## [0.40.4] - 2026-08-21

### Added

- **Keyboard pagination on browse/search pages.** The Left and Right arrow keys
  now navigate to the previous/next page of results. Keys are ignored while
  typing in a field or when a modal is open, and fall through to the browser's
  default behaviour on the first/last page. Backed by a new global
  `keybindings.js` registry (`Keybindings.register`/`unregister`) so future
  shortcuts can be added without re-implementing the "don't steal keys while
  typing" guard.

## [0.40.3] - 2026-08-21

### Fixed

- **Browse/search pagination no longer bounces back to page 1 when a non-default
  duration or sort is active.** Pagination links omitted the `duration` filter
  (and carried a stale `hide_short=0` param), so paging landed on a URL without
  `duration`; the client-side preference-restore then re-applied the saved filter
  via `applyFacets()`, which rebuilds the URL without `page` — sending the user
  to page 1. Links now carry `duration`, and `restorePreferences()` skips any URL
  that already has a `page` param so explicit pagination is never hijacked.

## [0.40.2] - 2026-08-21

### Changed

- **Admin re-enrich returns `400` instead of `500` on an invalid job request.**
  Both the `/edit` and `/re-enrich` routes now catch `ValueError` from
  `catalog_enrich` param validation and surface it as `400 Bad Request` rather
  than letting it become an unhandled 500 (defense against future
  steps-schema drift).

## [0.40.1] - 2026-08-21

### Fixed

- **Admin catalog edit/re-enrich no longer 500s.** The re-enrich trigger sent
  `steps="classify,meta,art,tags"`, a combo that is no longer in the
  `catalog_enrich` schema (it now includes the `identify` step), so
  `validate_params` raised `ValueError` → 500 on every edit with “Re-enrich after
  save” enabled. Both the `/edit` and `/re-enrich` routes now send the valid
  `classify,identify,meta,art,tags` combo, so an edited `imdb_tt` /
  `override_artwork_tt_id` / `lookup_title` is re-resolved before meta/art.

## [0.40.0] - 2026-08-21

### Added

- **Artwork-only IMDb `tt#` override (`override_artwork_tt_id`).** A new,
  non-unique catalog column that decouples poster selection from identity. When
  set on an item, the `art` enrichment step resolves the poster from this `tt#`
  (via `search_by_imdb_id`) instead of `imdb_tt`/`tmdb_id`/title, and bypasses the
  cached `poster_url` so the new art applies on the next `art` run. It is read
  **only** by the art step — identity resolution, `imdb_tt` promotion, and metadata
  ignore it — so hosted/riffed versions can be pointed at the correct (or official
  riffed) poster without any risk of being misidentified as the uncut film.
  Exposed as an “Artwork tt Override” field in the admin edit dialog; edits are
  audit-logged. DB migration **v25** adds the column (additive, `NULL` = no change).

### Fixed

- **Admin catalog edit no longer 500s on a duplicate IMDb `tt#`.** Assigning an
  `imdb_tt` already held by another item now returns `409 Conflict` naming the
  conflicting item (title + friendly_token) instead of letting the
  `catalog.imdb_tt` UNIQUE index raise an unhandled `IntegrityError`. A defensive
  `IntegrityError`→409 guard also covers the write race after the pre-check.

## [0.39.0] - 2026-08-20

### Added

- **Local TMDB index + identity-first enrichment.** A standalone, rebuildable
  SQLite index (`tmdb_index_path`, separate from `webqueue.db`) is built from the
  TMDB daily ID-export dumps via the new `tmdb_index_refresh` job, and an offline
  resolver (`TMDBLocalIndex.resolve`) maps titles — including original-language
  titles — to a `tmdb_id` with no network call.
- **New `identify` enrichment step** (runs after `classify`) resolves each item to
  a stable `tmdb_id` + IMDb `tt#` via an accuracy-first waterfall: admin `tt#` →
  IMDb `tt#` scraped from the item description/source URL (the primary fix for
  YouTube full-movie rips) → original-language title → English title → API search.
  Resolved identities are **auto-promoted** to `catalog.imdb_tt` on authoritative
  or exact/high-confidence hits (guarded by the v23 unique index) with an
  `item_edit_log` audit entry recording the resolution source.
- **Identity-first art & metadata.** The `art` and `meta` steps now fetch by cached
  `imdb_tt`/`tmdb_id` and skip fuzzy title search when identity is known — fixing
  wrong posters on hosted/ambiguously-titled films.
- **`tmdb_coverage_report` job** summarising which catalog items are identified and
  why the rest are not (a cleanup worklist).
- Config keys `tmdb_index_path` and `tmdb_index_source_dir`.

### Changed

- DB migration **v24** adds `last_identify_at`, `identify_source`, and
  `identify_reason` to `item_enrichment_state`. Existing items are re-identified
  only on a `force` enrichment run.

## [0.38.28] - 2026-08-20

### Fixed

- **Playlist-rotation tests exercised the wrong data shape.** The
  `_make_mutable_playlist` test helper (and the immutable/promo rotation cases)
  stored `saved_playlist_items.media_id` as the bare `friendly_token`, but every
  production write path stores the full **manifest URL**. Since 0.38.21,
  `rotate_playlist_item_to_bottom()` resolves `friendly_token → manifest_url`
  before querying, so the token-keyed test rows never matched and four rotation
  tests failed (while three "noop" tests passed for the wrong reason). Tests now
  seed items with manifest URLs, matching production, and assert on manifest
  URLs. No production code change — rotation has been correct since 0.38.21.

## [0.38.27] - 2026-08-20

### Fixed

- **Edit modal** uses site CSS variables throughout (supports light and dark themes).
  The old inline `<style>` block with hardcoded hex colors has been removed.
- **IMDB tt field** now appears in the edit modal (Core Metadata section) with client-side
  format validation and a helper note explaining its effect on enrichment.

## [0.38.26] - 2026-08-20

### Added

- **Canonical IMDB tt identifier for catalog items.** Admins can set an IMDB
  `tt<xxxxxxx>` number on any catalog item via `PATCH /admin/catalog/{token}/imdb-tt`
  or the `/edit` endpoint. When set, the meta enrichment step bypasses fuzzy
  title matching and performs a direct IMDB-keyed lookup against both TMDB
  (`/find/{id}?external_source=imdb_id`) and OMDB (`?i={id}`), giving reliable
  results for titles that are hard to match by name alone.  The field is stored
  in the `catalog` table (`imdb_tt TEXT`, sparse unique index), flows through
  `ItemClassification.imdb_tt`, and is surfaced in item-data and audit-log
  responses.  Backfilling existing items is left for a future task.
  DB migration: v23.

## [0.38.25] - 2026-08-20

### Changed

- **"Clear played" button is now disabled when an item is not within the
  active played timeout window.** Admins can now instantly see which items are
  currently hidden from regular users (button enabled = item is hidden; button
  grayed out = no active timeout). The button tooltip reflects the current state.
  `browse()` and `search()` now include a `played_at` column (most recent
  completion timestamp) so no extra queries are needed.

## [0.38.24] - 2026-08-20

### Fixed

- **Search 500 errors on certain terms.** The FTS5 index in the production
  database was corrupted, causing `sqlite3.DatabaseError: database disk image is
  malformed` for queries whose index pages were affected (e.g. "halloween",
  "maniac", "nightmare"). The FTS index was rebuilt in-place on the server.
  The search route now catches `sqlite3.DatabaseError` and returns a 503 with
  a user-friendly "Search is temporarily unavailable" message instead of a raw
  500 crash, so any future FTS corruption degrades gracefully.

## [0.38.23] - 2026-08-20

### Fixed

- **Admin fetch queue display.** Job history "Detail" column now shows readable
  summaries for fetch queue jobs ("Queued 3 URLs", "1 done · 2 failed", progress
  hostname) instead of blank or raw JSON. The detail modal renders a clean URL
  list for add jobs and a ✅/⚠️/❌ summary for drain jobs. A **Download Queue**
  section is now visible in the Jobs tab, showing all items with status icons,
  error messages inline under failed items, and a × button to remove finished
  entries. Refreshes automatically every 5 seconds with the job list.

## [0.38.22] - 2026-08-19

### Added

- **Persistent fetch queue.** Two new admin jobs replace the need to babysit
  single-URL downloads: **Fetch Queue — Add URL(s)** accepts a multi-line
  textarea of URLs (one per line), enqueues each as a separate item, then
  automatically starts the drain if it is not already running. **Fetch Queue —
  Process** is a single-flight drain worker that claims items one at a time,
  runs the yt-dlp download + MediaCMS upload, marks each done or failed, and
  loops until the queue is empty. URLs can be added at any time — new items are
  picked up on the drain's next iteration. The original **Fetch (download →
  MediaCMS)** job is unchanged for immediate one-shot downloads. DB migration
  v22 adds the `fetch_queue` table (url, quality, max_videos, add_to_playlist,
  status, timestamps, result/error).

## [0.38.21] - 2026-08-19

### Fixed

- **Playlist rotation never fired.** `CompletionRecorder._finalize()` passed the
  `friendly_token` (short code) to `rotate_playlist_item_to_bottom()`, but
  `saved_playlist_items.media_id` stores the full manifest URL. The lookup
  always returned zero rows, so played items silently stayed at the top.
  `rotate_playlist_item_to_bottom()` now resolves a `friendly_token` →
  `manifest_url` via a catalog lookup before querying the playlist table.

- **Queue lock gap during fallback loading.** `set_active_schedule()` (which
  starts the immutable-event pay-to-play lock) was called only after all
  fallback items were appended to the queue. For large fallback playlists this
  left a gap of up to ~90 s where the pre-fire lock had expired but the event
  lock had not yet started, allowing pay-to-play submissions during loading.
  `set_active_schedule()` is now called immediately after the event items are
  loaded (and `last_item_uid`/`last_item_media_id` are known), before the
  fallback items loop.

## [0.38.20] - 2026-08-19

### Fixed

- **YouTube download ENOENT on upload.** `download_video()` was using an
  unfiltered `glob(f"{safe_filename}.*")` to locate the output file after
  `yt-dlp` finished. `.fNNN.ext` format fragments (video/audio-only streams)
  and `.part` partial-download files both sort before the final `.mp4`
  alphabetically, so `downloaded_files[0]` would pick them. Since
  `_cleanup_temp_fragments` immediately deletes fragments and partials, the
  upload call received a path to a file that no longer existed, raising
  `[Errno 2] No such file or directory`. The glob now filters out any candidate
  whose name contains `.part` or matches `.fNNN.` (format-ID pattern). If
  no final merged file is found after a nominally successful `yt-dlp` run, a
  descriptive exception is raised so the retry loop handles it correctly.

## [0.38.19] - 2026-08-17

### Changed

- **Removed category display from item detail view.** Categories are now hidden
  on item detail pages to match the browse/search interface where the category
  facet dropdown was previously removed. The category display is commented out
  and can be easily restored if needed.

## [0.38.18] - 2026-08-17

### Added

- **Admin action buttons in My List view.** Admins (rank ≥ 3) now have access
  to Edit, Re-enrich, and View in MediaCMS buttons on My List cards, matching
  the functionality available in catalog browse and detail views. Non-admin users
  continue to see only Queue and My List buttons.

## [0.38.17] - 2026-08-17

### Changed

- **Improved MediaCMS link button consistency and placement.** Standardized the
  button label to "View in MediaCMS" across both browse cards and detail pages.
  Moved the button to appear with other non-destructive admin actions (after Edit,
  before Hide/Delete). Added centered text alignment for visual consistency with
  other action buttons.

## [0.38.16] - 2026-08-17

### Fixed

- **Duration range filters now apply upper bounds correctly.** The browse and
  browse_count methods were using the old `_duration_filter` function which only
  applied minimum duration, completely ignoring the `max_duration_sec` parameter.
  They now use `_duration_range_filter` like the search methods, so filters like
  "10-60 min", "10-45 min", and "10-30 min" properly exclude items longer than
  the upper bound.

## [0.38.15] - 2026-08-17

### Fixed

- **Tag list now respects active duration filter.** Tags are only shown if they have
  > 2 items matching the current duration filter. For example, with "10+ min" selected,
  a tag with 3 total items but only 1 item ≥10min will not appear in the dropdown.
  This prevents noise tags from appearing when they have insufficient relevant content.

## [0.38.14] - 2026-08-17

### Changed

- **Replaced "Hide <10 min" checkbox with Duration filter dropdown.** Browse/search
  now offers granular duration filtering: All durations, 10+ min (default), 1+ hour,
  2+ hours, 10-60 min, 10-45 min, 10-30 min, and < 10 min. Backend supports both
  minimum and maximum duration filters. Default remains "10+ min" (matches old
  checkbox behavior). JavaScript restores saved duration preference from localStorage.

## [0.38.13] - 2026-08-17

### Changed

- **Removed Categories facet from catalog browse UI.** Category dropdown is
  temporarily hidden from the browse/search interface. Backend category
  filtering still works via URL params. The filter control bar now shows only
  Tags, Sort, and Hide <10 min.

### Added

- **Admin CMS link buttons on catalog pages.** Browse results cards and item
  detail pages now show a "📺 CMS" / "📺 Open in CMS" button (admins only) that
  opens the item's MediaCMS view page in a new tab.

### Fixed

- **Tag facet cleanup.** Added `Commercials`, `channelzpromo`, `promo`,
  `commercial`, `donotplay`, `hidden`, `hide`, and `Halifax` to the hidden tag
  list. Tags with 2 or fewer items are now filtered out of the tag dropdown.

## [0.38.12] - 2026-08-16

### Fixed

- **Edit modal always loaded data for the first item on the page.** The
  `openEditModal` function used `document.querySelector()` to scrape title,
  description, and duration from the DOM, which always returned the first
  matching element regardless of which item's Edit button was clicked. Fixed by
  adding a new `GET /admin/catalog/{token}/data` endpoint that returns item +
  enrichment state as JSON, and rewriting `openEditModal` to fetch from that
  endpoint instead of DOM scraping. The modal now correctly loads the clicked
  item's data.

## [0.38.11] - 2026-08-16

### Fixed

- **Per-item enrichment failed with "Pipeline steps must be one of ...".** Both
  the "Re-run Enrichment" button and "Re-enrich after save" switch were passing
  `"steps": "classify,title,meta,art,tags"`, but that combo is not in the
  `catalog_enrich` schema's allowed enum values. Changed both callsites to use
  `"classify,meta,art,tags"` (the "Enrichment only" preset), which runs the
  full classify → metadata → art → tags pipeline without the sync step.

## [0.38.10] - 2026-08-16

### Fixed

- **Per-item enrichment triggers crashed with "no attribute 'run_job'".** The
  "Re-run Enrichment" button and the "Re-enrich after save" switch in the item
  edit dialog both called `job_manager.run_job()`, but the method is named
  `run()`. Both calls now use the correct method name.

## [0.38.9] - 2026-08-16

### Changed

- **Removed superseded jobs from the admin jobs list.** The unified **Catalog
  Enrichment Pipeline** (`catalog_enrich`) now covers what the standalone
  **Catalog Sync**, **Enrich Titles**, **Enrich Movie Metadata**, and **Enrich
  TV Metadata** jobs did, so those four are no longer registered in the admin UI.
  The underlying task functions remain available to the pipeline; catalog sync is
  still driven by the startup loop and the queue-management "Sync Now" button.

### Fixed

- **Jobs-list "last run" line was mis-spaced.** `.job-last-run` is a flex
  container, so the whitespace text nodes around the status badge collapsed,
  jamming the status against the timestamp. The label is now capitalized
  (`Last Run:`) and a flex `gap` restores the spaces after the colon and between
  the status and the date.

## [0.38.8] - 2026-08-16

### Fixed

- **Deleting an item from the browse/search view dropped your active search.**
  The delete button always redirected to the base `/catalog/browse`, discarding
  any query/filter/sort/page params. `deleteItem` now takes a post-delete
  behavior: the browse and search views (both rendered from `browse.html`, whose
  state lives in the URL) reload in place to preserve the active search, while
  the item detail view still redirects to the catalog (its page no longer
  exists).

## [0.38.7] - 2026-08-16

### Fixed

- **Deleting a catalog item 500'd (`no such column: id`).** `delete_catalog_item`
  queried `catalog.id` and `catalog_tags/categories/people.item_id`, but the
  schema keys every catalog table on `friendly_token` (the `catalog` primary key)
  — there is no `id`/`item_id` column, so the delete failed for every item on
  every database, *after* the MediaCMS item had already been removed. The method
  now deletes by `friendly_token`: it removes the FTS row and the (non-cascaded)
  people/studio associations explicitly, then deletes the catalog row, letting
  `ON DELETE CASCADE` clear `catalog_tags`/`catalog_categories`.

## [0.38.6] - 2026-08-16

### Fixed

- **Disabling promos in the admin panel 500'd and had no effect.** Under the
  hardened systemd unit (`ProtectSystem=strict`), `/etc/kryten-webqueue` was not
  in `ReadWritePaths`, so `Config.save()`'s atomic temp-file write failed with
  `OSError: [Errno 30] Read-only file system`. The promo config `PUT` only caught
  `RuntimeError`, so it surfaced as a 500 — and because the exception fired
  *before* `PromoDirector.update_config()`, the running director kept its old
  settings while the in-memory config had already been mutated. The panel showed
  promos disabled while they kept inserting. Fixes:
  - `deploy/kryten-webqueue.service` now lists `/etc/kryten-webqueue` in
    `ReadWritePaths` so config edits persist. **Deploy note:** existing hosts must
    reinstall the unit (`sudo cp`/`systemctl daemon-reload`) for the change to
    apply.
  - The promo config `PUT` now catches `OSError` as well and, on any persist
    failure, rolls the in-memory config back so the GET view and the live director
    stay consistent instead of silently diverging.
- **Promos leaked into non-preemptable scheduled events.** The production
  `active_schedule` table was missing the `last_item_media_id` column (migration
  drift: `_migrations` recorded the version but the `ALTER` never landed). Every
  schedule fire therefore threw at `set_active_schedule`, so the event-lock row
  was never written, `is_event_lock_active()` returned `False`, and the promo
  director inserted promos during a non-preemptable event. `run_migrations` now
  reconciles the `active_schedule` event-lock columns (`last_item_uid`,
  `lock_disabled`, `last_item_media_id`) idempotently on startup — a no-op on
  healthy databases, a self-repair on drifted ones.

## [0.38.5] - 2026-08-16

### Fixed

- **Weekend workbook window rolled forward a weekend too early.** The
  `fetchurls` job's `upcoming_weekend_sheet` used `today + ((4 - weekday) % 7)`,
  which pushed Saturday and Sunday runs to *next* week's Friday — so a Sunday run
  overwrote the in-progress weekend's playlists (e.g. `8.14-8.15`) with the next
  sheet (`8.21-8.22`). Dropped the `% 7` so `friday = today + (4 - weekday)`:
  Mon–Fri target the coming Friday, and Sat/Sun stay on the current weekend's
  Friday. The window now rolls forward on **Monday** instead of Saturday.

## [0.38.4] - 2026-08-15

### Changed

- **Admin job action buttons now sit in fixed, aligned columns.** The action rail
  is a fixed three-column grid: Run/Begin (col 1), edit-schedule (col 2, empty
  placeholder when no schedule exists), and a toggling add/delete-schedule button
  (col 3). Buttons line up across every row regardless of schedule state. Dropped
  the trailing ellipsis from the "Begin"/"Running" labels for a more uniform look,
  and the delete-schedule button now uses the standard `btn-danger` style instead
  of an inline (and mis-named) color variable.

## [0.38.3] - 2026-08-15

### Changed

- **Reverted to sans-serif everywhere.** The 0.38.0 serif experiment (Georgia for
  body and headings) was reverted; `--font-body` and `--font-heading` now use the
  same Inter sans stack as the rest of the UI.
- **Restored the colored light-mode pills.** The 0.38.0 light-mode "contrast"
  overrides that flattened every `.np-chip-*` to solid amber were removed, bringing
  back the mint-green people and peach tag pills in light mode. All pills keep their
  colored translucent styles in both themes.
- **Pill-shaped badges.** `.qi-badge` and `.job-badge` were rounded from 3px to full
  999px pills to match the catalog/queue chips.

### Fixed

- **Login title now centers.** The Channel-Z Unicode title rendered at the default
  h1 size overflowed the 400px auth container (with `white-space: nowrap`), so it
  could not center. It now uses a clamped `font-size` that fits and centers.
- **Admin jobs list is a real aligned grid.** Previously each row was its own grid,
  so the status/last-run/action columns never lined up. `.jobs-list` is now the
  shared grid and rows use `display: contents`, so buttons and timestamps align in
  columns across every row. Job badges are more visible and the last-run timestamp
  is larger (0.75rem -> 0.9rem).

## [0.38.2] - 2026-08-15

### Fixed

- **Login 500 / `TemplateRuntimeError: No filter named 'escapejs'`.** The Delete
  Permanently buttons added in 0.38.0 used `{{ item.title | escapejs }}`, but
  `escapejs` is a Django filter and does not exist in Jinja2, so every render of
  `catalog/browse.html` and `catalog/item_detail.html` raised a 500 — including the
  post-login redirect to `/catalog/browse`. The title is now passed via
  HTML-autoescaped `data-token`/`data-title` attributes and read in JS through
  `this.dataset`, which is both correct for Jinja2 and XSS-safe.

## [0.38.1] - 2026-08-15

### Fixed

- **v0.38.0 shipped without its feature code.** The 0.38.0 release commit staged
  only the version bump and `CHANGELOG.md`; the eleven modified template, CSS, JS,
  and route files were left uncommitted in the working tree, so the published build
  contained the new version string but none of the visual/UX changes. This release
  commits and ships the actual implementation described under 0.38.0 below.

## [0.38.0] - 2026-08-15

### Added

- **Delete Permanently feature** for admins. Catalog items can now be permanently
  deleted from both the local database and MediaCMS via a 🗑️ Delete button on
  browse cards and item detail pages (admin-only). The deletion requires explicit
  confirmation with a "CANNOT be undone" warning, removes the item from all
  catalog tables (tags, categories, people, main catalog) in proper FK order, and
  logs the action with admin username and item title for audit trail. The MediaCMS
  deletion is idempotent (404 treated as success) to handle edge cases gracefully.

- **Clickable queue items.** Queue items (both in the main queue list and the
  Now Playing card) now link to their catalog detail pages. Clicking a queue item's
  title or cover art navigates to `/catalog/item/{friendly_token}` for quick access
  to full metadata, tags, and queueing options. Links are conditionally rendered
  only when `friendly_token` exists (graceful degradation for non-catalog items).

### Changed

- **Typography system overhaul.** Established a consistent three-font hierarchy:
  Georgia serif (body text and headings), Inter sans-serif with weights 400/500/600/700
  (UI elements, navigation, buttons), and Consolas monospace (logs, code). Headings
  now use font-weight 600-700 for proper visual hierarchy, nav links are semi-bold
  (600) with an animated underline on hover, and the navbar displays the Channel-Z
  Unicode logo (🟩🟨🟧🟥Channel-Z🟥🟧🟨🟩).

- **Admin jobs grid layout.** The admin dashboard jobs panel now uses CSS Grid
  instead of flexbox, with properly aligned columns (`minmax(0, 1fr)` for text
  columns to prevent overflow). Job names, statuses, and actions stay aligned
  across rows for improved readability.

- **Size increases for readability.** Job badges and queue item badges increased
  to 0.85rem, queue item titles to 1rem, now-playing descriptions to 0.95rem, and
  metadata chips to 0.9rem. The Back link on detail pages is now styled as a
  simple text link (`.back-link` utility class) rather than a button.

- **Light mode contrast improvements.** Pills and badges in light mode now use
  explicit high-contrast color overrides (solid backgrounds with proper text colors)
  to meet WCAG AA accessibility standards. Race page pills also received light mode
  overrides with solid backgrounds.

- **Login page polish.** The login page now displays the Channel-Z Unicode logo as
  the title (Georgia serif, bold), enhanced instructional text sizing (1.1rem,
  semi-bold), smart button states (disabled until input has content), Enter key
  submission on both username and OTP fields, and auto-focus on the OTP input after
  code delivery.

## [0.37.0] - 2026-08-14

### Added

- **Admin manual item editor.** Admins can now directly edit catalog item metadata
  via an "Edit" button on catalog tiles and detail pages. The modal editor allows
  editing both core metadata (title, description, duration) and advanced enrichment
  state (content_type, lookup fields, hosted show, TV episode details). Edits can
  optionally sync back to MediaCMS and trigger re-enrichment. All changes are logged
  to an audit trail (`item_edit_log` table) tracking who edited what and when. This
  complements the existing re-enrich button for cases where auto-enrichment cannot
  fix problematic metadata.

## [0.36.7] - 2026-08-14

### Fixed

- **`force` now re-derives classification from the raw title.** The enrichment
  pipeline cached `content_type`/`lookup_title` from the first classify run and
  reused them on every subsequent run — so classify-logic improvements (e.g. the
  new dub/sub and YouTube-pipe title cleaning) never reached already-classified
  items even under `force`. A forced run now bypasses the cache and recomputes
  the classification, so title/lookup fixes take effect on re-enrichment.

## [0.36.6] - 2026-08-14

### Fixed

- **`(Dubbed)` / `(Subbed)` markers no longer break art lookup.** `(dubbed)` is
  stripped from both the display title and the search query (dubbed is the
  default). `(subbed)`/`(subs)`/`(subtitles)` stay in the display title but are
  omitted from the metadata/art search.
- **YouTube “full movie” pipe titles are cleaned properly.** Detection now matches
  non-adjacent variants like “Full **Horror** Movie”, the title is taken from the
  first segment before the pipe, and the year is extracted from the whole string
  (it often trails after the last pipe, e.g. “… | Larry Bucha (1961)”). Both the
  search query and the display title use this cleanup consistently (previously the
  display title was never tidied for pipe uploads).

## [0.36.5] - 2026-08-14

### Changed

- **Tags step no longer reads every item.** With `mediacms_manage_all_media` set,
  the tags step now issues a single idempotent `add_tags` POST per item (the
  server skips tags already present) instead of a per-item `GET` to read current
  tags/owner. The redundant per-item reverse-sync `GET` was also removed — catalog
  sync already mirrors CMS tags in bulk via `/api/v1/media_facets`. Stock-CMS
  (owner-scoped) deployments still do the ownership `GET` on the fallback path.

## [0.36.4] - 2026-08-14

### Changed

- **Catalog sync pulls tags/categories in bulk.** Instead of one
  `GET /api/v1/media/{token}` per item (10k+ requests, ~30+ min), sync now
  prefetches every item's facets from a new `GET /api/v1/media_facets` endpoint
  in a handful of paginated calls (~35s for the full catalog). Falls back to the
  per-item detail endpoint automatically when the bulk endpoint is unavailable
  (stock MediaCMS). See `scripts/patch_mediacms_bulk_facets.py` for the CMS-side
  endpoint.

## [0.36.3] - 2026-08-14

### Added

- **`mediacms_manage_all_media` config flag.** When set (paired with a CMS whose
  `bulk_actions` is patched to let managers/superusers tag any media), the tags
  step pushes derived genre/MPAA/hosted tags to CMS for every item, not just
  media the API user owns. Defaults to `false` (owner-only, safe).

### Changed

- **MPAA rating tags are now alphanumeric** (`mpaar`, `mpaapg13`, …) to match
  MediaCMS's `Tag.save()` normalization (which strips non-alphanumerics), so tags
  round-trip cleanly between the local catalog and CMS without creating hyphenated
  duplicates on reverse-sync.

## [0.36.2] - 2026-08-14

### Fixed

- **Stop flooding MediaCMS with futile tag-push 400s.** The tags step attempted
  `POST /media/user/bulk_actions` (`add_tags`) for every enriched item, but that
  endpoint filters `Media.objects.filter(user=request.user, ...)` with no manager
  or superuser bypass, so pushes against media owned by other users always return
  400 "No matching media found". The step now looks up the API token's username
  once via `/whoami` and only attempts the CMS push for media that user actually
  owns. Local `catalog_tags` remains the source of truth for derived
  genre/MPAA/hosted tags, so tags still display regardless.

## [0.36.1] - 2026-08-14

### Fixed

- **Tags now appear on item detail pages.** The tags enrichment step pushed tags to
  MediaCMS via `PUT /media/{token}`, but that endpoint only accepts title/description
  and silently ignores a `tags` field — so tags never landed in CMS and thus never
  reverse-synced into the local catalog. Tag pushes now use the correct
  `POST /media/user/bulk_actions` (`action: add_tags`) endpoint, and computed
  genre/MPAA/hosted-show tags are also written directly to the local `catalog_tags`
  table so they display regardless of CMS write success.
- **Person and Studio facet links now work.** Clicking a person or studio chip on an
  item detail page dropped the filter and landed on the unfiltered browse page whenever
  the user had a saved sort or hide-short preference: the `applyFacets()` redirect
  rebuilt the URL from the dropdowns only and discarded the `person`/`studio` query
  params. It now preserves them.

## [0.36.0] - 2026-08-14

### Added

- **New hosted movie shows.** Added support for "13 Nights of Elvira", "JBB" (shorthand
  for Joe Bob Briggs), and "TLDI" (shorthand for The Last Drive-In).
- **Hosted movie title formatting.** Hosted movies now display as "Movie Title (YYYY) - Show Name"
  (e.g., "Friday the 13th (1980) - Svengoolie"), ensuring year is always in parentheses
  and show name is appended as a suffix.
- **Collapsible cast & crew in descriptions.** When person/role/studio data exists, the
  "Cast & Crew" section in item descriptions is now collapsed by default to avoid
  duplication. Users can expand it with a single click.
- **Improved YouTube title cleanup.** Enhanced detection of YouTube imports with pipe
  characters and "full movie" patterns (e.g., "Title | Full Movie HD | Description"),
  extracting the clean title before the first pipe.
- **Distinct tag styling.** Tags now display with orange/accent color borders to
  differentiate them from categories (purple) and persons/studios (green/gold).

### Fixed

- **Better Monstervision title extraction.** Monstervision titles like "Monstervision 01
  Friday the 13th Part 1" now extract to clean movie titles with proper database lookups.

## [0.35.9] - 2026-08-14

### Fixed

- **Missing database column for categories step.** Added `last_categories_at` column
  to `item_enrichment_state` table (migration v20) to support the categories enrichment
  step. This fixes `OperationalError: no such column: e.last_categories_at` that blocked
  enrichment jobs when the categories step was included.

## [0.35.8] - 2026-08-14

### Fixed

- **TV show poster art preservation.** Fixed art enrichment step to use TV show
  searches instead of movie searches for TV episodes. Previously, searching for
  "The X-Files" as a movie would find the 1998 X-Files movie poster instead of
  the TV series poster, causing ~90% of TV show posters to be replaced with
  incorrect movie posters or wiped out entirely. Now uses `search_tv_show()` for
  TV content to get the correct series poster art.
- **Deleted items removed from catalog.** Catalog sync now tracks and removes
  items that have been deleted from MediaCMS. Items with `synced_at` timestamps
  older than the sync start time are identified as deleted and removed from the
  catalog along with their category, tag, people, and studio associations.

### Added

- **TMDBProvider.search_tv_show() and OMDBProvider.search_tv_show().** New methods
  to search for TV series and return show posters (for use with TV episode items).

## [0.35.7] - 2026-08-14

### Added

- **INFO-level logging for enrichment pipeline.** The catalog enrichment pipeline
  now logs INFO-level messages when starting, processing each step, and completing,
  including counts of items found, processed, changed, skipped, and any errors.
  Makes it much easier to monitor and debug enrichment job progress.

## [0.35.6] - 2026-08-14

### Fixed

- **Better error messages for deleted media items.** When attempting to queue
  an item that no longer exists in MediaCMS (has been deleted), users now see
  "Item no longer available (media may have been deleted)" instead of the
  generic httpx error message "Expected HTTP 200 OK, not 500 Internal Server
  Error". Also added specific handling for 404 responses and attempts to
  extract short error messages from CyTube responses.

## [0.35.5] - 2026-08-14

### Fixed

- **SQL binding parameter error in enrichment pipeline.** Fixed `update_catalog`
  method to support partial updates (updating only specific fields like title
  or description without requiring all fields). Previously, the method required
  all catalog fields to be present, causing "You did not supply a value for
  binding parameter" errors when the meta and title enrichment steps attempted
  partial updates. Now builds SQL dynamically based on provided fields.

## [0.35.4] - 2026-08-13

### Fixed

- **JSON decode error handling in enrichment pipeline.** All API calls to TMDB,
  OMDB, and MediaCMS now catch `json.JSONDecodeError` in addition to HTTP errors,
  preventing malformed responses from crashing enrichment jobs.
  - Added error handling to `TMDBProvider` search methods
  - Added error handling to `OMDBProvider` search methods  
  - Added error handling to CMS API calls in meta, title, and tags steps
  - Enhanced `parse_meta_json` logging to capture malformed JSON for debugging

## [0.35.3] - 2026-08-13

### Added

- **Job run detail view.** Every row in the "Recent Job Runs" table now has an
  ℹ button that opens a modal with the full output for that run.
  - **Pipeline enrichment reports** are rendered as a per-step table
    (Processed / Changed / Skipped / Failed) with any per-step error messages
    shown inline beneath their row.
  - **In-progress snapshots** are clearly labelled as such with a ⏳ indicator
    and show the last heartbeat values while the job is still running.
  - **Legacy / other job results** fall back to pretty-printed JSON.
- **Summary column** now understands the `catalog_enrich` report format and
  shows a compact per-step summary (e.g. `classify: 5200✓ · meta: 1500✓ (42s)`).
  An ⏳ prefix marks an in-progress heartbeat.
- Runs table shows 15 rows (up from 10) and marks still-running rows with an
  amber "running…" indicator instead of a blank ended-at cell.

## [0.35.2] - 2026-08-13

### Fixed

- **Job / schedule modals no longer clip off-screen.** The job-runner and
  schedule parameter dialogs could grow taller than the viewport, pushing
  the Cancel/Save/Run buttons below the fold where they were unreachable.

  - `.modal-box` is now a flex column capped at `90vh` with `max-width`
    widened from 420 px to 540 px.
  - All scrollable content is wrapped in a `.modal-body` div that absorbs
    the overflow; the action buttons are pinned at the bottom with a
    separator line and `flex-shrink: 0`, so they are always reachable
    regardless of how many parameters a job defines.

## [0.35.1] - 2026-08-13

### Fixed

- **Catalog Enrich job UX.** The `catalog_enrich` admin job modal was
  unusable — raw comma-separated step names, unexplained "tokens" field.

  - **Steps** is now a dropdown of labelled presets (e.g. *"Full pipeline",
    "Enrichment only", "Art only", "Title cleanup only"*) rather than a
    free-text field requiring knowledge of internal step names.
  - **Specific items** replaces the opaque "Tokens" label. Placeholder text
    and help text explain that these are the short MediaCMS media IDs visible
    in item URLs, and that leaving it blank processes the whole catalog.
  - **All fields** now show help text beneath them (Force re-run, Dry run,
    Item limit, Description quality threshold are all explained).
  - Help text rendering added to `_jobFieldHtml` in `admin.js` — all jobs
    that define a `help` key on their schema fields now display it. A
    `placeholder` key is also honoured on text/number inputs.
  - `.field-help` CSS class added for the muted hint lines.
  - Token parsing accepts comma- or space-separated IDs and ignores `"all"`
    for the default blank case.

## [0.35.0] - 2026-08-13

### Added

- **Unified Catalog Enrichment Pipeline** (`kryten_webqueue/catalog/enrichment/`).
  Consolidates `enrichtitles`, `enrichmeta`, `enrichtv`, and the sync-time art
  resolver into a single `CatalogEnrichmentPipeline` with composable, named steps.

  **Steps:** `sync` → `classify` → `title` → `meta` → `art` → `tags` →
  `categories` (stub, deferred).

  **Key fixes:**
  - Art step uses `classification.lookup_title` (the extracted film title, e.g.
    `"Phantom of the Mall (1989)"`) instead of the raw CMS title (`"Phantom of
    the Mall Svengoolie"`). Svengoolie, MonsterVision, Last Drive-In, Rifftrax,
    and MST3K items can now resolve TMDB posters correctly.
  - Single `HOSTED_SHOW_REGISTRY` replaces three scattered `_HOSTED_PATTERNS`
    lists; hosted-show detection is now authoritative in `classify.py`.
  - Single `normalise.py` replaces five separate title-cleaning implementations.
  - `meta_json` cached in `item_enrichment_state` carries `poster_url` so art
    and meta share one TMDB call (no double lookup).
  - Meta step populates `catalog_people` / `catalog_studios` tables from TMDB
    credits automatically.

  **New job:** `catalog_enrich` — full or partial pipeline; params: `steps`,
  `tokens`, `force`, `dry_run`, `limit`, `min_score`.

  **Backward-compat wrappers:** `enrichtitles`, `enrichmeta`, `enrichtv` now
  delegate to the new pipeline (`steps=classify,title` / `classify,meta`).

  **Re-enrich button** on the item detail admin panel — force-runs all
  enrichment steps for a single item without touching the cron schedule.

  **DB migration v19:** `item_enrichment_state` table — per-item cache of
  classification, TMDB/OMDB result, and per-step timestamps.

## [0.34.16] - 2026-08-13

### Added

- **Cast, crew, and studio facets.** New M-to-many tables (`people`,
  `catalog_people`, `studios`, `catalog_studios` — migration v18) mirror the
  tag model.  Supported roles: `cast`, `director`, `producer`, `writer`.

  - **Item detail page** shows Director, Cast, Producers, Writer, and Studio
    chip groups.  Each chip is a link to `Browse` filtered by that person or
    studio — e.g. clicking James Cameron shows every item he's involved in,
    regardless of role.

  - **Browse and search** accept `person=` and `studio=` query params and
    filter results via `AND friendly_token IN (...)` subqueries (same pattern
    as category/tag).  The active filter is shown as a dismissible banner with
    a **Clear** link.  Filter persists across pagination.

  - **Spec committed** — `docs/SPEC_CATALOG_ENRICHMENT_PIPELINE.md` defines the
    full consolidated enrichment pipeline (Sorties 1–7) that will populate
    these tables automatically.

## [0.34.15] - 2026-08-13

### Fixed

- **Title normalisation at sync time.** The catalog sync now applies two
  cleanups to every title before storing it:

  - **File extensions stripped** (`_strip_extension`): titles like
    `(1973) Godzilla vs. Megalon.mp4` no longer display or search with the
    `.mp4` suffix.  Applies to mp4, mkv, avi, mov, wmv, m4v, webm, flv, ts,
    mpg/mpeg, m2ts, vob, divx, xvid.

  - **Leading year moved to trailing position** (`_normalize_leading_year`):
    titles stored as `(1989) Godzilla vs. Biollante` are rewritten to
    `Godzilla vs. Biollante (1989)` in the database so they display correctly
    and TMDB/OMDB can match them.

  Extension stripping is now also applied *before* `_normalize_leading_year`
  in the TMDB and OMDB search callers, and *after* year-removal inside
  `_clean_title` (so extensions exposed once a trailing year is stripped are
  also removed).  All existing titles will be corrected on the next catalog
  sync.

## [0.34.14] - 2026-08-13

### Added

- **My List (watchlist).** Each user can now save titles to a personal watchlist.
  - **"+ My List" / "✓ My List" toggle button** on every catalog tile (browse,
    search) and on the item detail page.  The button transforms in-place after
    the first click and can be clicked again to remove the item — no page reload.
    State is loaded once on page load via `GET /user/watchlist` and applied
    client-side, so the grid renders at full speed with no per-tile server
    overhead.
  - **My List page** at `/user/my-list` — same catalog-grid layout as browse,
    newest-added first, with Queue and "✓ My List" (remove) buttons per tile.
    Empty-state prompt links back to Browse.  Paginated at 24 per page.
  - **"My List" nav link** in the top navbar (visible only when logged in,
    between Browse and Queue).
  - DB: `user_watchlist` table (migration v17).  Lists are per-username, with a
    `UNIQUE (username, friendly_token)` guard; duplicate adds are silently
    ignored.
  - API: `GET /user/watchlist` (token list), `POST /user/watchlist/{token}`
    (add, 409 if duplicate), `DELETE /user/watchlist/{token}` (remove).

## [0.34.12] - 2026-08-13

### Fixed

- **Search no longer 500s on special characters.** Titles like "C.H.U.D. (1984)"
  were causing SQLite FTS5 parse errors because `(`, `)`, `:`, `"`, and other
  metacharacters have syntactic meaning in FTS5 MATCH queries.  A
  `_sanitize_fts_query()` helper now strips all non-word characters and
  collapses whitespace before the MATCH call so any user-typed query is safe.
  All-punctuation queries ("!!!") return an empty result gracefully rather than
  raising.

### Added

- **Duration filter on browse/search.** Short items (under 10 minutes — music
  videos, trailers, commercials, promos, sketches) are now hidden from the
  catalog by default.  A **"Hide <10 min"** checkbox in the browse/search
  controls lets users reveal them (or switch to showing only short items via
  category/tag).  The preference persists in `localStorage` across sessions.
  - `browse()`, `browse_count()`, `search()`, `search_count()` all accept a
    `min_duration_sec` keyword argument (default `0` = no filter).
  - The `/catalog/browse` and `/catalog/search` page routes expose a
    `hide_short` query parameter (default `1`), which maps `600 s` as the
    minimum duration.

## [0.34.11] - 2026-08-13

### Fixed

- **Cover art now found for many more films.** Three improvements to the search
  strategy in `CoverArtResolver`:

  - **Retry thumbnail-source movies on every sync.** Previously any item with a
    saved `cover_art_path` (including the thumbnail fallback) was never
    re-checked against TMDB/OMDB. Now items with `cover_art_source='thumbnail'`
    and `duration_sec > 1800` (movie-length) are retried on each catalog sync,
    so a title that failed the first time around gets another chance.

  - **Leading-year normalization.** Titles stored as `(1989) Godzilla vs.
    Biollante` are now converted to `Godzilla vs. Biollante (1989)` before
    the first TMDB/OMDB search attempt so the API sees a properly-formatted
    query. (`_normalize_leading_year` helper; applied in `_search_tmdb` and
    `_search_omdb`.)

  - **Smarter `_clean_title`.** Year extraction now prefers a
    parenthesised year over a bare leading year (fixes `1917 (2019)` extracting
    year 2019, not 1917). Added noise-stripping for `(Dubbed)`, `(English)`,
    `(Uncut)` and similar language/edition tags; trailing `Svengoolie`
    attribution; and bare trailing quality markers like `HD`.

## [0.34.10] - 2026-08-13

### Fixed

- **Startup crash.** `app.py` referenced the now-removed `playlist_pass` key in
  the return value of `purge_promo_hide_state()`.

## [0.34.9] - 2026-08-13

### Changed

- **Playlist continuation is now driven by rotation, not pass tracking.**
  Replaced the broken `playlist_item_played` pass-continuation mechanism with
  automatic playlist rotation: when an item plays past the 50% threshold,
  `CompletionRecorder` calls `rotate_playlist_item_to_bottom`, which moves the
  item to the end of every mutable playlist containing it. `fire_schedule` and
  `PlaylistImporter` always load from position 0 — no filtering needed. Mutable
  playlists now naturally advance across preemptions without ever getting stuck.

- **Recently-played hiding simplified.** All played items (episodes, movies,
  everything) now record a `play_completions` time-window row. The `playlist_item_played`
  table is no longer written to; the "release whole collection on last item"
  behaviour is removed. The per-item time-window applies uniformly to all catalog
  items.

- **Admin playlist UI.** "Load Entire List" button removed; "Import to Live"
  always loads the full playlist in current order (which is the rotated order).

### Removed

- `get_playlist_played_media_ids` DB method
- `skip_played` parameter from `PlaylistImporter.import_playlist`
- `?full=1` query parameter from `POST /admin/playlists/{id}/import`
- `by_playlist_pass` key from `GET /admin/catalog/recently-played/debug` response
- `playlist_pass` key from `POST /admin/catalog/{token}/clear-played` response

## [0.34.7] - 2026-08-13

### Fixed

- **Event lock lifts at the correct time (Bug #1).** The scheduled-event
  pay-to-play lock was lifting ~30 minutes late when `last_item_uid` was never
  captured (e.g. a CyTube `queue`-event timeout during bulk add left the field
  `NULL`). With no uid anchor `_maybe_lift_event_lock` returned early and the
  only fallback was the `estimated_end_at + 5 min` time safety net, which fires
  roughly when the *last* item finishes rather than when it *starts*.
  Fix: `fire_schedule` now always records `last_item_media_id` (the manifest
  URL of the last scheduled item) even when the uid is unavailable. The lock
  lift logic now matches on `media_id` first and falls back to `last_item_uid`,
  so pay-to-play reopens as soon as the last scheduled item begins playing
  regardless of whether the uid was captured. DB migration v12 adds the new
  `last_item_media_id TEXT` column to `active_schedule`.

- **Schedule modifications apply immediately (Bug #2).** When a schedule was
  updated via the admin UI, the APScheduler job was re-registered only if
  `fire_at` was present in the request body. The `update_schedule` route now
  always re-registers the job after any modification, and it reads the
  authoritative `fire_at` from the database (not from the request body) to
  avoid stale or mismatched values. If the updated `fire_at` is already in the
  past, the job is not re-armed (preventing an accidental immediate re-fire).

- Cover art downloads for movies: corrected TMDB API parameter from `year` to
  `primary_release_year` in movie search. TV searches already used the correct
  `first_air_date_year` parameter, which is why cover art worked for TV but
  not movies.

## [0.34.4] - 2026-08-12

### Changed

- Full re-theme: both dark and light modes now use a late-1970s palette.
  - **Dark mode**: deep walnut-brown backgrounds (`#1a1208`–`#2f2010`), warm
    cream text (`#f2e8d0`), harvest-gold accent (`#e89610`, 7.4:1 on bg),
    avocado-green success, burnt-orange warning, rust danger.
  - **Light mode**: warm cream surfaces (`#f5edd6`–`#fdf8ec`), dark-chocolate
    text (`#2c1e08`), dark-amber accent (`#8a4e00`, 6:1 on cream), deep
    avocado success, dark-amber warning, dark-rust danger.
- Added `--accent-text` CSS variable (dark in dark mode, cream in light mode)
  so text on accent-colored buttons, badges, and pagination is always
  legible. All hardcoded `color: white` / `color: #333` on tinted backgrounds
  replaced with the appropriate token.

## [0.34.3] - 2026-08-12

### Fixed

- Dark mode: replaced low-contrast purple accent (`#6c5ce7`) with pale orange
  (`#f5a742`, hover `#ffbc5e`) in both the default `:root` and the explicit
  `[data-theme="dark"]` blocks. Light mode accent is unchanged.

## [0.34.2] - 2026-08-12

### Removed

- Job chaining: removed the "Run next" chain feature entirely.
  Removed `_on_job_complete()` from `JobScheduler`, `set_post_run_hook()` and
  `_post_run_hook` from `JobManager`, `run_next_job` from `upsert_job_schedule()`,
  the `run_next_job` field from POST/PUT API bodies, and the "Run next"
  dropdown from the schedule edit modal. The `run_next_job` DB column is
  preserved (unused) for schema compatibility.

## [0.34.1] - 2026-08-12

### Fixed

- `JobScheduler._register()`: bad cron expressions in the DB (e.g. hour=27)
  are now logged at WARNING and skipped rather than raising `ValueError` during
  startup and preventing the service from starting.
- `JobScheduler.upsert()`: validates the cron expression via APScheduler before
  persisting; raises `ValueError` with a clear message so the API route can
  return HTTP 400 instead of saving an unrunnable schedule.
- `/admin/job-schedules` POST and PUT: APScheduler validation errors now surface
  as HTTP 400 with the rejection reason.

## [0.34.0] - 2026-08-11

### Added

- **Played Movies sync** (`fetchurls` job): after resolving weekend URLs, the job
  now idempotently records each movie found (col B = "Movie"/"Movie Event",
  col C = title) to the "Played Movies" worksheet in the same workbook via the
  Graph Excel API. Air dates are written as Excel date serials. Skipped on
  dry-run and local-workbook runs. Result surfaced as `played_movies` in job
  detail.
- **Job schedule persistence** (`job_schedules` table, DB migration v15): new
  `JobScheduler` class persists full-cron (5-field) schedules for any registered
  job. Schedules survive restarts; each job may have one schedule. Chaining:
  when a scheduled run completes, `run_next_job` (from the schedule row) is
  triggered immediately using its own saved params.
- **`/admin/job-schedules` REST API**: CRUD endpoints for job schedules
  (GET list, GET one, POST upsert, PUT update, DELETE).
- **Admin Jobs UI**: schedule buttons (⊕ create / ⏰ edit / × remove) added to
  the right of each job's Run button. Edit modal exposes cron expression, active
  toggle, per-job saved params, and a "Run next" chain dropdown.
- **`motd_posters` job**: standalone job that resolves every movie in the
  upcoming weekend sheet via the OMDB API, downloads poster images to
  `config.motd.poster_dir`, and writes a `<div class="poster-grid">` HTML
  snippet to `config.motd.output_dir`. Poster filenames follow
  `art-YYYY-MM-DD-movieN-nightM.jpg` (night 1=Fri, 2=Sat, 3=Sun). Supports
  all five section types including Sunday. Falls back to a random placeholder
  image when OMDB has no result. Always overwrites (idempotent re-run with
  corrected year in title).
- `MOTDConfig` added to `Config` (`motd.poster_dir`, `motd.poster_base_url`,
  `motd.output_dir`).
- `JobManager.set_post_run_hook()`: registers an async callback invoked after
  every job run (used internally by `JobScheduler` for chain triggering).

## [0.33.11] - 2026-08-11

### Added

- `rehost_emotes` job: permanent HTTP failures (404, 403, 410, etc.) now trigger `remove_emote` on the channel instead of silently failing. Removed emotes are tracked separately, excluded from the after-backup, and listed in a summary log line at the end of the run.
- `ApiGateClient.remove_emote(name)` added.

## [0.33.10] - 2026-08-11

### Fixed

- `rehost_emotes` download: replaced `timeout=60` with `timeout=(10, 30)` so a stalled response body (headers received but no chunks sent — common CDN bot-detection) times out after 30 s per chunk instead of hanging indefinitely. Added `Referer` and `Accept-Language` headers. Promoted retry/error log calls to INFO.

## [0.33.9] - 2026-08-11

### Fixed

- `rehost_emotes` job: per-emote "downloading" log line promoted from DEBUG to INFO so it appears before the download starts, not after.

## [0.33.8] - 2026-08-11

### Added

- `rehost_emotes` job: per-run log file written to `backup_dir/rehost-emotes-{stamp}.log`; INFO-level logging per emote with download timing; failed-emotes summary at completion.

## [0.33.7] - 2026-08-11

### Fixed

- `rehost_emotes` job: polite download backoff (15 → 30 → 60 → 120 s + jitter); permanent 4xx skipped immediately; 429 honours `Retry-After`; removed double-retry via urllib3.
- Removed phantom `source` field from `ApiGateClient.update_emote`; emote objects are `{name, image}` only.

## [0.33.6] - 2026-08-07

### Fixed
- `deploy/kryten-webqueue.service`: updated for pipx deployment — `ExecStart`
  now points to `~/.local/bin/kryten-webqueue`, `WorkingDirectory` set to
  `/home/kryten`, `ProtectHome=false`, and `ReadWritePaths` extended to cover
  `~/.local` (pipx venv) and `~/emote_backups` (rehost job backups).

## [0.33.5] - 2026-08-07

### Fixed
- Ensure console script entry points (`kryten-webqueue`) are present in the
  published wheel so `pipx install kryten-webqueue` exposes the executable.

## [0.33.4] - 2026-08-07

### Added
- `rehost_emotes` job: fetches the current channel emote list, downloads any
  images not yet hosted on `dropsugar.co`, places them in
  `/home/mediacms.io/mediacms/static/emotes/{bare_name}{ext}` with `www-data`
  group ownership, updates each emote URL via api-gate, and saves timestamped
  before/after JSON backups in `~/emote_backups/`. Runnable on demand from
  Admin → Jobs or automatically on a configurable interval (default 24 h).
  New config section `emote_rehost` (see `config.example.json`).
- `ApiGateClient.get_emotes()` and `ApiGateClient.update_emote()` methods.

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [0.33.3] — 2026-08-06

### Fixed

- **yt-dlp JS runtime and remote challenge solver enabled.** Deno 2.9.5 is now installed system-wide on the server (`/usr/local/bin/deno`), resolving the "No supported JavaScript runtime could be found" warning that caused some YouTube formats to be missing. Additionally, `remote_components = ["ejs:github", "ejs:npm"]` is now set in the central `_YoutubeDLWithJSRuntimes` wrapper so yt-dlp can fetch and cache the EJS challenge solver script and NPM package on first use.

## [0.33.3] — 2026-08-06

### Fixed

- **yt-dlp JS runtime and remote challenge solver enabled.** Deno 2.9.5 is now installed system-wide on the server (`/usr/local/bin/deno`), resolving the "No supported JavaScript runtime could be found" warning that caused some YouTube formats to be missing. Additionally, `remote_components = ["ejs:github", "ejs:npm"]` is now set in the central `_YoutubeDLWithJSRuntimes` wrapper so yt-dlp can fetch and cache the EJS challenge solver script and NPM package on first use.

## [0.33.2] — 2026-07-29

### Added

- **Per-user submission quota on feedback and title suggestions.** Each user may now submit at most **2 per day and 6 per week** for feedback *and* (independently) for suggestions. Exceeding either tier returns `429` with a message pointing at the day/week limit. Implemented as a new `QuotaLimiter` (multi-tier sliding window) wired into the two submit endpoints, in addition to the existing short-burst throttle. Search/resolve requests are unaffected.

## [0.33.1] — 2026-07-29

### Changed

- **Applied `black` formatting across the codebase.** Repository-wide `black` pass (default profile) to bring all source and test modules — including the vendored `integrations/cmsutils/*` tools — into a consistent style. No behavioral changes; purely cosmetic.

## [0.33.0] — 2026-07-29

### Added

- **Sunday schedule in the "Fetch URLs (weekend workbook)" job.** `fetchurls` now resolves two additional column-A sections from the weekend workbook: `SUNDAY MORNING` → the **"Sunday Morning"** saved playlist (slug `sunday-morning`), and `SUNDAY AFTERNOON` → the **"Sunday Daytime"** saved playlist (slug `sunday-daytime`). The two new sections join the existing Friday/Saturday sections and are resolved and imported the same way (dropsugar.co validated via HEAD; YouTube/Tubi auto-downloaded and posted to the CMS). The job's `section` parameter gains `sunday-morning` and `sunday-daytime` options (`all` still runs every section). Sunday lives in the existing `M.D-M.D` weekend sheet as extra rows — the worksheet naming scheme is unchanged (first sheet with Sunday rows is `8.7-8.8`).

## [0.32.3] — 2026-07-09

### Fixed

- **Tag/category-classified promos are now also exempt from recently-played hiding.** v0.32.2 only exempted promo-*pool* clips, but most station promos/bumpers (e.g. “CHANNEL Z …”) are classified by hidden category (`Z Channel Promos`) or tag (`channelz`, `bumpers`, …) instead, so they were still being recorded and appeared in the recently-played debug list. `record_play_completion` now skips any item hidden from the public catalog by a promo pool **or** a hidden category/tag. On startup the service self-heals by purging any such rows written by earlier builds (`purge_promo_hide_state`, now covering the tag/category case).

## [0.32.2] — 2026-07-09

### Fixed

- **Promo clips are exempt from recently-played hiding.** Playing a promo-pool clip no longer records any hide state — promos are already excluded from the public catalog and must not be treated like normal mutable/immutable playlist items. `record_play_completion` now skips promo-pool members entirely. A one-time migration (v14) purges any promo hide state recorded before this fix; the same cleanup is also available on-demand via `purge_promo_hide_state()`.

## [0.32.1] — 2026-07-09

### Added

- **Admin controls to test recently-played hiding in situ** without waiting for real playback:
  - `POST /admin/catalog/{token}/mark-played` — simulates a genuine completion via the same `record_play_completion` the poll loop uses, so it also exercises the mutable-playlist pass logic (marking episodes, resetting on the last item).
  - `POST /admin/catalog/{token}/clear-played` — removes an item's completion and playlist-pass rows so it reappears for regular users immediately.
  - `GET /admin/catalog/recently-played/debug` — read-only snapshot of exactly what regular users are not seeing and why (time-window vs mutable-playlist pass).
  - The admin catalog browser gains **Mark played** and **Clear played** buttons per item.

## [0.32.0] — 2026-07-09

### Added

- **Hide recently-played items from the public catalog.** Regular users no longer see a title in browse/search for a configurable window after it has actually finished playing. Admins (rank ≥ 3) always see every title. The window is set by `catalog_recently_played_hide_days` (default `21`; `0` disables).
  - **Based on genuine play-completion, not queue time.** A new `CompletionRecorder` runs in the poll loop and records a completion only when the now-playing pointer advances off an item that played past ~50% of its duration (`play_completions` table). This means an item that was pay-to-queued and then **refunded/removed by an admin before it played never counts as played**, and an early admin *skip* of the currently-playing item doesn't either.
  - **Mutable playlists (TV-show collections) are handled as a unit.** Short (< 1 hour) episodes of a mutable playlist are governed by playlist position instead of the day window: each hides as it plays, and reaching the playlist's **last item** releases the whole collection at once (`playlist_item_played` table). This lets admins append S2/S3 to a show without re-hiding S1 piecemeal or over-playing season 1. Longer items (e.g. a movie) inside a mutable playlist still follow the normal completion + day-window rule.
  - **Firing a mutable playlist skips episodes already played in the current pass.** `fire_schedule` (scheduled or manual "fire now"), including the appended fallback playlist, now omits already-played episodes so a re-fire continues where the pass left off instead of replaying from the start. Once the last item plays the pass resets and the next fire loads the full playlist again. Immutable/promo playlists are unaffected.
  - **Manual "import playlist to live queue" honors the same skip, with an override.** Importing a saved playlist now skips already-played episodes by default (matching automated firing); pass `?full=1` on the import endpoint to force-load the entire list regardless of pass state. Automated use (a playlist attached to a schedule as a fallback) always observes the played/non-played rules. The playlist editor exposes both as **Import to Live** (skip played) and **Load Entire List** (full) buttons.
  - Promos are unaffected — promo/immutable-playlist items are already excluded from the public catalog.

[0.32.0]: https://github.com/grobertson/kryten-webqueue/releases/tag/v0.32.0
[0.32.1]: https://github.com/grobertson/kryten-webqueue/releases/tag/v0.32.1
[0.32.2]: https://github.com/grobertson/kryten-webqueue/releases/tag/v0.32.2
[0.32.3]: https://github.com/grobertson/kryten-webqueue/releases/tag/v0.32.3

## [0.31.0] — 2026-07-04

### Fixed

- **Moderation list "Remove" button now works.** The button was rendered with `onclick="removeModEntry(${JSON.stringify(e.username)})"` — `JSON.stringify` wraps the value in double quotes that immediately terminate the `onclick="…"` attribute, so browsers reported *"unexpected end of input at admin:1:16"* and the function was never called. The button now uses a `data-mod-rm-username` attribute with a delegated `click` listener on the stable `#mod-entries-list` container, consistent with how the "Moderate…" buttons in the Recent Users table work. The existing `confirm()` dialog inside `removeModEntry` is unaffected and will now prompt as intended.

[0.31.0]: https://github.com/grobertson/kryten-webqueue/releases/tag/v0.31.0

## [0.30.0] — 2026-07-04

### Fixed

- **Clean shutdown when a catalog sync (or other job) is in progress.** Previously, shutting the server down while a background job was running caused a cascade of WARNING/ERROR log lines as the database connection and HTTP client were closed underneath the still-running job task. Three changes fix this:
  - `JobManager` gains a `stop()` method that cancels all in-flight task and awaits them.
  - The lifespan shutdown now calls `job_manager.stop()` *before* closing the database, HTTP clients, or any other shared resource, so the cancelled tasks can still record their final status cleanly.
  - Background loop tasks (`bg_tasks`) are now properly awaited after cancellation, preventing "Task exception was never retrieved" warnings.
  - `JobManager._execute` wraps every database write in a defensive `try/except` so that a race between task teardown and resource teardown never produces an unhandled exception or spurious ERROR log.
  - `CatalogSync.sync` adds an explicit `asyncio.CancelledError` handler that logs a clean info message and re-raises (letting `JobManager` record the `cancelled` status), and wraps the error-path `finish_sync_log` calls defensively for the same reason.

[0.30.0]: https://github.com/grobertson/kryten-webqueue/releases/tag/v0.30.0

## [0.29.0] — 2026-07-04

### Changed

- **Admin JavaScript moved to external static files.** All inline `{% block scripts %}` JavaScript has been extracted from the five admin templates into individual per-page files under `static/js/` (`admin.js`, `admin-playlists.js`, `admin-promos.js`, `admin-schedules.js`, `admin-queue-mgmt.js`). Shared utilities `showModal`/`closeModal` and `fmtDur` were promoted to `main.js` (previously only defined per-page). Duplicate `escapeHtml`/`fmtDur`/`showModal`/`closeModal` definitions are removed from per-page files. Each template now references its JS via a single `<script src="/static/js/...">` tag — no functional changes, better cacheability and maintainability.

[0.29.0]: https://github.com/grobertson/kryten-webqueue/releases/tag/v0.29.0

## [0.28.0] — 2026-07-04

### Added

- **Moderation tab on the admin dashboard.** A new "Moderation" tab provides full-coverage access to the kryten-moderator service without leaving the admin panel. Four sections are lazy-loaded on first open:
  - *Service Status* — compact stat grid showing live health, version, uptime, users tracked, bans enforced, and mutes enforced (with a Refresh button).
  - *Moderation List* — filterable table (All / Ban / SMute / Mute) of active entries, showing username, action badge, reason, issuing moderator, and timestamp. Entries can be removed individually (with confirmation); new entries are added via an inline "Add entry…" collapsible form (username, action, optional reason). The logged-in admin's username is recorded as the moderator automatically.
  - *Username Patterns* — table of banned username patterns with regex indicator, action badge, description, and who added them. Patterns can be removed individually; new ones are added via an inline "Add pattern…" form with a regex toggle.
  - *Recent Users* — configurable look-back window (minutes) loads a table of users recently seen in the channel, sorted by last-seen descending. Unmoderated users show a "Moderate…" button that opens a modal to pick an action and optional reason, immediately adding a moderation entry and refreshing both the recent-users and moderation-list tables.
- New `GET|POST|DELETE /admin/moderation/entries[/{username}]`, `GET|POST|DELETE /admin/moderation/patterns[/{pattern}]`, `GET /admin/moderation/recent`, and `GET /admin/moderation/status` proxy endpoints (admin-only); the configured `channel` is resolved server-side so it never needs to be specified in the UI.

### Changed

- **`catalog/db.py` split into `catalog/db/` package.** The monolithic database module has been broken into four focused mixins (`_CatalogMixin`, `_PlaylistsMixin`, `_QueueMixin`, `_FeedbackMixin`) wired together in a single `Database` class. Public API is unchanged.

[0.28.0]: https://github.com/grobertson/kryten-webqueue/releases/tag/v0.28.0

## [0.27.1] — 2026-06-23

### Fixed

- **"Suggest a Title" search row layout.** The Search button is now reliably pinned to the right end of the title input on the same row, instead of overlapping it on wide viewports (seen in Opera/Blink). The input inherited a `width: 100%` that conflicted with its flex sizing; the row now sizes the input with `flex` + `min-width: 0` and gives the button a fixed natural width.
- **Suggestion results now use the full width on wide screens.** The candidate cards were confined to the narrow ~760px form column and stacked into many short rows. The results grid now breaks out of the form column and centers on the viewport (up to 1100px), so wide screens show up to four cards per row; it still collapses to fewer columns (and a single column on mobile) as the viewport narrows, with no horizontal overflow.

[0.27.1]: https://github.com/grobertson/kryten-webqueue/releases/tag/v0.27.1

## [0.27.0] — 2026-06-23

### Added

- **Viewer feedback + "Suggest a Title".** A new **Feedback** page (login required, linked in the nav) lets viewers contribute to Channel-Z in two tabs. *Feedback* is a simple text box — submit and get an instant thank-you. *Suggest a Title* resolves what you type against our movie databases (TMDB + OMDB) and shows the candidate matches so you can confirm the right one; pick a match and it's recorded for the team. A title we can't match is still accepted (stored as **unresolved**), and if we already have it you're told right away with a link to watch it now.
- **Admin triage queues for feedback & suggestions.** Both feeds land in the admin dashboard with the same lightweight workflow: mark entries **read/unread** and **delete** stale ones, with a per-tab unread badge and an "unread only" filter. Suggestion rows show the resolved match (title/year/source), whether we **already have it in the catalog** (with a direct link to the item), or that it's unresolved.

### Changed

- **Admin dashboard is now tabbed**, mirroring the user profile page. The at-a-glance sections (Overview, Jobs, Sync Logs) plus the new Feedback and Suggestions queues are organized into tabs; the Playlists / Schedules / Queue Management / Promos pages remain linked as before.
- **Race odds column is now a fixed width.** The odds/bet-total column on the `/race` view no longer auto-sizes to each entry's bet total, so the lanes (and the track rails) line up cleanly instead of staggering as bets come in.
- **Race view now supports 8 cars.** Added Brown and White lane colours to match the economy's expanded 8-car grid.

[0.27.0]: https://github.com/grobertson/kryten-webqueue/releases/tag/v0.27.0

## [0.26.0] — 2026-06-22

### Changed

- **Race view is now smooth, with cars, drivers, and live commentary.** The economy now ships the whole race as a precomputed timeline (economy 0.13.0), so the `/race` view animates it client-side with `requestAnimationFrame` + interpolation — cars glide continuously and re-sync to the server clock instead of jumping between polls. Visual overhaul: each racer is a little CSS race **car** (cabin + wheels) that drives down a striped track from a colour start-cap to a checkered finish, with the **driver's name** (e.g. *Manuel Transmission*) under its colour, a live **position** column, and bet totals. A **commentary banner** above the field shows play-by-play (start, driver-named lead changes, close-finish, winner call) with the newest line replacing the last. Now shows all **6** cars.
- **Race WebSocket bandwidth cut.** The heavy position timeline is broadcast only once per race; subsequent frames carry just the server `elapsed` re-sync hint (the browser self-animates), so per-tick traffic stays tiny even with many spectators. Late-joiners still receive the full timeline on connect.

[0.26.0]: https://github.com/grobertson/kryten-webqueue/releases/tag/v0.26.0

## [0.25.0] — 2026-06-22

### Added

- **Live web race view at `/race`.** The economy's racing game play-by-play moved off public chat (which flooded the channel) and onto a visual web view anyone can watch — no login required. A new public page animates the race in real time: each racer glides along its lane toward the finish, with live positions, odds, the betting countdown, per-colour bet totals, and a winner banner + payouts when it ends. A background `RacePoller` polls api-gate's `GET /economy/race` adaptively (fast while a race is live, backing off when idle) and pushes frames to spectators over a dedicated public `/ws/race` WebSocket; a newly-opened view is immediately shown a race already in progress. The race WebSocket carries only race frames (no user or queue data), and a “Race” link was added to the nav.

[0.25.0]: https://github.com/grobertson/kryten-webqueue/releases/tag/v0.25.0

## [0.24.0] — 2026-06-21

### Added

- **Live readability preview for the chat-color picker.** The dashboard's chat-color editor now previews the chosen color exactly as it renders in chat — a sample chat line (gray timestamp, username, message) on the near-black chat background (`#111`) — and scores it as you pick, mirroring kryten-economy's server-side guard (combined APCA lightness contrast × red-chroma penalty). A contrast badge reports **ok / warn / reject**: colors that fail the readability threshold (very dark colors and harsh pure reds) show a **reject** badge and the **Save button is disabled**, so users can't buy a color the server would refuse; borderline colors get a non-blocking **warn**. The thresholds (`reject < 30`, `warn < 40`) and background match the economy service so the dashboard and server always agree.

[0.24.0]: https://github.com/grobertson/kryten-webqueue/releases/tag/v0.24.0

## [0.23.1] — 2026-06-21

### Changed

- **Release CI hardening (no runtime changes).** PyPI publishing was moved out of a reusable workflow into a top-level one. PyPI Trusted Publishing matches the OIDC `job_workflow_ref` claim — the filename of the workflow containing the running job — against the configured publisher (`python-publish.yml`); invoking that workflow via a reusable `uses:` call is unsupported by PyPI and raised a "workflow misconfiguration" warning. `python-publish.yml` now triggers via `workflow_run` after `release.yml` completes (keeping it top-level so the publisher filename stays `python-publish.yml`), and `release.yml` no longer calls it reusably. All GitHub Actions were bumped off the deprecated Node 20 runtime: `actions/checkout@v7`, `actions/setup-python@v6`, `actions/upload-artifact@v7`, `actions/download-artifact@v8`, and `astral-sh/setup-uv@v8.2.0`.

[0.23.1]: https://github.com/grobertson/kryten-webqueue/releases/tag/v0.23.1

## [0.23.0] — 2026-06-21

### Fixed

- **Scheduled-event pre-fire lock lingered until midnight.** The pay-to-play pre-fire lock lives in `playlist_schedules` and was gated on `fire_at > datetime('now')`. `fire_at` is stored as a raw ISO string with a `T` separator (e.g. `2026-06-21T15:00:00+00:00`, or `…Z` from the admin UI) while SQLite's `datetime('now')` is space-separated, so the two were compared as **strings** — `'T'` sorts after `' '`, keeping the condition true from fire time until the calendar date rolled over. A 15-minute pre-fire lock effectively lasted until midnight, the queue stayed locked with no active-schedule row to show for it, and "Clear Active" couldn't lift it. The lock queries now wrap `fire_at` in `datetime(…)` so the comparison is over normalized timestamps and the lock releases exactly at `fire_at`. `get_next_schedule` shared the same flaw (already-fired events showed as "next" until midnight) and is fixed too.

### Added

- **Clear admin lockout indicator + one-click "End lockout now".** The admin Schedules page now shows a prominent banner whenever pay-to-play is closed — covering the pre-fire window (which has no active-schedule row and was previously invisible until a queue attempt failed) as well as an in-progress immutable event. A new `GET /admin/schedules/lock-status` reports the authoritative state, and `POST /admin/schedules/unlock` now lifts an in-progress event lock **and** every active pre-fire lock in a single action (it previously lifted only one), so one click reliably reopens the queue. Schedules stay armed — a recurring event re-locks on its next firing.

[0.23.0]: https://github.com/grobertson/kryten-webqueue/releases/tag/v0.23.0

## [0.22.0] - 2026-06-19

### Added

- **Shoutout on the Vanity Items tab.** The dashboard's Vanity tab gains a third item — **Shoutout** — alongside Greeting and Chat color, each now with a short call-to-action. Sending a shoutout posts the user's message to public chat (`📢 <user>: …`) via the new `POST /user/vanity/shoutout` route, which proxies the api-gate `POST /economy/vanity/shoutout` endpoint. The message is the user's own input (validated server-side: trimmed, non-empty, max 200 chars); the cost/availability come from the account summary; the username is always taken from the authenticated session.

## [0.21.0] — 2026-06-17

### Changed

- **Catalog sync no longer runs on startup.** The background sync loop now waits a full interval before its first run instead of syncing immediately when the process starts, so a restart won't kick off a sync. Admins can still trigger it on demand with the "Sync Catalog" button.
- **Friendlier job buttons.** Jobs that open a parameter dialog before running now show **"Begin…"** instead of "Run…", signalling that a dialog (with a Cancel) comes next rather than an immediate action. One-click jobs keep the plain **"Run"** label.

[0.21.0]: https://github.com/grobertson/kryten-webqueue/releases/tag/v0.21.0

## [0.20.1] — 2026-06-17

### Fixed

- **Z-Coin dashboard layout polish.** The left account column is now a fixed 320px width (was a flexible 280–360px range that shifted with content), and the tab strip has proper folder-tab styling — filled inactive tabs with hover feedback and an active tab that visually connects to its panel — instead of the previous near-invisible underline.

[0.20.1]: https://github.com/grobertson/kryten-webqueue/releases/tag/v0.20.1

## [0.20.0] — 2026-06-17

### Added

- **Richer fetchurls / job logging.** The fetchurls job now logs a per-section resolved/failed summary and a WARNING line for every failing URL (with its Excel row and the reason), and folds a compact `failures_detail` list into the `job_runs` record so the admin "Detail" column shows a concrete example instead of just a count. The `run()` result gained `section_summary` and `failure_details`.
- **Actionable log format.** Application loggers (`kryten_webqueue.*`) now include the source `file:line` in each line via a dedicated formatter, while uvicorn keeps its leaner format.

### Fixed

- **SharePoint download failures lost their detail.** `download_sharepoint_xlsx` raised `SystemExit` (a `BaseException` the job manager's `except Exception` couldn't catch), so a failed download could bubble up uncaught with no recorded detail. It now raises `RuntimeError` with the HTTP status and a response excerpt, so the failure is caught, logged, and recorded in the job run.

[0.20.0]: https://github.com/grobertson/kryten-webqueue/releases/tag/v0.20.0

## [0.19.0] — 2026-06-17

### Changed

- **Z-Coin dashboard reorganized into tabs.** The account page was overcrowded with three side-by-side columns. It's now a widened account card (balance, rank, progress, perks) beside a tabbed container with **Queue History**, **Recent Transactions**, and a new **Vanity Items** tab. Each tab lazy-loads its data on first view; the vanity greeting/color editors moved out of the cramped left column into their own roomier tab. Collapses to a single column on narrow screens.

[0.19.0]: https://github.com/grobertson/kryten-webqueue/releases/tag/v0.19.0

## [0.18.0] — 2026-06-17

### Fixed

- **Active scheduled event lingered on the admin page after it ended.** The `active_schedule` row was only removed by the manual "Clear Active Schedule" button — the lock auto-lifted but the row (and its banner) stayed. The queue shadow now clears it automatically on the next poll once the event is genuinely over, via two signals: the last scheduled item has left the queue (event temp items auto-remove after playing), or the estimated end is more than 5 minutes in the past (safety net for a missed boundary or a restart mid-event). The schedules page also hides a well-past banner immediately and re-checks every 15s.

### Added

- **Live admin dashboard.** The admin page now subscribes to the same `/ws` feed as the public queue, so the queue item count and now-playing update without a reload. Job status refreshes every 5s while the tab is visible (jobs are DB-polled, not broadcast), and a fired schedule triggers an immediate jobs refresh.

[0.18.0]: https://github.com/grobertson/kryten-webqueue/releases/tag/v0.18.0

## [0.17.0] — 2026-06-17

### Added

- **Search now combines with category/tag filters.** A free-text search ANDs with the selected category and/or tag instead of ignoring them. `db.search()` / `db.search_count()` accept `category` and `tag`; the `/catalog/search` page and JSON route pass them through and keep the dropdowns populated/selected; `applyFacets()` includes the active facets when a query is present. (Shared `_facet_filter()` SQL helper keeps browse and search behavior identical.)
- **Clear empty-results messaging.** When a search and/or facet filter returns nothing, the catalog page now explains *why* — naming the active query and filters — and offers one-click escapes ("Search without filters", "Clear filters", "Back to browse") instead of a bare "No items found."

[0.17.0]: https://github.com/grobertson/kryten-webqueue/releases/tag/v0.17.0

## [0.16.0] — 2026-06-17

### Added

- **Light / dark theme toggle.** A navbar button switches between dark (default) and light themes. The choice persists in `localStorage`; first-time visitors follow their OS `prefers-color-scheme`. An inline pre-paint script in `base.html` applies the saved/preferred theme before first render to avoid a flash. Light/dark palettes are defined as `:root[data-theme="..."]` overrides of the existing CSS variables, so the whole UI re-themes without per-component changes.

### Changed

- **Clearer playlist terminology (display only).** Admin playlist/schedule/promo screens now label reserved playlists as **Non-preemptable** and normal ones as **Preemptable** (previously "Immutable" / "Mutable"). This is a wording change only — the `is_immutable` data field, API payloads, and config keys are unchanged.

[0.16.0]: https://github.com/grobertson/kryten-webqueue/releases/tag/v0.16.0

## [0.15.2] — 2026-06-17

### Fixed

- **Promos were inserted into immutable playlists during a schedule fire.** A scheduled event clears the queue and loads its items over several seconds (throttled adds + 422 retries), but the event lock that suppresses promos was only recorded *after* the entire load finished. Meanwhile the state poller (every ~3s) saw a partially-built queue with no lock and slotted a general promo between the freshly-added immutable items. `PromoDirector` now exposes a re-entrant `suppressed()` guard that `fire_schedule` (and manual playlist import) holds for the whole load — spanning through `set_active_schedule`, so for an immutable event the persistent lock is already live by the time suppression lifts (a clean handoff with no race window). When suppression releases, the next poll re-baselines now-playing instead of treating the bulk load as content advancing, so no promo fires on the wrong boundary. This also satisfies the general rule: never evaluate promos while a bulk queue insert/append is in progress, regardless of playlist type.

[0.15.2]: https://github.com/grobertson/kryten-webqueue/releases/tag/v0.15.2

## [0.15.1] — 2026-06-17

### Fixed

- **Application logs were silently dropped.** The app never configured Python logging — `uvicorn.run(log_level="info")` only sets up uvicorn's own loggers, leaving the `kryten_webqueue` hierarchy with no handler, so Python's "last resort" path emitted only `WARNING`+. Every `logger.info(...)` (including all promo-insertion diagnostics) was discarded. A new `logging_config.build_log_config()` installs a `dictConfig` (passed to uvicorn via `log_config`) that attaches a console handler to the application loggers.
- **Silent failure in the promo poll loop.** `PromoDirector.on_poll()` swallowed every exception from the immutable-event-lock check with a bare `except: return` and no log line, hiding faults. It now logs at `WARNING` with a traceback before skipping the cycle.

### Added

- **Configurable log levels.** New `log_level` (default `INFO`) and `promo_log_level` (default falls back to `log_level`) config fields. Set `promo_log_level` to `DEBUG` for a full per-poll trace of promo decisions without flooding the rest of the app (the `kryten_webqueue.promos` logger is independently tunable).
- **Deep promo observability.** `PromoDirector` now emits detailed diagnostics across the whole insertion path: now-playing advance + cadence counter, clip selection (order, pool size, sequential index, random no-repeat avoidance), weighted type pick (candidates/weights/skipped), cadence-due reason, idempotency-guard skips, lead-in decisions, and the add/move/uid result. It warns on single-clip pools (which always repeat) and **errors** when an add succeeds but returns no uid (an untracked insertion that would otherwise repeat every poll).

[0.15.1]: https://github.com/grobertson/kryten-webqueue/releases/tag/v0.15.1

## [0.15.0] — 2026-06-14

### Added

- **Account progression panel on the Z-Coin dashboard.** The left column now surfaces the user's economy account in full: current rank/level, a progress bar toward the next milestone (remaining Z + percent), active perks (including spend discount), and their purchased vanity items. Powered by the new api-gate `GET /economy/account/{username}` endpoint (economy `account.summary`), proxied via `GET /user/account`.
- **Vanity item editing dialogs.** Inline **Edit** buttons open dialogs to purchase/update the custom greeting (textarea, 200-char limit) and custom chat color (native color picker synced with a 6-digit hex field). Backed by `POST /user/vanity/greeting` and `POST /user/vanity/color`, which proxy the economy `vanity.set_greeting` / `vanity.set_color` commands. The username is taken from the authenticated session, never the request body.
- **Transaction credit/debit filter.** The Recent Transactions column gains an All / Credits / Debits toggle and a **Load more** control, with friendlier titles derived from each transaction's `trigger_id` (e.g. `presence.base` → "Watching reward", `spend.vanity.chat_color` → "Custom color") instead of raw `earn` labels.

### Changed

- **Queue history pagination.** `GET /queue/history` now accepts `limit`/`offset` and returns a `total` count; the dashboard's middle column paginates through the full history with Prev/Next controls instead of showing only the most recent 20 entries.

## [0.14.2] — 2026-06-13

### Added

- **Save all search/browse results to a playlist.** The Browse/search results page now shows an admin-only **Save results to playlist** button. It appends every catalog item matching the current search query or browse facets (across all pages, honouring the hidden-items toggle) to a playlist of your choosing. Where a season/episode marker is detectable in the title (`S01E02`, `1x02`, `Season 1 Episode 2`, …) items are laid out in proper series → season → episode order; everything else falls back to a stable alphabetical placement. Items already in the target playlist are skipped, so re-running is idempotent. Backend: `POST /admin/playlists/{id}/append-results` (admin-only) plus a de-duplicating bulk `Database.append_playlist_items` and a pure `playlists.ordering` helper.

## [0.14.1] — 2026-06-13

### Fixed

- **Cancel/refund PM notifications only fire for AFK owners.** A user who *leaves* the channel is no longer connected to CyTube and cannot receive a PM, so the leave path now skips the notification entirely (the refund + WS state update still happen). AFK owners — who are still present — are PM'd as before. `presence_refund.notify_user` now governs the AFK case only.
- **`no_repeat` promo selection is now deterministic.** When a `no_repeat` random draw matched the previous clip it was retried up to 8 times and could still return a repeat (a flaky guarantee for small pools). It now draws from the pool excluding the last clip, so a consecutive repeat never occurs for pools of 2+.

## [0.14.0] — 2026-06-13

### Added

- **Inline promo settings editing (plan O2).** The **Promos** admin page settings panel is now editable: toggle the system enable, set the movie threshold, general cadence (`every_n_items` / `every_m_minutes` / `no_repeat`), and per-type `enabled` / `order` / `weight`, then **Save**. Changes are persisted to the service config file and hot-applied to the running `PromoDirector` — no restart required. Backend: `PUT /admin/promos/config` (admin-only) plus `Config.save()` (atomic write back to the loaded config file) and `PromoDirector.update_config()`.
- **Cancel/refund notifications (plan O4).** When the presence monitor cancels & refunds a pending paid item, the owner now receives a PM explaining it ("… cancelled and refunded because you left the channel / you went AFK"). Controlled by `presence_refund.notify_user` (default on); best-effort so a failed PM never blocks the refund.

### Changed

- **`presence_refund.on_afk` now defaults on (plan O1).** AFK-based cancel/refund is enabled by default now that Kryten-Robot v1.10.0 (which tracks CyTube's `setAFK` event) is released. Set it off if running against an older Robot.

### Tested

- DB-level test asserting promo pool clips are hidden from browse/search and rejected by pay-to-play (`get_item`), and become visible again when the `promo_type` is cleared (plan §2.9 gap).
- Config save round-trip + no-source-path guard; presence-cancel PM (sent / suppressed) coverage.


### Added

- **Promo admin UI.** A new **Promos** admin page (`/admin/promos`, linked from the admin panel):
  - **Promo pool designation** — assign any saved playlist a promo type from a dropdown (or clear it), reusing the existing playlist editor for the clips. Immutable playlists are excluded (release them first). Promo pools are flagged with a badge on the Playlists page.
  - **Promo settings panel** — read-only display of the live `promos` configuration (system enable, movie threshold, general cadence, and a per-type table of enabled/order/weight). Inline editing is a planned follow-up; values come from the config file.
- **Live-queue promo badges.** Promo items in the public queue view now render distinctly, badged by promo type (Channel ID, Event, Mod Shoutout, Feature, Viewer's Choice) with a separate accent.
- Backend: `GET /admin/promos/config` and `GET /admin/promos/pools` (admin-only).

## [0.11.0] — 2026-06-13

### Added

- **Promo insertion system (`PromoDirector`).** Curated promo clips are now inserted between mutable content as playback advances, driven by the state poller:
  - **General promos** (`channel_identity`, `event`, `mod_shoutout`) inserted on a cadence — every N content items or every M minutes, whichever comes first — with weighted type selection and per-type `random`/`sequential` clip ordering plus an optional `no_repeat` guard.
  - **Feature Presentation** lead-in immediately before a mutable-playlist movie (`duration_sec >= movie_threshold_seconds`).
  - **Viewer's Choice** lead-in immediately before any pay-to-play item (a paid movie gets Viewer's Choice, never Feature Presentation). Inserted synchronously at pay time so it is in place before a "play next" item can begin, and removed automatically if the paid item is later cancelled/refunded (including presence-based cancels).
  - When both are due before the same item the order is `[general][lead-in][content]`. Promos are added as CyTube **temp** items (via the throttled add helper) so they auto-remove after playing and never accumulate across loops. The director is a no-op during an immutable scheduled event.
- **Promo pools.** A saved playlist can be designated a promo pool by tagging it with a `promo_type` (via the playlist create/update API). Promo pools are hidden from public browse/search and excluded from pay-to-play, the same treatment as immutable playlists.
- Config: `promos` block — global `enabled`, `movie_threshold_seconds`, a `general` cadence block (`every_n_items`, `every_m_minutes`, `no_repeat`), and per-type `enabled`/`order`/`weight` settings.
- DB: migration v10 (`promo_type` on `saved_playlists` + index) and v11 (`is_promo`, `promo_type`, `lead_in_for_uid` on `queue_shadow`).

### Note

- Backend promo designation and the full insertion engine ship in this release. A dedicated admin promo-settings panel and live-queue promo badges are a planned follow-up; pools can be designated today via the playlist API and `promos` config is file-based.

## [0.10.0] — 2026-06-13

### Added

- **Presence-based cancel/refund of pending paid items.** When a viewer who paid to queue an item leaves the channel (or goes AFK), their not-yet-played paid items are now automatically refunded and removed after a configurable grace period. The currently-playing item is never cancelled, and free/scheduled items are left untouched. If the owner returns before the grace window elapses the item is kept; transient api-gate/robot lookup failures are treated as inconclusive and never trigger a cancellation. Implemented by a new `PresenceRefundMonitor` running on its own interval (decoupled from the 3s state poll).
- Config: `presence_refund` block — `enabled` (default `true`), `on_leave` (default `true`), `on_afk` (default `false`; enable once Kryten-Robot ≥ 1.10.0, which tracks CyTube's `setAFK` event, is deployed), `grace_seconds` (default `60`), and `check_interval_seconds` (default `15`).

## [0.9.13] — 2026-06-12

### Fixed

- **Bulk playlist loads no longer fail with spurious `422 Unprocessable Entity`.** When importing a saved playlist into the live queue or firing a scheduled playlist, items were added back-to-back with no pacing. CyTube validates each queued item server-side (fetching the custom MediaCMS manifest), and adding faster than it can validate triggers a transient `queueFail` — surfaced by api-gate as HTTP 422 — even for perfectly valid URLs. The importer and scheduled-fire loops now throttle consecutive adds and retry the transient 422 with a short backoff.

### Added

- Config: `playlist_bulk_add_delay_sec` (default `0.5`) — pause between consecutive CyTube adds during bulk loads — and `playlist_bulk_add_max_retries` (default `2`) — retries on a transient 422.

## [0.9.12] — 2026-06-12

### Fixed

- **`fetch`/`fetchurls` no longer crash with "Invalid js_runtimes format".** Newer yt-dlp expects `js_runtimes` as a dict of `{runtime: {config}}`, not a list; the vendored downloader now passes `js_runtimes={'deno': {}, 'node': {}}`.

## [0.9.11] — 2026-06-12

### Fixed

- **`fetch`/`fetchurls` now enable a Node.js JavaScript runtime for yt-dlp.** yt-dlp needs an external JS runtime to solve YouTube's JS challenges; only `deno` is enabled by default, so hosts with only Node installed hit a "No supported JavaScript runtime could be found" warning and could miss formats. The vendored downloader now passes `js_runtimes=['deno', 'node']` to every yt-dlp call (priority deno > node, so the highest-priority available runtime is used), applied centrally via a thin `YoutubeDL` wrapper.

## [0.9.10] — 2026-06-12

### Changed

- **Graceful handling of expected job failures.** Misconfiguration and bad-input errors (e.g. `fetchurls` not finding this weekend's worksheet, a missing/unauthenticated workbook, or a missing optional dependency) are now recorded as a clean, actionable message in the job-run history and logged at WARNING — no stack trace. A new internal `JobError` distinguishes these expected failures from unexpected bugs (which still log a full traceback and keep their exception-type prefix).
- The `fetchurls` "sheet not found" message now reads as guidance ("This weekend's worksheet 'M.D-M.D' was not found…") and lists only the date-format weekend sheets instead of every tab in the workbook.
- The admin Jobs history table now shows a **Detail** column — the failure message for failed runs, or a compact summary (sheet, imported playlists, counts) for successful ones.

## [0.9.8] — 2026-06-12

### Added

- **`fetchurls` job now reads the Channel Z workbook from SharePoint** (Microsoft Graph) and **writes resolved dropsugar URLs back to column F**, restoring the original tool's full round-trip. The service authenticates *silently* from a pre-seeded MSAL token cache and never prompts interactively. A one-time sign-in helper seeds the cache: `python -m kryten_webqueue.jobs.fetchurls_auth` (also installed as `kryten-webqueue-fetchurls-auth`). It prints a device-code URL; sign in once and the ~90-day refresh token is cached for unattended runs. If the cache is missing/expired the job fails with a clear "run fetchurls_auth" message.
  - New config under `fetchurls`: `sharepoint_tenant_id`, `sharepoint_client_id`, `sharepoint_sharing_url`, `token_cache_path`. A local `workbook_path` (or a per-run `workbook_path` param) still works as a fallback/override.
  - New `writeback` job parameter (default on) controls column-F writeback; `dry_run` and local-file mode skip it.
  - Added `msal` as a core dependency.
- **`fetchurls` imports into three fixed, well-known playlists** — `Friday Night`, `Saturday Morning`, `Saturday Night` — instead of date-prefixed names. The playlists are matched by name (any creator), their items replaced in place on every run (idempotent), and their existing immutability preserved; if a playlist is missing it is (re)created as immutable so the reserved status is retained.

### Fixed

- Bulk/`cm:` playlist imports for items not yet in the local catalog (e.g. freshly downloaded by `fetch`/`fetchurls` before a sync) now construct the CyTube manifest URL from the token instead of leaving a bare token that wouldn't play.

## [0.9.7] — 2026-06-11

### Changed

- **Paid-queue chat announcement reworded.** A purchased item now announces as `"<title> added to the queue with Zcoin by <user> and is now <position>."` where `<position>` is `next` for the item immediately after the currently-playing one, or an English ordinal counting the now-playing item as first (e.g. `third`, `forty-second`, `one hundred seventh`). Position is computed relative to the currently-playing item and wraps around the playlist.
- **Admin queueing is no longer announced** in the channel chat (only paid placements are announced).
- Renamed the admin Schedules heading from “Scheduled Fires” to “Scheduled Events”.

## [0.9.6] — 2026-06-11

### Added

- **Richer Bulk Text Import on the admin Playlists editor.** The text import now accepts, one entry per line:
  - **dropsugar.co links** (watch `?m=TOKEN` or manifest `/api/v1/media/cytube/TOKEN.json`) — resolved against the catalog for title/duration, falling back to a constructed manifest URL when the token isn't catalogued yet.
  - **YouTube / youtu.be links** — playlist (`list=`), start-time (`t`/`start`) and all other arguments are stripped, leaving a clean `yt:VIDEOID` item.
  - Legacy `cm:token`, `yt:id`, and bare catalog tokens (unchanged).
  - Trailing free text after a URL (e.g. `URL - My Title`) is used as a title hint.
- **Upload a local text file** into the importer via a "Choose text file…" button (contents are loaded into the textarea for review before parsing).

### Changed

- The text import parser is now **tolerant**: blank lines, whole-line `#` comments, and inline trailing `#` comments are ignored, and links to unknown sites are skipped (reported as `unsupported_site`) instead of failing the import.

## [0.9.5] — 2026-06-11

### Changed

- No code changes — version bump only, to refresh the PyPI release index.

## [0.9.4] — 2026-06-11

### Added

- **App version in the footer.** Every view now shows the running `kryten-webqueue` version (e.g. `v0.9.4`) in the footer, sourced from the installed package metadata.
- **Scheduled-event fallback playlist.** Each schedule can name an optional *mutable* fallback playlist that is appended to the live CyTube queue right after the event's items, so the queue is no longer left empty once a scheduled event is exhausted — no manual intervention required. The fallback items aren't part of the "scheduled event", so they stay available for pay-to-play/search and don't affect when the event lock lifts. Configured via a dropdown (mutable playlists only) in the admin Schedule editor.

### Fixed

- **Playlist rows with a description no longer break row formatting.** The admin table action cell was a `display:flex` `<td>`, which dropped it from the table layout so its bottom border stopped aligning once a name + description grew taller. Action cells are now normal table cells (top-aligned, inline button layout), so buttons and row separators line up regardless of description length.

## [0.9.3] — 2026-06-11

### Fixed

- **Queue ETAs are computed from the remainder of the *currently-playing* item and wrap around the playlist.** Previously the schedule was built as if the item at list index 0 always played next, so whenever the now-playing item was not at the head, every ETA was wrong. ETAs now start from the time left on the current item and walk the rest of the list in true play order (item after current → end → wrap to the front), matching CyTube's looping playlist.
- **Paid items keep their purchase order (FIFO).** New paid items were being anchored against a stale `queue_shadow.position` read from the DB (poll reconciliation only re-indexed positions in memory), which could drop every new item directly after the now-playing item and scramble the order. The FIFO anchor is now derived from the in-memory shadow (the authoritative play order), and reconciliation persists positions back to the DB so DB-backed queries no longer drift.

### Added

- **One-click playlist Reserve/Release.** The admin Playlists list now has a direct Reserve/Release action (and a Mutable/Immutable status) to toggle a saved playlist's immutability without digging into the editor. Immutable playlists' items stay hidden from public browse/search and reserved for scheduled play; releasing returns them to the catalog and pay-to-play.
- **Scheduled-event pay-to-play lock with auto-expiry + manual unlock.** While an *immutable* scheduled playlist is playing, pay-to-play is locked so the curated event can't be interrupted. The lock now **auto-lifts once the last scheduled item begins playing** (so viewers can queue content for after the event). Admins get an **Unlock now** button (on the active-event banner and during a schedule's pre-fire window) that lifts the current lock while keeping the schedule armed for future firings — no more deleting the schedule to clear a lock.

## [0.9.2] — 2026-06-09

### Fixed

- Added missing `python-slugify>=8.0` core dependency (required by the `fetch` job).

## [0.9.1] — 2026-06-09

### Fixed

- Moved `requests`, `openpyxl`, `pyyaml`, and `yt-dlp` from the optional `[jobs]` extra into core dependencies; the `jobs` extra is removed. This fixes installation under `pipx` and other tools that do not support `package[extra]` syntax.

## [0.9.0] — 2026-06-09

### Added

- **Reimplemented content jobs (vendored).** Five tools are vendored into `kryten_webqueue/integrations/` and driven in-process as parameterized jobs, replacing the Windows-script workflow:
  - `enrichtitles`, `enrichmeta`, `enrichtv` — clean titles / enrich movie & TV metadata via TMDb/OMDb, pushing to MediaCMS. Params: `dry_run`, `limit`, `days` (+ tool-specific `tubi_upgrade`, `min_score`, `min_duration`, `max_duration`, `delay`).
  - `fetch` — download a yt-dlp-supported URL (single or playlist) to MediaCMS with `quality` (`best`/`good`/`medium`) and an optional **Add to playlist** that appends the uploaded item(s) to a saved playlist.
  - `fetchurls` — read the upcoming **weekend's** Channel Z workbook from a local `.xlsx` (file-only, no SharePoint/Graph in v1), resolve off-site URLs via the in-process downloader, and import each section as a saved playlist named `{sheet}-{section}` (idempotent re-runs replace items). The target sheet is always the imminent Fri/Sat (Friday → today; Sat/Sun → next Friday).
  Each blocking tool runs off the event loop via `asyncio.to_thread`, bridging progress back to the `job_runs` row. Jobs whose optional dependencies are missing register normally but fail the run fast with a clear "dependency not installed" message. New optional extra `jobs` (`yt-dlp`, `openpyxl`, `requests`, `pyyaml`); `fetch` additionally needs `ffmpeg` on the host. New config: `fetch_cookies_path`, `fetchurls.workbook_path`.
- **Parameterized background jobs.** The job framework now supports declarative parameter schemas: `JobManager.register(name, func, *, label, schema)` and `run(name, *, triggered_by, params)`. Job functions receive `(params, ctx)` where `ctx` exposes `db`, `api_gate`, `config`, `triggered_by`, and an async `progress(detail)` callback that writes live progress to the run's `job_runs` row. Submitted params are validated/coerced against the schema (required, defaults, `string`/`int`/`float`/`bool`/`enum`/`playlist` types) and persisted to the new `job_runs.params` column. The admin **Run** button opens a schema-driven modal for jobs that declare parameters (and runs immediately for those that don't); each job also shows a last-run summary. New endpoint `GET /admin/jobs/{name}/schema`; `GET /admin/jobs` now includes each job's `schema` + `last_run`; `POST /admin/jobs/{name}/run` accepts a JSON `{params}` body (400 on invalid params).
- **Browse sort control.** Browse and search now offer a *Sort by* dropdown — `Default` (quality-weighted), `Title A–Z`, `Title Z–A`, `Newest first`, `Oldest first` — available to everyone. The choice carries through pagination and the facet form and is remembered per-browser via `localStorage`. `Newest`/`Oldest` order by the catalog `added_at`, which is now populated from the MediaCMS `add_date` on sync (and backfilled from `synced_at` for existing rows).
- **Branded placeholder art with hover-to-thumbnail.** Tiles without a real poster match (no TMDB/OMDB art) now show a random branded placeholder from `placeholder_dir` instead of the raw MediaCMS thumbnail; hovering reveals the real thumbnail via a CSS crossfade. The placeholder list is cached in memory and rescanned periodically.
- **Admin tile actions.** Catalog tiles now offer admins (rank ≥ 3) *Add to playlist* (picker modal), *+ Recent* (append to the admin's most recently created playlist, no modal), and *Hide* (tags the item `kryten-hidden` in MediaCMS and hides it locally immediately). New endpoints: `POST /admin/playlists/{id}/append`, `POST /admin/playlists/recent/append`, `POST /admin/catalog/{token}/hide`, and `POST /admin/catalog/{token}/unhide`.

### Changed

- **Tile action buttons stack vertically**, full-width, for clearer affordance at narrow tile widths.

### Fixed

- **Job-run history no longer shows phantom `running` rows.** A job's running flag lived only in memory, so a restart or killed worker mid-run left the `job_runs` row stuck at `running` forever. On startup such orphans are now reconciled to a new `interrupted` status (styled in the admin dashboard).

### Removed

- **Live queue page no longer shows the order number or a drag handle.** The `qi-pos` index and the non-functional `qi-drag` (☰) affordance were removed; reordering lives in the playlist editor, not the live queue.

## [0.8.2] - 2026-06-08

### Fixed

- **Queue ETAs no longer depend on the server clock/timezone.** Predicted start times were emitted as absolute UTC timestamps, so any host clock skew or timezone misconfiguration shifted every ETA by the offset (the persistent "TZ issue"). The shadow now also emits a clock-independent relative offset (`estimated_start_in_sec` = seconds-from-now until an item plays), and the queue page computes the wall-clock time from the **browser's** own clock (`Date.now() + offset`). The absolute timestamp is retained for compatibility and as a fallback. Result: ETAs are correct regardless of server clock/timezone.

## [0.8.1] - 2026-06-08

### Added

- **True RRULE-based recurring schedules.** Recurring schedules now auto-re-arm: after an automatic timed fire, the scheduler computes the next occurrence from the schedule's `rrule` (anchored on its fire time), advances `fire_at`, clears `fired_at`, and registers the next job — no manual re-arming needed. On startup, recurring schedules whose fire time elapsed while the service was down are advanced to their next future occurrence. Manual "Fire Now" intentionally does **not** advance the recurrence; the originally scheduled occurrence stays armed. Unparseable or exhausted rules are logged and left inert. Adds an explicit `python-dateutil` dependency for RRULE parsing.

## [0.8.0] - 2026-06-08

### Added

- **Admin Playlists UI.** The placeholder is replaced with a full management page: list/create/delete saved playlists, a two-column item editor (catalog search-to-add, drag-and-drop plus up/down reorder, per-item remove), bulk text import (`cm:`/`type:id`/bare-token, with unresolved-line reporting), rename + immutable toggle, and "Import to Live" to load a playlist into the CyTube queue. A new stateless `POST /admin/playlists/parse-text` endpoint exposes the existing text parser so parsed items merge into the editor and persist via the existing `PUT /{id}/items`.
- **Admin Schedules UI.** List of scheduled fires with playlist names, local fire times, lock window and status; create/edit/delete with `fire_at` (datetime-local → UTC), `pre_fire_lock_minutes`, `is_recurring`/`rrule`, and active toggle; "Fire Now"; and an active-schedule banner with "Clear Active".
- **Admin Queue Management UI.** Live `queue_shadow` table (auto-refreshing) with pay/scheduled metadata, ETA, paid-by and Z cost; remove (auto-refund), jump, an admin add-item modal (catalog search + placement mode), and the catalog sync log with a "Sync Now" trigger.
- **Upcoming-schedule announcement on the Queue page.** A public `GET /queue/next-schedule` feeds a banner with the next scheduled playlist, its fire time, and a live countdown (noting when pay-to-play is closed).
- Shared admin CSS for section headers, forms, modals, badges, the playlist editor list, drag-reorder, and catalog-add results.

### Changed

- **Specific pre-fire-lock messaging.** Submitting during a lock window now returns `Pay-to-play is closed: "[event]" starts in N min.` instead of a generic locked error (surfaced in the existing toast).

## [0.7.5] - 2026-06-08

### Added

- **Hidden categories/tags with an admin reveal toggle.** Items in the categories `Z Channel Promos`, `Z Event Movies`, `Weekday Z Promos` and the tags `grindhousebumper`, `commercialsforbumpers`, `bumpers`, `channelz`, `grindhousetrailer`, `publicaccess`, `religioustv` are now excluded from the catalog browse/search results and from the category/tag facet dropdowns. Admins (rank ≥ 3) see a notice — "Certain items are hidden from results. Show hidden items?" — that toggles them back into view via `?show_hidden=1` (ignored for non-admins).
- **Modern, readability-focused typography.** The UI now loads Inter (body/controls) and Sora (headings) from Google Fonts, with antialiasing and `optimizeLegibility` enabled.

### Removed

- **"Play Next" buttons** are no longer shown on the catalog browse cards or the item detail page (the underlying play-next queue mechanism is unchanged).

## [0.7.4] - 2026-06-08

### Changed

- **Catalog item detail page redesigned** to a two-column layout: the poster and action buttons (Queue / Play Next / Queue as Admin) stack in a sticky left column, while the right column shows the title, a divider, the formatted description, and **Category** / **Tags** facet rows. Category and tag chips link back into a filtered catalog browse. Categories/tags are sourced from the catalog join tables (populated by sync since 0.7.0).

## [0.7.3] - 2026-06-08

### Fixed

- **Description line breaks now render.** MediaCMS stores descriptions as newline-delimited plain text (`Synopsis:` / `Tagline:` / `Cast & Crew:` sections separated by `\n`), but the catalog item-detail page collapsed those newlines into a single run-on paragraph. Both the item-detail description and the Now Playing card now use `white-space: pre-line` to preserve the line/paragraph breaks; the Now Playing card also normalizes legacy `\r\n` line endings.

## [0.7.2] - 2026-06-08

### Changed

- **Now Playing card redesigned for readability.** The card is now a vertical stack: the title spans the full width across the top (with a divider), then a row pairs a 2:3 poster with the time display, the progress bar, and the **Remaining** time directly under the bar. Below that, the item **description** and **category/tag chips** are shown when available. The now-playing state is enriched server-side with the catalog description and category/tag names for the playing item.
- **"Hide Previous" now defaults to on** so the Queue page opens focused on what's still to come.

## [0.7.0] - 2026-06-08

### Added

- **Category & tag search facets on the catalog listing.** The category dropdown is now populated with the distinct MediaCMS categories that actually have items, and a new **Tags** dropdown sits beside it. Selecting either narrows the listing; both are preserved across pagination. Catalog sync now fetches per-item `categories_info`/`tags_info` from the MediaCMS media-detail endpoint (the bulk `manage_media` list omits them) and maintains the `categories`/`tags` join tables. Facet dropdowns only surface categories/tags with at least one item, and tags are ordered by usage.
- **"Hide Previous" toggle on the Queue page** — a switch in the Up Next header hides every item before the currently-playing one, for a cleaner view of what's still to come.

### Fixed

- **Queue page no longer overflows the viewport width.** The three-column queue grid now uses `minmax(0, …)` tracks (and `min-width: 0` on its columns) so long titles or the no-wrap Now Playing times can't blow the layout past 100% width. The queue column was also slimmed slightly.

## [0.6.6] - 2026-06-08

### Changed

- **Queue view polish.** Three refinements to the Queue page: (1) **Predicted start times** now render reliably in the viewer's local timezone — the frontend defensively treats timezone-less timestamps as UTC before converting, so ETAs no longer risk being misread as server time. (2) **Now Playing card** is larger and easier to read — bigger cover art (128px), a larger title that wraps cleanly, and the elapsed/remaining times no longer wrap. (3) **The currently-playing item is now highlighted** in the queue list with an accent tint and ring. The now-playing playlist `uid` is resolved server-side (matching media id/type against the shadow playlist when CyTube's `changeMedia` payload omits it) so the matching queue item is identified reliably.

## [0.6.5] - 2026-06-08

### Changed

- **Refined catalog browse ordering** — Tightened the quality-weighted sort introduced in 0.6.4 based on feedback. (1) Dropped the popularity (times-queued) tier, which discouraged discovery. (2) Replaced the weak "has cover art" test with a real-poster signal: items are led by `cover_art_source IN ('tmdb', 'omdb')` rather than mere presence of a `cover_art_path`/`thumbnail_url` — nearly every item carries a MediaCMS thumbnail, and the resolver also caches that thumbnail as a last-resort cover (`cover_art_source = 'thumbnail'`), so the old test was almost always true. A genuine TMDB/OMDB poster match also implies a well-formed, matchable title. Letter-first-then-alphabetical ordering (which correctly sinks `"02 - Episode"` style entries) is retained.

[0.6.5]: https://github.com/grobertson/kryten-webqueue/releases/tag/v0.6.5

## [0.6.4] - 2026-06-08

### Changed

- **Quality-weighted catalog browse ordering** — The catalog landing no longer leads with alphabetical junk (art-less, number-prefixed "02 - Episode" entries). Browse results are now ranked by signals derived entirely from existing data — no curation or featured-item maintenance required: (1) items with box art (cover or thumbnail) first, (2) then by real popularity (times queued, from `queue_history`), (3) titles beginning with a letter before number/symbol-prefixed titles, (4) then alphabetical for a stable tail. Applies to both the unfiltered landing and category-filtered browse; search continues to use full-text relevance.

[0.6.4]: https://github.com/grobertson/kryten-webqueue/releases/tag/v0.6.4

## [0.6.3] - 2026-06-08

### Fixed

- **Queue items missing title/duration for externally-queued media** — CyTube playlist items nest their metadata under a `media` key (`{uid, temp, queueby, media: {id, title, seconds, type}}`), but the shadow reconciler read flat fields, so any item not added by the running webqueue instance showed "Unknown" with a `0:00` duration. The reconciler now reads the nested `media` object (with a flat-key fallback) and backfills title/duration/media-id onto known items. Externally-queued items now also show their CyTube `queueby` as the requester.
- **Now Playing runtime showing `NaN:NaN`** — The now-playing total used the preformatted `duration` string instead of the numeric `seconds`, producing `NaN:NaN` for the total and remaining time. It now uses `seconds` (with a numeric fallback).
- **Estimated start times** — Now derived from the numeric now-playing `seconds`/`currentTime`, so the queue ETAs are correct now that item durations are read properly.

### Added

- **Sticky, highlighted Now Playing card** — The Now Playing card is pinned below the navbar while scrolling a long queue, is highlighted with a subtle accent ring/glow, and the page auto-scrolls it into view on load.
- **Case-sensitivity notice on login** — The OTP login view now warns that the CyTube username is case-sensitive and must match exactly (e.g. `TacoBelmont` ≠ `tacobelmont`); the username field no longer auto-capitalizes or autocorrects.

### Changed

- **Sticky navbar hardening** — Added `scroll-padding-top` (via a `--nav-height` variable) so scrolled-to content clears the sticky header.

[0.6.3]: https://github.com/grobertson/kryten-webqueue/releases/tag/v0.6.3
## [0.6.2] - 2026-06-07

### Fixed

- **Queue position resolution when something is playing** — CyTube's now-playing payload (`changeMedia`) carries the media `{id, type, title, seconds}` but no playlist `uid`, so `_now_playing_uid()` always returned `None`, causing Queue / Play Next / Queue-as-Admin to fail with "Queue position unavailable (now-playing unknown)" (HTTP 400) even while a video was clearly playing. The now-playing uid is now recovered by matching the media `id`/`type` against the shadow playlist (which does carry uids). Fixes all queue insertion paths.

[0.6.2]: https://github.com/grobertson/kryten-webqueue/releases/tag/v0.6.2

## [0.6.1] - 2026-06-05

### Added

- **Receipt confirmation modal for Queue & Play Next** — Clicking **Queue** or **Play Next** now opens a receipt-style modal before spending. It calls `/queue/preview` and shows the item title, price, any rank discount, total cost, current balance, and balance after the transaction, then asks the user to confirm. Unavailable purchases (insufficient balance, cooldown, daily limit, blackout) disable the confirm button with an explanatory message.
- **Enriched `/queue/preview` receipt data** — The preview endpoint now returns the catalog `title`, `base_cost`, `discount_amount`, current `balance`, and `balance_after` in addition to the existing cost/discount fields. `base_cost` comes from the economy service when available and is otherwise derived from the discount percentage.
- **Shared modal styling** — Added CSS for `.modal-overlay`/`.modal-box`/`.modal-actions` (also styling the existing admin queue modal) plus a dedicated receipt table layout.

[0.6.1]: https://github.com/grobertson/kryten-webqueue/releases/tag/v0.6.1

## [0.6.0] - 2026-06-05

### Added

- **Item detail page** — Clicking a tile's cover art or title now opens `/catalog/item/{friendly_token}`, a dedicated view showing the cover art, full MediaCMS description, duration, and the same action buttons as the tile (Queue, Play Next, and Queue as Admin for admins). Unknown tokens render a 404 "Item not found" page.
- **Queue page metadata & reorder handle** — Up-next and now-playing items are now enriched with catalog metadata (cover-art thumbnail, correct title, duration) by matching on `friendly_token` or `manifest_url`. Each queue row gains a drag handle affordance, cover thumbnail, paid-by/tier badges, and a correct ETA. Enrichment is applied to both the `/queue/state` response and the WebSocket broadcast.
- **Generic background job runner** — New `JobManager` runs registered async jobs as background tasks and records each run (start, end, status, detail) to a new `job_runs` table. The Admin page lists registered jobs with **Run** buttons and shows a recent-run history table styled like the catalog sync log. Catalog Sync is now wired through this framework.
- **Admin job routes** — `GET /admin/jobs`, `GET /admin/jobs/runs`, and `POST /admin/jobs/{name}/run`.

### Changed

- **Top-bar rebrand to "Channel-Z"** — The navigation brand and page-title suffix now read "Channel-Z" instead of "DropSugar Queue"/"DropSugar".
- **Footer credit links to GitHub** — "kryten-webqueue" in the footer now links to the project's GitHub repository.
- **All admin time displays are human-readable and timezone-aware** — Sync-log and job-run timestamps are rendered in the browser's local timezone via shared `formatLocalDateTime`/`formatLocalTime` helpers.

### Fixed

- **Empty now-playing UID is handled safely** — When the robot KV is uninitialised and the now-playing UID is unavailable, Queue and Play Next purchases are cancelled and refunded instead of landing in an undefined position.
- **Admin "Queue as Admin" position prompt** — Admins are now prompted to resolve the inserted item's position: *Play next & refund pending* (refunds money and removes pending paid items from the queue), *Play after all purchased items*, or *Cancel*.

[0.6.0]: https://github.com/grobertson/kryten-webqueue/releases/tag/v0.6.0

## [0.5.2] - 2026-06-05

### Fixed

- **Queue items now land in the correct playlist position** — Positioning is computed relative to the currently-playing item and the persistent pay-queue list (`queue_shadow` rows with `is_pay = 1`):
  - **Play Next** — moved to immediately *after* the currently-playing item (previously `prepend`, which placed it before the active item). Existing pay items shift down one position.
  - **Queue** — moved to immediately after the *last* item in the persistent pay-queue list, or after the currently-playing item when no pay items exist (previously left at the end of the playlist when the pay list was empty).
  - **Queue as Admin** — same target as Queue, but the item is *not* added to the persistent pay list (`is_pay = 0`).
  - All paths now add to CyTube with `position="end"` and then issue a single `move` to the resolved target UID, refunding (where applicable) and removing the orphaned item if the move fails.

[0.5.2]: https://github.com/grobertson/kryten-webqueue/releases/tag/v0.5.2

## [0.5.1] - 2026-06-05

### Added

- **Version logged at startup** — Service version is now read from package metadata (`importlib.metadata`) and logged when the lifespan starts: `kryten-webqueue v<version> started on <host>:<port>`. The same version is exposed in the FastAPI OpenAPI schema (replacing the stale hard-coded `"0.1.0"`)

[0.5.1]: https://github.com/grobertson/kryten-webqueue/releases/tag/v0.5.1

## [0.5.0] - 2026-06-04

### Added

- **Queue as Admin** — Admin users (rank ≥ 3) now see a "Queue as Admin" button on catalog cards. It queues the item at zero cost in the first available non-pay slot (top of the free section, below any paid items), treating it exactly like a non-paid item and skipping all economy interaction. New route `POST /admin/queue/add` and `insert_admin_queue()` ordering helper
- **Channel announcement on successful queue** — After an item is successfully queued and positioned, the channel chat receives `"<title> has been queued in position <N> by <user>"`, where position counts from the currently-playing item (position 0), so position 1 is the next item to play. Added `ApiGateClient.send_chat()`

### Fixed

- **Wrong manifest URL stored during catalog sync** — `_build_manifest_url()` was producing the MediaCMS watch/detail page URL (`/view?m=TOKEN`, which returns HTTP 302) instead of the real CyTube manifest (`/api/v1/media/cytube/TOKEN.json?format=json`). CyTube rejected the 302 with "Expected HTTP 200 OK, not 302 Found", causing every queue attempt to fail. Existing rows are corrected on the next startup sync
- **queueFail now surfaced from the command response** — Instead of relying on a timeout, the Robot's `addvideo` command response now carries the CyTube `queueFail` reason. The api-gate returns it as HTTP 422 and webqueue refunds the spend and reports the actual reason. webqueue no longer needs to subscribe to the `kryten.events.cytube.channel-z.queuefail` events channel
- **Refund when an item cannot be positioned** — If `playlist_move` fails after a successful add, the spend is now refunded and the mis-placed item is removed, rather than leaving a paid item in the wrong slot

[0.5.0]: https://github.com/grobertson/kryten-webqueue/releases/tag/v0.5.0

## [0.4.6] - 2026-06-04

### Fixed

- **Wrong media ID sent to CyTube** — `/queue/add` and `/queue/playnext` were passing `friendly_token` (the MediaCMS slug, e.g. `"my-movie-2024"`) as the `id` field for CyTube custom media type `"cm"`. CyTube requires the manifest URL as the ID; the slug was silently rejected, the `queue` confirmation event never fired, the Robot waited 8 seconds, and kryten-py's matching 8-second timeout fired first giving a 504. Fixed by passing `item["manifest_url"]` as `media_id` to CyTube and threading `friendly_token` separately through `insert_pay_queue` / `insert_pay_playnext` for spend/history records

[0.4.6]: https://github.com/grobertson/kryten-webqueue/releases/tag/v0.4.6

## [0.4.5] - 2026-06-04

### Fixed

- **Unhandled `HTTPStatusError` from `playlist_add`** — Both `insert_pay_queue` and `insert_pay_playnext` now catch `httpx.HTTPStatusError` thrown when the api-gate returns a non-2xx response for `/playlist/add`. On failure the spend is refunded (best-effort) and a `{success: False, error: "Failed to add to playlist"}` dict is returned so the route can surface a 400 to the browser instead of crashing with an unhandled 500

[0.4.5]: https://github.com/grobertson/kryten-webqueue/releases/tag/v0.4.5

## [0.4.4] - 2026-06-04

### Fixed

- **`cost_z` field name** — Economy preview response uses `cost_z` not `cost`/`z_cost`; the wrong key names caused every queue/add and queue/playnext call to raise HTTP 502 "Cost preview returned no cost value"
- **Eligibility not surfaced** — Queue routes now check `preview.get("available")` before attempting the spend; when `False`, the `error_code` from the preview (`cooldown_active`, `daily_limit_reached`, `insufficient_balance`, `blackout_active`) is returned as HTTP 400 so the UI can display a meaningful message

[0.4.4]: https://github.com/grobertson/kryten-webqueue/releases/tag/v0.4.4

## [0.4.3] - 2026-06-04

### Fixed

- **Phantom `success` checks on economy responses** — `api-gate` economy routes use `_unwrap()` which strips the outer `{success, data}` envelope before returning. Both `/queue/add` and `/queue/playnext` were checking `preview.get("success")` on the already-stripped data dict, which was always `None` → always HTTP 400 "Cost preview failed". Removed the checks entirely; `raise_for_status()` in the httpx client already propagates non-2xx responses as `HTTPStatusError`
- **Spend error handling** — Replaced `spend_result.get("success")` check with `try/except httpx.HTTPStatusError` around the `queue_spend` call for a clean error dict on failure

[0.4.3]: https://github.com/grobertson/kryten-webqueue/releases/tag/v0.4.3

## [0.4.2] - 2026-06-03

### Fixed

- **`/images/` 404s in development** — Mounted `StaticFiles` at `/images` pointing to `config.image_dir` in `app.py`; previously only the nginx alias served these in production, but uvicorn had no route so any direct or dev request returned 404

[0.4.2]: https://github.com/grobertson/kryten-webqueue/releases/tag/v0.4.2

## [0.4.1] - 2026-06-03

### Added

- **Parallel TMDB movie + TV search** — Replaced `search/multi` (which mixed in person results) with concurrent `search/movie` + `search/tv` calls; picks highest-popularity result across both
- **Title cleaning** — `_clean_title()` strips year suffixes, episode tags (`S01E02`), and resolution noise (`1080p`, `BluRay`, `x264`, etc.) before retrying a failed lookup
- **Year extraction** — Parsed year passed to TMDB as the `year` filter when available
- **`w780` poster size** — Upgraded from `w500` for higher-quality cover art
- **Thumbnail fallback** — If no external art is found, falls back to the MediaCMS thumbnail URL already stored in the catalog
- **DB migration 2** — Clears all cached `cover_art_path` / `cover_art_source` rows on first startup to force a full repoll with the improved resolver

### Changed

- **OMDB lookup** — Now passes extracted year to improve match accuracy

[0.4.1]: https://github.com/grobertson/kryten-webqueue/releases/tag/v0.4.1

## [0.4.0] - 2026-06-02

### Added

- **Pagination** — Browse and search pages use page-number controls; `browse_count` / `search_count` added to db for total page calculation
- **Admin stub routes** — `/admin/playlists`, `/admin/schedules`, `/admin/queue-mgmt` page routes with stub templates
- **Queue page improvements** — `qi-info`/`qi-right` layout, total duration, remaining time, initial HTTP load, "queued by" metadata
- **CSS additions** — `.user-header`, `.user-rank`, `.user-online`, `.balance-meta`, `.tx-time`, `.qi-info`, `.qi-meta`, `.qi-right`, `.queue-summary`, `.np-meta`, `.np-times`

### Fixed

- **Cover art paths** — Static image references updated from `/static/images` to `/images` (nginx alias)
- **TMDB search** — Filter to prefer `poster_path` results over person `profile_path` matches
- **Queue button error handling** — JS now surfaces API error messages inline rather than failing silently

### Changed

- **User dashboard** — Shows rank name, Z balance with comma formatting (`toLocaleString`), `describeTx` helper for transaction labels, transaction dates

[0.4.0]: https://github.com/grobertson/kryten-webqueue/releases/tag/v0.4.0

## [0.3.2] - 2026-06-02

### Added

- **Cover art resolver logging** — INFO/WARNING log entries to diagnose silent failures in TMDB/OMDB lookups

[0.3.2]: https://github.com/grobertson/kryten-webqueue/releases/tag/v0.3.2

## [0.3.1] - 2026-06-02

### Fixed

- **Cover art rate limiting** — Added 250ms delay between API calls to avoid hitting TMDB/OMDB rate limits

[0.3.1]: https://github.com/grobertson/kryten-webqueue/releases/tag/v0.3.1

## [0.3.0] - 2026-06-02

### Added

- **TMDB/OMDB cover art** — Fetches and caches box art from TMDB (primary) and OMDB (fallback) during catalog sync; MediaCMS thumbnail is last resort

[0.3.0]: https://github.com/grobertson/kryten-webqueue/releases/tag/v0.3.0

## [0.2.9] - 2026-06-02

### Added

- **MediaCMS thumbnail fallback** — Shows MediaCMS-sourced thumbnail as cover art when no external art is available

[0.2.9]: https://github.com/grobertson/kryten-webqueue/releases/tag/v0.2.9

## [0.2.8] - 2026-06-02

### Fixed

- **`manifest_url`** — Now uses the watch page URL instead of the raw media URL
- **Catalog search route** — Added missing template handler for `/catalog/search`

[0.2.8]: https://github.com/grobertson/kryten-webqueue/releases/tag/v0.2.8

## [0.2.7] - 2026-06-02

### Fixed

- **Full catalog sync** — Switched from `/media` (capped at 1000 items) to `/manage_media` endpoint for complete pagination

[0.2.7]: https://github.com/grobertson/kryten-webqueue/releases/tag/v0.2.7

## [0.2.6] - 2026-06-02

### Fixed

- **Catalog pagination** — Follow `next` URL from MediaCMS API response instead of constructing page numbers manually

[0.2.6]: https://github.com/grobertson/kryten-webqueue/releases/tag/v0.2.6

## [0.2.5] - 2026-06-02

### Fixed

- **Network error messages** — Clear per-host error messages; distinguish DNS failure, connection refused, and timeout

[0.2.5]: https://github.com/grobertson/kryten-webqueue/releases/tag/v0.2.5

## [0.2.4] - 2026-06-02

### Fixed

- **MediaCMS URL misconfiguration** — Strip trailing `/api/v1` from `mediacms_url` if accidentally included; log 4xx response URL and body for debugging

[0.2.4]: https://github.com/grobertson/kryten-webqueue/releases/tag/v0.2.4

## [0.2.3] - 2026-06-01

### Fixed

- **Catalog sync error logging** — Log full traceback on sync failure instead of message-only

[0.2.3]: https://github.com/grobertson/kryten-webqueue/releases/tag/v0.2.3

## [0.2.2] - 2026-06-01

### Fixed

- **Catalog sync startup timing** — Run catalog sync immediately on startup; add `INFO`-level progress logging

[0.2.2]: https://github.com/grobertson/kryten-webqueue/releases/tag/v0.2.2

## [0.2.1] - 2026-06-01

### Fixed

- **Starlette compatibility** — Updated `TemplateResponse` calls to Starlette ≥0.36 signature `(request, name, context)`

[0.2.1]: https://github.com/grobertson/kryten-webqueue/releases/tag/v0.2.1

## [0.2.0] - 2026-05-31

### Added

- **`main()` entrypoint** — Allows `kryten-webqueue` console script invocation
- **Deploy files in wheel** — nginx config and systemd unit included as `shared-data` for `pipx`-based installs

### Fixed

- **nginx TLS hardening** — `http2` directive syntax fixed; proxy keep-alive headers added

[0.2.0]: https://github.com/grobertson/kryten-webqueue/releases/tag/v0.2.0

## [0.1.6] - 2026-05-31

### Changed

- **CI** — Restored original two-workflow pattern (release.yml + python-publish.yml)

[0.1.6]: https://github.com/grobertson/kryten-webqueue/releases/tag/v0.1.6

## [0.1.3] - 2026-05-31

### Fixed

- **Duration parsing** — Parse `HH:MM:SS` strings to seconds
- **Duration/currentTime coercion** — Coerce API string values to `float`

[0.1.3]: https://github.com/grobertson/kryten-webqueue/releases/tag/v0.1.3

## [0.1.0] - 2026-05-31

### Added

- Initial release: FastAPI app with catalog sync from MediaCMS, SQLite catalog DB, queue/playnext routes, session auth, Jinja2 templates for browse/search/queue/user pages, nginx + systemd deploy configs

[0.1.0]: https://github.com/grobertson/kryten-webqueue/releases/tag/v0.1.0
