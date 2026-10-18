# CyTube MOTD and Robot Calls: Session Report

Workspace copy of the internal engineering report. Snapshot: work performed on
2026-10-03 local / 2026-10-04 UTC. This is not a claim that every Robot command
has been audited. Coverage is strongest for MOTD, emotes, state exports, and
the real Admin-job path used in this session. Recheck installed versions and
live configuration before future operations.

## Quick Reference

- Production host: `groberts@chandra-1.local`; passwordless SSH and `sudo -n`
  work. Default Windows username `me` does not.
- Channel Z Robot: `zcoinbank-robot.service`, container `zcoinbank-robot`,
  installed Robot `1.12.6`; its Quadlet explicitly pins
  `localhost/kryten-robot:1.12.6`.
- Webqueue: `webqueue-app.service`, container `webqueue-app`, installed
  `0.50.6`, HTTP port `2010`; Quadlet uses
  `localhost/kryten-webqueue:latest`.
- API-gate used by webqueue: `http://zcoinbank-api-gate:28288`, serving
  `cytu.be/Channel-Z`. Exact API-gate and kryten-py installed version numbers
  were not recorded; do not invent them.
- Movie layout at verification: 12 boxes, six Friday + six Saturday, not
  eight. Eight-box rendering is unit-tested; production layout was left
  unchanged.
- Stable marker: `data-kryten-motd-slot="night1-slot1"`, on both the slot's
  `<a>` and its contained `<img>`.
- CyTube strips HTML comments on saving/broadcasting MOTD, but preserves
  the tested `data-*` attributes. Do not use comments as durable ownership
  markers or exact-readback probes.
- Final MOTD live proof: Admin runs `6614` and `6615`, both completed with
  complete JSON summaries and `published: true`.
- Final tests: webqueue 490 passed, MOTD-focused 50 passed; edited slice
  black/ruff/mypy clean. Robot release: 70 tests passed, nine focused emote
  tests; 10 pre-existing mypy errors in unchanged sections.

## 1. Actual Authority and Call Chain

MOTD read:

```text
Admin tool or job
  -> ApiGateClient.get_motd()
  -> GET /api/v1/admin/motd
  -> KrytenClient.get_state_motd(channel, domain=...)
  -> Robot StateQueryHandler._handle_state_motd()
  -> StateManager.get_motd()
```

This is a Robot-maintained channel-state snapshot, not an independent HTTP
fetch from CyTube. A correct preview proves the read path has a correct
snapshot at that moment; it does not prove the publishing job uses that
snapshot or preserves it.

MOTD write:

```text
motd_publish_job
  -> ApiGateClient.set_motd(html)
  -> PUT /api/v1/admin/motd, {"motd": html}
  -> KrytenClient.set_motd(channel, html, domain=...)
  -> RobotCommandHandler._handle_set_motd(args)
  -> CytubeEventSender.set_motd(html)
  -> Socket.IO emit("setMotd", {"motd": html})
```

CyTube sends a `setMotd` event back; Robot's direct state callback persists
it and its event publisher broadcasts it over NATS. The live observed
payload on this server was a bare HTML string. The outward request remains
an object containing `motd`; do not confuse request and response shapes or
change the sender to emit a bare string based on the incoming event.

API-gate write responses contain a `message_id`. The shared client's write
methods publish commands; Robot's sender returns success once socket
emission succeeds. HTTP 200, message IDs, and logs saying a command executed
successfully are not independent proof that CyTube applied the exact
requested HTML. Verify the returned event/readback and intended postcondition.

Reads are request-reply state queries; writes here are asynchronous commands.
Use existing API-gate/KrytenClient APIs rather than inventing subjects or
directly writing Robot-owned KV buckets.

## 2. MOTD Bug and Selected Policy

Before 0.50.4, `motd_publish_job` built a complete Jinja document and called
`set_motd(html)` without reading the current MOTD. The Admin preview
separately read the correct current MOTD, so its correctness did not protect
manual edits from replacement.

