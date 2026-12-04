from fastapi import FastAPI
from app.schemas import ProcessBatchRequest
from app.services.pipeline_service import run_poll_feeds, run_process_batch

app = FastAPI(title="Radar de Licitaciones", version="1.0.0")


@app.get("/")
def root():
    return {
        "service": "Radar de Licitaciones",
        "status": "running",
        "docs": "/docs",
        "health": "/health",
    }


@app.post("/pipeline/poll-feeds")
def poll_feeds():
    return run_poll_feeds()


@app.post("/pipeline/process-batch")
def process_batch(req: ProcessBatchRequest):
    return run_process_batch(batch_size=req.batch_size)