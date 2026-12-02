# Configuration

The private workspace's `profile.json` is editable. Use `workspace.py configure` to validate changes and retain a backup. Every user-fillable value in `assets/profile.default.json` and `examples/` is `xxx`. No research presets are included. Schema version, confirmation state, protected-key storage and delivery history are maintained separately from user preference placeholders.

Replace every `xxx` before confirmation. Use native JSON numbers and booleans where required; clear unused optional strings/arrays instead of leaving placeholders. `doctor` lists unresolved fields. Partially filled drafts can be saved, but cannot be confirmed or collected.

| Field | Meaning |
|---|---|
| `topics` | Arbitrary research topics with stable IDs, labels, queries and keyword groups |
| `digest.max_papers` | Maximum selected papers per digest, 1–100; no minimum |
| `digest.publication_types` | Allowed source-reported types, such as `journal-article`, `review`, `proceedings-article`, `preprint` |
| `digest.include_preprints` | Permit preprints; separate labels remain mandatory |
| `digest.include_title_only` | Permit candidates without an abstract; only tentative relevance is allowed |
| `language` | `zh-CN` or `en` for analysis and digest presentation |
| `timezone` | User-selected IANA timezone (`xxx` in templates); accounts for daylight saving |
| `schedule` | Intent: enabled, manual/daily/weekly, HH:MM, and weekday codes; does not register a task |
| `delivery.channel` | `local`, `codex`, or `connector`; external delivery needs a real authorized connector |
| `journals` | `mode`: any/prefer/only; `names`: named preferences or whitelist; `exclude`: exclusions |
| `journal_watch` | Optional Crossref journal discovery using verified journal names and ISSNs |
| `sources` | crossref/arxiv/openalex/scopus; authenticated sources need the user's keys |
| `selection_guidance` | Freeform scientific preferences applied by the reviewing assistant |
| `excluded_terms` | Whole normalized terms excluded from eligible candidates |
| `collection.publication_age_days` | User-filled recent-publication window; imprecise dates retain their precision |
| `collection.initial_days` / `overlap_days` | Discovery lookback and overlap; not guaranteed database completeness |
| `collection.page_size` / `scopus_page_size` | User-filled independent page sizes, bounded by the account's verified access |
| `collection.max_pages` / `max_runtime_seconds` | Per-query page and collection runtime budgets |
| `collection.contact_email` | Optional contact for metadata requests; keep it in the private workspace |
| `learning.enabled` | Enable local preference learning from explicit favorites |
| `learning.max_keywords` / `max_score_boost` | 1–40 displayed terms; bounded candidate bonus from 0 to 12 |
| `learning.background_limit` / `seed_terms` | 1–5000 background records; optional user terms, empty array when unused |
| `library.interactive` / `port` | Enable the loopback service; port 0 chooses a free port |
| `library.high_impact_threshold` | Nonnegative JIF threshold; a badge requires a strictly greater verified value |
| `summary.fulltext_first` | Boolean; attempt lawful full text for selected recommendations before summarizing |
| `summary.max_access_routes_per_paper` | Integer from 1 to 10; bounded access attempts per selected paper |

## Topic example

```json
{
  "id": "xxx",
  "label": "xxx",
  "queries": ["xxx"],
  "require_all": [["xxx"]],
  "boost_terms": ["xxx"],
  "exclude_title_terms": ["xxx"],
  "context_any": ["xxx"],
  "require_title_any": ["xxx"],
  "subtopic_rules": [{"label": "xxx", "terms": ["xxx"]}]
}
```

Each `require_all` group must match at least one alternative in the actual title or abstract. Groups combine with AND. Boost terms only affect candidate ordering. Missing terms can cause false negatives; broad terms can cause false positives, so the assistant reviews the returned pool.

Optional `context_any` requires one contextual term in the title/abstract; `require_title_any` requires one term in the title itself. Clear these arrays when no additional constraint is wanted.

## Preference patch example

```json
{
  "timezone": "xxx",
  "schedule": {"enabled": "xxx", "frequency": "xxx", "time": "xxx", "weekdays": ["xxx"]},
  "digest": {"max_papers": "xxx", "include_preprints": "xxx"},
  "sources": ["xxx"],
  "journals": {"mode": "xxx", "names": ["xxx"], "exclude": ["xxx"]},
  "selection_guidance": ["xxx"]
}
```

Fill journal names using verified names. `prefer` changes ranking; `only` excludes nonmatching journal records. A permitted preprint is evaluated separately from a journal whitelist. Explicit journal exclusions still apply. The helper synchronizes the `preprint` publication type when changing `include_preprints` without an explicit type list. Enabling preprints does not enable an additional source by itself.

No journal metrics or domain lists are bundled. The assistant can verify JIF values against accessible primary sources and store a private `journal-metrics.json`; see [bibliometrics.md](bibliometrics.md). JCR/CAS ranks and institutional lists need separate dated evidence. Different providers classify document types differently; an unknown type is not silently called a journal article.

`preferences_confirmed`, `previously_delivered_dois` and stored deliveries serve different purposes. The first records onboarding completion; the latter two prevent duplicate notifications. Configuration edits must not clear delivery history. Keys live in protected storage; `credentials` contains references only.

Older profiles without `summary` use full-text-first with up to four access routes; set `fulltext_first` to false for an abstract-only preference. All new template values remain `xxx`. File attachment alone never marks full text read.

The static library UI and reading-card labels currently use Chinese. English digest reports and agent-written analysis are supported. The configured timezone controls report dates; API discovery windows retain their documented source-date semantics.
