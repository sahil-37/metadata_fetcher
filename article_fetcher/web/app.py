from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
import os
from dotenv import load_dotenv

# Load environment variables from .env file
load_dotenv()

from article_fetcher.api.fetch_router import router as fetch_router

app = FastAPI(
    title="Scientific Literature Fetcher",
    description="FastAPI application for fetching and standardizing scientific literature metadata from PubMed, Scopus, and Semantic Scholar",
    version="1.0.0"
)

# Mount static files and templates from the new structure
static_path = "article_fetcher/web/frontend/static"
templates_path = "article_fetcher/web/frontend/templates"

if os.path.exists(static_path):
    app.mount("/static", StaticFiles(directory=static_path), name="static")

if os.path.exists(templates_path):
    templates = Jinja2Templates(directory=templates_path)
else:
    # Create templates directory if it doesn't exist
    os.makedirs(templates_path, exist_ok=True)
    templates = Jinja2Templates(directory=templates_path)

# Include routers
app.include_router(fetch_router, prefix="/api/v1", tags=["fetch"])

@app.get("/", response_class=HTMLResponse)
async def read_root(request: Request):
    """Main UI page"""
    return templates.TemplateResponse("index.html", {"request": request})

@app.get("/health")
async def health_check():
    """Health check endpoint"""
    return {"status": "healthy", "message": "Scientific Literature Fetcher API is running"}

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("article_fetcher.web.app:app", host="0.0.0.0", port=8000, reload=True)