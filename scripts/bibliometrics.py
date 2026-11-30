"""Provenanced citation snapshots, verified JIF values and delivery timestamps."""
from __future__ import annotations

import datetime as dt
import json
import math
from pathlib import Path
import re
import unicodedata
from urllib.parse import urlsplit


CITATION_SOURCES = ("OpenAlex", "Scopus", "Crossref")


def citation_snapshot(source, value, as_of=None):
    if source not in CITATION_SOURCES or isinstance(value, bool):
        return {}
    if not isinstance(value, (int, str)) or not re.fullmatch(r"\d+", str(value)):
        return {}
    return {source: {"count": int(value), "source": source,
                     "as_of": as_of or dt.datetime.now(dt.timezone.utc).isoformat()}}


def merge_citations(*snapshots):
    merged = {}
    for snapshot in snapshots:
        for source, item in (snapshot or {}).items():
            if not isinstance(item, dict):
                continue
            stamp = item.get("as_of")
            try:
                parsed = dt.datetime.fromisoformat(stamp.replace("Z", "+00:00"))
                if parsed.tzinfo is None:
                    continue
            except (AttributeError, TypeError, ValueError):
                continue
            clean = citation_snapshot(source, item.get("count"), parsed.astimezone(dt.timezone.utc).isoformat())
            if clean and (source not in merged or clean[source]["as_of"] >= merged[source]["as_of"]):
                merged[source] = clean[source]
    return merged


def selected_citation(paper, source="auto"):
    snapshots = merge_citations(paper.get("citations"))
    return next((snapshots[key] for key in CITATION_SOURCES if key in snapshots), None) if source == "auto" else snapshots.get(source)


def journal_name(value):
    value = unicodedata.normalize("NFKC", str(value or "")).casefold().replace("&", " and ")
    return " ".join(re.findall(r"\w+", value))


def issns(values):
    if isinstance(values, str):
        values = [values]
    result = set()
    for value in values or []:
        compact = re.sub(r"[-\s]", "", str(value)).upper()
        if re.fullmatch(r"\d{7}[\dX]", compact):
            result.add(compact[:4] + "-" + compact[4:])
    return sorted(result)


def validate_registry(data):
    from configuration import placeholder_fields
    if placeholder_fields(data):
        raise ValueError("Replace xxx placeholders in the journal metrics registry")
    if not isinstance(data, dict) or data.get("schema_version") != 1 or not isinstance(data.get("journals"), list):
        raise ValueError("Expected journal metrics schema_version 1 with a journals array")
    result = []
    for entry in data["journals"]:
        if not isinstance(entry, dict):
            raise ValueError("Each journal metric must be an object")
        value, year = entry.get("value"), entry.get("year")
        if entry.get("metric") != "JIF" or type(value) not in (int, float) or not math.isfinite(value) or value < 0:
            raise ValueError("Only finite, nonnegative two-year JIF values are accepted")
        try:
            verified = dt.date.fromisoformat(entry["verified_at"])
        except (KeyError, TypeError, ValueError):
            raise ValueError("Each JIF requires an ISO verification date") from None
        if type(year) is not int or not 1975 <= year < verified.year or verified > dt.datetime.now(dt.timezone.utc).date():
            raise ValueError("JIF year must precede its verification year; future verification is invalid")
        url = urlsplit(str(entry.get("source_url", "")))
        if url.scheme != "https" or not url.hostname or url.username or url.password:
            raise ValueError("Each JIF requires an HTTPS source URL")
        if not entry.get("journal") or not entry.get("source_label"):
            raise ValueError("Each JIF requires a journal name and source label")
        aliases = entry.get("aliases", [])
        if not isinstance(aliases, list) or not all(isinstance(alias, str) for alias in aliases):
            raise ValueError("Journal aliases must be a list of names")
        result.append({key: entry[key] for key in ("journal", "metric", "value", "year", "verified_at", "source_url", "source_label")} |
                      {"aliases": aliases, "issns": issns(entry.get("issns", []))})
    return result


def load_registry(workspace):
    path = Path(workspace) / "journal-metrics.json"
    if not path.exists():
        return [], ""
    try:
        return validate_registry(json.loads(path.read_text(encoding="utf-8-sig"))), ""
    except (ValueError, OSError) as error:
        return [], "期刊指标表暂不可用：" + str(error)


def journal_metric(paper, registry):
    if paper.get("preprint") or paper.get("publication_type") not in {"journal-article", "review"}:
        return None
    identifiers, name = set(issns(paper.get("issns"))), journal_name(paper.get("journal"))
    matches = []
    for entry in registry:
        known = set(entry["issns"])
        if identifiers and known:
            match = bool(identifiers & known)
        else:
            match = bool(name) and name in {journal_name(label) for label in [entry["journal"], *entry["aliases"]]}
        if match:
            matches.append(entry)
    if not matches:
        return None
    latest = max(entry["year"] for entry in matches)
    matches = [entry for entry in matches if entry["year"] == latest]
    if len({entry["value"] for entry in matches}) != 1:
        return None
    return dict(max(matches, key=lambda entry: entry["verified_at"]))


def decorate_library(store, papers, profile=None):
    registry, error = load_registry(store.root)
    delivered = {row[0]: row[1] for row in store.db.execute(
        "SELECT i.paper_key, MAX(d.updated) FROM digest_items i JOIN deliveries d "
        "ON i.digest_id=d.digest_id WHERE d.status='sent' GROUP BY i.paper_key")}
    for paper in papers:
        current = store.get(paper["key"]) or {}
        paper["citations"] = merge_citations(paper.get("citations"), current.get("citations"))
        if journal_name(paper.get("journal")) == journal_name(current.get("journal")):
            paper["issns"] = issns(paper.get("issns", []) + current.get("issns", []))
        paper["citation"] = selected_citation(paper)
        paper["pushed_at"] = delivered.get(paper["key"], "")
        paper["journal_metric"] = journal_metric(paper, registry)
    return {"registry_count": len(registry), "registry_error": error,
            "high_impact_threshold": (profile or {}).get("library", {}).get("high_impact_threshold", 10),
            "verified_years": sorted({entry["year"] for entry in registry}, reverse=True)}


def report_metric_lines(paper, language="zh-CN", threshold=10):
    lines = []
    citation = selected_citation(paper)
    if citation:
        lines.append(f"- Citations: {citation['count']} ({citation['source']}; retrieved {citation['as_of'][:10]})" if language == "en" else
                     f"- 被引次数：{citation['count']}（{citation['source']}；采集于 {citation['as_of'][:10]}）")
    metric = paper.get("journal_metric")
    if metric:
        badge = f"[IF > {threshold:g}]" if metric["value"] > threshold else ""
        lines.append(f"- Journal impact factor: {badge} JIF {metric['value']:g} ({metric['year']}); source: {metric['source_url']}" if language == "en" else
                     f"- 期刊影响因子：{badge} JIF {metric['value']:g}（{metric['year']}）；来源：{metric['source_url']}")
    return lines