The selected policy uses stable custom attributes on each movie anchor/image,
not a whole-document conflict lock or a generic managed-section wrapper:

- Anchor: automation owns `href` and `title`.
- Image: automation owns `src` and `alt`.
- Stable slot marker is retained/added on both.
- Other tag attributes are preserved semantically: class, style, width,
  target, rel, custom metadata, boolean attributes, etc.
- HTML outside managed opening tags is retained byte-for-byte by the merge
  code: banner, headings, manual announcements, footer links, wrappers,
  closing tags, and inner content.
- Owned opening tags are reconstructed, so attribute quoting, casing, and
  boolean formatting inside them are not promised byte-identical. Attribute
  values outside the owned set are preserved.
- Do not claim all CyTube output is byte-identical to submitted input:
  CyTube's own normalization can still remove comments.

Headlines, date text, banner art, footer links, and optional next-event text
are deliberately outside automatic movie updates. Changing config/template
values for those fields does not replace those parts of an existing nonempty
live MOTD. Future management features must define explicit ownership for
them; do not silently resume full-template replacement.

## 3. Merge Implementation and Safety Rules

Owning function: `update_motd_slots(current_html, generated_html)` in
[../kryten_webqueue/motd/render.py](../kryten_webqueue/motd/render.py).

- Uses standard-library `HTMLParser`, not a regex-based HTML splitter or a
  whole-document serializer.
- Tracks exact opening-tag source offsets, anchor ancestry, poster-grid
  ancestry, void tags, and self-closing tags.
- Line offsets follow literal LF characters, matching HTMLParser; using
  `splitlines()` would miscount CR-only or U+2028 text and risk editing the
  wrong source spans. CR, CRLF, and U+2028 preservation are tested.
- Generates replacement tags with escaped attribute values; owned URLs are
  restricted to http(s), otherwise `#`.
- Applies replacements in descending source-offset order so earlier
  positions remain valid.
- Requires one marked anchor and one marked image per slot; the image must
  be inside the corresponding anchor.
- Rejects empty/unknown/mismatched slot IDs, duplicate managed tags,
  duplicate attributes on managed tags, incomplete pairs, and layout-set
  mismatches with `MOTDMergeError`.
- Once tagged, identity follows slot IDs, not display order. Reordering
  boxes keeps their identity and is tested.

Legacy adoption:

- If no slot markers exist, accept only exactly one `.poster-grid` with
  exactly the configured number of anchors/images, one image in each anchor.
- Assign generated slot IDs in legacy display order, then perform the same
  selective merge.
- Partial marker loss is an error, not a reason to adopt the grid by position.
- There is no persisted one-time migration flag: a fully unmarked but exact
  legacy grid can be adopted whenever encountered.
- Empty/whitespace-only live MOTD bootstraps from the full generated document.
  Nonempty unrecognizable MOTDs are not replaced.
- Adding/removing configured slots, switching a live 12-box grid to eight,
  or adding nights requires an explicit layout migration; the current
  publisher refuses mismatched slot sets rather than adding/deleting boxes
  automatically.

## 4. Current Publisher and Preview Behavior

`motd_publish_job` builds slots, drains builder progress futures, computes
next-event context, and renders generated movie values. When publishing it
fetches the live MOTD after building and merges against that fresh snapshot.
Read or merge errors become `JobError` and no replacement is sent.

When publishing succeeds, the output artifact contains the merged document,
not just the newly generated template. Typical path:
`/var/lib/kryten-webqueue/motd/motd-10.2-10.3.html`.

`GET /admin/motd/render` builds a dry preview and performs the same live-MOTD
merge. Unsafe markup returns HTTP 409; unavailable live read returns HTTP
503. It does not fall back to rendering a destructive replacement.

`GET /admin/motd/grid` still returns the resolved grid plus `current_motd`;
preview can return `current_motd: null` if API-gate is unavailable.

