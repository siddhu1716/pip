# Local memory records

## Windows profile migration in Desk 0.2

Schema version 2 adds imported saves, origins, import history and versioned checkpoints with durable focus deadlines to the existing screenshot database. Existing screenshot IDs, captures and image bytes are preserved. Each explicitly selected legacy folder gets a consistent SQLite backup and verified media. Saved items remain scoped to their source import, including multiple original URLs that share a legacy content ID. Independent managed copies let the new Desk reopen media after the old profile or safety backup moves.

The active Desk reads saved notes, links, images and videos, their project and reason, source events, checkpoint versions and associated focus state. Older checkpoint events and project settings supply missing versions where supported. The original journal in the backup can contain other journal history, pairing values and preferences. The importer does not enable legacy capture, cloud integrations, listeners or connector credentials. [Windows workflow and recovery](windows-work-loop.md) · [Migration schema](../crates/pip-core/src/migration.sql)

## Sprint 0 screenshot library

Pip Desk stores explicitly selected images in `screenshot-library.sqlite3` under the per-user application directory for `app.pipcompanion.desk`. Schema version 1 writes two records in one transaction. `originals` holds the SHA-256 content ID, format and exact bytes. `captures` holds the filename, project, reason, picker origin, save time and searchable text. Saving the same file with a second reason creates a second capture. Retrying the same capture reuses its record.

The file picker gives the interface a temporary selection token. Saving records only the filename from the selected path. **Open original** takes a content ID, verifies the stored bytes and materializes a copy under `originals/` for the system viewer. The database and these copies persist in the local user profile. This milestone reads and writes its own database. The legacy mappings and migration acceptance cases below are for the next stage. [Schema](../crates/pip-core/src/schema.sql) · [Workflow](shared-screenshot.md)

Desk 0.5.2 adds three origins to `captures` without changing its tables. **Window capture** is a PNG of a window or screen the user picked in the circle overlay, named after the window's title. **Pasted image** and **Dropped file** keep the picture's own name, without folders, and the extension of what it contains. A save no longer asks for a project or reason first. **Add a note** later updates that capture's project, reason and searchable text in place. If the new note makes it identical to an earlier capture of the same picture, the later capture is removed and the earlier one is kept. A circled part is never stored. [Saving tests](../crates/pip-core/tests/saving.rs) · [Capture tests](../crates/pip-core/tests/capture.rs)

### Memory plugins

Pip's own library is always on: the screenshot library above, the phone inbox and imported saves, searched together on Home. LearnKit is optional procedural memory that learns the steps Pip takes for a request. It keeps its records in its own database, outside the Desk profile, and Pip reads them only through LearnKit's read-only MCP tools. Supermemory remains an opt-in connection of the Windows 0.6 desktop and its local mirror. Pip Desk doesn't send anything to it. [Data boundaries](threat-model.md)

## Phase 0 inventory

| Input | Records and semantics to retain |
| --- | --- |
| Full Windows and Mac desktop profiles | `journal.sqlite` holds `saves`, multiple `source_event` origins per artefact, `events`, versioned `project_checkpoint` records and profile `settings`. `saved-media/` holds original image/video bytes. `saves_fts` and `save_vector` are derived. The same database can also contain device, invitation, focus-delivery and audit tables. |
| Native Mac preview | `library.sqlite3` holds integer-keyed `saves(id,body)`, a singleton `checkpoint(project,step)` and `focus_sessions` with start, deadline and optional end. Older inputs may lack the focus table. Its importer reads the original in a SQLite read transaction and marks completed imports. [Native layout](../macos/Library.swift) · [Existing importer](../macos/migrate.py) |
| Portable library | The archive carries selected save fields, origins and managed originals. It is an artefact interchange format. An operating profile additionally holds checkpoints, focus, journal and settings. [Archive implementation](../memory_archive.py) |

### Mapping into the shared core

Keep the full desktop's existing content ID. Image and video IDs hash the original bytes. For links and notes retain Pip's canonicalization and type-specific hashing so existing references resolve. A media source is the managed filename; a link source is its original URL; a note source contains its text. Keep these meanings separate when populating `type`, `source`, `source_uri`, `content_hash`, creation time and user context. Preserve provenance records and project membership. Assign a stable project ID for each legacy project and retain its display name. Preserve unassigned items. Keep checkpoint version IDs and `supersedes_id` intact.

For the Mac preview, classify URL-only rows as links and other rows as notes using the existing importer fixtures. Keep their native source identity or a stable import mapping. Record the preview origin. An unknown original save time or confidence stays unknown; record import time separately. If a preview has already been imported into a full profile, reconcile the content and checkpoint mapping before inserting. A completed focus session must stay completed. An expired deadline must not restart focus or unblock a phone. Define retention explicitly for new records and preserve user-authored text on repeat imports.

### Migration and recovery acceptance

1. Start from disposable copies of a full Windows profile, a full Mac profile and a native Mac preview. Capture a consistent SQLite backup, managed originals and their hashes, record counts and checkpoint lineage. Coordinate with writers before copying media. Keep backups under the same user's local account.
2. Import into a sibling profile using versioned, additive migrations. Stage originals and record an import mapping and completion state. An interrupted import must be recoverable without modifying the source. Verify identical record IDs and hashes after a second run. Rebuild FTS and embeddings from the imported records.
3. Check both profiles with SQLite integrity and foreign-key checks. Reopen an original after moving its source, search by its reason, resume the correct project and expire a focus timer offline. Validate empty profiles, repeated notes, multiple origins, missing media and an input that became unreadable. Surface an unresolved original by name.
4. Switch to the new profile only after checks pass. Roll back by returning to the original profile. Keep the source and backup available through acceptance. Preserve the ability to export new work created after cutover before rollback. Credentials, bearer URLs, OS grants and consent settings require their own migration decision.

The first shared screenshot test uses a synthetic profile. The later 50-item round trip adds export, import and delete, including derived objects. A local Phase 0 probe already recovered the same PNG bytes by reason after a library reopen and source move in the Python implementation. It exercised the reference behavior for the future port.

## Existing desktop behavior

An artefact is an explicit save. Its durable ID is the digest of a canonical URL, note text or original media bytes. A record includes the type, source, display title, creation time, project, reason, derived OCR and analysis. The original source URL or exact media is preserved. Repeated submissions can add a reason to the same artefact.

Preferences are explicit journal events. Project checkpoints describe the user's current objective and next action. Episodes represent timed journal entries. Journal settings and connector credentials belong to the profile. An artefact archive is for the saved library and its originals.

The first memory migration must preserve existing IDs and records. Updating or removing a source must update derived local data. Backups made by the user remain under their control.
