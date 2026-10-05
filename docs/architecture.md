# Architecture Notes

The prototype uses dependency injection around a provider-independent `ModelAdapter`.

## Model boundary

`SafetyPipeline` calls only:

```python
model.generate(model_input)
```

It does not directly import or call an external LLM SDK. Provider-specific code lives outside the pipeline.

Current adapters:

- `MockModelAdapter`: deterministic local behavior for tests and development.
- `OpenAIModelAdapter`: real API-backed generation through the OpenAI Responses API.

`app/model_factory.py` selects the provider from `MODEL_PROVIDER` and loads `.env` configuration. The default is `mock` so test runs do not accidentally make paid API calls.

## Pipeline

```text
SafetyRequest
    |
    v
Input Validator
    |
    v
Context Isolation / Prompt Assembly
    |
    v
ModelAdapter
    |
    v
Output Guardrail
    |
    v
Policy Engine
    |
    v
PipelineResult + JSONL logging
```

The result metadata records the model provider and model name. This is required so experiment artifacts remain traceable when model backends change.
