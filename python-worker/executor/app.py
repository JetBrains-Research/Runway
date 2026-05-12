import contextlib
import logging
import os

from fastapi import FastAPI

from executor.execution import shutdown_process_pool
from executor.nats_service import NatsService, load_nats_settings

logging.basicConfig(level=getattr(logging, os.getenv("LOG_LEVEL", "INFO")))


@contextlib.asynccontextmanager
async def lifespan(_: FastAPI):
    nats_service = NatsService(load_nats_settings())
    await nats_service.start()
    try:
        yield
    finally:
        await nats_service.stop()
        shutdown_process_pool()


app = FastAPI(title="Runway Python Worker", lifespan=lifespan)


@app.get("/health")
async def health_check():
    return {"status": "healthy"}