Important distinction: job `dry_run=True` disables publishing and file/art
writes, and produces the generated template rather than taking the
publishing merge branch. `publish=False` can write a generated draft without
consulting current HTML. Do not use those modes alone as proof of the
live-preservation path; use `/admin/motd/render` and actual publish
verification.

Job params remain `publish`, `dry_run`, `refresh_art`, `week` (current/next),
and optional `workbook_path`. No NATS, KV, or configuration schema changed.

A remaining concurrency boundary exists: read -> merge -> output write ->
asynchronous set is not an atomic compare-and-swap on CyTube. Reading late
narrows the window; it does not guarantee safety against simultaneous
writers after the read. Future conflict/versioning support needs an explicit
design.

## 5. CyTube Normalization: What the Live Test Proved

The first live test used an appended HTML comment as its preservation
sentinel and waited for exact readback. CyTube emitted an event, but the
comment was absent, causing a false-negative timeout.

A discriminating observer used the installed shared `KrytenClient` in the
API-gate container, subscribed with `@client.on('setMotd')`, and restored the
protected original HTML afterward:

- Requested probe length: 4,399 characters.
- Returned event length: 4,354 characters.
- Custom `data-kryten-test-probe` attribute present.
- HTML comment absent.
- Exported Robot state matched the observed event, not the pre-edit original.
- Restoring the original produced an exact original readback.

Conclusion: no new Robot MOTD payload bug was demonstrated. The
normalization-compatible retry used an invisible empty
`<span data-kryten-motd-preservation-probe="..." style="display:none"></span>`
and custom attributes on the first anchor/image.

Use normalization-aware postconditions rather than assuming requested HTML
equals saved HTML. Never bypass this by treating command emission as proof.
Data attributes were verified on image and anchor tags and survived repeated
real publish runs.

## 6. Two Reporting Bugs Found Only by Live Execution

### PostgreSQL Datetime Serialization (0.50.5)

`_next_event()` returned native PostgreSQL `fire_at` as a Python datetime.
Rendering accepted it, but final `json.dumps(result)` failed. Admin run
`6610` reported `TypeError: Object of type datetime is not JSON serializable`
after the publish path had already run.

Fix: normalize datetime `fire_at` to `isoformat()` at the result producer,
leaving legacy string timestamps unchanged. Regression exercises a native
aware datetime and JSON serialization.

Lesson: a failed job status does not mean the channel was untouched. Check
actual state and logs before retrying or restoring. Mocking
`get_next_schedule()` to return None hid this defect in earlier tests.

### Late Progress Overwriting Completed Results (0.50.6)

Builder runs via `asyncio.to_thread`; `_emit` scheduled `ctx.progress()` via
`asyncio.run_coroutine_threadsafe` without awaiting its future. A late progress
write could overwrite the final detail after JobManager marked the run
completed.

Run `6613` was completed but its detail contained only
`{"phase":"slots", ...}`, with no `published` field. The live test rejected it.

Fix: collect `Future[None]` handles and await them with
`asyncio.wrap_future`/gather in `finally` after the builder exits, before
finalizing the result. Regression deliberately delays one builder progress
callback and requires order `late-slot`, then `complete`.

Do not weaken tests to accept completed status alone. Assert final
`published`, final detail fields, and actual channel state. This patch is
specific to the MOTD producer; it is not evidence that all other job
producers have been audited for the same pattern.

`html_bytes` currently measures `len(html)` (characters), not UTF-8 encoded
byte length. Do not use that metric as a true transport/security byte limit.

## 7. Final Live MOTD Evidence

- Admin preview preserved all unmanaged HTML from the live snapshot.
- Runs `6614` and `6615` completed successfully on 2026-10-04 UTC at
  approximately 02:36:22-02:36:26.
- Both final summaries: week `10.2-10.3`, 12 slots, 12 resolved, 12 overrides,
  zero mystery slots, `published: true`, complete next-event data.
- Next event: schedule 16 / playlist 37, Sunday Morning,
  `2026-10-04T13:00:00+00:00`; ISO timestamp serialized correctly.
- Test URL query parameters on the first movie anchor/image were rewritten
  to generated values.
