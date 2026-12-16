# Selected sources · v3.7.2 preview

Only a site administrator in a browser session can authorize a provider.
Use Connectors → Mail, calendars, files and notes. Supply a name and one
explicit source. The connection belongs to the current project. Grant
access in the account that owns the selected source. Switch projects before
starting consent. A callback in a different session or project will be rejected.

Set the server-only client ID and secret pairs in .env.example on the API and
worker. Configure GOOGLE_TOKEN_ENCRYPTION_KEY with a stable base64-encoded
32-byte random key. The existing connector vault encrypts each credential with
its connector ID as associated data. Back up the key separately. Register the
exact HTTPS callback shown in the UI for each provider. Only enable the
read permissions below. Keep query strings out of proxy and API access logs.

| Provider | Client prefix | Permission | Selection |
| --- | --- | --- | --- |
| Outlook | MICROSOFT | Mail.Read | One mailbox folder ID or inbox, last 30 days |
| Microsoft 365 Calendar | MICROSOFT | Calendars.Read | One calendar ID, occurrences from 30 days ago to 90 days ahead |
| OneDrive | MICROSOFT | Files.Read | One folder item ID |
| SharePoint | MICROSOFT | Files.Read.All | Drive and folder item IDs |
| OneNote | MICROSOFT | Notes.Read | One section ID |
| Google Drive | DRIVE | drive.readonly | One folder ID |
| Dropbox | DROPBOX | files.metadata.read and files.content.read | One relative folder path |
| Notion | NOTION | Read content capability only | One shared page ID, top-level text blocks |

The Microsoft client also requests offline access. Provider permissions may be
broader than the selected source. In particular, Files.Read.All and
drive.readonly cover other readable files. Engram limits requests to selected
containers. Use a dedicated account or app folder where possible. Notion
capabilities are configured in the developer console. Use a read-only app.
Disable access logging of callback query strings before a live consent test.

## Obsidian and Markdown

Mount an operator-controlled tree read-only at /run/engram-notes in the worker.
Create a subdirectory named for each permitted project UUID, then a folder
such as Notes containing UTF-8 Markdown files. Enter Notes in Connectors.
Every directory and file is opened relative to a pinned directory descriptor
on Linux. Hidden directories, symlinks, special files and hard links are
excluded or rejected. Only direct children are synchronized. Keep repository
metadata, secrets and unrelated files outside the mount.

## Sync and removal

The scheduler polls bounded snapshots. Stable provider IDs and revisions skip
unchanged downloads. Revisions and content hashes prevent duplicate imports.
Markdown uses a relative filename and content digest. Renaming a Markdown file
retires its old source and creates a new one. Cloud files support TXT, MD,
PDF, DOCX and CSV, with native Google Docs exported as text. Only direct
children are selected. Keep selections under 250 entries, 4 MiB per response
or file and 24 MiB of changed files per run. Larger or incomplete listings fail
without treating unseen items as deleted. Use a smaller folder and retry.

A complete snapshot retires missing documents and pending candidates, including
items outside the rolling date window. Older documents are soft deleted.
Reviewed memories remain. Disconnect stops future syncs, drops local credentials
and retains imported documents. Revoke the external application in the
provider account as well. The connector does not request account-wide session
revocation rights. An invalid refresh grant pauses the affected connection
and shows a reconnect message. Temporary outages leave the schedule enabled.
For a revoked provider grant, disconnect the old source and authorize a new
selection. Check the provider account before granting read access again.

## Qualification

Run backend/tests/test_selected_sources.py against disposable PostgreSQL and
Redis. Set ENGRAM_TEST_MINIO=1 and point MINIO_ENDPOINT at an isolated test
instance to exercise actual object uploads and downloads. The tests create and
remove a separate bucket per case. Provider and AI responses are simulated. Before production enablement,
repeat consent, second sync, change, move, cancellation, revocation and
disconnect with disposable provider accounts. Confirm that reviewed memories
survive and that a different project cannot see the source or review queue.
Record only test results and sanitized run IDs.
