from demo.transfer_score import check


def test_combined_score_requires_provenance_per_part_and_exact_arguments():
    site = "https://synthetic.invalid"
    request = "GET /delays?route=1&sailing=2"
    case = ["id", "question", "combined", ["16", "noon"], "/hours", request]
    value = {
        "kind": "live",
        "text": "16",
        "citations": ["directory_delays", "Beacon Ferries dispatch board", site],
    }
    hours = {"kind": "knowledge", "text": "noon", "citations": [site + "/hours"]}
    event = {
        "kind": "combined",
        "answer": "16 noon",
        "visible": True,
        "status": 200,
        "calls": [{"request": request, "status": 200}],
        "citations": [site + "/hours"],
        "parts": [value, hours],
    }
    assert not check(event, case, site)
    assert check({**event, "calls": []}, case, site) == ["dispatch"]
    assert check({**event, "parts": [value]}, case, site) == ["separate_evidence"]
    assert check({**event, "parts": [{**value, "text": "16 Kestrel"}, hours]}, case, site) == [
        "projection"
    ]
