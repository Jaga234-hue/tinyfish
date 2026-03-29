"""
database_models.py
------------------
SQLAlchemy ORM models:
  - Job          : top-level analysis job
  - AnalysisResult: final aggregated results JSON
  - JobProgress  : per-step progress events (used for SSE streaming)
"""

import datetime
from sqlalchemy import Column, Integer, String, Text, DateTime, JSON, ForeignKey
from sqlalchemy.orm import relationship
from database import Base


class Job(Base):
    __tablename__ = "jobs"

    id = Column(String, primary_key=True, index=True)
    product_name = Column(String, index=True)
    platforms = Column(JSON, default=list)
    status = Column(String, default="PENDING")  # PENDING | IN_PROGRESS | COMPLETED | FAILED
    created_at = Column(DateTime, default=datetime.datetime.utcnow)
    completed_at = Column(DateTime, nullable=True)
    error_message = Column(Text, nullable=True)

    results = relationship("AnalysisResult", back_populates="job")
    progress_steps = relationship("JobProgress", back_populates="job", order_by="JobProgress.id")


class AnalysisResult(Base):
    __tablename__ = "analysis_results"

    id = Column(Integer, primary_key=True, index=True)
    job_id = Column(String, ForeignKey("jobs.id"))
    aggregated_data = Column(JSON)

    job = relationship("Job", back_populates="results")


class JobProgress(Base):
    """
    One row per progress event — consumed by the SSE /stream/{job_id} endpoint.
    step     : machine-readable step name  e.g. 'fetch_trends', 'scrape_twitter'
    status   : 'STARTED' | 'COMPLETED' | 'FAILED'
    message  : human-readable log line shown in the Flutter terminal
    """
    __tablename__ = "job_progress"

    id = Column(Integer, primary_key=True, index=True)
    job_id = Column(String, ForeignKey("jobs.id"), index=True)
    step = Column(String)
    status = Column(String)
    message = Column(Text)
    extra_data = Column(JSON, nullable=True)  # e.g. {"posts": 5}
    timestamp = Column(DateTime, default=datetime.datetime.utcnow)

    job = relationship("Job", back_populates="progress_steps")