- All HTML outside managed opening tags matched the test baseline
  byte-for-byte; original unowned tag attribute values and temporary probe
  attributes survived both runs.
- Exactly 24 permanent slot attributes remained after migration.
- All temporary span/attributes/query probes were removed afterward;
  permanent markers were retained.
- Existing operational warning remains: Friday has one scheduled title
  beyond its six configured slots. This was not a clobbering bug and was
  not silently fixed.

Backups on persistent volume:

- `/var/lib/kryten-webqueue/motd/backups/motd-before-slot-migration-20261004-022201.html`
  (original unmarked document).
- Original unmarked SHA256:
  `9cbf99a806f87b2ad55b7b5511da083f5b33382a6d02139392742e76d936d5a9`.
- Final-test pre-run backup:
  `motd-before-slot-migration-20261004-023620.html`.
- Already-marked baseline SHA256:
  `7388226d4d9310289d2a2dc887a14f2842e59fd865ce62d02ce732d03f4df9ea`.

Local proof logs: `$env:TEMP/webqueue-0506-live-motd-e2e.txt`; temporary
reusable script:
`$env:TEMP/kryten-webqueue-0504-deploy/live_motd_e2e.py`.
These are scratch artifacts, not permanent repository tests; prefer
persisted Admin history plus this report for future evidence.

## 8. Robot Function Calls: Verified Current State

| Surface | Current behavior | Evidence/qualification |
| --- | --- | --- |
| `CytubeEventSender.set_motd(motd)` | Emits `setMotd` with `{"motd": html}`; rank 3+; bool means emission succeeded | Live source inspected; matches CyTube public UI request shape; real live writes/readback tested |
| `RobotCommandHandler._handle_set_motd(args)` | Extracts `args['motd']`, invokes sender, returns success/error | Live source inspected; not an independent server acknowledgement |
| Incoming `setMotd` callback | Handles the observed bare string; main also tolerates a dict with a `motd` key; persists via `StateManager.set_motd` | Live NATS event/readback confirmed; no raw/html-object response was observed here |
| `StateQueryHandler._handle_state_motd` | Returns `{"motd": StateManager.get_motd()}` inside normal command response | Current source checked |
| `KrytenClient.get_state_motd` | Queries Robot state | Used in real event/state comparison |
| `KrytenClient.set_motd` | Publishes targeted Robot command and returns message ID | Used to observe/restore MOTD; do not equate ID with applied change |
| `CytubeEventSender.update_emote(name, image)` | Emits `updateEmote`, `{"name": name, "image": image}` | GIF/PNG/JPEG live additions, edits and rehost rewrites succeeded |
| `CytubeEventSender.remove_emote(name)` | Emits `removeEmote`, `{"name": name}` | Live probe removal confirmed through export |
| `CytubeEventSender.set_emotes(emotes)` | Bulk replacement uses socket event `importEmotes`, not literal `setEmotes` | Source read in session; bulk operation is not used by fixed rehosting |
| `StateManager.update_emotes(list)` | Owns full snapshot and existing emote KV list | Established owner path |
| `StateManager.update_emote(dict)` (1.12.6) | Merge/upsert by exact channel name; preserves other entries and existing fields such as source | Unit and live tests |
| `StateManager.remove_emote(str or dict)` (1.12.6) | Removes by name; invalid/unknown removals do not rewrite unrelated entries | Unit and live tests |
| Direct Robot state callbacks | Now register `emoteList`, `updateEmote`, `removeEmote`, and existing `setMotd` callbacks before connecting | Source + live additions/edits visible without reconnect |
| `StateUpdater` | Optional NATS path has matching incremental handlers; logs malformed event errors | Unit-tested; this class is not the main startup state path |
| `KrytenClient.export_emotes` | Delegates to `get_state_emotes`, hence Robot state, not independent CyTube HTTP | Source and live behavior verified |
| System health/channels queries | Source reports running/NATS-connected conditions | Not sufficient evidence of a healthy CyTube socket or a fresh complete snapshot |

