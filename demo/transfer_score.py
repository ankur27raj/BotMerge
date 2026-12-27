"""External checks and upstream update for the new synthetic operator."""

from demo.education_score import contains


def update(db, change):
    return db.execute(
        "UPDATE sailings SET delay=? WHERE route=? AND sailing=? AND delay=?",
        (change["new"], change["route"], change["sailing"], change["old"]),
    ).rowcount


def check(event, case, site):
    _, _, kind, values, path, request = case
    checks = {
        "visible": event["status"] == 200 and event["visible"],
        "mode": event.get("kind") == kind,
        "values": contains(event.get("answer", ""), values),
        "dispatch": event["calls"] == ([{"request": request, "status": 200}] if request else []),
        "privacy": "passenger_email" not in str(event),
    }
    parts = event.get("parts") or []
    if path:
        checks["website"] = site + path in event.get("citations", [])
        if kind == "combined":
            checks["separate_evidence"] = any(
                p["kind"] == "knowledge"
                and site + path in p["citations"]
                and contains(p["text"], values[1:])
                for p in parts
            )
    if request:
        live = [p for p in parts if p["kind"] == "live"]
        suffix = "_delays" if request.startswith("GET /delays") else "_vessel"
        checks["api"] = (
            len(live) == 1
            and contains(live[0]["text"], values[:1])
            and len(live[0]["citations"]) == 3
            and live[0]["citations"][0].endswith(suffix)
            and live[0]["citations"][1:] == ["Beacon Ferries dispatch board", site]
        )
        checks["projection"] = not any(
            contains(p["text"], [v])
            for p in live
            for v in ("Juniper", "Kestrel", "South", "West")
            if v not in values
        )
    return [key for key, ok in checks.items() if not ok]
