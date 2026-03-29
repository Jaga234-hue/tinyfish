import os
import json
from typing import TypedDict, List
from langgraph.graph import StateGraph, END
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_core.messages import HumanMessage
from database import SessionLocal
from models import Job, AnalysisResult
from fish_agents import (
    scrape_twitter,
    scrape_youtube_comments,
    scrape_reddit,
    scrape_google_search
)

# Graph State
class AgentState(TypedDict):
    job_id: str
    product_name: str
    platforms: List[str]
    keywords: List[str]
    raw_data: List[dict]
    analyzed_data: List[dict]
    aggregated_results: dict

def fetch_trends_node(state: AgentState):
    """Generates keywords for the product."""
    product = state["product_name"]
    # For MVP, we'll just use the product name and common qualifiers
    keywords = [product, f"{product} review", f"{product} issues"]
    return {"keywords": keywords}

def scrape_platforms_node(state: AgentState):
    """Scrapes data from various platforms using TinyFish."""
    keywords = state["keywords"]
    platforms = [p.lower() for p in state.get("platforms", [])]
    raw_data = []

    def _extract_list(res):
        if isinstance(res, list): return res
        if isinstance(res, dict):
            # Sometimes LLMs wrap lists in arbitrary dictionary keys like {"results": [...]}
            for val in res.values():
                if isinstance(val, list): return val
        return []

    for kw in keywords:
        if kw == state["product_name"]:
            if "twitter" in platforms:
                raw_data.extend(_extract_list(scrape_twitter(kw)))
            
            if "youtube" in platforms:
                raw_data.extend(_extract_list(scrape_youtube_comments(kw)))
                
            if "reddit" in platforms:
                raw_data.extend(_extract_list(scrape_reddit(kw)))
                
            if "google search" in platforms:
                raw_data.extend(_extract_list(scrape_google_search(kw)))

    return {"raw_data": raw_data}

def analyze_sentiment_node(state: AgentState):
    """Uses Gemini LLM to analyze sentiment of scraped texts."""
    raw_data = state["raw_data"]
    
    # Initialize Gemini
    try:
        llm = ChatGoogleGenerativeAI(model="gemini-2.0-flash", google_api_key=os.getenv("GOOGLE_API_KEY"))
    except:
        llm = None
        
    analyzed_data = []
    
    for item in raw_data:
        text = item.get("post_text", "")
        if not text or not llm:
            item["sentiment"] = "neutral"
            item["negative_reason"] = ""
            analyzed_data.append(item)
            continue
            
        prompt = (
            f"Analyze the sentiment of the following text regarding a product or brand.\n"
            f"Text: '{text}'\n\n"
            f"Reply with ONLY a valid JSON object with two keys: 'sentiment' (can be 'positive', 'neutral', or 'negative') "
            f"and 'negative_reason' (a short summary of the complaint if negative, otherwise empty string)."
        )
        
        try:
            res = llm.invoke([HumanMessage(content=prompt)])
            response_text = res.content.replace("```json", "").replace("```", "").strip()
            parsed = json.loads(response_text)
            item["sentiment"] = parsed.get("sentiment", "neutral")
            item["negative_reason"] = parsed.get("negative_reason", "")
        except Exception as e:
            item["sentiment"] = "neutral"
            item["negative_reason"] = ""
            
        analyzed_data.append(item)
        
    return {"analyzed_data": analyzed_data}

def aggregate_node(state: AgentState):
    """Aggregates data for the frontend."""
    analyzed_data = state["analyzed_data"]
    
    sentiment_counts = {"positive": 0, "neutral": 0, "negative": 0}
    platform_counts = {}
    negative_reasons = []
    
    for item in analyzed_data:
        sent = item.get("sentiment", "neutral").lower()
        if sent in sentiment_counts:
            sentiment_counts[sent] += 1
            
        plat = item.get("platform", "unknown")
        platform_counts[plat] = platform_counts.get(plat, 0) + 1
        
        if sent == "negative" and item.get("negative_reason"):
            negative_reasons.append(item["negative_reason"])
            
    aggregated = {
        "total_posts": len(analyzed_data),
        "sentiment_distribution": sentiment_counts,
        "platform_distribution": platform_counts,
        "negative_reasons": list(set(negative_reasons))[:10], # Top 10 unique reasons
        "raw_samples": analyzed_data[:50] # Send up to 50 for the frontend to show
    }
    
    return {"aggregated_results": aggregated}

def save_results_node(state: AgentState):
    """Saves workflow state to DB."""
    db = SessionLocal()
    try:
        job = db.query(Job).filter(Job.id == state["job_id"]).first()
        if job:
            import datetime
            job.status = "COMPLETED"
            job.completed_at = datetime.datetime.utcnow()
            
            result = AnalysisResult(
                job_id=job.id,
                aggregated_data=state["aggregated_results"]
            )
            db.add(result)
            db.commit()
    finally:
        db.close()
        
    return state

# Build the Graph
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
