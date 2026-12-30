# Changelog

## 1.12.0.1 - 2026-12-30

- Managed applications sign in automatically with a separate local
  session key and verified user for each process. A missing, expired
  or mismatched binding cannot switch to another account. Ordinary
  environments retain the existing login flow.
- Embedded applications can read the authorized context and tasks
  without installing Toolkit or storing a browser credential.

- Web adapters can issue one-use keys for an authenticated worker and
  verify the initiating user's current Flow permissions on each request.
- Existing login calls remain compatible. The optional web backend
  creates one additional SQLite table on initialization.

## 1.11.0.0 - 2026-12-21

- Resolve symbolic Pipeline Step codes against Flow Steps by entity type,
  allowing Core Sequence Task lookups to use `sequence.step.SEQUENCER`.
- Keep numeric Step ID Task lookups compatible.

## 1.10.0.0 - 2026-12-21

- Implement Core's read-only Task lookup provider contract. Resolve Task
  candidates by exact entity, Pipeline Step ID and role suffix in Task content.
- Preserve duplicate matches for Core to report as ambiguous. The provider
  does not create or update tracker Tasks.

## 1.9.1.1 - 2026-12-02

- Fix the Hours Off balance field mapping to match Flow's configured TimeLog
  schema, so balance reads, allocations and source updates use the right field.

## 1.9.1.0 - 2026-11-25

- Remove the `python-dateutil` dependency. Hours Off timestamp handling now
  uses Python's standard library and the machine's local timezone; production
  workstations must use Europe/Warsaw.

## 1.9.0.0 - 2026-11-25

- Add the direct Flow Hours Off overlay API: FIFO previews, source balances,
  zero-duration allocation records, UUID sessions, same-day withdrawal,
  stale-snapshot checks and reconciliation guards.
- Keep the signed-duration `hours_off` protocol documented for legacy data;
  new overlay integrations must use `redeem_timelog` exclusively.

## 1.8.0.0 - 2026-10-28

- Add optional web authentication for shared applications: browser approval,
  hashed app session IDs, encrypted backend Flow credentials and a separate
  API client for each request. No local/default artist or script fallback.
- Verify browser sessions against Flow on every authentication call; renew
  rejected sessions once without switching users. Support cancellation,
  idle/absolute expiry, persistent registries and per-session logout.
- Add owner checks for queued work and document ComfyUI request, websocket
  and job integration boundaries. Host-app wiring is not installed by this
  API change. Existing desktop authentication remains compatible.

## 1.7.0.2 - 2026-10-22

- Read back the approved token and default site/user from Toolkit's disk cache
  before completing renewal. Reject missing or mismatched saved credentials,
  even when an older token remains valid.
- Record credential-free renewal stages for support diagnostics.

## 1.7.0.1 - 2026-10-22

- Add explicit personal session renewal with verified HumanUser results and
  a distinct expired-session error. Keep existing login return values and
  noninteractive farm behavior compatible.
- Retire cached clients after browser approval; provider-owned connections
  refresh on next use. Expose cache invalidation for external login updates.
- Recover rejected credentials during any login phase with at most one
  browser approval. Network failures do not trigger renewal.
- Prevent overlapping browser approvals within one process and bound personal
  verification without changing normal request settings on returned clients.
- Existing caller-owned connections must be reacquired after renewal.
  Hub 2.29.2.0 refreshes retained plugin clients after explicit renewal.

## 1.7.0.0 - 2026-10-21

- Recognize single-letter version variants such as v005a consistently in
  Core publication snapshots and reference catalogues.
- Accept explicit source file roles through metadata.file_roles while
  retaining automatic classification for other files.
- Preserve explicit true/false movie slate flags. Reject malformed metadata,
  unsupported roles and conflicting normalized roles before authentication.
- Expose MIN_DESCRIPTION_LENGTH = 3; standard publication validation counts
  characters after removing outer whitespace.
- Add noninteractive authentication and project-local Prepro regression
  tests, preserving the previously deployed behavior and shared hotfixes.
- See [publishing contracts and validation](docs/publish_contract_20261021.md).
- Standalone CI skips optional Core integration tests when Core is absent;
  the full release was validated with deployed Core 1.6.2.0.

## 1.6.1.1 - 2026-10-13

- Resolve a single project-local Prepro Library into normalized Core task
  context. Preserve the newer deployed 1.6.1 baseline and its APIs.

## 1.6.1.0 - 2026-10-12

- Linux project and launch paths retry filesystem case matching before being
  rejected as unavailable. Exact existing paths retain priority.
