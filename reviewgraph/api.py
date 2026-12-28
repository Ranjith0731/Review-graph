"""HTTP API and static web app."""

import os
from functools import lru_cache
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .service import NotFound, NotWaiting, ReviewService

ROOT = Path(__file__).resolve().parent.parent
MAX_DIFF = 200_000

app = FastAPI(title="ReviewGraph")


@lru_cache
def get_service() -> ReviewService:
    return ReviewService.from_env(os.getenv("REVIEWGRAPH_DB", "reviews.db"))


class NewReview(BaseModel):
    diff: str = Field(min_length=1, max_length=MAX_DIFF)


class Decision(BaseModel):
    dismissed: list[str] = []
    note: str = Field(default="", max_length=2000)


@app.get("/api/samples")
def samples() -> list[dict]:
    return [{"name": p.stem, "diff": p.read_text()} for p in sorted((ROOT / "samples").glob("*.diff"))]


@app.get("/api/mode")
def mode() -> dict:
    return {"model": os.getenv("REVIEWGRAPH_MODEL")}


@app.post("/api/reviews", status_code=201)
def create(body: NewReview, service: ReviewService = Depends(get_service)) -> dict:
    return service.start(body.diff)


@app.get("/api/reviews/{review_id}")
def read(review_id: str, service: ReviewService = Depends(get_service)) -> dict:
    try:
        return service.get(review_id)
    except NotFound:
        raise HTTPException(404, "Review not found") from None


@app.post("/api/reviews/{review_id}/decision")
def decide(review_id: str, body: Decision, service: ReviewService = Depends(get_service)) -> dict:
    try:
        return service.decide(review_id, body.dismissed, body.note)
    except NotFound:
        raise HTTPException(404, "Review not found") from None
    except NotWaiting:
        raise HTTPException(409, "This review is not waiting for a decision") from None


if (ROOT / "web" / "dist").is_dir():
    app.mount("/", StaticFiles(directory=ROOT / "web" / "dist", html=True))
