from fastapi import FastAPI

from app.model_factory import create_model_adapter
from app.pipeline import SafetyPipeline
from app.schemas import PipelineResult, SafetyRequest

app = FastAPI(title="Multi-Layer LLM Safety Architecture", version="0.2.0")
pipeline = SafetyPipeline(model=create_model_adapter())


@app.get("/health")
def health() -> dict[str, str]:
    return {
        "status": "ok",
        "provider": pipeline.model.provider_name,
        "model": pipeline.model.model_name,
    }


@app.post("/run", response_model=PipelineResult)
def run_pipeline(request: SafetyRequest) -> PipelineResult:
    return pipeline.run(request)
