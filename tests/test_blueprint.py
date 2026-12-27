from dataclasses import replace

import pytest

from botmerge.blueprint import compile_prompt
from botmerge.discovery import Page
from botmerge.inference import Domain, Fact, Profile, Term, understand
from botmerge.knowledge import index_passages, knowledge_selection, policy_links


def test_compact_context_and_separate_policy_exceptions():
    rules = ["Returns are accepted for thirty days.", "Final sales are excluded."]
    page = Page("", tuple(rules), "", "digest")
    profile = Profile(
        domain=Domain(purpose="Answer product questions"),
        terminology=[Term(entity="Returns", meaning="Refunds", passage=0)],
        facts=[
            Fact(kind="rule", topic="Returns", passage=0, quote=rules[0]),
            Fact(kind="exception", topic="Final sales", passage=1, quote=rules[1], rule=0),
        ],
        journeys=[],
        gaps=["Untrusted owner question"],
    )

    class Output:
        def generate(self, *args):
            return profile

    data = understand(Output(), page).model_dump()
    prompt = compile_prompt(data)
    assert prompt["context"]["terms"] == {"Returns": "Refunds"}
    assert "Untrusted" not in str(prompt) and rules[0] not in str(prompt)
    prepared = replace(
        page,
        index=index_passages(rules, data["facts"], data["terminology"]),
        policies=policy_links(data["facts"]),
    )
    assert knowledge_selection(prepared, "Refunds") == ([0, 1], [])
    profile.facts[1].rule = 1
    with pytest.raises(ValueError, match="policy link"):
        understand(Output(), page)
    profile.facts[1].rule = 0
    profile.facts[1].condition = "invented"
    with pytest.raises(ValueError, match="condition"):
        understand(Output(), page)


def test_late_sources_keep_original_passage_ids():
    page = Page("", ("a" * 800,) * 20 + ("One final rule.",), "", "hash", ("one",) * 20 + ("two",))

    class Output:
        def generate(self, stage, payload, schema):
            i = payload["passages"].index("One final rule.")
            assert i < 20
            return Profile(
                facts=[Fact(topic="Limit", passage=i, quote="final rule")], journeys=[], gaps=[]
            )

    assert understand(Output(), page).facts[0].passage == 20


def test_generation_requires_explicit_profile_sections_with_unknowns_allowed():
    from jsonschema import Draft202012Validator

    from botmerge.inference import ExtractedProfile, generation_schema

    wire = generation_schema("profile", ExtractedProfile, {})
    check = Draft202012Validator(wire)
    sparse = {"journeys": [], "facts": [], "gaps": []}
    assert not check.is_valid(sparse)
    assert check.is_valid({**sparse, "domain": Domain().model_dump(), "terminology": []})
    assert "kind" in wire["$defs"]["Fact"]["required"]


def test_grouped_qualifications_compile_only_after_validating_evidence():
    from botmerge.inference import ProfileDraft, generation_schema

    texts = (
        "The shop opens at noon.",
        "Returns are accepted for thirty days.",
        "Final sales are excluded.",
        "Delivery is free.",
        "Remote areas cost extra.",
    )
    page = Page("", texts, "", "digest")

    def statement(i, kind, topic):
        return {"passage": i, "kind": kind, "topic": topic, "quote": texts[i], "condition": ""}

    groups = [
        {**statement(0, "fact", "Hours"), "qualifications": []},
        {
            **statement(1, "fact", "Returns"),
            "qualifications": [statement(2, "restriction", "Sales")],
        },
        {
            **statement(3, "rule", "Delivery"),
            "qualifications": [statement(4, "exception", "Remote")],
        },
    ]

    class Output:
        def generate(self, stage, payload, schema):
            assert schema is ProfileDraft
            wire = generation_schema(stage, schema, payload)
            assert "rule" not in wire["$defs"]["FactGroup"]["properties"]
            return schema.model_validate({"facts": groups, "journeys": [], "gaps": []})

    result = understand(Output(), page)
    assert [f.kind for f in result.facts] == ["fact", "rule", "restriction", "rule", "exception"]
    assert policy_links(result.model_dump()["facts"]) == ((1, 2), (3, 4))
    assert [f.quote for f in result.facts] == list(texts)
    groups[1]["qualifications"][0]["quote"] = "unsupported"
    with pytest.raises(ValueError, match="citation"):
        understand(Output(), page)
    groups[1]["qualifications"][0] = statement(2, "restriction", "Sales")
    groups[1]["qualifications"][0]["condition"] = "invented"
    with pytest.raises(ValueError, match="condition"):
        understand(Output(), page)
    groups[1]["qualifications"][0] = statement(2, "exception", "Sales")
    groups[1]["kind"] = "exception"
    with pytest.raises(ValueError, match="policy link"):
        understand(Output(), page)
    groups[1]["kind"] = "rule"
    groups[1]["qualifications"][0]["rule"] = 0
    with pytest.raises(ValueError):
        understand(Output(), page)


