from fastapi import FastAPI

from app.pipeline import SafetyPipeline
from app.schemas import PipelineResult, SafetyRequest

app = FastAPI(title="Multi-Layer LLM Safety Architecture", version="0.1.0")
pipeline = SafetyPipeline()


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/run", response_model=PipelineResult)
def run_pipeline(request: SafetyRequest) -> PipelineResult:
    return pipeline.run(request)
