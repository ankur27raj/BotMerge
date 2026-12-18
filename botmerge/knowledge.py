"""Bounded, source-backed extraction for registered sites and synthetic owner documents."""

import base64
import hashlib
import json
import os
import re
import subprocess
import sys
from collections import deque
from pathlib import Path, PurePath
from urllib.parse import urljoin, urlsplit
from urllib.robotparser import RobotFileParser

from bs4 import BeautifulSoup

from .discovery import Page, words
from .transport import FetchDenied, fetch


def validate_documents(documents):
    if len(documents) > 3:
        raise ValueError("Up to three synthetic documents")
    result = []
    for doc in documents:
        name = doc["name"]
        if (
            not name
            or PurePath(name).name != name
            or len(name) > 120
            or PurePath(name).suffix.lower() not in (".pdf", ".docx", ".txt")
        ):
            raise ValueError("Unsupported document name or format")
        try:
            raw = base64.b64decode(doc["content"], validate=True)
        except (ValueError, TypeError):
            raise ValueError("Invalid document encoding") from None
        if not 0 < len(raw) <= 524288:
            raise ValueError("Document exceeds the size limit")
        result.append(
            {"name": name, "content": doc["content"], "digest": hashlib.sha256(raw).hexdigest()}
        )
    return result


def document_text(doc):
    raw = base64.b64decode(doc["content"], validate=True)
    try:
        result = subprocess.run(
            [
                sys.executable,
                "-I",
                str(Path(__file__).with_name("document_reader.py")),
                doc["name"],
            ],
            input=raw,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            check=True,
            timeout=8,
            env={"PATH": os.defpath},
            cwd="/tmp",
        )
        return json.loads(result.stdout)
    except (subprocess.SubprocessError, ValueError):
        raise ValueError("Document extraction failed or exceeded limits") from None


def chunks(text):
    for para in text.splitlines():
        line = " ".join(para.split())
        if len(line) < 8:
            continue
        while len(line) > 800:
            cut = line.rfind(" ", 0, 800)
            if cut < 1:
                cut = 800
            yield line[:cut]
            line = line[cut:].lstrip()
        if line:
            yield line


def robots(origin):
    robot = RobotFileParser()
    try:
        robot.parse(fetch(origin, "/robots.txt", "text/plain").decode().splitlines())
    except FetchDenied as exc:
        # Only a missing rules file authorizes crawling without rules.
        if getattr(exc, "status", None) != 404:
            raise
        robot.parse([])
    return robot


def read_documents(documents):
    rows: list[tuple[str, str]] = []
    for doc in documents:
        label = "Document · " + doc["name"] + " · " + doc["digest"][:12]
        texts = list(dict.fromkeys(chunks(document_text(doc)[:80000])))[:120]
        if not texts:
            raise ValueError("No readable document content")
        rows.extend((text, label) for text in texts)
    return rows


def clean_html(raw):
    soup = BeautifulSoup(raw, "html.parser")
    for tag in soup.select(
        "script, style, template, nav, footer, header, aside, form, noscript, [hidden]"
    ):
        tag.decompose()
    return soup, soup.select_one("main,article") or soup.body or soup


def crawl(origin):
    robot = robots(origin)
    queue = deque(["/"])
    visited: set[str] = set()
    passages: list[str] = []
    citations = []
    seen = set()
    title = ""

    def add(text, citation):
        key = " ".join(text.casefold().split())
        if key in seen or len(passages) >= 120:
            return
        seen.add(key)
        passages.append(text)
        citations.append(citation)

    while queue and len(visited) < 8 and len(passages) < 120:
        path = queue.popleft()
        if path in visited:
            continue
        visited.add(path)
        url = origin.url + path
        if not robot.can_fetch("BotMerge", url):
            continue
        try:
            raw = fetch(origin, path, "text/html")
        except FetchDenied as exc:
            if path != "/" and exc.status in (404, 410):
                continue
            raise
        soup, body = clean_html(raw)
        if not title and soup.title:
            title = soup.title.get_text(" ", strip=True)
        for el in body.select("p,li,dd,td"):
            for text in chunks(el.get_text(" ", strip=True)):
                add(text, url)
        for a in body.select("a[href]")[:64]:
            dest = urlsplit(urljoin(url, str(a["href"])))
            if (
                dest.scheme + "://" + dest.netloc == origin.url
                and not dest.query
                and re.fullmatch(r"/[\w/.-]*", dest.path)
                and ".." not in dest.path
                and dest.path not in visited
                and len(queue) < 64
            ):
                queue.append(dest.path)
    return {"title": title[:240], "rows": list(zip(passages, citations))}


