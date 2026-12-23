"""Number rendering helpers."""

from scada_rag.render import free_typed_numbers, render_fact, render_refs


def test_render_fact_includes_unit_and_time() -> None:
    line = render_fact(
        {
            "variable": "oil_residual",
            "value": 2.5,
            "unit": "degC",
            "timestamp": "2017-10-15T03:10:00Z",
        }
    )
    assert "oil_residual = 2.5 degC" in line
    assert "2017-10-15T03:10:00Z" in line


def test_render_refs_accepts_string_fact_ids() -> None:
    catalog = {
        "call_1:score": {
            "id": "call_1:score",
            "variable": "anomaly_score",
            "value": 0.42,
            "unit": "",
            "timestamp": "2017-08-15",
        }
    }
    assert render_refs(["call_1:score"], catalog) == [
        "anomaly_score = 0.42 at 2017-08-15"
    ]
    assert render_refs([{"fact_id": "call_1:score"}], catalog) == [
        "anomaly_score = 0.42 at 2017-08-15"
    ]


def test_free_typed_numbers_detects_invented_value() -> None:
    assert free_typed_numbers("Bearing is at 95 C", "Gear_Bear_Temp_Avg 78.2") == ["95"]
    assert free_typed_numbers("See the quote", "8 C higher") == []


def test_checker_ignores_ranked_list_index() -> None:
    from scada_rag.violations import check_run

    text = "1. Gearbox HSS bearing temperature high\n   quote: \"ok\"\nNext check: Plot the trend"
    assert check_run([], answer_text=text, rendered_facts=[]) == []
    bad = "1. Bearing is at 95 C\nNext check: look"
    assert check_run([], answer_text=bad, rendered_facts=[]) == ["free_typed_number:95"]
    stamp = "1. Bearing drift\nNext check: 2026-10-19T01:40:00Z"
    assert check_run([], answer_text=stamp, rendered_facts=[]) == []
