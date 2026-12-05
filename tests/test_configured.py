"""Contract, ingestion, and dynamic dispatch regressions using independently supplied inputs."""

import asyncio
import base64
import hashlib
import io
import json
import tempfile
import zipfile
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from uuid import uuid4

import httpx
import pgserver
import pytest
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from botmerge.contracts import build_target, compile_read, parse_spec, project
from botmerge.discovery import Page, approved_config, discover
from botmerge.knowledge import document_text, index_passages, ingest, relevant, validate_documents
from botmerge.mcp_runtime import app_for
from botmerge.policy import Registry, Scope
from botmerge.transport import Origin
from demo.run import endpoint


def spec(origin):
    obj = {
        "type": "object",
        "properties": {"value": {"type": "integer"}, "internal": {"type": "string"}},
    }
    return {
        "openapi": "3.1.0",
        "info": {"title": "Reference", "version": "1"},
        "servers": [{"url": origin}],
        "paths": {
            "/reference/{code}": {
                "get": {
                    "summary": "Read reference value",
                    "description": "Returns a public reference value for the selected period.",
                    "parameters": [
                        {
                            "name": "code",
                            "in": "path",
                            "required": True,
                            "schema": {"type": "string", "enum": ["AAA", "BBB"]},
                        },
                        {
                            "name": "period",
                            "in": "query",
                            "required": True,
                            "schema": {"type": "integer", "minimum": 1, "maximum": 12},
                        },
                    ],
                    "responses": {
                        "200": {
                            "description": "Public result",
                            "content": {
                                "application/json": {
                                    "schema": {"type": "object", "properties": {"record": obj}}
                                }
                            },
                        }
                    },
                }
            }
        },
    }


@contextmanager
def business():
    requests = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            requests.append(self.path)
            entries = {
                "/.well-known/botmerge": ("text/plain", b"x" * 32),
                "/robots.txt": ("text/plain", b"User-agent: *\nDisallow: /hidden\n"),
                "/": (
                    "text/html",
                    b"<title>Sample</title><nav>Noise</nav><main><p>Read the reference value.</p><a href='/hours'>hours</a><a href='/hidden'>hidden</a></main>",
                ),
                "/hours": (
                    "text/html",
                    b"<main><p>Read the reference value.</p><p>The support office opens at nine.</p></main>",
                ),
            }
            typ, data = entries.get(
                self.path,
                (
                    "application/json",
                    json.dumps(
                        {
                            "record": {
                                "value": int(self.path.split("=")[-1]) if "=" in self.path else 0,
                                "internal": "never disclose",
                            }
                        }
                    ).encode(),
                ),
            )
            self.send_response(200)
            self.send_header("Content-Type", typ)
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *args):
            pass

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as listener:
        t = Thread(target=listener.serve_forever, daemon=True)
        t.start()
        try:
            yield Origin(f"http://127.0.0.1:{listener.server_port}", True), requests
        finally:
            listener.shutdown()
            t.join()


def test_one_server_two_arguments_and_revocation():
    with (
        tempfile.TemporaryDirectory(dir="/tmp", prefix="bm-config-") as tmp,
        business() as (origin, requests),
    ):
        pg = pgserver.get_server(Path(tmp) / "pg")
        try:
            registry = Registry(pg.get_uri())
            registry.initialize()
            scope = Scope(uuid4(), uuid4())
            registry.create(scope)
            raw = spec(origin.url)

            async def run(url):
                async with (
                    httpx.AsyncClient(
                        headers={"authorization": "Bearer synthetic"}, trust_env=False
                    ) as client,
                    streamable_http_client(url, http_client=client) as (r, w, _),
                    ClientSession(r, w) as session,
                ):
                    await session.initialize()
                    assert not (await session.list_tools()).tools
                    options = discover(
                        Page("Test", ("Read reference value",), origin.url, "digest"),
                        "reference",
                        parse_spec(json.dumps(raw)),
                        registered_origin=origin,
                    )
                    candidate = options[0]
                    config = approved_config(candidate, ["record.value"], True)
                    grant = registry.publish(scope, config["name"], config)
                    (tool,) = (await session.list_tools()).tools
                    assert set(tool.inputSchema["required"]) == {"code", "period"}
                    for code, period in (("AAA", 2), ("BBB", 5)):
                        reply = await session.call_tool(tool.name, {"code": code, "period": period})
                        assert reply.structuredContent["data"] == {"record.value": period}
                    assert (
                        await session.call_tool(tool.name, {"code": "BAD", "period": 3})
                    ).isError
                    registry.revoke(scope, grant)
                    assert (
                        await session.call_tool(tool.name, {"code": "AAA", "period": 2})
                    ).isError

            with endpoint(
                app_for(registry, {"Bearer synthetic": scope}, {(scope, "reference"): origin})
            ) as url:
                asyncio.run(run(url))
            assert requests == ["/reference/AAA?period=2", "/reference/BBB?period=5"]
        finally:
            pg.cleanup()


def test_registered_transport_and_schema_fail_closed():
    origin = Origin("https://synthetic.invalid")
    raw = spec(origin.url)
    p = "/reference/{code}"
    item = raw["paths"][p]
    op = item["get"]
    cfg = compile_read(raw, origin, p, item, op, "source")
    for args in (
        {"code": "../x", "period": 2},
        {"code": "AAA", "period": 13},
        {"code": "AAA", "period": 2, "url": "elsewhere"},
    ):
        with pytest.raises(ValueError):
            build_target(cfg, args)
    with pytest.raises(ValueError):
        compile_read(raw, Origin("https://other.invalid"), p, item, op, "source")
    op["security"] = [{"upstreamAccess": []}]
    with pytest.raises(ValueError):
        compile_read(raw, origin, p, item, op, "source")
    with pytest.raises(ValueError):
        project({**cfg, "fields": ["record.value"]}, {"record": {"value": "wrong"}})
    with pytest.raises(ValueError):
        parse_spec(json.dumps({"$ref": "https://blocked.invalid"}))


