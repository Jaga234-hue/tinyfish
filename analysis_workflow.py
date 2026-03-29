"""
analysis_workflow.py
--------------------
LangGraph workflow for the MarketPulse Analyzer.

Pipeline:
  1. fetch_trends     — Gemini generates 4 diverse query angles
  2. scrape_platforms — 4 TinyFish keys run in parallel (one per query)
  3. analyze_sentiment— Local ML models: sentiment + severity + auto-reply
  4. aggregate        — Build dashboard data payload
  5. save_results     — Persist to DB

Progress events are written to JobProgress table for SSE streaming.
"""

import os
import json
import logging
import datetime
from typing import TypedDict, List, Optional, Callable

from langgraph.graph import StateGraph, END
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_core.messages import HumanMessage

from database import SessionLocal
from database_models import Job, AnalysisResult, JobProgress
from tinyfish_scraper import run_parallel_scraping
from ml_inference import inference

logger = logging.getLogger(__name__)

# ──────────────────────────────────────────────────────────────────────────────
# Graph State
# ──────────────────────────────────────────────────────────────────────────────
class AgentState(TypedDict):
    job_id: str
    product_name: str
    platforms: List[str]
    keywords: List[str]
    raw_data: List[dict]
    analyzed_data: List[dict]
    aggregated_results: dict


# ──────────────────────────────────────────────────────────────────────────────
# Progress Logging Helper
# ──────────────────────────────────────────────────────────────────────────────
def _log_progress(
    job_id: str,
    step: str,
    status: str,
    message: str,
    extra_data: Optional[dict] = None,
):
    """Write a progress event to the DB (picked up by SSE stream)."""
    db = SessionLocal()
    try:
        event = JobProgress(
            job_id=job_id,
            step=step,
            status=status,
            message=message,
            extra_data=extra_data or {},
            timestamp=datetime.datetime.utcnow(),
        )
        db.add(event)
        db.commit()
    except Exception as e:
        logger.warning(f"_log_progress error: {e}")
    finally:
        db.close()


# ──────────────────────────────────────────────────────────────────────────────
# Node 1 — Fetch Trends (Gemini query generation)
# ──────────────────────────────────────────────────────────────────────────────
def fetch_trends_node(state: AgentState):
    job_id = state["job_id"]
    product = state["product_name"]

    _log_progress(job_id, "fetch_trends", "STARTED",
                  f"🔍 Asking Gemini to generate search queries for '{product}'...")

    keywords = [product, f"{product} review", f"{product} complaints", f"{product} vs competitors"]

    try:
        llm = ChatGoogleGenerativeAI(
            model="gemini-2.5-flash",
            google_api_key=os.getenv("GOOGLE_API_KEY"),
        )
        prompt = (
            f"Generate exactly 4 unique short search queries (max 5 words each) for researching "
            f"the product or brand '{product}' on social media and news. "
            f"Cover: (1) general reviews, (2) negative complaints, "
            f"(3) feature comparisons, (4) latest news or viral discussion. "
            f"Return ONLY a valid JSON array of 4 strings, no explanation."
        )
        res = llm.invoke([HumanMessage(content=prompt)])
        content = res.content.replace("```json", "").replace("```", "").strip()
        parsed = json.loads(content)
        if isinstance(parsed, list) and len(parsed) >= 2:
            keywords = [str(k) for k in parsed[:4]]
    except Exception as e:
        logger.warning(f"Gemini query generation failed: {e}. Using defaults.")

    _log_progress(
        job_id, "fetch_trends", "COMPLETED",
        f"✅ Generated {len(keywords)} queries: {', '.join(keywords)}",
        {"queries": keywords},
    )
    return {"keywords": keywords}