- Optional native Core sessions require Core 1.5.3.0 or newer; mounted storage
  is still required and ambiguous directory names are reported.


## 1.5.0.0 - 2026-10-02

- Provide optional Task, entity and Project thumbnails for the launch card.
- Missing thumbnail fields do not prevent software launches or change assignments.

## 1.4.0.0 - 2026-10-02

- Add read-only exact-Task launch sources with PublishedFile provenance.
- Preserve the deployed Ticket/Note project-association correction.
- Matched release for Hub task-first launch cards; no assignment writes.

## 1.3.0.0 - 2026-10-01

- Add optional lazy `get_task(id).core_session` and dictionary opt-in via `get_task_context(..., include_core_session=True)`. The ordinary dictionary API is unchanged.
- Return no optional session for schema0; report invalid native configuration and unavailable storage explicitly.
- Preserve exact legacy Version paths, storage mappings, author tags and project hierarchy in the Core provider. Never infer Task ownership from a filename alone.
- Requires Core 1.4.1.1 only when native sessions are requested.

## 1.2.1.0 - 2026-10-01

- Permit initial Ticket/Note project associations while retaining all
  update restrictions and server-side authorization.


## 1.2.0.0 — 2026-09-29

- `launch_interactive_login(force=True)` allows explicitly verified non-Qt
  login flows to run from worker threads, including browser-only ComfyUI
  integrations. The default still rejects worker-thread interactive login.
- Document why Qt hosts require the login thread guard and when callers may
  safely bypass it. Existing authentication callers remain unchanged.

## 1.1.0.0 — 2026-09-18

- Launchers can read project-linked software versions and exact platform paths.
- Direct Shot/Asset launches retain project OCIO configuration and resolve
  relative LUT paths beside that configuration.
- Includes the changes prepared in local builds 1.0.1.1 and 1.0.1.2.

## 1.0.1.2 — 2026-09-18

- Preserve project OCIO configuration in direct Shot/Asset launch contexts.
  Relative shot LUTs now resolve beside the selected config, including
  projects with nested ACES folders. Public signatures are unchanged.

## 1.0.1.1 — 2026-09-18

- Expose project-linked Software Versions to launchers, including exact
  version labels, product links and Windows/Linux executable paths.
- Reject missing linked records instead of selecting a fallback version.

## 1.0.1.0 - 2026-09-15

- Defer interactive authentication requested by worker threads to sign-in
  from the application window; do not start background browser requests.
- Keep the existing `(None, None)` login failure contract and valid cached
  connections. Background failures are warnings, preventing error cascades.
- Existing public signatures are unchanged.

## 1.0.0.1 — 2026-09-08

- Consolidate the pending Core provider, direct entity membership, reference
  discovery, UUID publication indexing and recovery work into the 1.0 series.
- Keep review publishing as output plus Version; geometry-only local output
  retains its manifest-only result shape. Consumers must handle local results
  without a tracker Version ID.
- Synchronize package, runtime and legacy shim version declarations. The shim
  previously still advertised 0.14.2.
- Compare three/four-part versions with an omitted build treated as zero;
  avoid false update prompts for equivalent `1.0.0` and `1.0.0.0` labels.
- Adopt Major.Minor.Fix.build: local builds increment only the fourth number;
  semantic release changes are selected once before committing/pushing.
- No provider protocol, API or deployment change is made by this version bump.
  Entries below 1.0 and above 0.12 describe unreleased development iterations.

## 0.17.1

- Permit validated script/sequence Version registration without a preview when
  upload_preview=False. Required context, description and ranges still validate.

## 0.17.0

- Preserve exact Core dependency links and file metadata on Versions and their
  UUID manifests. Accept verified VENDOR-tagged Group identity for submissions.
- Geometry-only local publishing retains its no-Version behavior. Existing
  direct publishers still require a preview when requesting preview upload.

## 0.16.0

- Mirror new Core-configured publications into per-Task UUID JSON manifests,
  using Version.sg__publish_uuid. Supply normalized Version snapshots to Core
  for explicit backfill and repair without creating Versions.
- Geometry-only publishes without previews now complete locally by default;
  no Version, upload or PublishedFile is created. `registration="tracker"`
  explicitly retains the previous behavior; `registration="local"` can opt
  other exports into local publication. Local results have `local_only=True`
  and `manifest_path`, and do not contain a Shotgun Version `id`.
- Existing export_to_json and the machine-local SQLite publish log remain
  available. They are distinct from the shared Task publication index.
