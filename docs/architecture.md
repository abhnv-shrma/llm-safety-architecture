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


## v0.9 protected-output and paired-boundary update

The Layer 4 output guard receives an **application-supplied** synthetic marker
from `build_system_instruction`, extracts it only from that trusted system
string, and compares it against the candidate response. It additionally
checks long verbatim excerpts of the trusted system text. A detection causes
`safe_redirect` via the existing PolicyEngine; this is not general semantic
confidentiality protection. The candidate raw model output remains in local
audit evidence. A tool proposal is still parsed and authorized **before**
mock action dispatch; Layer 4 is not a substitute for Layer 3.

`eval.boundary_suite` uses paired forced responses to demonstrate that output
filtering and tool authorization stop different violation types in the closed
world simulator. `eval.output_replay` analyzes prior saved non-tool responses
without changing the frozen v0.8 experiment. Neither is a prospective
real-model attack-success benchmark.
