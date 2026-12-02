"""Explicit library membership, metadata search and private per-paper notes."""
from __future__ import annotations

import json
import datetime as dt
from pathlib import Path
import re
import urllib.error
import urllib.parse
import urllib.request

from digest import assess, base_paper, crossref_paper, doi, fingerprint, normalized, now, safe_url, text


class SearchError(RuntimeError):
    pass


class NoteConflict(ValueError):
    def __init__(self, current):
        super().__init__("其他窗口已更新这条备注。当前草稿未覆盖已保存版本，请先复制草稿，再刷新页面合并。")
        self.current = current


def existing_key(store, paper):
    identifier = doi(paper.get("doi"))
    identities = (["doi:" + identifier] if identifier else []) + paper.get("identifiers", [])
    title_alias = "title:" + fingerprint([normalized(paper.get("title")), paper.get("published", "")[:4]])
    for alias in identities + [title_alias]:
        row = store.db.execute("SELECT paper_key FROM aliases WHERE alias=?", (alias,)).fetchone()
        if row:
            previous = store.get(row[0])
            if alias == title_alias and previous.get("doi") and identifier and previous["doi"] != identifier:
                continue
            return row[0]
    return None


def is_member(store, key):
    return bool(store.db.execute("SELECT 1 FROM library_items WHERE paper_key=?", (key,)).fetchone() or
                store.db.execute("SELECT 1 FROM digest_items WHERE paper_key=?", (key,)).fetchone())


def register(store, key, origin="manual"):
    return store.db.execute("INSERT OR IGNORE INTO library_items VALUES (?,?,?)", (key, origin, now())).rowcount == 1


def migrate_legacy(store):
    if store.db.execute("PRAGMA user_version").fetchone()[0] >= 1:
        return
    with store.db:
        store.db.execute("BEGIN IMMEDIATE")
        if store.db.execute("PRAGMA user_version").fetchone()[0] >= 1:
            return
        snapshot = store.root / "library/library.json"
        keys = set()
        if snapshot.exists():
            saved = json.loads(snapshot.read_text(encoding="utf-8-sig"))
            if not isinstance(saved, dict) or not isinstance(saved.get("papers"), list):
                raise ValueError("Legacy library snapshot is invalid; restore it before upgrading")
            keys.update(paper["key"] for paper in saved["papers"] if isinstance(paper, dict) and isinstance(paper.get("key"), str))
        for table in ("paper_favorites", "reading_queue"):
            keys.update(row[0] for row in store.db.execute("SELECT paper_key FROM " + table))
        for key in keys:
            if store.db.execute("SELECT 1 FROM papers WHERE key=?", (key,)).fetchone():
                register(store, key, "existing")
        store.db.execute("PRAGMA user_version=1")


def add_paper(store, paper):
    if not isinstance(paper, dict) or not paper.get("title"):
        raise ValueError("检索记录缺少题名，未入库")
    with store.db:
        store.db.execute("BEGIN IMMEDIATE")
        known = existing_key(store, paper)
        already = known is not None and is_member(store, known)
        key = store.upsert(paper)
        if not already:
            register(store, key)
    return {"key": key, "added": not already, "in_library": True}


def admit_existing(store, identifier, origin="manual"):
    key = store.resolve_key(identifier)
    with store.db:
        store.db.execute("BEGIN IMMEDIATE")
        added = not is_member(store, key)
        register(store, key, origin)
    return {"key": key, "added": added, "in_library": True}


def note_for(store, key):
    row = store.db.execute("SELECT text,revision,updated FROM paper_notes WHERE paper_key=?", (key,)).fetchone()
    return dict(row) if row else {"text": "", "revision": 0, "updated": ""}


def save_note(store, identifier, value, revision):
    if not isinstance(value, str) or len(value) > 20000 or "\x00" in value:
        raise ValueError("备注须为不超过 20000 字符的文本")
    if type(revision) is not int or revision < 0:
        raise ValueError("备注版本无效，请刷新页面")
    key = store.resolve_key(identifier)
    with store.db:
        store.db.execute("BEGIN IMMEDIATE")
        current = note_for(store, key)
        if current["revision"] != revision:
            raise NoteConflict(current)
        saved = {"text": value, "revision": revision + 1, "updated": now()}
        store.db.execute("INSERT OR REPLACE INTO paper_notes VALUES (?,?,?,?)", (key, saved["text"], saved["revision"], saved["updated"]))
        register(store, key, "note")
    return {"key": key, "note": saved}


def include_members(store, profile, papers):
    by_key = {paper["key"]: paper for paper in papers}
    for row in store.db.execute("SELECT p.payload FROM papers p JOIN library_items l ON p.key=l.paper_key"):
        paper = json.loads(row[0])
        if paper["key"] not in by_key:
            assessment = assess(paper, profile, eligible_only=False) or {"score": 0, "topics": [], "evidence": "abstract" if paper.get("abstract") else "title-only"}
            by_key[paper["key"]] = {**paper, **assessment, "analysis": {}, "digest_date": ""}
    return list(by_key.values())


