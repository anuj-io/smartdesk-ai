# Ticket service

Create a `TicketService(db_path: Path, settings: Settings)` from
`smartdesk.tickets`. Use a stable, unique conversation ID for each chat.

- `submit(thread_id, TicketDraft)` validates and pauses for review. It returns
  an empty dict. Repeating the same pending submission is safe.
- `pending(thread_id)` returns the draft awaiting a decision or an approved
  creation retry, or `None`. After a creation error, call `decide` with
  `APPROVE` again to check or retry the recorded operation. Editing or
  cancelling is available before approval.
- `decide(thread_id, TicketDecision)` resumes the checkpoint. Approval returns
  an issue dict, editing returns `{"draft": TicketDraft}`, and cancellation
  returns an empty dict. Submit the corrected draft for a new approval.
- `list_tickets(email)` returns issue dicts for that employee.
- `detail(email, number)` returns an issue dict after checking ownership.

Issue dicts contain `number`, `title`, `url`, `status`, `labels`, and
`comment` (the latest comment body, or an empty string). Errors use
`TicketError`, a `ValueError` with a user-safe message.
If the draft has no domain, the service suggests HR for common HR terms and
IT otherwise. Show the resulting pending draft and allow a correction before
approval.

The chat can suggest an editable summary and description from recent user
messages. The ticket service still validates the finished draft, and only
explicit approval can trigger creation.

With an empty GitHub repository setting, tickets are simulated and persisted
in SQLite and use `local://tickets/<number>` URLs. Configure a dedicated
**private** repository and a token with
Issues read/write and repository metadata read access for GitHub integration.
Checkpoints, ownership mappings, and simulated issues are local sensitive
data. Keep the database out of source control. Email lookup is a demo identity
mechanism and does not authenticate employees.

The graph pauses at a LangGraph interrupt and resumes into a separate creation
node only after approval. SqliteSaver persists the checkpoint. A separate
SQLite guard file serializes operations across processes, and a creation
journal records intent before the GitHub POST. GitHub has no issue creation
idempotency key. If the response is lost, the service searches the private
repository for the request marker before linking the issue. If no match is
found, it stops without posting again. A ticket administrator must inspect
the repository and journal before clearing an unconfirmed request for retry.
Stop the application and back up the database before any manual repair. Only
reset a `creating` journal entry to `ready` after confirming no issue exists
and no request is still in flight. Retain the checkpoint and request ID.

Run the credential-free tests with
`PYTHONPATH=. python -m pytest tests/test_tickets.py -q`. GitHub responses
are mocked. Live creation and lookup require a separate private test
repository and have to be verified independently.

## SQLite backup and restore

Every confirmed issue is recorded in `ticket_snapshots` with the original summary,
description, department, external number, URL, status, labels, latest comment and
UTC observation time. Join `ticket_links` on backend and number for ownership.
The archive covers tickets created through this installation. It refreshes on
lookup, without background polling. Temporary outages can return a dated copy
for the same owner. A rejected ownership check never falls back to the cache.

Approval and changed GitHub snapshots trigger an atomic replacement of
`data/smartdesk.sqlite.sql`. This is a rolling full database export, including
employee emails, chat history and LangGraph checkpoints. Keep it private. A copy
on the same disk cannot protect against loss of the machine. For a separate
dated export and a restore into a **new** file, use these commands.

```sh
uv run python -m smartdesk.backup --output backups/helpdesk-$(date +%Y%m%d-%H%M%S).sql
sqlite3 restored.sqlite < data/smartdesk.sqlite.sql
sqlite3 restored.sqlite 'PRAGMA integrity_check; PRAGMA foreign_key_check;'
SMARTDESK_DB_PATH=restored.sqlite uv run streamlit run app.py
```

Expect `ok` and no foreign key violations. Restore only a trusted dump. Stop the
old instance before using a restored database with live GitHub. Check for issues
created after the backup before resuming old pending drafts.
