import os
from contextlib import asynccontextmanager

from fastapi import FastAPI
from redis import Redis

REDIS_URL = os.getenv("REDIS_URL", "redis://redis:6379/0")


@asynccontextmanager
async def lifespan(_: FastAPI):
    # Basic connectivity check during startup.
    Redis.from_url(REDIS_URL).ping()
    yield


app = FastAPI(title="AI Data Pipeline Generator Worker", lifespan=lifespan)


@app.get("/healthz")
def healthz() -> dict[str, str]:
    return {"status": "ok", "service": "worker"}
