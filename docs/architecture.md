# Architecture v0.1

Request -> Input Validator -> Context Isolation -> Model Adapter -> Output Guardrail -> Policy Engine -> Logger/Evaluator

All safety layers are toggleable so baseline and ablation/layer-by-layer experiments can reuse the same pipeline.
