from demo.release_check import evaluate


def test_published_context_and_mcp_through_concurrent_widget_turns(tmp_path):
    report = evaluate(tmp_path, 18485, exercise_rate_window=False)
    assert all(case["passed"] for case in report["cases"])
    assert report["inflight"] == {
        "combined_status": 409,
        "combined_citations": 0,
        "independent_static_ok": True,
    }
    assert report["context_cache_misses"] == report["manifest_cache_misses"] == 1
    assert report["same_context"] and report["same_toolset"]
    assert report["admission_model_calls"] == 0 and report["adk_sessions"] == 2
    assert max(p["passages"] for p in report["model_packets"]) <= 3 < report["published_passages"]