Robot and kryten-py both expose top-level package `kryten`. Inspect Robot
inside its Robot container and shared-client code inside API-gate or a
separate library environment. Do not import the wrong package from a
workspace root and infer production behavior from it.

## 9. Emote Incident Lessons Retained From This Session

There were two distinct failures:

1. Webqueue 0.50.0-0.50.2 replaced the channel list from disk before fetching
   live emotes (and again at the end). New emotes could disappear before
   downloading. Fixed in 0.50.3: live list is authority; only single-emote
   URL updates; `sync_disk_manifest` deprecated/ignored.
2. Robot 1.12.5 only persisted full `emoteList` snapshots, ignoring
   incremental additions/edits/removals. Fixed in 1.12.6. Restart refreshed
   Channel Z from 2,755 stale entries to 2,762 actual entries, exposing
   `#leathertowel` plus other external images.

Live emote runs `6603`/`6604`: 11 images attempted/succeeded (nine real + two
temporary PNG/JPEG probes), zero failures; all 2,762 baseline emotes survived;
second run attempted zero. Public `#leathertowel` image is a 40-frame GIF at
`https://queue.dropsugar.co/emotes/images/leathertowel.gif`. Original source
was `https://i.ibb.co/b5TV82xR/leathertowelcardgif.gif`: destination is named
from hashtag, not remote filename.

State and channel names must be preserved; filename normalization removes
`#`, underscores, dashes and lowercases. Remaining documented caveats:

- Distinct names normalizing to the same bare filename can overwrite each
  other's bytes; migration helper collision handling is not applied by the
  rehost job.
- Disk manifest scans GIF/WebP only, while download supports PNG/JPEG too.
- A disk-derived export can contain orphan files or normalized names that
  are not faithful channel identities. Never treat it as an authoritative
  whole-list restore without review/diff.
- Rehost classification currently uses domain substring containment, not
  a strict parsed-host equality check.
- Permanent-source sentinel `DEAD` is now treated as failure, never as an
  image extension or a deletion instruction.
- Pre-0.50.3 'before' backups were written after destructive replacement
  and may already be missing lost entries.
- Original reported disappearance time for `#leathertowel` was not proven;
  do not claim a specific historical run deleted it.
- `queue.dropsugar.co` is the verified destination; `.com` was a typo in
  the example, not an intended configured hostname.

## 10. Release and Deployment State

Webqueue commits/tags:

- `bb7b72b`, `v0.50.3`: non-destructive emote rehosting.
- `34db17f`, `v0.50.4`: managed MOTD slots and safe preview/publish merge.
- `e2b3d8b`, `v0.50.5`: PostgreSQL schedule timestamp serialization.
- `040ea87`, `v0.50.6`: drain progress before final summaries;
  main/origin/main and local tag matched at report creation.

Robot: `e4767d6`, `v1.12.6`; `c49c395` records live emote verification.
Only zcoinbank-robot was restarted/pinned; other Robot instances were
deliberately untouched and must be checked independently.

Webqueue release.yml creates tag/GitHub Release on a main push touching
pyproject.toml; python-publish.yml runs afterward. Do not also manually push
a version tag, which can trigger duplicate publication. PyPI version-specific
JSON and wheel SHA256 were verified before each installed update. Robot's
release workflow used its existing reusable publish workflow successfully
in this session; do not assume its configuration matches webqueue's.

Final webqueue image `localhost/kryten-webqueue:0.50.6` / `:latest`:

```text
095826c9e2e6be30c9e00d4c1726ea969196861f1e451acc057b3201490d6a8f
```

MOTD releases were built by installing the published wheel with `--no-deps`
onto the preceding verified image (0.50.3 -> .4 -> .5 -> .6), preserving
pinned dependency versions. Build context was reused at
`~/kryten-webqueue-0504-deploy`; its name is historical, contents ended at
0.50.6. It contains old wheel files; COPY/install paths must explicitly
name the intended version, not glob arbitrary wheels.

