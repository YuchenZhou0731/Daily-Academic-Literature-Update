"""Evidence-aware five-section presentations without rewriting delivered reports."""
from __future__ import annotations

import hashlib
import json


SECTIONS = (("goal", "研究目标"), ("method", "研究方法"), ("result", "研究结果"),
            ("conclusion", "研究结论"), ("discussion", "不足与讨论"))
ABSTRACT_NOTICE = "未获取全文阅读权限"


def abstract_hash(paper):
    return hashlib.sha256(paper.get("abstract", "").encode("utf-8")).hexdigest()


def validate_entry(paper, entry, store=None):
    from reading import reading_info
    basis = entry.get("reading_basis", "abstract" if paper.get("abstract") else "metadata")
    if basis not in {"fulltext", "abstract", "metadata"}:
        raise ValueError("reading_basis must be fulltext, abstract or metadata")
    fields = [field for field, _ in SECTIONS] + ["limitation"]
    if basis == "fulltext":
        if store is None:
            raise ValueError("Full-text summaries require a verified completed reading")
        info = reading_info(store, paper["key"])
        if info.get("status") != "fulltext-read" or not info.get("card"):
            raise ValueError("Complete source-verified full-text reading before a full-text summary")
        if entry.get("source_sha256") != (info.get("source") or {}).get("sha256"):
            raise ValueError("Full-text summary source hash does not match the completed reading")
    elif basis == "abstract" and not paper.get("abstract"):
        raise ValueError("An abstract summary requires an actual abstract")
    elif basis == "metadata" and any(entry.get(field, "").strip() for field in fields):
        raise ValueError("Title-only metadata cannot support methods, results, conclusions or discussion")
    if entry.get("summary_schema") == "2" and basis != "metadata":
        if any(not entry.get(field, "").strip() for field, _ in SECTIONS):
            raise ValueError("Five-section summaries require goal, method, result, conclusion and discussion")
    return basis


def presentation(paper):
    analysis = dict(paper.get("analysis") or {})
    info = paper.get("reading") or {}
    card = info.get("card") or {}
    fulltext = info.get("status") == "fulltext-read" and bool(card)
    if fulltext:
        sections = {"goal": card.get("objective", ""), "method": card.get("method", ""),
                    "result": card.get("result", ""), "conclusion": card.get("conclusion", ""),
                    "discussion": card.get("limitations", "")}
        notice = "已阅读全文（作者预印本版本）" if card.get("source_version") == "preprint" else "已阅读全文"
        return {"basis": "fulltext", "sections": sections, "notice": notice, "updated": card.get("reviewed_at", ""),
                "version_note": card.get("version_note", ""),
                "evidence": card.get("evidence", []), "relevance": card.get("relevance") or analysis.get("relevance", "")}
    if analysis.get("reading_basis") == "fulltext":
        return {"basis": "needs-review", "sections": {}, "notice": "全文来源缺失或已变更，原全文总结待复核", "relevance": "", "evidence": []}
    basis = "abstract" if paper.get("abstract") else "metadata"
    sections = {field: analysis.get(field, "") for field, _ in SECTIONS}
    sections["discussion"] = sections["discussion"] or analysis.get("limitation", "")
    checked = info.get("access_check") or {}
    notice = ABSTRACT_NOTICE if checked or analysis.get("summary_schema") == "2" else "仅依据摘要；全文访问状态待核验"
    return {"basis": basis, "sections": sections if basis == "abstract" else {},
            "notice": notice if basis == "abstract" else "仅获取标题与元数据，尚未读取摘要和全文",
            "access_reason": checked.get("reason", ""),
            "relevance": analysis.get("relevance", ""), "evidence": []}


def decorate_library(store, papers):
    for paper in papers:
        row = store.db.execute("SELECT payload FROM paper_summaries WHERE paper_key=?", (paper["key"],)).fetchone()
        if row:
            saved = json.loads(row[0])
            current = store.get(paper["key"])
            if saved.get("reading_basis") == "abstract" and current and saved.get("abstract_sha256") == abstract_hash(current):
                paper["abstract"] = current.get("abstract", "")
                paper["abstract_source"] = current.get("abstract_source", "")
            if saved.get("abstract_sha256") == abstract_hash(paper) or saved.get("reading_basis") == "fulltext":
                paper["analysis"] = {**paper.get("analysis", {}), **saved}
        paper["presentation"] = presentation(paper)
    return papers


def save(store, identifier, entry):
    from digest import now
    key = store.resolve_key(identifier)
    paper = store.get(key)
    if entry.get("key") != key or entry.get("summary_schema") != "2":
        raise ValueError("A revised summary requires the stored key and summary_schema 2")
    if any(not isinstance(value, str) for value in entry.values()):
        raise ValueError("Summary fields must be strings")
    basis = validate_entry(paper, entry, store)
    value = {**entry, "reading_basis": basis, "abstract_sha256": abstract_hash(paper), "updated_at": now()}
    with store.db:
        store.db.execute("INSERT OR REPLACE INTO paper_summaries VALUES (?,?,?)", (key, json.dumps(value, ensure_ascii=False), value["updated_at"]))
    return {"key": key, "reading_basis": basis, "updated_at": value["updated_at"]}


def register_parser(commands):
    parser = commands.add_parser("summary", help="Update the library summary without re-delivering a digest")
    sub = parser.add_subparsers(dest="summary_action", required=True)
    update = sub.add_parser("update")
    update.add_argument("--key", required=True)
    update.add_argument("--analysis", required=True)


def execute(args, workspace, profile):
    from digest import Store, load_json, render_library
    store = Store(workspace)
    try:
        result = save(store, args.key, load_json(args.analysis))
        render_library(store, profile)
        return result
    finally:
        store.close()
