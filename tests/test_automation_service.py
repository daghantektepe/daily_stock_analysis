# -*- coding: utf-8 -*-
"""Automation center: switches, schedule/catch-up, job runs, kept-alive service, API."""

from __future__ import annotations

import json
import sys
import time
from dataclasses import replace
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from src.services import automation_service as auto
from src.services.automation_service import JOBS, AutomationService


@pytest.fixture
def fake_jobs(tmp_path: Path, monkeypatch):
    """Point every job at tiny scripts in a temp repo root instead of the real maintenance scripts."""
    scripts = tmp_path / "scripts"
    scripts.mkdir()
    (scripts / "ok.py").write_text("print('step ok')\n", encoding="utf-8")
    (scripts / "fail.py").write_text("import sys\nprint('step failed')\nsys.exit(3)\n", encoding="utf-8")
    (scripts / "loop.py").write_text("import time\nprint('loop up', flush=True)\ntime.sleep(60)\n", encoding="utf-8")
    monkeypatch.setitem(JOBS, "live_scanner", replace(JOBS["live_scanner"], commands=(("scripts/loop.py",),)))
    monkeypatch.setitem(JOBS, "daily_paper_step", replace(JOBS["daily_paper_step"], commands=(("scripts/ok.py",), ("scripts/ok.py",))))
    monkeypatch.setitem(JOBS, "engine_crosscheck", replace(JOBS["engine_crosscheck"], commands=(("scripts/ok.py",),),
                                                           requires_module=None))
    for name in ("crypto_close_scan", "crypto_day_watch", "midas_portfolio_watch"):
        monkeypatch.setitem(JOBS, name, replace(JOBS[name], commands=(("scripts/ok.py",),)))
    return tmp_path


def _service(root: Path, now: datetime | None = None) -> AutomationService:
    clock = (lambda: now) if now else datetime.now
    return AutomationService(root=root, data_dir=root / "automation", python=sys.executable, clock=clock, is_windows=False)


def _wait_idle(service: AutomationService, name: str, timeout: float = 20.0) -> None:
    deadline = time.monotonic() + timeout
    while name in service._running and time.monotonic() < deadline:
        time.sleep(0.05)
    assert name not in service._running


def test_every_switch_defaults_off_and_a_broken_state_file_keeps_them_off(fake_jobs: Path) -> None:
    service = _service(fake_jobs)
    status = service.status()
    assert {j["name"] for j in status["jobs"]} == set(JOBS)
    assert not any(j["enabled"] for j in status["jobs"])
    assert status["supervisor_active"] is False
    (fake_jobs / "automation").mkdir()
    (fake_jobs / "automation" / "state.json").write_text("{not json", encoding="utf-8")
    assert not any(j["enabled"] for j in _service(fake_jobs).status()["jobs"])


def test_daily_job_runs_once_per_slot_with_catch_up_and_failure_backoff(fake_jobs: Path) -> None:
    service = _service(fake_jobs)
    job = service._job_state("daily_paper_step")
    job["enabled"] = True
    morning = datetime(2026, 12, 2, 10, 0)
    assert service.is_due("daily_paper_step", morning)  # 00:30 slot missed while the PC was off -> catch up
    job["last_run"] = {"started_at": "2026-12-02T10:00:00", "finished_at": "2026-12-02T10:05:00", "ok": True}
    job["last_success_at"] = "2026-12-02T10:05:00"
    assert not service.is_due("daily_paper_step", morning + timedelta(hours=3))
    assert not service.is_due("daily_paper_step", datetime(2026, 12, 3, 0, 20))  # before the next slot
    assert service.is_due("daily_paper_step", datetime(2026, 12, 3, 0, 31))
    job["last_run"] = {"started_at": "2026-12-03T00:31:00", "finished_at": "2026-12-03T00:32:00", "ok": False}
    assert not service.is_due("daily_paper_step", datetime(2026, 12, 3, 0, 50))  # wait before retrying a failure
    assert service.is_due("daily_paper_step", datetime(2026, 12, 3, 1, 40))
    job["enabled"] = False
    assert not service.is_due("daily_paper_step", datetime(2026, 12, 3, 1, 40))