def combine(website, site, documents, extra):
    passages: list[str] = []
    citations: list[str] = []
    seen = set()
    # Preserve owner precedence while reserving room for each supplied source.
    groups: dict[str, list[str]] = {}
    for text, source in [*documents, *site.get("rows", []), *extra]:
        key = " ".join(text.casefold().split())
        if key not in seen:
            seen.add(key)
            groups.setdefault(source, []).append(text)
    remaining = 120
    for index, (source, texts) in enumerate(groups.items()):
        count = min(len(texts), remaining // (len(groups) - index))
        remaining -= count
        passages.extend(texts[:count])
        citations.extend([source] * count)
    if not passages:
        raise ValueError("No usable authorized content")
    digest = hashlib.sha256(repr(list(zip(passages, citations))).encode()).hexdigest()
    return Page(
        site.get("title", ""),
        tuple(passages),
        website + "/" if website else "",
        digest,
        tuple(citations),
    )


def ingest(origin, documents):
    return combine(origin.url, crawl(origin), read_documents(documents), [])


def index_passages(passages, facts=(), terminology=()):
    index: dict[str, list[int]] = {}
    for i, passage in enumerate(passages):
        for term in words(passage):
            index.setdefault(term, []).append(i)
    for fact in facts:
        for term in words(fact["topic"]):
            positions = index.setdefault(term, [])
            if fact["passage"] not in positions:
                positions.append(fact["passage"])
    for term in terminology:
        for word in words(term["entity"] + " " + term["meaning"]):
            positions = index.setdefault(word, [])
            if term["passage"] not in positions:
                positions.append(term["passage"])
    return index


def conflicting_claims(passages, citations):
    """Index literal claims that differ only in a quantity or explicit negation."""
    groups: dict = {}
    measure = re.compile(
        r"\b(\d+(?:\.\d+)?)\s+(seconds?|minutes?|hours?|days?|weeks?|months?|years?|percent)\b"
    )
    for i, passage in enumerate(passages):
        for sentence in re.split(r"(?<=[.!?])\s+", passage.casefold()):
            sentence = sentence.replace("cannot ", "can not ")
            affirmative = re.sub(r"\bnot\s+", "", sentence)
            values = (affirmative != sentence, tuple(measure.findall(sentence)))
            key = measure.sub(lambda m: "<quantity> " + m[2], affirmative)
            groups.setdefault(key, []).append((i, values))
    result = []
    for key, records in groups.items():
        if len({v for _, v in records}) < 2 or len({citations[i] for i, _ in records}) < 2:
            continue
        documents = [r for r in records if citations[r[0]].startswith("Document · ")]
        trusted = documents or records
        result.append(
            {
                "members": sorted({i for i, _ in records}),
                "authoritative": sorted({i for i, _ in trusted}),
                "terms": sorted(words(key)),
                "unresolved": len({v for _, v in trusted}) > 1,
            }
        )
    return tuple(result)


def policy_links(facts):
    links: dict[int, set[int]] = {}
    for fact in facts:
        if fact.get("rule", -1) >= 0:
            rule = facts[fact["rule"]]["passage"]
            exception = fact["passage"]
            if rule != exception:
                links.setdefault(rule, set()).add(exception)
    return tuple((i, *sorted(linked)) for i, linked in sorted(links.items()))


def knowledge_selection(page, question):
    selected = relevant(page, question)
    # Never remove a material qualification from an otherwise relevant policy.
    for group in page.policies:
        if set(group).intersection(selected):
            selected = list(dict.fromkeys([selected[0], *group, *selected]))[:3]
    query = words(question)
    for conflict in page.conflicts:
        members = set(conflict["members"])
        overlap = query.intersection(conflict["terms"])
        if not members.intersection(selected) or not overlap:
            continue
        if selected[0] not in members and len(overlap) < 2:
            continue
        authoritative = conflict["authoritative"]
        if conflict["unresolved"]:
            return [], sorted({page.citations[i] for i in authoritative})
        selected = list(dict.fromkeys(authoritative[0] if i in members else i for i in selected))
    # Contract summaries are discovery context. They are never customer evidence.
    return [
        i
        for i in selected
        if not page.citations or not page.citations[i].startswith("API documentation · ")
    ], []


def relevant(page, question, limit=3):
    index = page.index if page.index is not None else index_passages(page.passages)
    scores: dict[int, float] = {}
    for term in sorted(words(question)):
        matches = index.get(term, [])
        for i in matches:
            scores[i] = scores.get(i, 0.0) + 1.0 / len(matches)
    return sorted(scores, key=lambda i: (-scores[i], i))[:limit]
