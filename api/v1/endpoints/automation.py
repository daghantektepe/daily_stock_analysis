# -*- coding: utf-8 -*-
"""Automation center endpoints: job switches, run-now buttons, Windows helpers."""

from __future__ import annotations

from typing import Any, Dict

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from src.services.automation_service import AutomationService

router = APIRouter()


class JobSwitch(BaseModel):
    enabled: bool


def _service(request: Request) -> AutomationService:
    service = getattr(request.app.state, "automation_service", None)
    if service is None:
        raise HTTPException(status_code=503, detail="Otomasyon servisi bu süreçte başlatılmadı.")
    return service


@router.get("/status")
def get_automation_status(request: Request) -> Dict[str, Any]:
    return _service(request).status()


@router.post("/jobs/{name}/enabled")
def set_job_enabled(name: str, body: JobSwitch, request: Request) -> Dict[str, Any]:
    service = _service(request)
    try:
        service.set_enabled(name, body.enabled)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=f"Bilinmeyen görev: {name}") from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return service.status()


@router.post("/jobs/{name}/run")
def run_job_now(name: str, request: Request) -> Dict[str, Any]:
    service = _service(request)
    try:
        started = service.run_now(name)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=f"Bilinmeyen görev: {name}") from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if not started:
        raise HTTPException(status_code=409, detail="Görev zaten çalışıyor.")
    return service.status()


@router.post("/windows/{action}")
def run_windows_action(action: str, request: Request) -> Dict[str, Any]:
    service = _service(request)
    try:
        result = service.windows_action(action)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=f"Bilinmeyen işlem: {action}") from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {**result, "status": service.status()}