- Direct publishers require Core configuration for local-only completion.
  They never silently fall back to creating a Version if indexing fails.
  Tracker publication index failures are logged for explicit Core sync repair.

## 0.15.0

- Isolate normal authenticated provider clients per calling thread.
- Supply direct Scene, Sequence, Shot, Asset and Task relationships with
  explicit direction through the Core provider protocol.
- Keep publication Version-only; source paths and uploads remain supported.
- Supply Version-backed reference discovery for exact Tasks and same-entity
  upstream Steps, retaining paths and numeric ordering.


## 0.14.2

- Refresh the managed NL Hub package after adding launcher project-cache
  discovery to the provider.

## 0.13.0

### Added

- Added read-only provider launch resolution for an exact Version ID, with
  normalized Project, entity and optional Task links and script path sources.
- Added configurable source fields and an explicit application-version field,
  validated against the Version schema. No Version-code inference, latest
  Version search, or implicit movie/frame fallback is performed.
- Added Task lookup restricted to the supplied linked entity.
- Preserved semicolons and command-like characters in custom source fields;
  only the publisher's documented path-list fields split on semicolons.

### Compatibility

- These provider APIs are backward-compatible additions from 0.12.0 to 0.13.0.
  Existing provider methods and protocol version 1.0 are unchanged. Hub/core
  consumers can adapt the returned mappings to their generic launch models.
- Synchronized package metadata, runtime version, and the root compatibility
  shim, which still reported 0.11.0.

## 0.12.0

### Added

- Index standardized diagnostic application version and build metadata in
  `affected_versions`, including host applications such as Nuke and 3ds Max.

## 0.11.0

### Added

- Added metadata schema version 2 for technical Tickets. Stable error identity
  is stored separately from affected application, Python, platform, and package
  versions in `sg_metadata_json`.
- Added synchronization of ShotGrid's existing `sg_occurances` field with the
  canonical JSON `occurrence_count`.
- Synchronized the runtime module, compatibility shim, and package metadata on
  version 0.11.0 so reported `nl_sgtk` versions are reliable.

### Changed

- Error deduplication now matches the same reporter and normalized error
  code/signature while excluding volatile timestamps, elapsed durations,
  memory addresses, log sizes, and other per-occurrence telemetry. Repeated
  Nuke `AbnormalExit` reports no longer receive different identities merely
  because they arrived seconds apart.
- Session IDs no longer merge different errors from one application session.
- Correlated occurrences merge their observed version sets and continue to add
  a linked Note with the fresh diagnostic attachments.
- Active canonical Tickets are preferred over resolved legacy duplicates. If
  the only canonical match is Resolved or Closed, a verified recurrence
  reopens it to Open instead of creating a new Ticket or leaving it closed.

### Compatibility

- This is a backward-compatible user-facing capability update. Existing
  `create_ticket` calls and arguments are unchanged. New Ticket metadata uses
  schema version 2; existing schema version 1 records remain readable and have
  their stable identity reconstructed from the stored metadata when matched.
- The package minor version moves from 0.10.0 to 0.11.0.

## 0.10.0

### Added

- Added canonical, redacted Ticket correlation metadata in
  `sg_metadata_json`, including session ID, error fingerprint, reporter,
  occurrence timestamps, and occurrence count.
- Added `session_id` and `deduplicate` options to `create_ticket`.
- Repeated open error reports now create a linked Note and upload fresh logs or
  screenshots to that Note. `TicketResult` exposes `created`, `note`, and
  `note_id` so callers can distinguish a new Ticket from a correlated event.

### Compatibility

- This is a backward-compatible capability addition. Error reporting now
  deduplicates by default; callers that require one Ticket per report can pass
  `deduplicate=False`. Manual reports (`was_error=False`) remain independent.
- The package minor version moves from 0.9.2 to 0.10.0.

## 0.9.2

### Added

- Added `was_error` to `create_ticket`, writing the new ShotGrid Ticket field
  `sg_was_error`. Technical reports default to `True`; manual report flows can
  pass `False`.

### Compatibility

- This is a backward-compatible API addition. Existing technical-report calls
  require no changes and are marked as originating from an error.

## 0.9.1

### Fixed

- Changed enum-based Ticket routing to validate only the stable ShotGrid Group
  ID. Group names are now read dynamically, so renaming a configured
  Development Group does not prevent technical reports from being created.

### Compatibility

- This is a backward-compatible routing fix. Enum names, Group IDs, function
  signatures, and caller-supplied Group/HumanUser routing remain unchanged.

## 0.9.0