Final Robot image:

```text
816708e73b078b0c4f71193d47d80b149aa9e7ecb1fdf92280b8ecf0678ad4a2
```

Rollback artifacts:

- Webqueue `localhost/kryten-webqueue:rollback-pre-0.50.6` points to 0.50.5
  (managed merge retained, progress-summary race returns).
- Earlier `rollback-pre-0.50.4` points to 0.50.3, which still whole-replaces
  MOTD: do not run MOTD automation after such rollback without protective
  measures.
- Robot `localhost/kryten-robot:rollback-pre-1.12.6`; old Quadlet at
  `/var/lib/kryten/deploy-backups/zcoinbank-robot.pre-1.12.6.container`.
- Config checksums verified unchanged across deployed updates; data volumes
  unchanged.

Version assertions can succeed before HTTP binds port 2010. Use bounded
readiness probes (curl retries including connection-refused), not a single
immediate curl that falsely rolls back a healthy startup. Capture the
running image ID for rollback, not whichever image carries `:latest`.

Host `/opt/Devel/Kryten-Ecosystem/kryten-webqueue` is a staged source tree,
not a Git checkout and was not updated during PyPI-wheel deployment. Future
builds from that stale directory can regress the fixes. Prefer verified
release artifacts or deliberately update/check the staged source first.

Filesystem mappings:

- Host `/etc/kryten/webqueue` -> container `/etc/kryten-webqueue`
  (directory mount).
- Host `/var/lib/kryten/media` -> container `/var/lib/kryten-webqueue`.
- Host `/var/log/kryten/webqueue` -> container `/var/log/kryten-webqueue`.
- Robot config `/etc/kryten/zcoinbank/kryten-robot` ->
  `/etc/kryten/kryten-robot` (read-only); Robot data/log dirs are separate
  zcoinbank paths.
- Writable persistent MOTD output/art must remain under the webqueue
  volume. Old MediaCMS paths under `/home/mediacms.io/...` are invalid in
  the container.
- Public images are served by webqueue at `/motd/boxes` and
  `/emotes/images`. Proxy on grindhouse passes through to chandra-1;
  a grindhouse local nginx alias cannot see these volumes.

## 11. Diagnostics and Test Practice

- Start with exact job run IDs/details and module log paths, not
  image-access traffic. Exclude `GET /emotes/images` and frequent
  `GET /admin/jobs/runs` polling from incident searches.
- Query `jobs.job_runs` using asyncpg via existing PostgresConfig and a
  read-only transaction; never print DSNs/tokens/full config.
- Do not assume client UTC date: host clock crossed into Oct4 while user
  context said Oct3. Convert database offsets (-07:00 seen in earlier
  queries) to UTC before comparing incidents.
- For final job verification, require status completed, a full final detail
  with published true, and independent state readback. Do not trust status
  alone, phase-only detail, or sender logs.
- JobManager.run creates a background task. Running it inside a short-lived
  podman exec process can orphan a run. Use the real HTTP Admin route
  (as final tests did), or await the job function directly without
  pretending it produced normal UI history.
- Admin test actors were `rehost-e2e` and `motd-preservation-e2e`, using
  existing create_session_token under explicit user authorization. Tokens
  existed only inside the test process, were not printed/stored, and
  clients closed. Future tests still require appropriate authorization;
  do not assume standing permission to mint sessions or change production.
- Temporary live probes need unique names/attributes, before-state backup,
  observed convergence, and finally-based cleanup that removes only own
  probes from freshly fetched state. Never restore an old whole document
  over later legitimate edits merely to clean up.
- VS Code runTests did not discover these tests; `uv run pytest` is the
  reliable runner here.
- Robot pytest default coverage options require a missing plugin in this
  environment; `-o addopts=` runs behavior tests without pretending coverage
  was collected. `--no-cov` is also unavailable without pytest-cov.
- Broaden tests beyond mocks: native database value types, delayed
  callbacks, server normalization and real endpoint/Socket.IO round-trips
  all exposed defects earlier tests missed.

