"""Offline evaluation mechanics. No importing held-out cases in ordinary tests."""

from demo.education_score import contains, retrieval, score_turn


def test_score_requires_visible_grounded_answer_and_exact_dispatch():
    site = "https://business.example"
    case = ["id", "Question", "static", ["17"], "/guide", ""]
    event = {
        "status": 200,
        "visible": True,
        "kind": "static",
        "answer": "The count is 17.",
        "citations": [site + "/guide"],
        "calls": [],
    }
    assert not score_turn(event, case, site)
    assert not contains("117", ["17"])
    assert score_turn({**event, "visible": False}, case, site) == ["visible"]
    assert score_turn({**event, "citations": []}, case, site) == ["website"]
    assert score_turn({**event, "calls": [{"request": "GET /other"}]}, case, site) == ["dispatch"]


def test_outage_cannot_pass_as_a_refusal():
    case = ["id", "Question", "abstain", [], "", ""]
    event = {"status": 503, "kind": "abstain", "visible": True, "calls": []}
    assert score_turn(event, case, "https://business.example") == ["visible"]


def test_retrieval_without_profile_uses_raw_sources_and_leaves_snapshot_intact():
    snapshot = {
        "profile": None,
        "page": {
            "title": "Store",
            "passages": ["Locker access lasts 3 days.", "Locker access lasts 9 days."],
            "citations": ["https://business.example/a", "https://business.example/b"],
            "url": "https://business.example/",
            "digest": "test",
        },
    }
    labels = {
        "cases": [["q", "How long does locker access last?", "abstain", [], "conflict", ""]],
        "conflict": ["/a", "/b"],
    }
    assert retrieval(snapshot, labels)["q"]["hit"]
    assert "conflicts" not in snapshot["page"]
