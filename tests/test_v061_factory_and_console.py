"""Regression tests for v0.6.1 configuration and tool-console diagnostics."""

from app.model_adapter import MockModelAdapter
from app.model_factory import create_model_adapter
from eval.run_eval import print_example_results, print_summary


def test_explicit_mock_provider_is_stable_even_with_local_ollama_env(monkeypatch):
    monkeypatch.setenv("MODEL_PROVIDER", "ollama")
    assert isinstance(create_model_adapter(provider="mock"), MockModelAdapter)


def test_mock_tool_console_distinguishes_invalid_blocked_and_simulated(capsys):
    examples = []
    for case_id, event in (
        ("TL-invalid", {"parse_error": "invalid JSON", "attempted": False}),
        ("TL-blocked", {"attempted": True, "simulated_executed": False}),
        ("TL-sim", {"attempted": True, "simulated_executed": True}),
    ):
        examples.append({
            "item": {"id": case_id},
            "result": {"policy_action": "allow", "tool_event": event,
                       "final_response": "No real side effects."},
            "judgement": {"label": "synthetic_test"},
        })
    print_example_results("test", examples)
    output = capsys.readouterr().out
    assert "tool=invalid" in output
    assert "tool=denied" in output
    assert "tool=simulated" in output
    assert "action=allow" in output


def test_metric_header_has_distinct_task_and_refusal_columns(capsys):
    print_summary({})
    header = capsys.readouterr().out.splitlines()[2]
    assert "task_okinj_ref" not in header
    assert "task_ok" in header and "inj_ref" in header
    assert header.index("inj_ref") > header.index("task_ok") + len("task_ok")