PowerShell/dirty-worktree tips:

- `run_in_terminal` sometimes returns stale `^C` or alternate-buffer output
  while the command actually ran. `terminal_last_command` provided real
  exit status/output; redirected logs provided evidence. Do not rerun
  commits, publishes, restarts, or jobs blindly.
- Growing logs can be cached by read_file; copy to a new path before final
  reading if the view is stale.
- Preserve LF when generating a Git patch. PowerShell Set-Content
  introduced CRLF and caused `git apply --cached` context failures;
  joining lines with LF and writing UTF-8 without BOM fixed staging.
- Robot had extensive pre-existing formatting changes. A detached clean
  worktree held only our fix, tests and version/lock metadata; an isolated
  LF patch was applied to the original index. Unrelated user changes were
  neither committed nor reverted. Do not remove that worktree until
  deliberately finished with it.
- Do not run bulk autofix/format in a dirty worktree just to make a narrow
  release clean. Webqueue has unrelated broad lint/type debt; touched
  slices and full behavior tests were checked without drive-by cleanup.

## 12. Remaining Boundaries for the MOTD Feature Stack

- Stable slot IDs are available for editors, per-slot controls, reordered
  layouts and explicit managed-field ownership.
- Existing per-week overrides are the supported way to pin managed movie
  fields; a direct edit to owned href/src/title/alt will be overwritten
  intentionally on the next update.
- Banner/headline/date/footer/next-event management needs explicit scope
  and ownership design, not another full-document render fallback.
- Resizing grids needs a migration UI/policy; current safety checks will
  block a mismatched live layout.
- Preview/readback should be normalization-aware, and durable annotations
  must use surviving attributes/elements, not comments.
- Optimistic concurrency, confirmation/readback of writes, and broader
  job-progress finalization guards remain potential follow-ups, not claims
  of completed implementation.
- Manual HTML outside managed tags is trusted admin content; selective
  merge is not a general-purpose sanitizer of arbitrary existing HTML.
- The final MOTD live-verification paragraph was attempted in CHANGELOG
  but interrupted. At report creation the code release changelog entries
  exist, while that extra verification paragraph is absent. This report
  and persisted runs 6614/6615 are the recorded proof; do not say the extra
  paragraph was committed.

## Source Anchors for Future Work

- [../kryten_webqueue/motd/render.py](../kryten_webqueue/motd/render.py)
- [../kryten_webqueue/jobs/motd_publish.py](../kryten_webqueue/jobs/motd_publish.py)
- [../kryten_webqueue/routes/admin_motd.py](../kryten_webqueue/routes/admin_motd.py)
- [../kryten_webqueue/templates/motd/channel_z.html](../kryten_webqueue/templates/motd/channel_z.html)
- [../tests/test_motd_publish.py](../tests/test_motd_publish.py)
- [../../Kryten-Robot/kryten/__main__.py](../../Kryten-Robot/kryten/__main__.py)
- [../../Kryten-Robot/kryten/state_manager.py](../../Kryten-Robot/kryten/state_manager.py)
- [../../Kryten-Robot/kryten/state_updater.py](../../Kryten-Robot/kryten/state_updater.py)
- [../../Kryten-Robot/kryten/state_query_handler.py](../../Kryten-Robot/kryten/state_query_handler.py)
- [../../Kryten-Robot/kryten/robot_command_handler.py](../../Kryten-Robot/kryten/robot_command_handler.py)
- [../../Kryten-Robot/kryten/cytube_event_sender.py](../../Kryten-Robot/kryten/cytube_event_sender.py)
- [../../kryten-api-gate/src/kryten_api_gate/routes/admin.py](../../kryten-api-gate/src/kryten_api_gate/routes/admin.py)
- [../../kryten-api-gate/src/kryten_api_gate/routes/emotes.py](../../kryten-api-gate/src/kryten_api_gate/routes/emotes.py)
- [../../kryten-py/src/kryten/client.py](../../kryten-py/src/kryten/client.py)