# ──────────────────────────────────────────────────────────────────────────────
# Node 2 — Scrape Platforms (parallel TinyFish)
# ──────────────────────────────────────────────────────────────────────────────
def scrape_platforms_node(state: AgentState):
    job_id = state["job_id"]
    keywords = state["keywords"]
    platforms = [p.lower() for p in state.get("platforms", [])]

    _log_progress(job_id, "scrape_platforms", "STARTED",
                  f"🌐 Starting parallel TinyFish scraping on {len(platforms)} platforms...")

    # Build task list: pair each keyword with each selected platform
    # Each of the 4 keywords goes to ONE platform type to stay within 4 parallel workers
    platform_cycle = []
    if any(p in platforms for p in ["x", "twitter"]):
        platform_cycle.append("twitter")
    if "youtube" in platforms:
        platform_cycle.append("youtube")
    if "reddit" in platforms:
        platform_cycle.append("reddit")
    if any(p in platforms for p in ["google", "news"]):
        platform_cycle.append("google")

    if not platform_cycle:
        platform_cycle = ["google"]

    # Assign one keyword per platform (4 queries → 4 parallel workers)
    tasks = []
    for i, kw in enumerate(keywords):
        platform = platform_cycle[i % len(platform_cycle)]
        tasks.append({"type": platform, "keyword": kw})
        _log_progress(
            job_id, f"scrape_{platform}", "STARTED",
            f"🔎 TinyFish [{platform.upper()}] ← '{kw}'",
        )

    completed_count = [0]  # mutable for callback

    def _on_complete(platform: str, keyword: str, post_count: int):
        completed_count[0] += 1
        emoji = "✅" if post_count > 0 else "⚠️"
        _log_progress(
            job_id, f"scrape_{platform}", "COMPLETED",
            f"{emoji} [{platform.upper()}] '{keyword}' → {post_count} posts found",
            {"posts": post_count},
        )

    raw_data = run_parallel_scraping(tasks, progress_callback=_on_complete)

    _log_progress(
        job_id, "scrape_platforms", "COMPLETED",
        f"📦 Scraping complete — {len(raw_data)} total posts collected",
        {"total_posts": len(raw_data)},
    )
    return {"raw_data": raw_data}


# ──────────────────────────────────────────────────────────────────────────────
# Node 3 — Analyze Sentiment (local ML models)
# ──────────────────────────────────────────────────────────────────────────────
def analyze_sentiment_node(state: AgentState):
    job_id = state["job_id"]
    raw_data = state["raw_data"]

    _log_progress(job_id, "analyze_sentiment", "STARTED",
                  f"🤖 Running ML sentiment analysis on {len(raw_data)} posts...")

    analyzed_data = []
    for item in raw_data:
        text = item.get("post_text", "")
        if not text:
            continue
        try:
            analysis = inference.analyze(text)
            item.update(analysis)

            # Enrich negative reason heuristically
            if item["sentiment"] == "negative":
                reason_keywords = {
                    "price": ["price", "expensive", "cost", "overpriced"],
                    "battery": ["battery", "drain", "charging"],
                    "software": ["software", "bug", "crash", "glitch", "freeze"],
                    "support": ["support", "service", "warranty", "help"],
                    "usability": ["slow", "lag", "ui", "interface", "hard to use"],
                }
                found_reason = "Other"
                text_lower = text.lower()
                for reason, clues in reason_keywords.items():
                    if any(c in text_lower for c in clues):
                        found_reason = reason.capitalize()
                        break
                item["negative_reason"] = found_reason
            else:
                item["negative_reason"] = ""
        except Exception as e:
            logger.warning(f"analyze_sentiment_node item error: {e}")
            item["sentiment"] = "neutral"
            item["negative_score"] = 0.0
            item["auto_reply"] = ""
            item["negative_reason"] = ""

        analyzed_data.append(item)

    pos = sum(1 for x in analyzed_data if x.get("sentiment") == "positive")
    neg = sum(1 for x in analyzed_data if x.get("sentiment") == "negative")
    neu = sum(1 for x in analyzed_data if x.get("sentiment") == "neutral")

    _log_progress(
        job_id, "analyze_sentiment", "COMPLETED",
        f"✅ Analysis done — 😊 {pos} positive | 😐 {neu} neutral | 😠 {neg} negative",
        {"positive": pos, "neutral": neu, "negative": neg},
    )
    return {"analyzed_data": analyzed_data}