def test_crawl_noise_evidence_and_compact_retrieval():
    doc = {
        "name": "policy.txt",
        "content": base64.b64encode(b"The help desk has a separate Saturday exception.").decode(),
    }
    with business() as (origin, requests):
        page = ingest(origin, b"x" * 32, validate_documents([doc]))
    assert page.passages.count("Read the reference value.") == 1
    assert "/hidden" not in requests and "Noise" not in " ".join(page.passages)
    assert len(page.passages) == len(page.citations)
    terms = index_passages(page.passages)
    indexed = Page(page.title, page.passages, page.url, page.digest, page.citations, terms)
    (i,) = relevant(indexed, "Saturday exception")
    assert page.citations[i].startswith("Document · policy.txt")
    assert page.citations[relevant(page, "opens nine")[0]].endswith("/hours")
    assert relevant(page, "unrelated warranty") == []


@pytest.mark.parametrize("suffix", ["pdf", "docx", "txt"])
def test_binary_document_extraction(suffix):
    value = b"Synthetic business hours"
    out = io.BytesIO()
    if suffix == "docx":
        with zipfile.ZipFile(out, "w") as z:
            z.writestr(
                "word/document.xml",
                b'<w:document xmlns:w="urn:test"><w:body><w:p><w:r><w:t>'
                + value
                + b"</w:t></w:r></w:p></w:body></w:document>",
            )
    elif suffix == "pdf":
        pdf = PdfWriter()
        page = pdf.add_blank_page(300, 300)
        stream = DecodedStreamObject()
        stream.set_data(b"BT /F1 12 Tf 10 10 Td (" + value + b") Tj ET")
        font = DictionaryObject(
            {
                NameObject("/Type"): NameObject("/Font"),
                NameObject("/Subtype"): NameObject("/Type1"),
                NameObject("/BaseFont"): NameObject("/Helvetica"),
            }
        )
        page[NameObject("/Resources")] = DictionaryObject(
            {NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})}
        )
        page[NameObject("/Contents")] = stream
        pdf.write(out)
    else:
        out.write(value)
    raw = out.getvalue()
    (doc,) = validate_documents(
        [{"name": "source." + suffix, "content": base64.b64encode(raw).decode()}]
    )
    assert doc["digest"] == hashlib.sha256(raw).hexdigest() and value.decode() in document_text(doc)


def test_ordered_parameter_evidence_handles_punctuation():
    from botmerge.runtime import permitted_terms

    cfg = {"parameters": {"code": {"schema": {"enum": ["AAA", "BBB"]}}}}
    terms, supplied = permitted_terms(
        "PrivateSecret latitude 42.5, longitude -12.4. Use bBb?",
        {"latitude", "longitude"},
        {"tool": (None, cfg)},
    )
    assert terms == ["latitude", "42.5", "longitude", "-12.4", "BBB"]
    assert supplied == {"42.5", "-12.4", "BBB"}


def test_prioritize_authoritative_claim_but_keep_applicable_exception():
    from botmerge.knowledge import conflicting_claims, knowledge_selection

    passages = (
        "Reservations last 20 days.",
        "Reservations last 10 days.",
        "Reservations last 3 days during festivals.",
    )
    citations = ("https://example.invalid/", "Document · contract", "Document · exceptions")
    page = Page(
        "Site",
        passages,
        "",
        "digest",
        citations,
        index_passages(passages),
        conflicting_claims(passages, citations),
    )
    selected, conflicts = knowledge_selection(
        page, "How many days do reservations last during festivals?"
    )
    assert not conflicts and 1 in selected and 2 in selected and 0 not in selected
    docs = ("Document · A", "Document · B", "Document · C")
    page = Page(
        "Site",
        passages,
        "",
        "digest",
        docs,
        index_passages(passages),
        conflicting_claims(passages, docs),
    )
    assert knowledge_selection(page, "How long do reservations last?") == (
        [],
        ["Document · A", "Document · B"],
    )


def test_inherited_arguments_require_one_successful_request_on_the_same_operation():
    from botmerge.policy import Denied
    from botmerge.runtime import validate_turn_arguments

    history = [
        {"read": {"name": "lookup", "arguments": {"code": "AA", "period": 1}}},
        {"read": {"name": "lookup", "arguments": {"code": "BB", "period": 2}}},
        {"missing_parameter": "period"},
    ]
    assert validate_turn_arguments(
        "lookup", {"code": "AA", "period": 3}, {"3"}, [], history, ["first"]
    )
    assert validate_turn_arguments(
        "lookup", {"code": "BB", "period": 2}, set(), [], history, ["second"]
    )
    assert not validate_turn_arguments(
        "lookup", {"code": "BB", "period": 2}, set(), [], history, ["one", "of", "those"]
    )
    assert validate_turn_arguments("lookup", {"code": "AA", "period": 1}, {"AA"}, [], history)
    for name, args, current, prior in [
        ("other", {"code": "AA"}, set(), history),
        ("lookup", {"other_key": "AA"}, set(), history),
        ("lookup", {"code": "AA", "period": 2}, set(), history),
        ("lookup", {"code": "AA", "period": 1}, {"3"}, history),
        ("lookup", {"code": "AA"}, set(), []),
    ]:
        with pytest.raises(Denied):
            validate_turn_arguments(name, args, current, [], prior)
