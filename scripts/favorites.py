"""Persistent favorites and bounded, evidence-linked keyword preferences."""
from __future__ import annotations

from collections import Counter, defaultdict
import json
import math
import re

from digest import assess, fingerprint, normalized, now


VERSION = "favorite-keywords-v1"
STOP = set("""a an the and or of to in on at by for from with without into across within through
is are was were be been being this that these those we our us it its they their them you your
as than then if else both each all any some many most more less such very not no can could may
might will would should also only here there however therefore thus using used use uses based
new novel paper papers study studies research method methods model models modelling modeling
result results show shows shown showing demonstrate demonstrated demonstrates proposed propose
approach approaches framework work works data dataset datasets analysis analyses estimate
estimated estimates estimation estimations evaluate evaluated evaluation evaluations improve
improved improvement improvements compare compared comparison comparisons performance accuracy
accurate effect effects effective different difference differences high higher low lower large
small larger smaller significant significantly respectively obtained obtain provide provides
provided present presented presents application applications apply applied values value total
experimental experiments experiment various several first second third one two four five
between during under over per via due about further including include includes potential
conclusion conclusions abstract introduction copyright reserved rights elsevier springer ieee
article articles author authors journal publication published available open access science
figure figures table tables publisher corresponding email supplementary supporting
controls determines resolves quantifies computes simulates predicts describes reproduces
accounts considered investigate investigated achieve achieved conducted suggesting suggested
indicate indicates indicated estimating
""".split())


def seed_terms(profile):
    terms = []
    for topic in profile["topics"]:
        terms += [term for group in topic["require_all"] for term in group]
        terms += topic.get("boost_terms", [])
        terms += topic.get("context_any", [])
        terms += topic.get("require_title_any", [])
    terms += profile.get("learning", {}).get("seed_terms", [])
    return {normalized(term): term for term in terms if normalized(term) and normalized(term) not in STOP}


def matches(content, term):
    return f" {term} " in f" {content} "


def extract(paper, profile):
    fields = {"title": paper.get("title", ""), "abstract": paper.get("abstract", "")}
    counts = Counter()
    evidence = defaultdict(set)
    labels = {}
    for field, content in fields.items():
        weight = 3 if field == "title" else 1
        for segment in re.split(r"[.;:!?()\n]+", content):
            tokens = re.findall(r"[a-z0-9]+", normalized(segment))
            for size in (1, 2, 3):
                for index in range(len(tokens) - size + 1):
                    words = tokens[index:index + size]
                    if any(word in STOP for word in words) or not any(word.isalpha() for word in words):
                        continue
                    if any(len(word) < 3 and word not in {"3d", "2d"} for word in words):
                        continue
                    term = " ".join(words)
                    counts[term] += weight
                    evidence[term].add(field)
                    labels[term] = term
        content_norm = normalized(content)
        for term, label in seed_terms(profile).items():
            if label.isalpha() and label.isupper() and len(label) <= 5:
                found = bool(re.search(r"\b" + re.escape(label) + r"\b", content))
            else:
                found = matches(content_norm, term)
            if found:
                counts[term] += weight
                evidence[term].add(field)
                labels[term] = label
    return {term: {"count": min(count, 12), "label": labels[term], "fields": sorted(evidence[term])}
            for term, count in counts.items()}


def active_favorites(store):
    return [{**json.loads(row["payload"]), "starred_at": row["updated"]}
            for row in store.db.execute("SELECT p.payload,f.updated FROM paper_favorites f JOIN papers p ON p.key=f.paper_key WHERE f.starred=1 ORDER BY f.updated DESC,p.key")]


def learned_model(store, profile):
    settings = profile.get("learning", {})
    favorites = active_favorites(store)
    ignored = [row[0] for row in store.db.execute("SELECT term FROM learning_exclusions ORDER BY term")]
    signature_data = [(p["key"], p.get("title", ""), p.get("abstract", "")) for p in favorites]
    background_version = tuple(store.db.execute("SELECT COUNT(*),MAX(last_seen) FROM papers").fetchone()) if favorites else ()
    signature = fingerprint([VERSION, signature_data, ignored, settings, seed_terms(profile), background_version])
    cached = store.db.execute("SELECT payload FROM preference_cache WHERE id='favorites'").fetchone()
    if cached:
        model = json.loads(cached[0])
        if model["signature"] == signature:
            return model
    terms = []
    if settings.get("enabled", True) and favorites:
        aggregate = {}
        for paper in favorites:
            for term, item in extract(paper, profile).items():
                if term in ignored:
                    continue
                value = aggregate.setdefault(term, {"term": item["label"], "normalized": term, "frequency": 0, "papers": []})
                value["frequency"] += item["count"]
                value["papers"].append({"key": paper["key"], "title": paper["title"], "fields": item["fields"]})
        candidates = sorted(aggregate.values(), key=lambda item: (-item["frequency"], item["normalized"]))[:200]
        background = []
        for row in store.db.execute("SELECT payload FROM papers ORDER BY last_seen DESC,key LIMIT ?", (int(settings.get("background_limit", 1000)),)):
            paper = json.loads(row[0])
            background.append(normalized(paper.get("title", "") + " " + paper.get("abstract", "")))
        seeds = seed_terms(profile)
        for item in candidates:
            term = item["normalized"]
            frequency = sum(matches(content, term) for content in background)
            specificity = 1 + min(3, math.log((1 + len(background)) / (1 + frequency)))
            support = len(item["papers"])
            phrase_bonus = 1.25 if len(term.split()) > 1 else 0.8
            seed_bonus = 1.25 if term in seeds else 1
            item["support"] = support
            item["score"] = math.log1p(item["frequency"]) * (1 + math.log1p(support)) * specificity * phrase_bonus * seed_bonus
        candidates.sort(key=lambda item: (-item["score"], -len(item["normalized"].split()), item["normalized"]))
        for item in candidates:
            if any(matches(chosen["normalized"], item["normalized"]) for chosen in terms):
                continue
            terms.append(item)
            if len(terms) >= int(settings.get("max_keywords", 16)):
                break
        maximum = max((item["score"] for item in terms), default=1)
        for item in terms:
            item["weight"] = round(item.pop("score") / maximum, 4)
            item.pop("frequency")
    model = {"version": VERSION, "signature": signature, "updated": now(), "favorite_count": len(favorites),
             "terms": terms, "ignored_terms": ignored, "evidence": "title-and-available-abstract", "scope": "ranking-only"}
    in_transaction = store.db.in_transaction
    store.db.execute("INSERT OR REPLACE INTO preference_cache VALUES ('favorites',?)", (json.dumps(model, ensure_ascii=False),))
    if not in_transaction:
        store.db.commit()
    return model