def test_daily_job_with_several_slots_runs_once_per_slot(fake_jobs: Path) -> None:
    service = _service(fake_jobs)
    job = service._job_state("crypto_day_watch")  # 09:05, 13:05, 17:05, 21:05
    job["enabled"] = True
    job["last_run"] = {"started_at": "2026-12-20T09:05:00", "finished_at": "2026-12-20T09:06:00", "ok": True}
    job["last_success_at"] = "2026-12-20T09:06:00"
    assert not service.is_due("crypto_day_watch", datetime(2026, 12, 20, 13, 0))
    assert service.is_due("crypto_day_watch", datetime(2026, 12, 20, 13, 5))
    assert service.is_due("crypto_day_watch", datetime(2026, 12, 21, 2, 0))  # 21:05 missed overnight -> catch up
    job["last_success_at"] = job["last_run"]["finished_at"] = "2026-12-20T21:06:00"
    assert not service.is_due("crypto_day_watch", datetime(2026, 12, 21, 9, 0))
    assert "09:05, 13:05, 17:05, 21:05" in service.next_run_text("crypto_day_watch")


def test_weekly_job_and_missing_dependency(fake_jobs: Path, monkeypatch) -> None:
    service = _service(fake_jobs)
    job = service._job_state("engine_crosscheck")
    job["enabled"] = True
    now = datetime(2026, 12, 10, 12, 0)
    assert service.is_due("engine_crosscheck", now)
    job["last_run"] = {"started_at": "2026-12-07T12:00:00", "finished_at": "2026-12-07T12:03:00", "ok": True}
    job["last_success_at"] = "2026-12-07T12:03:00"
    assert not service.is_due("engine_crosscheck", now)
    assert service.is_due("engine_crosscheck", now + timedelta(days=5))

    monkeypatch.setitem(JOBS, "engine_crosscheck", replace(JOBS["engine_crosscheck"], requires_module="no_such_module_xyz"))
    assert not service.is_due("engine_crosscheck", now + timedelta(days=5))
    with pytest.raises(ValueError, match="requirements-research.txt"):
        service.set_enabled("engine_crosscheck", True)
    with pytest.raises(ValueError):
        service.run_now("engine_crosscheck")


def test_run_now_records_steps_logs_and_failures(fake_jobs: Path, monkeypatch) -> None:
    service = _service(fake_jobs)
    assert service.run_now("daily_paper_step") is True
    _wait_idle(service, "daily_paper_step")
    last = service._job_state("daily_paper_step")["last_run"]
    assert last["ok"] is True and [s["exit_code"] for s in last["steps"]] == [0, 0]
    assert last["trigger"] == "manual"
    assert "step ok" in "\n".join(service.status()["jobs"][1]["log_tail"])
    saved = json.loads((fake_jobs / "automation" / "state.json").read_text(encoding="utf-8"))
    assert saved["jobs"]["daily_paper_step"]["last_success_at"]

    monkeypatch.setitem(JOBS, "daily_paper_step", replace(JOBS["daily_paper_step"],
                                                          commands=(("scripts/fail.py",), ("scripts/ok.py",))))
    service.run_now("daily_paper_step")
    _wait_idle(service, "daily_paper_step")
    last = service._job_state("daily_paper_step")["last_run"]
    assert last["ok"] is False and [s["exit_code"] for s in last["steps"]] == [3, 0]
    with pytest.raises(ValueError):
        service.run_now("live_scanner")
    with pytest.raises(KeyError):
        service.run_now("rm -rf")


def test_service_job_is_kept_running_and_stopped_by_its_switch(fake_jobs: Path) -> None:
    service = _service(fake_jobs)
    try:
        service.set_enabled("live_scanner", True)
        assert service._service_running("live_scanner")
        proc = service._services["live_scanner"].process
        proc.kill()
        proc.wait(timeout=10)
        service._services["live_scanner"].last_start -= auto.SERVICE_RESTART_BACKOFF_SECONDS
        service.tick()  # crashed -> restarted after the backoff
        assert service._service_running("live_scanner")
        assert service.status()["jobs"][0]["restarts"] == 1
        service.set_enabled("live_scanner", False)
        assert not service._service_running("live_scanner")
        assert _service(fake_jobs).status()["jobs"][0]["enabled"] is False  # switch persisted
    finally:
        service.stop()


