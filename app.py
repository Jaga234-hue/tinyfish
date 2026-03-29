import json
from typing import List, Optional
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
from tinyfish import TinyFish

app = FastAPI(title="TinyFish Search API")

# Initialize TinyFish client (Using the key from test.py)
client = TinyFish(api_key="sk-tinyfish-0569lHQ2i8yG-lmdkta1sztpEL6qTTU-")

class SearchRequest(BaseModel):
    url: str
    query: str


@app.get("/")
async def root():
    return {"message": "TinyFish API is running"}

@app.post("/search")
def search_platform(request: SearchRequest):
    """
    Search for a query on a platform and return structured data.
    """
    goal = (
        f"Search for '{request.query}'. "
        """return result in json format"""
    )

    try:
        response = client.agent.run(
            url=request.url,
            goal=(goal),
        )

        if response.status == "COMPLETED" and response.result:
            
            return(json.dumps(response.result, indent=2))
        elif response.error:
            return(f"\n❌ Error: {response.error.message}")
        else:
            return ("\n⚠️ No structured result returned. Full response object:")
            return (response.model_dump_json(indent=2))


    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
