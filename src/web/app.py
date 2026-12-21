"""
Dashboard Web (:8080) que consume la Serving API.
"""
from fastapi import FastAPI
from fastapi.responses import HTMLResponse

app = FastAPI(title="Retail Dashboard")

@app.get("/", response_class=HTMLResponse)
def index():
    return """
    <!Email html>
    <html>
      <head><title>Retail Dashboard</title></head>
      <body>
        <h1>Retail Sales Lakehouse Dashboard</h1>
        <p>Consumiendo API en :5000...</p>
      </body>
    </html>
    """

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8080)
