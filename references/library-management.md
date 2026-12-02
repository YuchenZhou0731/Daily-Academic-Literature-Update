# Search, membership and private notes

`library_items` records papers the user already has. Raw metadata in `papers` remains separate: collection stores candidates before selection. Normal `prepare` excludes members and archived papers. `archive` rechecks membership in a write transaction, preventing a paper added after preparation from entering a new routine report. Retry an existing pending delivery from its report.

Archival, explicit admission, favoriting or saving a personal note creates membership. Removing a star or clearing a note does not make a paper new. Automatic full-text reading queues do not create membership before archival. DOI and provider identifiers establish identity; normalized title/year is the fallback. Conflicting nonempty DOIs are not merged solely for matching titles. Do not assume a preprint and journal version are equivalent without shared identifiers.

## Online lookup and admission

The interactive page accepts DOI, DOI links or titles. Exact library matches return locally. Crossref supplies DOI/title metadata; DOI misses can use DataCite. Configured OpenAlex can supplement unmatched searches using the existing protected key and free-allowance checks. Provider failures are shown separately from zero matches. No new account or model API key is required.

Search results are not admitted until the user selects **加入文献库**. Existing records offer **已在库中 · 查看**. A result identifier expires after 15 minutes and binds admission to server-retrieved metadata. Check title, authors, year and version before selecting an ambiguous title match. Admission preserves the paper outside daily topic/date filters and excludes it from future routine recommendations; it does not star, mark read, generate a report or send a notification.

Commands use `python -I -B scripts/digest.py --workspace "xxx"` followed by:

- `catalog search --query "xxx"`: search without admission.
- `catalog add --doi "xxx"`: resolve a unique DOI and admit it.
- `catalog add --key "xxx"`: admit a stored record.

## Notes and counts

Every paper has a collapsible note editor. **保存备注** stores plain text locally; library search also matches saved notes. Drafts survive page filtering/sorting. Save before leaving; a dirty draft triggers the browser's leave-page prompt. Concurrent edits use revision checks: a stale editor retains its draft rather than overwriting newer text.

- `note show --key "xxx"`: read text and current revision.
- `note set --key "xxx" --file "xxx" --revision xxx`: save a UTF-8 text file against that revision. An empty file clears the note while retaining its version and membership.

Notes are private observations, not published-paper evidence or keyword-learning inputs. Scheduled collection does not edit them. Static HTML is a snapshot; use the interactive library to search online and edit notes.

Counts distinguish **当前显示**, **已入库** and **待筛选候选**. Filters change the displayed count only; raw metadata is excluded from library totals. **已入选日报** records archival selection; successful delivery timestamps are separate.

## Upgrade an existing workspace

Back up the private workspace and stop its old library service before replacing code. Keep the same workspace and restart the service afterward. On first use, a one-time migration admits stored records from the previous `library/library.json` snapshot, existing favorites and reading queue. Archived papers are also members. It preserves paper payloads, reports and deliveries; raw cache records outside those sets remain candidates. Later snapshots do not trigger migration again.

If the old snapshot is absent, archived/favorite/reading history still migrates. If it is malformed, restore a valid snapshot before retrying. Do not copy someone else's database, keys, personal notes or scheduler identity into an installation.
