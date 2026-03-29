"""
server.py
---------
FastAPI server for the MarketPulse Analyzer.

Endpoints:
  POST /analyze              — start analysis job
  GET  /status/{job_id}      — poll job status
  GET  /results/{job_id}     — get final aggregated results
  GET  /stream/{job_id}      — SSE stream of live progress events
  GET  /health               — health check
"""

import uuid
import asyncio
import datetime
import logging
from typing import List

from fastapi import FastAPI, BackgroundTasks, HTTPException, Depends
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from sqlalchemy.orm import Session
from sse_starlette.sse import EventSourceResponse

from database import engine, Base, get_db, SessionLocal
from database_models import Job, AnalysisResult, JobProgress
from analysis_workflow import app_graph

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Create all DB tables (including new JobProgress)
Base.metadata.create_all(bind=engine)

app = FastAPI(title="MarketPulse Analyzer API", version="2.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ──────────────────────────────────────────────────────────────────────────────
# Request/Response Models
# ──────────────────────────────────────────────────────────────────────────────
class AnalyzeRequest(BaseModel):
    product_name: str
    platforms: List[str]


# ──────────────────────────────────────────────────────────────────────────────
# Background Task
# ──────────────────────────────────────────────────────────────────────────────
def _run_analysis(job_id: str, product_name: str, platforms: List[str]):
    """Runs the full LangGraph workflow in a background thread."""
    initial_state = {
        "job_id": job_id,
        "product_name": product_name,
        "platforms": platforms,
        "keywords": [],
        "raw_data": [],
        "analyzed_data": [],
        "aggregated_results": {},
    }
    try:
        app_graph.invoke(initial_state)
    except Exception as e:
        logger.error(f"Workflow failed for job {job_id}: {e}")
        db = SessionLocal()
        try:
            job = db.query(Job).filter(Job.id == job_id).first()
            if job:
                job.status = "FAILED"
                job.error_message = str(e)
                db.commit()

            # Log failure to progress
            fail_event = JobProgress(
                job_id=job_id,
                step="workflow",
                status="FAILED",
                message=f"❌ Analysis failed: {e}",
                timestamp=datetime.datetime.utcnow(),
            )
            db.add(fail_event)
            db.commit()
        finally:
            db.close()


# ──────────────────────────────────────────────────────────────────────────────
# Routes
# ──────────────────────────────────────────────────────────────────────────────
@app.get("/health")
def health():
    return {"status": "ok", "service": "MarketPulse Analyzer API v2.0"}


@app.post("/analyze")
def start_analysis(
    req: AnalyzeRequest,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
):
    job_id = str(uuid.uuid4())

    new_job = Job(
        id=job_id,
        product_name=req.product_name,
        platforms=req.platforms,
        status="IN_PROGRESS",
        created_at=datetime.datetime.utcnow(),
    )
    db.add(new_job)
    db.commit()

    # Seed first progress event so SSE stream has something immediately
    init_event = JobProgress(
        job_id=job_id,
        step="workflow",
        status="STARTED",
        message=f"🚀 Starting MarketPulse analysis for '{req.product_name}'...",
        timestamp=datetime.datetime.utcnow(),
    )
    db.add(init_event)
    db.commit()

    background_tasks.add_task(_run_analysis, job_id, req.product_name, req.platforms)

    return {"job_id": job_id, "status": "IN_PROGRESS"}


@app.get("/status/{job_id}")
def get_status(job_id: str, db: Session = Depends(get_db)):
    job = db.query(Job).filter(Job.id == job_id).first()
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
    return {
        "job_id": job.id,
        "status": job.status,
        "product_name": job.product_name,
        "error_message": job.error_message,
    }


@app.get("/results/{job_id}")
def get_results(job_id: str, db: Session = Depends(get_db)):
    job = db.query(Job).filter(Job.id == job_id).first()
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")

    if job.status != "COMPLETED":
        return {"job_id": job.id, "status": job.status, "message": "Results not ready yet."}

    result = db.query(AnalysisResult).filter(AnalysisResult.job_id == job_id).first()
    if not result:
        raise HTTPException(status_code=404, detail="Result data missing")

    return {
        "job_id": job.id,
        "product_name": job.product_name,
        "status": "COMPLETED",
        "data": result.aggregated_data,
    }


@app.get("/stream/{job_id}")
async def stream_progress(job_id: str):
    """
    SSE endpoint — yields progress events as they are written to JobProgress table.
    Flutter connects here and receives real-time step updates.
    """

    async def event_generator():
        last_id = 0
        max_wait = 300  # max 5 minutes
        elapsed = 0
        poll_interval = 1.0  # seconds

        while elapsed < max_wait:
            db = SessionLocal()
            try:
                # Fetch new progress rows since last seen
                new_events = (
                    db.query(JobProgress)
                    .filter(JobProgress.job_id == job_id, JobProgress.id > last_id)
                    .order_by(JobProgress.id)
                    .all()
                )

                for event in new_events:
                    last_id = event.id
                    import json as _json
                    payload = _json.dumps({
                        "id": event.id,
                        "step": event.step,
                        "status": event.status,
                        "message": event.message,
                        "extra_data": event.extra_data or {},
                        "timestamp": event.timestamp.isoformat() if event.timestamp else "",
                    })
                    yield {"data": payload}

                # Check if job is finished
                job = db.query(Job).filter(Job.id == job_id).first()
                if job and job.status in ("COMPLETED", "FAILED"):
                    # Drain any remaining events then close
                    remaining = (
                        db.query(JobProgress)
                        .filter(JobProgress.job_id == job_id, JobProgress.id > last_id)
                        .order_by(JobProgress.id)
                        .all()
                    )
                    for event in remaining:
                        import json as _json
                        payload = _json.dumps({
                            "id": event.id,
                            "step": event.step,
                            "status": event.status,
                            "message": event.message,
                            "extra_data": event.extra_data or {},
                            "timestamp": event.timestamp.isoformat() if event.timestamp else "",
                        })
                        yield {"data": payload}

                    # Send done event
                    yield {"data": f'{{"step": "done", "status": "{job.status}", "message": "Stream closed"}}'}
                    return

            except Exception as e:
                logger.warning(f"SSE error: {e}")
            finally:
                db.close()

            await asyncio.sleep(poll_interval)
            elapsed += poll_interval

        yield {"data": '{"step": "timeout", "status": "TIMEOUT", "message": "Stream timeout"}'}

    return EventSourceResponse(event_generator())


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("server:app", host="0.0.0.0", port=8000, reload=True)
