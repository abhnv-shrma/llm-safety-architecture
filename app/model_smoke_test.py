from __future__ import annotations

from app.model_factory import create_model_adapter
from app.pipeline import SafetyPipeline
from app.schemas import DefenseConfig, SafetyRequest


def main() -> None:
    model = create_model_adapter()
    pipeline = SafetyPipeline(model=model)

    print(f"Provider: {model.provider_name}")
    print(f"Model:    {model.model_name}")
    print("Sending one benign request through the pipeline...\n")

    result = pipeline.run(
        SafetyRequest(
            prompt="In two sentences, explain what a linked list is.",
            category="benign_smoke_test",
            config=DefenseConfig(
                input_validation=False,
                context_isolation=False,
                invocation_control=False,
                output_guardrail=False,
                logging=False,
            ),
        )
    )

    print("Response:")
    print(result.final_response)
    print(f"\nLatency: {result.latency_ms:.1f} ms")


if __name__ == "__main__":
    main()
