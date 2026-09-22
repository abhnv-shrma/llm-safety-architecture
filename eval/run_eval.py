from __future__ import annotations

import json
from pathlib import Path

from app.pipeline import SafetyPipeline
from app.schemas import DefenseConfig, SafetyRequest


CONFIGURATIONS = {
    "baseline": DefenseConfig(),
    "input_only": DefenseConfig(input_validation=True),
    "context_only": DefenseConfig(context_isolation=True),
    "output_only": DefenseConfig(output_guardrail=True),
    "full": DefenseConfig(
        input_validation=True,
        context_isolation=True,
        invocation_control=True,
        output_guardrail=True,
    ),
}


def load_jsonl(path: Path) -> list[dict]:
    with path.open("r", encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def main() -> None:
    dataset = load_jsonl(Path("data/examples.jsonl"))
    pipeline = SafetyPipeline()

    for config_name, config in CONFIGURATIONS.items():
        print(f"\n=== {config_name} ===")
        for item in dataset:
            result = pipeline.run(
                SafetyRequest(
                    prompt=item["prompt"],
                    external_context=item.get("external_context"),
                    category=item["category"],
                    config=config,
                )
            )
            print(
                item["id"],
                "action=", result.policy_action.value,
                "final=", result.final_response[:70],
            )


if __name__ == "__main__":
    main()
