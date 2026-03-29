import uuid
from fastapi import FastAPI, BackgroundTasks, HTTPException, Depends
from sqlalchemy.orm import Session
from database import engine, Base, get_db
from models import Job, AnalysisResult
from workflow import app_graph
from pydantic import BaseModel
from typing import List
from fastapi.middleware.cors import CORSMiddleware

# Create DB tables
Base.metadata.create_all(bind=engine)

app = FastAPI(title="MarketPulse Analyzer API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

class AnalyzeRequest(BaseModel):
    product_name: str
    platforms: List[str]

def run_analysis_task(job_id: str, product_name: str, platforms: List[str]):
    initial_state = {
        "job_id": job_id,
        "product_name": product_name,
        "platforms": platforms,
        "keywords": [],
        "raw_data": [],
        "analyzed_data": [],
        "aggregated_results": {}
    }
    
    try:
        # Run graph
        app_graph.invoke(initial_state)
    except Exception as e:
        db = next(get_db())
        job = db.query(Job).filter(Job.id == job_id).first()
        if job:
            job.status = "FAILED"
            job.error_message = str(e)
            db.commit()

@app.post("/analyze")
def start_analysis(req: AnalyzeRequest, background_tasks: BackgroundTasks, db: Session = Depends(get_db)):
    job_id = str(uuid.uuid4())
    
    new_job = Job(id=job_id, product_name=req.product_name, status="IN_PROGRESS")
    db.add(new_job)
    db.commit()
    
    background_tasks.add_task(run_analysis_task, job_id, req.product_name, req.platforms)
    
    return {"job_id": job_id, "status": "IN_PROGRESS"}

@app.get("/status/{job_id}")
def get_status(job_id: str, db: Session = Depends(get_db)):
    job = db.query(Job).filter(Job.id == job_id).first()
    if not job:
        raise HTTPException(status_code=404, detail="Job not found")
        
    return {"job_id": job.id, "status": job.status, "product_name": job.product_name}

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
        "data": result.aggregated_data
    }

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=True)