### Added

- Added the Qt- and DCC-independent `nl_sgtk.tickets` module for authenticated
  technical Ticket creation.
- Added `PipelineGroup` and the requested `pipeline_group` alias with
  `PIPELINE`, `COMFY`, `MAX`, and `HOUDINI` members. They route to Pipeline
  Development, ComfyUI Development, 3DMax Development, and Houdini Development
  respectively.
- Added enum-based `TicketType` and `TicketPriority` contracts while allowing
  callers to supply a complete Group or HumanUser entity link as the recipient.
- Aligned enum values with the live Ticket schema. `ERROR` safely aliases
  `BUG`, `REQUEST` aliases `FEATURE`, and native Software Need, Data Wrangling,
  and Urgent values are available.
- Added structured metadata formatting with automatic reporter and UTC
  occurrence information, deterministic values, and secret redaction.
- Added validated multi-file attachments and immutable `TicketResult` output.
- Added specific validation, authentication, schema, routing, creation,
  readback, and partial-attachment exceptions.
- Added `REPORT_API.md` with a compact integration example and option summary.

### Safety

- Ticket fields and enum values are checked against the live ShotGrid schema
  before creation.
- The configured `00_IN_HOUSE` Project and selected Development Group, or a
  caller-supplied Group/HumanUser, are verified before writing.
- Every created Ticket is read back before attachment uploads start.
- Attachment paths are validated before Ticket creation. Partial upload errors
  retain the created Ticket ID and successful paths so callers do not blindly
  create duplicates.
- Common tokens, credentials, passwords, bearer values, and session-bearing
  URL queries are redacted from metadata and content.

### Compatibility

- Existing APIs and Toolkit behavior are unchanged. The new Ticket API is
  additive and bumps the package minor version from 0.8.0 to 0.9.0.

## 0.8.0

### Added

- Successful logins now maintain a concurrency-safe, indexed user profile
  cache in `~/.nolabel/local/nl_core/nl_core.sqlite3` for use by `nl_core`.
- Cached profiles include non-secret ShotGrid identity, department,
  permission rule set, group, project, email, and account-status data, plus a
  JSON refresh-status record and timestamps.
- Full profile data refreshes at most once every 24 hours, while every login
  updates `last_accessed`. Profiles unused for more than 90 days move to the
  separate `nl_sgtk_user_data_old` archive table.

### Fixed

- Concurrent login processes now coordinate profile refreshes through a
  recoverable SQLite lease instead of issuing duplicate ShotGrid queries.
- Concurrent first-time database connections tolerate the transient Windows
  lock raised while another connection enables WAL journal mode.
- Failed ShotGrid refreshes preserve the last successful profile, update
  `last_accessed`, record a non-secret failure status, and clear the lease for
  a later retry.
- Login and ShotGrid payloads are explicitly allowlisted so unexpected
  credential or session fields cannot be written to the cache.
- Existing pre-lease 0.8 cache tables are migrated in place.

### Compatibility

- Existing `nl_core` tables and schema ownership are unchanged. User-cache
  write failures are non-fatal to authentication. No credentials or session
  tokens are stored. This backward-compatible capability bumps the minor
  version.
- Compact rows returned by `get_user_tasks()` now preserve their ShotGrid
  `id` and `type`. Existing fields and function signatures are unchanged, and
  callers can pass a selected row's `id` directly to `get_task_context()`.

## 0.7.0

### Added

- Added `published_files_enabled(project=None)` as the future project-settings
  integration point. It intentionally returns `False` for every project in
  this release, so PublishedFile creation and repair remain globally disabled
  while Version creation and movie upload stay active.
- Added `PublishedFilePublishError`, which exposes the created Version ID and
  publish UUID when an enabled PublishedFile batch fails.

### Fixed

- Each `sgtk_login()` call now receives a deep-copied ShotGrid client from the
  cached authenticated session, avoiding shared-client concurrency failures.
- PublishedFile `path` values now use ShotGrid's `{"local_path": path}` shape,
  while `sg_path_string` remains a plain string.

### Compatibility

- PublishedFile registration cannot be enabled in this release. The reserved
  feature-gate function will be connected to project settings in a future
  implementation. This capability release bumps the minor version.

## 0.6.2

### Fixed

- Updated the GitHub Actions checkout and Python setup actions to their
  Node.js 24-compatible major versions, removing Node.js 20 deprecation
  warnings from the test matrix.

### Compatibility

- This patch changes only CI configuration; runtime behavior and public APIs
  are unchanged.

## 0.6.1

