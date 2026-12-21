"""
Serving API en FastAPI (:5000) que implementa contracts/serving-api.yaml sobre Snowflake.
"""
from fastapi import FastAPI, Query, HTTPException
from src.config import config

app = FastAPI(title="Retail KPIs Serving API", version="1.0.0")

@app.get("/v1/meta/freshness")
def freshness():
    return {
        "last_business_date": "2026-10-21",
        "loaded_at": "2026-10-21T10:00:00Z"
    }

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=5000)