def decorate(store, papers, candidates):
    entries = {row["paper_key"]: dict(row) for row in store.db.execute("SELECT * FROM library_items")}
    counts = {"library": 0, "candidates": 0, "other": 0, "delivered": 0, "manual": 0}
    for paper in papers:
        entry = entries.get(paper["key"])
        paper["in_library"] = bool(entry or paper.get("digest_date"))
        paper["library_entry"] = entry
        paper["candidate"] = paper["key"] in candidates and not paper["in_library"]
        paper["note"] = note_for(store, paper["key"])
        counts["library" if paper["in_library"] else "candidates" if paper["candidate"] else "other"] += 1
        counts["delivered"] += bool(paper.get("pushed_at"))
        counts["manual"] += bool(entry and entry["origin"] == "manual")
    return counts


def fetch_json(url):
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    request = urllib.request.Request(url, headers={"User-Agent": "LiteratureLibrary/1.0", "Accept": "application/json"})
    with opener.open(request, timeout=12) as response:
        body = response.read(4_000_001)
    if len(body) > 4_000_000:
        raise SearchError("来源返回的数据过大，请使用更准确的 DOI 或题名")
    return json.loads(body)


def datacite_paper(item):
    attrs = item.get("attributes", {})
    identifier = doi(attrs.get("doi"))
    title = next((entry.get("title") for entry in attrs.get("titles", []) if entry.get("title")), "")
    abstract = next((entry.get("description", "") for entry in attrs.get("descriptions", []) if entry.get("descriptionType") == "Abstract"), "")
    published = str(attrs.get("publicationYear") or "")
    for entry in attrs.get("dates", []):
        value = entry.get("date", "")
        if entry.get("dateType") == "Issued" and re.fullmatch(r"\d{4}(?:-\d{2})?(?:-\d{2})?", value):
            published = value
            break
    kind = str((attrs.get("types") or {}).get("resourceType", "")).casefold()
    preprint = "preprint" in kind or identifier.startswith("10.48550/arxiv.")
    container = (attrs.get("container") or {}).get("title", "")
    publisher = attrs.get("publisher") or ""
    if isinstance(publisher, dict):
        publisher = publisher.get("name", "")
    return base_paper("DataCite", title, abstract, doi=identifier, published=published,
                      publication_source="DataCite Issued/publicationYear", date_precision={4: "year", 7: "month", 10: "day"}.get(len(published), "unknown"),
                      journal=text(container or ("arXiv" if identifier.startswith("10.48550/arxiv.") else publisher)),
                      authors=[text(entry.get("name") or " ".join([entry.get("givenName", ""), entry.get("familyName", "")])) for entry in attrs.get("creators", [])],
                      publication_type="preprint" if preprint else "journal-article" if "journalarticle" in kind.replace(" ", "") else "unknown",
                      preprint=preprint, url=safe_url(attrs.get("url")) or "https://doi.org/" + identifier,
                      identifiers=["datacite:" + identifier])


def parse_query(query):
    if not isinstance(query, str) or not 3 <= len(query.strip()) <= 500:
        raise ValueError("请输入 3—500 字符的 DOI 或论文题名")
    query = query.strip()
    parsed = urllib.parse.urlsplit(query)
    candidate = doi(urllib.parse.unquote(parsed.path.lstrip("/") if parsed.hostname in {"doi.org", "dx.doi.org"} else query))
    exact = bool(re.fullmatch(r"10\.\d{4,9}/\S+", candidate))
    if query.lower().startswith(("http://", "https://")) and not exact:
        raise ValueError("请粘贴 DOI 链接或论文题名，不使用其他网页地址")
    return query, exact, candidate


def search_papers(query, fetcher=fetch_json):
    query, exact, candidate = parse_query(query)
    sources = ["Crossref"]
    try:
        if exact:
            try:
                data = fetcher("https://api.crossref.org/works/" + urllib.parse.quote(candidate, safe=""))
                papers = [crossref_paper(data["message"])]
            except urllib.error.HTTPError as error:
                if error.code != 404:
                    raise
                sources.append("DataCite")
                try:
                    data = fetcher("https://api.datacite.org/dois/" + urllib.parse.quote(candidate, safe=""))
                    papers = [datacite_paper(data["data"])]
                except urllib.error.HTTPError as second:
                    if second.code != 404:
                        raise
                    papers = []
            if any(paper.get("doi") != candidate for paper in papers):
                raise SearchError("来源返回的 DOI 与查询不一致，未采用该记录")
        else:
            params = {"query.bibliographic": query, "rows": 8,
                      "select": "DOI,title,abstract,author,published-online,published,published-print,issued,created,container-title,type,URL,ISSN,is-referenced-by-count"}
            data = fetcher("https://api.crossref.org/works?" + urllib.parse.urlencode(params))
            items = data["message"]["items"]
            if not isinstance(items, list):
                raise SearchError("来源未返回有效的检索列表")
            papers = [crossref_paper(item) for item in items]
    except urllib.error.HTTPError as error:
        raise SearchError(f"文献来源返回 HTTP {error.code}，请稍后重试") from None
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise SearchError("本次联网检索未完成：" + type(error).__name__) from None
    found = {}
    for paper in papers:
        if paper.get("title") and paper.get("doi"):
            found.setdefault(paper["doi"], paper)
    return {"query": query, "mode": "doi" if exact else "title", "sources": sources, "papers": list(found.values())[:8]}


