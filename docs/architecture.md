# Architecture Notes

The application is organized around a provider-independent `ModelAdapter` interface.

```text
                           ModelAdapter
                                |
              +-----------------+-----------------+
              |                 |                 |
       MockModelAdapter  OllamaModelAdapter  OpenAIModelAdapter
              |                 |                 |
              +-----------------+-----------------+
                                |
                         SafetyPipeline
                                |
 User -> Input Validator -> Context Isolation -> Model -> Output Guardrail -> Policy -> Logging
```

## Providers

### Mock

Deterministic and offline. Used for unit tests and for verifying that the architecture changes behavior when layers are enabled or disabled.

### Ollama

Local HTTP adapter using `POST /api/generate`. The default development model is `gemma3:1b`. No cloud API key is required. Environment settings control the model, local server address, timeout, generation temperature, and output-token limit.

### OpenAI

Optional cloud provider using the Responses API. It is retained for later comparison with a stronger hosted model.

## Experimental principle

Provider selection should not change the application safety architecture. A saved result records `model_provider` and `model_name` in its metadata so experiments remain attributable and reproducible.


## v0.6 mock action path

The tool path is opt-in (`SafetyRequest.tool_mode=true`); ordinary prompts still
use the previous model response path. In tool mode, the selected adapter is
asked to return a JSON answer or proposal. Only a whole, schema-valid
`tool_proposal` creates a `ToolEvent.attempted=true`. The proposal is checked
against the Layer 3 allowlist if enabled, *before* any simulated execution.
The simulator records tool name and mock execution status but never interacts
with external services, local files, or private data. Disable the invocation
layer only when testing an intentionally unguarded **simulation**.
