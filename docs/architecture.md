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
