"""Fixed-path read-only proxy for model and prediction metadata."""
import math
import os

from fastapi import APIRouter, HTTPException
import httpx

router = APIRouter()


def validate_json(value):
    if isinstance(value, float) and not math.isfinite(value):
        raise ValueError("Forecast service returned a non-finite value")
    if isinstance(value, dict):
        for child in value.values():
            validate_json(child)
    elif isinstance(value, list):
        for child in value:
            validate_json(child)


async def fetch(path):
    base = os.getenv("FORECAST_URL", "http://forecast-service:8000").rstrip("/")
    try:
        async with httpx.AsyncClient(timeout=3) as client:
            response = await client.get(base + path)
            response.raise_for_status()
            payload = response.json()
            if not isinstance(payload, dict):
                raise ValueError("Expected a forecast metadata object")
            validate_json(payload)
            return payload
    except (httpx.HTTPError, ValueError, TypeError) as error:
        raise HTTPException(503, "Forecast metadata unavailable") from error


@router.get("/api/v1/forecast/latest")
async def latest():
    return await fetch("/api/v1/forecast/latest")


@router.get("/api/v1/models")
async def models():
    return await fetch("/api/v1/models")


@router.get("/api/v1/models/active")
async def active():
    return await fetch("/api/v1/models/active")


@router.get("/api/v1/model/evaluation")
async def evaluation():
    return await fetch("/api/v1/model/evaluation")