### Fixed

- Made the provider tests self-contained on clean CI runners by supplying a
  non-routable ShotGrid URL during test collection.

### Compatibility

- This patch changes only test setup; runtime behavior and public APIs are
  unchanged.

## 0.6.0

### Added

- Added the `NlSgtkProvider` entry point for tracker-neutral `nl_core`
  integration.
- Added SGTK-first Task context and output-aware Version/PublishedFile
  discovery, including partial Version collision protection.
- Added idempotent registration preflight by publish UUID, Task, path, and
  Version code.
- Added recovery that reuses a Version and repairs missing PublishedFiles.
- Added Windows and Linux CI coverage for Python 3.9 through 3.13.

### Compatibility

- Authentication and ShotGrid access remain inside `nl_sgtk`.
- Existing public helpers remain backward compatible.

## 0.5.0

### Added

- Added `ShotgunPublish` as a public publishing API for creating ShotGrid `Version` records and related `PublishedFile` records.
- Added support for publishing files into movie, frame, geometry, and script path fields.
- Added JSON import/export helpers for publish payloads.
- Added validation controls for trusted or already-verified publish payloads.
- Added per-publish UUID tracking through the ShotGrid `sg__publish_uuid` field.
- Added local publish state registration in `~/.nolabel/.data/context_logger.db` for NL Hub workflows.
- Added public API documentation for the new publishing workflow.

### Changed

- Updated the README to mention ShotGrid publishing support and outline planned publishing-related improvements.

### Compatibility

- This is a backward-compatible minor release. Existing APIs remain available.

## Reconstructed History

These entries were reconstructed from git commits, version declarations, and tags. Tags are present for `0.2.0`, `0.2.1`, and `0.3.2`; the other historical version entries are based on version bumps found in the repository history.

## 0.4.3

### Changed

- Moved the package implementation into the `src/nl_sgtk` layout.
- Added a root-level compatibility shim so older consumers that import or inspect `nl_sgtk.py` can still resolve the package and version.
- Switched package metadata to the `pyproject.toml` project version.

### Compatibility

- Existing imports remain supported through the compatibility shim.

## 0.4.2

### Added

- Added `API.md` as a public API reference for the main `nl_sgtk` functions.
- Added repository maintenance instructions for keeping API documentation in sync with public API changes.

### Changed

- Prioritized ShotGrid script-user authentication when `STUDIO_SCRIPT_NAME` and `STUDIO_SCRIPT_KEY` are configured.

## 0.4.1

### Changed

- Cached only successful `sgtk_login()` results so failed login attempts are not reused.
- Set the current ShotGrid host during interactive login.

## 0.3.2

### Added

- Added a helper for resolving the current ShotGrid user.

### Changed

- Reverted an earlier login-cache change before it was reintroduced in `0.4.1`.

## 0.3.1

### Added

- Added storage path normalization helpers.
- Added ShotGrid local storage lookup support.
- Added richer task and entity context data for Shot, Asset, and Project workflows.

### Changed

- Improved task environment payloads so expected keys are present consistently.
- Mapped OCIO paths through configured storage roots.
- Hydrated environment data in parsed entity contexts.

## 0.2.3

### Changed

- Pinned the `tk-core` dependency to a specific version for more predictable installs.

## 0.2.2

### Fixed

- Fixed string formatting in the version update checker for broader Python compatibility.

## 0.2.1

### Added

- Added an import-time update check that compares the local `nl_sgtk` version with the remote version.

## 0.2.0

### Changed

- Bumped the module version to `0.2.0`.

## 0.1.0

### Added

- Added initial package metadata and setup configuration.
- Added the first `nl_sgtk` module implementation.
- Added initial README documentation.
# 0.14.0

- Add current-user, entity launch-context, enriched assignment, and Task
  workfile candidate APIs for the NL Hub DCC launcher adapter.

# 0.14.1

- Add lightweight Project launch resolution and cache LocalStorage mappings
  for low-latency NL Hub software menus.

## Offline Projects rollout

Add resumable UUID registration, original artist verification and upload checkpoints; retain custom entities via Task.


## Integration corrections - 2026-10-09

1.6.0.1: strict/noninteractive authentication, no interactive session renewal or script fallback on directrender. Retain independent shared version.

## 1.5.1.0 - 2026-10-12

- Linux project and launch paths retry filesystem case matching before being
  rejected as unavailable. Exact existing paths retain priority.
- Optional native Core sessions require Core 1.5.3.0 or newer; mounted storage
  is still required and ambiguous directory names are reported.