def preference_boost(paper, model, profile):
    if not model["terms"] or not profile.get("learning", {}).get("enabled", True):
        return 0, []
    original = paper.get("title", "") + " " + paper.get("abstract", "")
    content = normalized(original)
    selected = []
    for item in model["terms"]:
        label = item["term"]
        if label.isalpha() and label.isupper() and len(label) <= 5:
            found = bool(re.search(r"\b" + re.escape(label) + r"\b", original))
        else:
            found = matches(content, item["normalized"])
        if found:
            selected.append(item)
    boost = min(float(profile.get("learning", {}).get("max_score_boost", 6)), sum(2 * item["weight"] for item in selected))
    return round(boost, 3), [item["term"] for item in selected]


def set_favorite(store, profile, identifier, starred):
    if not isinstance(starred, bool):
        raise ValueError("starred must be boolean")
    key = store.resolve_key(identifier)
    with store.db:
        old = store.db.execute("SELECT starred FROM paper_favorites WHERE paper_key=?", (key,)).fetchone()
        if old is None or bool(old[0]) != starred:
            store.db.execute("INSERT OR REPLACE INTO paper_favorites VALUES (?,?,?)", (key, int(starred), now()))
        if starred:
            from library_tools import register
            register(store, key, "favorite")
        model = learned_model(store, profile)
    return {"key": key, "starred": starred, "learning": model}


def ignore_term(store, profile, value, ignored=True):
    term = normalized(value)
    if not term or len(term) > 120:
        raise ValueError("Use a nonempty keyword of at most 120 characters")
    with store.db:
        if ignored:
            store.db.execute("INSERT OR REPLACE INTO learning_exclusions VALUES (?,?)", (term, now()))
        else:
            store.db.execute("DELETE FROM learning_exclusions WHERE term=?", (term,))
        model = learned_model(store, profile)
    return model


def decorate_library(store, profile, papers):
    favorites = {paper["key"]: paper for paper in active_favorites(store)}
    by_key = {paper["key"]: paper for paper in papers}
    for key, paper in favorites.items():
        if key not in by_key:
            assessment = assess(paper, profile, eligible_only=False) or {"score": 0, "topics": [], "evidence": "abstract" if paper.get("abstract") else "title-only"}
            by_key[key] = {**paper, **assessment, "analysis": {}, "digest_date": ""}
    for key, paper in by_key.items():
        paper["starred"] = key in favorites
        paper["starred_at"] = favorites[key]["starred_at"] if key in favorites else ""
    return list(by_key.values())


def register_parser(commands):
    parser = commands.add_parser("favorite", help="Star saved papers and inspect learned preferences")
    sub = parser.add_subparsers(dest="favorite_action", required=True)
    for action in ("add", "remove"):
        sub.add_parser(action).add_argument("--key", required=True)
    sub.add_parser("list")
    sub.add_parser("keywords")
    for action in ("ignore", "restore"):
        sub.add_parser(action).add_argument("--term", required=True)


def execute(args, workspace, profile):
    from digest import Store, render_library
    store = Store(workspace)
    try:
        action = args.favorite_action
        if action in {"add", "remove"}:
            result = set_favorite(store, profile, args.key, action == "add")
        elif action in {"ignore", "restore"}:
            result = ignore_term(store, profile, args.term, action == "ignore")
        elif action == "keywords":
            result = learned_model(store, profile)
        else:
            result = [{"key": p["key"], "title": p["title"], "doi": p.get("doi", ""), "starred_at": p["starred_at"]} for p in active_favorites(store)]
        if action in {"add", "remove", "ignore", "restore"}:
            render_library(store, profile)
        return result
    finally:
        store.close()