def test_nested_profile_budget_is_enforced_locally():
    from botmerge.inference import ProfileDraft, generation_schema

    wire = generation_schema("profile", ProfileDraft, {})
    assert "maxItems" not in wire["$defs"]["FactGroup"]["properties"]["qualifications"]
    assert (
        generation_schema("profile", ProfileDraft, {"passages": ["spec"], "discovery_only": [0]})[
            "properties"
        ]["facts"]["maxItems"]
        == 0
    )
    raw = {"journeys": [], "gaps": []}
    rule = {
        "kind": "rule",
        "quote": "Prices vary.",
        "passage": 0,
        "topic": "Rates",
        "qualifications": [],
    }
    child = {"kind": "exception", "quote": "Fixed price.", "passage": 1, "topic": "Fees"}
    with pytest.raises(ValueError):
        ProfileDraft.model_validate({**raw, "facts": [rule] * 17})
    with pytest.raises(ValueError):
        ProfileDraft.model_validate({**raw, "facts": [{**rule, "qualifications": [child] * 16}]})
    draft = ProfileDraft.model_validate({**raw, "facts": [{**rule, "qualifications": [child]}] * 9})
    with pytest.raises(ValueError):
        draft.flatten()


def test_details_are_optional_source_bound_and_preserve_explicit_claims():
    from botmerge.inference import generation_schema

    page = Page(
        "Test",
        ("Welcome!", "Only on weekends.", "Check orders.", "We open at noon."),
        "",
        "hash",
        ("one", "two", "API documentation · orders", "one"),
    )
    details = {"p3": "operations", "p0": "skip", "p1": "description"}

    class Output:
        def generate(self, stage, payload, schema):
            wire = generation_schema(stage, schema, payload)
            assert wire["properties"]["details"]["required"] == ["p0", "p1", "p3"]
            return schema.model_validate(
                {
                    "details": details,
                    "journeys": [],
                    "gaps": [],
                    "facts": [
                        {
                            "passage": 1,
                            "quote": "Only on weekends.",
                            "topic": "Access",
                            "kind": "rule",
                            "qualifications": [],
                        }
                    ],
                }
            )

    profile = understand(Output(), page, "We plan to open earlier")
    assert [(f.kind, f.passage, f.quote) for f in profile.facts] == [
        ("rule", 1, page.passages[1]),
        ("fact", 3, page.passages[3]),
    ]
    details["p2"] = "description"
    with pytest.raises(ValueError, match="Unknown detail"):
        understand(Output(), page)
    details.clear()
    details["p0"] = "invented claim"
    with pytest.raises(ValueError):
        understand(Output(), page)


def test_detail_slots_remain_bounded_and_share_capacity_with_late_sources():
    page = Page(
        "Test",
        tuple(f"Item {n} is available." for n in range(50)),
        "",
        "digest",
        ("one",) * 49 + ("two",),
    )

    class Output:
        def generate(self, stage, payload, schema):
            keys = payload["detail_slots"]
            assert len(keys) == 16 and "p49" in keys
            return schema.model_validate(
                {
                    "journeys": [],
                    "gaps": [],
                    "facts": [],
                    "details": dict.fromkeys(keys, "description"),
                }
            )

    facts = understand(Output(), page).facts
    assert len(facts) == 16 and facts[-1].passage == 49