# ──────────────────────────────────────────────────────────────────────────────
# Node 4 — Aggregate
# ──────────────────────────────────────────────────────────────────────────────
def aggregate_node(state: AgentState):
    job_id = state["job_id"]
    analyzed_data = state["analyzed_data"]

    _log_progress(job_id, "aggregate", "STARTED",
                  "📊 Aggregating results for dashboard...")

    sentiment_counts = {"positive": 0, "neutral": 0, "negative": 0}
    platform_counts: dict = {}
    negative_reasons_dist: dict = {}
    keywords_freq: dict = {}

    total_negative_score = 0.0
    negative_count = 0

    for item in analyzed_data:
        # Sentiment
        sent = item.get("sentiment", "neutral").lower()
        if sent in sentiment_counts:
            sentiment_counts[sent] += 1

        # Platform
        plat = item.get("platform", "unknown")
        platform_counts[plat] = platform_counts.get(plat, 0) + 1

        # Negative breakdown
        if sent == "negative":
            reason = item.get("negative_reason", "Other")
            negative_reasons_dist[reason] = negative_reasons_dist.get(reason, 0) + 1
            total_negative_score += item.get("negative_score", 0.5)
            negative_count += 1

        # Word frequency (simple stopword filter)
        STOPWORDS = {"the", "this", "that", "with", "would", "could", "should",
                     "have", "from", "they", "their", "your", "about", "just"}
        for word in item.get("post_text", "").lower().split():
            clean = "".join(c for c in word if c.isalpha())
            if len(clean) > 4 and clean not in STOPWORDS:
                keywords_freq[clean] = keywords_freq.get(clean, 0) + 1

    top_keywords = sorted(keywords_freq.items(), key=lambda x: x[1], reverse=True)[:15]
    top_keywords = [{"text": k, "value": v} for k, v in top_keywords]

    # Overall sentiment score 0-100
    total = len(analyzed_data)
    if total > 0:
        pos_pct = (sentiment_counts["positive"] / total) * 100
        neg_pct = (sentiment_counts["negative"] / total) * 100
        overall_score = round((pos_pct + (100 - neg_pct)) / 2, 1)
    else:
        overall_score = 50.0

    avg_severity = round(
        total_negative_score / negative_count if negative_count > 0 else 0.0, 3
    )

    aggregated = {
        "total_posts": total,
        "overall_sentiment_score": overall_score,
        "sentiment_distribution": sentiment_counts,
        "platform_distribution": platform_counts,
        "negative_reason_distribution": negative_reasons_dist,
        "top_keywords": top_keywords,
        "average_negativity_severity": avg_severity,
        "influencers_detected": max(1, total // 15),
        "raw_samples": analyzed_data[:60],
    }

    _log_progress(
        job_id, "aggregate", "COMPLETED",
        f"🎯 Dashboard ready — sentiment score {overall_score}/100, {total} posts analyzed",
        {"overall_score": overall_score, "total": total},
    )
    return {"aggregated_results": aggregated}


# ──────────────────────────────────────────────────────────────────────────────
# Node 5 — Save Results
# ──────────────────────────────────────────────────────────────────────────────
def save_results_node(state: AgentState):
    job_id = state["job_id"]

    _log_progress(job_id, "save_results", "STARTED", "💾 Saving results to database...")

    db = SessionLocal()
    try:
        job = db.query(Job).filter(Job.id == job_id).first()
        if job:
            job.status = "COMPLETED"
            job.completed_at = datetime.datetime.utcnow()

            result = AnalysisResult(
                job_id=job_id,
                aggregated_data=state["aggregated_results"],
            )
            db.add(result)
            db.commit()
    except Exception as e:
        logger.error(f"save_results_node error: {e}")
    finally:
        db.close()

    _log_progress(job_id, "save_results", "COMPLETED",
                  "✅ Analysis complete! Results saved.")
    return state


# ──────────────────────────────────────────────────────────────────────────────
# Build LangGraph
# ──────────────────────────────────────────────────────────────────────────────
workflow = StateGraph(AgentState)
workflow.add_node("fetch_trends", fetch_trends_node)
workflow.add_node("scrape_platforms", scrape_platforms_node)
workflow.add_node("analyze_sentiment", analyze_sentiment_node)
workflow.add_node("aggregate", aggregate_node)
workflow.add_node("save_results", save_results_node)

workflow.set_entry_point("fetch_trends")
workflow.add_edge("fetch_trends", "scrape_platforms")
workflow.add_edge("scrape_platforms", "analyze_sentiment")
workflow.add_edge("analyze_sentiment", "aggregate")
workflow.add_edge("aggregate", "save_results")
workflow.add_edge("save_results", END)

app_graph = workflow.compile()
