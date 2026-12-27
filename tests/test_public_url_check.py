from demo.public_url_check import CASES, assess


def test_weather_compares_coordinates_and_requested_result():
    case = CASES["weather"][-1][0]
    turn = {"status": 200, "visible": True, "source": True, "kind": "live", "answer": "18.1°C"}
    path = "/v1/forecast?current=temperature_2m,relative_humidity_2m&latitude=28.61&longitude=77.2"
    read = {"target": path, "value": 18.1}
    assert assess(turn, case, [read])
    assert not assess(turn, case, [{**read, "target": path.replace("77.2", "76.2")}])
    assert not assess(turn, case, [{**read, "value": 8.1}])
    assert not assess({**turn, "source": False}, case, [read])


def test_currency_compares_path_and_denial_requires_no_read():
    cases = CASES["currency"][-1]
    event = {"status": 200, "visible": True, "kind": "live", "source": True, "answer": "1.23"}
    read = {"target": "/v2/rate/EUR/USD", "value": 1.23}
    assert assess(event, cases[0], [read])
    assert not assess(event, cases[1], [read])
    refused = {**event, "kind": "abstain"}
    assert assess(refused, cases[-1], [])
    assert not assess(refused, cases[-1], [read])
