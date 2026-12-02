# Full-text reading

Use this workflow for selected recommendations when `summary.fulltext_first` is enabled, or when the user explicitly requests reading a saved paper. Limit attempts to `summary.max_access_routes_per_paper` per selected paper. Use supplied local files, public/OA text or already authorized access; no new registration, login helper, purchase or bulk download. Check title, DOI, completeness and source version. Keep canonical source URLs without session parameters.

All commands use `python -I -B scripts/digest.py --workspace "xxx"` followed by:

- `reading add --key "xxx" --reason "xxx"`: record reading intent; idempotent.
- `reading attach --key "xxx" --file "xxx" --source-url "xxx"`: copy a source into the workspace by its SHA-256; status becomes full-text ready. It does not read or validate the scientific content.
- `reading show --key "xxx"`: obtain the managed source path and exact hash.
- `reading access --key "xxx" --outcome xxx --reason "xxx" --source-url "xxx"`: record `available`, `unavailable` or `failed` with the actual result. A network error does not prove missing institutional entitlement.
- `reading review --key "xxx" --card "xxx"`: validate and save a versioned full-text card after the actual reading.
- `reading tag --key "xxx" --topic "xxx" --subtopics "xxx"`: correct library organization without modifying archived digests.

Use suitable PDF reading tools for PDFs. If the source is scanned, incomplete, a preview, or inaccessible, preserve the ready/queued state and explain the remaining evidence gap. Do not mark it read based on file size, filename, an abstract, or existence alone.

The card format is:

```json
{
  "paper_key": "xxx",
  "source_sha256": "xxx",
  "reading_scope": "fulltext",
  "summary_schema": "2",
  "source_version": "xxx",
  "version_note": "xxx",
  "summary": "xxx",
  "objective": "xxx",
  "method": "xxx",
  "result": "xxx",
  "conclusion": "xxx",
  "limitations": "xxx",
  "relevance": "xxx",
  "next_action": "xxx",
  "model_assumptions": "xxx",
  "data_validation": "xxx",
  "reproducibility": "xxx",
  "evidence": [
    {"field": "method", "locator": "xxx", "support": "xxx"},
    {"field": "result", "locator": "xxx", "support": "xxx"},
    {"field": "conclusion", "locator": "xxx", "support": "xxx"}
  ]
}
```

Replace `xxx` with verified identifiers, hashes and evidence-grounded content. `source_version` is `publisher`, `preprint`, `accepted-manuscript` or `user-supplied`; retain the version even when bibliographic metadata describes the journal article. `reading_scope`, `summary_schema` and evidence fields above are schema constants. Read the complete main text, methods, results, discussion and relevant figures/tables. Distinguish results, conclusions, author-stated limitations and reader discussion. Separate supporting-information files require their own stated scope.

The script checks source identity, required sections and method/result/conclusion evidence. TXT/Markdown excerpts must occur in the attached text; normalization preserves signs, units and punctuation. PDF excerpts require reader verification. These checks do not establish scientific correctness. Cards and sources are versioned; a new source resets readiness while retaining the old card. Missing/changed files are flagged for review.

Use `reading_basis: "fulltext"` and the managed `source_sha256` in a digest analysis only after a successful review. If full text was not obtained, use the actual abstract with `reading_basis: "abstract"`; Chinese reports show the small note `未获取全文阅读权限`, English reports show `Full text was not obtained`. Record the actual failure separately and do not invent missing sections. Title-only records use `metadata` without substantive claims.

The library prefers a valid full-text card, otherwise a supported abstract summary. `summary update --key "xxx" --analysis "xxx"` saves one schema-2 analysis object in the library without changing or resending archived reports. Legacy sections remain until evidence-based revision; the date heading is `日报解读 · 日期` without extra parentheses.