def test_windows_actions_are_fixed_and_refused_elsewhere(fake_jobs: Path) -> None:
    service = _service(fake_jobs)
    assert service.windows_status() == {"available": False}
    with pytest.raises(KeyError):
        service.windows_action("format c:")
    with pytest.raises(ValueError):
        service.windows_action("register_logon")


def test_api_switches_runs_and_errors(fake_jobs: Path) -> None:
    from api.v1.endpoints import automation

    app = FastAPI()
    app.include_router(automation.router, prefix="/api/v1/automation")
    client = TestClient(app)
    assert client.get("/api/v1/automation/status").status_code == 503  # service not created in this process

    service = _service(fake_jobs)
    app.state.automation_service = service
    assert client.get("/api/v1/automation/status").json()["jobs"][1]["name"] == "daily_paper_step"
    resp = client.post("/api/v1/automation/jobs/daily_paper_step/enabled", json={"enabled": True})
    assert resp.status_code == 200 and resp.json()["jobs"][1]["enabled"] is True
    assert client.post("/api/v1/automation/jobs/nope/enabled", json={"enabled": True}).status_code == 404
    assert client.post("/api/v1/automation/jobs/live_scanner/run").status_code == 400
    service._running["engine_crosscheck"] = None  # pretend it is running
    assert client.post("/api/v1/automation/jobs/engine_crosscheck/run").status_code == 409
    service._running.clear()
    assert client.post("/api/v1/automation/windows/register_logon").status_code == 400
    assert client.post("/api/v1/automation/windows/other").status_code == 404
    _wait_idle(service, "daily_paper_step")
    service.stop()


def test_hourly_jitter_job_fires_once_per_random_weekday_slot_and_skips_weekends(fake_jobs: Path) -> None:
    service = _service(fake_jobs, now=datetime(2026, 12, 25, 10, 0))  # Friday
    job = service._job_state("midas_portfolio_watch")
    job["enabled"] = True

    slots = service.get_today_jitter_slots("midas_portfolio_watch", now=datetime(2026, 12, 25, 8, 30))
    assert len(slots) == 14  # hours 09..22 inclusive
    parsed = {int(s.split(":")[0]): int(s.split(":")[1]) for s in slots}
    assert all(4 <= m <= 54 for m in parsed.values())
    # Re-reading on the same day yields the exact persisted random schedule
    assert service.get_today_jitter_slots("midas_portfolio_watch", now=datetime(2026, 12, 25, 12, 0)) == slots

    m09 = parsed[9]
    m10 = parsed[10]
    assert not service.is_due("midas_portfolio_watch", datetime(2026, 12, 25, 8, 55))
    if m09 > 0:
        assert not service.is_due("midas_portfolio_watch", datetime(2026, 12, 25, 9, m09 - 1))
    assert service.is_due("midas_portfolio_watch", datetime(2026, 12, 25, 9, m09))

    job["last_run"] = {
        "started_at": f"2026-12-25T09:{m09:02d}:05",
        "finished_at": f"2026-12-25T09:{m09:02d}:12",
        "ok": True,
    }
    job["last_success_at"] = f"2026-12-25T09:{m09:02d}:12"
    assert not service.is_due("midas_portfolio_watch", datetime(2026, 12, 25, 9, 59))
    assert not service.is_due("midas_portfolio_watch", datetime(2026, 12, 25, 10, m10 - 1))
    assert service.is_due("midas_portfolio_watch", datetime(2026, 12, 25, 10, m10))

    # Next slot label reflects exact randomized minute for today
    assert f"sıradaki: 10:{m10:02d}" in service.next_run_text("midas_portfolio_watch")

    # Weekends (Saturday 2026-12-26 & Sunday 2026-12-27) never fire when weekdays_only=True
    assert not service.is_due("midas_portfolio_watch", datetime(2026, 12, 26, 14, 59))
    assert not service.is_due("midas_portfolio_watch", datetime(2026, 12, 27, 14, 59))