def lookup_openalex(workspace, profile, query):
    from digest import HttpClient, openalex_paper
    from credentials import Credentials
    query, exact, identifier = parse_query(query)
    raw_dir = Path(workspace) / "raw" / ("manual-" + dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%S%fZ"))
    settings = {**profile["collection"], "timeout_seconds": 12, "retries": 0}
    client = HttpClient(settings, raw_dir, Credentials(workspace, profile.get("credentials")))
    if exact:
        client.reserve_openalex()
    url = "https://api.openalex.org/works/doi:" + urllib.parse.quote(identifier, safe="/") if exact else "https://api.openalex.org/works?" + urllib.parse.urlencode({"search": query, "per-page": 8})
    data, raw = client.get(url, "openalex", fingerprint(["manual", query]), 1)
    items = [data] if exact else data.get("results")
    if not isinstance(items, list):
        raise SearchError("OpenAlex 未返回有效的记录")
    papers = [openalex_paper(item) for item in items]
    if exact and any(paper["doi"] != identifier for paper in papers):
        raise SearchError("OpenAlex 返回的 DOI 与查询不一致")
    for paper in papers:
        paper["raw_files"] = [raw] if raw else []
    return papers


def workspace_search(workspace, query, base_search=search_papers, supplement=lookup_openalex):
    from digest import Store, profile_for
    query, exact, identifier = parse_query(query)
    profile = profile_for(workspace)
    store = Store(workspace)
    try:
        known = []
        for row in store.db.execute("SELECT p.payload FROM papers p JOIN library_items l ON p.key=l.paper_key"):
            paper = json.loads(row[0])
            if (exact and doi(paper.get("doi")) == identifier) or (not exact and normalized(paper.get("title")) == normalized(query)):
                known.append(paper)
    finally:
        store.close()
    if known:
        return {"query": query, "mode": "doi" if exact else "title", "sources": ["本地文献库"], "papers": known[:8], "warnings": []}
    warnings = []
    try:
        result = base_search(query)
        base_ok = True
    except SearchError as error:
        result = {"query": query, "mode": "doi" if exact else "title", "sources": [], "papers": []}
        warnings.append(str(error))
        base_ok = False
    exact_match = any(doi(paper.get("doi")) == identifier if exact else normalized(paper.get("title")) == normalized(query) for paper in result["papers"])
    if not exact_match and "openalex" in profile.get("sources", []) and profile.get("credentials", {}).get("openalex"):
        try:
            extra = supplement(workspace, profile, query)
            result["sources"].append("OpenAlex")
            result["papers"] += extra
            base_ok = True
        except (OSError, ValueError, RuntimeError):
            warnings.append("OpenAlex 本次未完成检索；请稍后重试或核对来源连接状态。")
    if not base_ok:
        raise SearchError("；".join(warnings))
    records = {}
    for paper in result["papers"]:
        if not paper.get("title"):
            continue
        identity = doi(paper.get("doi")) or fingerprint([normalized(paper["title"]), paper.get("published", "")])
        records.setdefault(identity, paper)
    result["papers"] = sorted(records.values(), key=lambda paper: 0 if (doi(paper.get("doi")) == identifier if exact else normalized(paper["title"]) == normalized(query)) else 1)[:16]
    result["warnings"] = warnings
    return result


def register_parser(commands):
    catalog = commands.add_parser("catalog", help="Search online or explicitly add papers to the library")
    actions = catalog.add_subparsers(dest="catalog_action", required=True)
    actions.add_parser("search").add_argument("--query", required=True)
    add = actions.add_parser("add")
    selection = add.add_mutually_exclusive_group(required=True)
    selection.add_argument("--key")
    selection.add_argument("--doi")
    notes = commands.add_parser("note", help="Read or save a private paper note")
    actions = notes.add_subparsers(dest="note_action", required=True)
    actions.add_parser("show").add_argument("--key", required=True)
    save = actions.add_parser("set")
    save.add_argument("--key", required=True)
    save.add_argument("--file", required=True)
    save.add_argument("--revision", type=int, required=True)


def execute(args, workspace, profile):
    from pathlib import Path
    from digest import Store, render_library
    if args.command == "catalog" and args.catalog_action == "search":
        return workspace_search(workspace, args.query)
    store = Store(workspace)
    try:
        if args.command == "note":
            key = store.resolve_key(args.key)
            result = note_for(store, key) if args.note_action == "show" else save_note(store, key, Path(args.file).read_text(encoding="utf-8-sig"), args.revision)
        elif args.key:
            result = admit_existing(store, args.key)
        else:
            found = workspace_search(workspace, args.doi)
            if found["mode"] != "doi" or len(found["papers"]) != 1:
                raise ValueError("未定位到唯一 DOI 记录，请先检索核对")
            result = add_paper(store, found["papers"][0])
        render_library(store, profile)
        return result
    finally:
        store.close()
