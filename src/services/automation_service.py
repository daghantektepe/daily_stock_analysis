# -*- coding: utf-8 -*-
"""Automation center: run the existing maintenance scripts from the web server.

The user turns each job on once in the web UI; the server then keeps it
running (the live scanner) or runs it on schedule (daily paper step, crypto
close scan and day watch, weekly engine cross-check), with catch-up when the PC was off at the scheduled time.
Jobs only launch the repository's own, already tested scripts with fixed
arguments; nothing from a request reaches a command line. No job places real
orders: the scripts themselves are paper / read-only.

State (on/off switches and last results) lives in ``data/automation/state.json``,
logs in ``data/automation/logs/<job>.log``. Every switch defaults to off.
"""

from __future__ import annotations

import importlib.util
import json
import logging
import os
import random
import subprocess
import sys
import tempfile
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

logger = logging.getLogger(__name__)

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_AUTOMATION_DIR = Path("data") / "automation"
SUPERVISOR_ENV = "DSA_AUTOMATION_SUPERVISOR"
TICK_SECONDS = 15.0
JOB_TIMEOUT_SECONDS = 2 * 60 * 60
SERVICE_RESTART_BACKOFF_SECONDS = 60.0
FAILED_DAILY_RETRY_SECONDS = 60 * 60
FAILED_WEEKLY_RETRY_SECONDS = 6 * 60 * 60
FAILED_HOURLY_RETRY_SECONDS = 10 * 60
LOG_KEEP_LINES = 3000
LOG_TAIL_LINES = 40

LEGACY_DAILY_TASK = "DailyStockAnalysis-DailyPaperStep"
LOGON_TASK = "DailyStockAnalysis-BIST"


@dataclass(frozen=True)
class JobSpec:
    name: str
    label: str
    description: str
    kind: str  # "service" (kept running) | "daily" | "weekly" | "hourly_jitter"
    commands: Tuple[Tuple[str, ...], ...]
    daily_at: str = "00:30"  # local time; several slots as "09:05,13:05"
    active_hours: str = "09:00-23:00"
    weekdays_only: bool = True
    jitter_min: int = 4
    jitter_max: int = 54
    requires_module: Optional[str] = None
    install_hint: Optional[str] = None


JOBS: Dict[str, JobSpec] = {
    spec.name: spec
    for spec in (
        JobSpec(
            name="live_scanner",
            label="Canlı kripto tarayıcı",
            description="Doğrulanmış trend kuralını canlı Binance fiyatlarıyla sanal olarak uygular. "
                        "Sunucu açık olduğu sürece arka planda çalışır; durursa yeniden başlatılır.",
            kind="service",
            commands=(("scripts/live_scanner.py", "run"),),
        ),
        JobSpec(
            name="daily_paper_step",
            label="Günlük sanal defter adımı",
            description="Hisse stratejilerinin sanal defterleri ve 120 günlük ileri sınav, kripto trend defteri, "
                        "sinyal isabeti ve haftalık rapor. Her gün 00:30'da; o saatte bilgisayar kapalıysa açılınca.",
            kind="daily",
            commands=(
                ("scripts/quant_paper.py", "step", "--refresh", "--notify"),
                ("scripts/crypto_trend.py", "paper", "--notify"),
                ("scripts/paper_trading_report.py", "--sync-bars", "--weekly-if-due"),
            ),
            daily_at="00:30",
        ),
        JobSpec(
            name="engine_crosscheck",
            label="Motor sağlaması (vectorbt)",
            description="Backtest motorlarını bağımsız bir kütüphaneyle karşılaştırır. Haftada bir.",
            kind="weekly",
            commands=(("scripts/crosscheck_engines.py",),),
            requires_module="vectorbt",
            install_hint=".venv\\Scripts\\python.exe -m pip install -r requirements-research.txt",
        ),
        # Slots are local time; 03:05 is five minutes after the 00:00 UTC daily close in Türkiye
        # (UTC+3). Elsewhere the decisions still come from closed bars, only their timing shifts.
        JobSpec(
            name="crypto_close_scan",
            label="Kripto kapanış taraması",
            description="Günlük mum 00:00 UTC'de (TR 03:00) kapanır. 03:05'te kapanmış mumlarla BTC/ETH'nin 5-SMA "
                        "kararları ve 100+ coin'in radar skorları kaydedilir; bildirim gönderilmez.",
            kind="daily",
            commands=(("scripts/crypto_scan.py", "close"),),
            daily_at="03:05",
        ),
        JobSpec(
            name="crypto_day_watch",
            label="Kripto gün içi kontrol",
            description="09:05, 13:05, 17:05 ve 21:05'te çalışır. Günün ilk çalışmasında günün kararlarını gönderir. "
                        "Sonra yalnızca gün o fiyatla kapanırsa BTC/ETH'nin 5-SMA hedefi değişecekse ya da "
                        "elinizdeki başka bir coin stop'un altına inerse uyarır.",
            kind="daily",
            commands=(("scripts/crypto_scan.py", "watch"),),
            daily_at="09:05,13:05,17:05,21:05",
        ),
        JobSpec(
            name="midas_portfolio_watch",
            label="Midas portföy saatlik takip (Gist + Telegram)",
            description="Hafta içi 09:00–23:00 TSİ arası her saat rastgele küsuratlı bir dakikada "
                        "(ör. 09:42, 10:27, 11:49) özel GitHub Gist'ten Midas portföyünü eşitler, "
                        "canlı fiyatlarla K/Z ve iz süren stop özetini Telegram'a gönderir.",
            kind="hourly_jitter",
            commands=(("scripts/midas_portfolio_watch.py", "run"),),
            active_hours="09:00-23:00",
            weekdays_only=True,
            jitter_min=4,
            jitter_max=54,
        ),
    )
}


def _now() -> datetime:
    return datetime.now()


def _iso(dt: Optional[datetime]) -> Optional[str]:
    return dt.isoformat(timespec="seconds") if dt else None


def _parse(value: Optional[str]) -> Optional[datetime]:
    return datetime.fromisoformat(value) if value else None


def _latest_slot(now: datetime, daily_at: str) -> datetime:
    """The most recent scheduled moment at or before ``now`` among "HH:MM[,HH:MM…]"."""
    slots = []
    for text in daily_at.split(","):
        hour, minute = (int(x) for x in text.strip().split(":"))
        slot = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
        slots.append(slot if slot <= now else slot - timedelta(days=1))
    return max(slots)


def _parse_hour_window(window_str: str) -> Tuple[int, int]:
    """Parse ``HH:MM-HH:MM`` or ``H-H`` into clamped integer ``(start_hour, end_hour_exclusive)``."""
    raw = str(window_str or "09:00-23:00").strip()
    parts = [p.strip() for p in raw.split("-", 1)]
    if len(parts) != 2:
        return 9, 23
    try:
        sh = int(parts[0].split(":", 1)[0])
        eh = int(parts[1].split(":", 1)[0])
    except ValueError:
        return 9, 23
    sh = max(0, min(23, sh))
    eh = max(sh + 1, min(24, eh))
    return sh, eh


def _resolve_jitter_config(spec: JobSpec) -> Tuple[int, int, bool]:
    hours_str = os.getenv("MIDAS_WATCH_HOURS", spec.active_hours) if spec.name == "midas_portfolio_watch" else spec.active_hours
    start_h, end_h = _parse_hour_window(hours_str)
    if spec.name == "midas_portfolio_watch":
        wd_raw = os.getenv("MIDAS_WATCH_WEEKDAYS_ONLY", "").strip().lower()
        if wd_raw in ("0", "false", "no", "off"):
            weekdays_only = False
        elif wd_raw in ("1", "true", "yes", "on"):
            weekdays_only = True
        else:
            weekdays_only = spec.weekdays_only
    else:
        weekdays_only = spec.weekdays_only
    return start_h, end_h, weekdays_only


def _get_or_create_day_jitter_slots(
    job_state: Dict[str, Any],
    day_iso: str,
    start_h: int,
    end_h: int,
    jmin: int,
    jmax: int,
    rng: Optional[random.Random] = None,
) -> Tuple[Dict[int, int], bool]:
    """Return ``{hour: minute}`` random slots for ``day_iso``, persisting only today's map."""
    existing = job_state.get("jitter_slots")
    hours = list(range(start_h, end_h))
    if isinstance(existing, dict) and existing.get("date") == day_iso and isinstance(existing.get("minutes"), dict):
        raw_mins = existing["minutes"]
        parsed: Dict[int, int] = {}
        for h in hours:
            val = raw_mins.get(str(h))
            if val is None and h in raw_mins:
                val = raw_mins[h]
            if isinstance(val, int) and 0 <= val <= 59:
                parsed[h] = val
        if len(parsed) == len(hours):
            return parsed, False

    gen = rng or random.SystemRandom()
    lo = max(0, min(59, int(jmin)))
    hi = max(lo, min(59, int(jmax)))
    minutes_map = {str(h): gen.randint(lo, hi) for h in hours}
    job_state["jitter_slots"] = {"date": day_iso, "minutes": minutes_map}
    return {int(k): v for k, v in minutes_map.items()}, True


def _latest_and_next_jitter_slot(
    now: datetime,
    slots: Dict[int, int],
    *,
    weekdays_only: bool,
) -> Tuple[Optional[datetime], Optional[datetime]]:
    if weekdays_only and now.weekday() >= 5:
        return None, None
    datetimes = sorted(
        now.replace(hour=h, minute=m, second=0, microsecond=0)
        for h, m in slots.items()
    )
    past = [dt for dt in datetimes if dt <= now]
    future = [dt for dt in datetimes if dt > now]
    return (past[-1] if past else None), (future[0] if future else None)


def supervisor_enabled() -> bool:
    return os.getenv(SUPERVISOR_ENV, "1").strip().lower() not in {"0", "false", "no", "off"}


@dataclass
class _Service:
    process: Optional[subprocess.Popen] = None
    log_handle: Any = None
    last_start: float = 0.0
    restarts: int = 0


@dataclass
class AutomationService:
    """Owns the job switches, the background supervisor and the job processes."""

    root: Path = REPO_ROOT
    data_dir: Path = field(default_factory=lambda: REPO_ROOT / DEFAULT_AUTOMATION_DIR)
    python: str = sys.executable
    clock: Callable[[], datetime] = _now
    is_windows: bool = os.name == "nt"

    def __post_init__(self) -> None:
        self.data_dir = Path(self.data_dir)
        self._lock = threading.RLock()
        self._running: Dict[str, threading.Thread] = {}
        self._services: Dict[str, _Service] = {name: _Service() for name, s in JOBS.items() if s.kind == "service"}
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._state = self._load()

    # ------------------------------------------------------------------ state
    @property
    def state_path(self) -> Path:
        return self.data_dir / "state.json"

    def log_path(self, name: str) -> Path:
        return self.data_dir / "logs" / f"{name}.log"

    def _load(self) -> Dict[str, Any]:
        try:
            raw = json.loads(self.state_path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            raw = {}
        except (OSError, ValueError) as exc:
            # Never guess switches from a broken file: keep everything off and say so in the log.
            logger.error("[automation] %s okunamadı, tüm görevler kapalı başlıyor: %s", self.state_path, exc)
            raw = {}
        jobs = raw.get("jobs") if isinstance(raw.get("jobs"), dict) else {}
        return {"jobs": {name: {"enabled": False, **(jobs.get(name) or {})} for name in JOBS}}

    def _save(self) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=str(self.data_dir), prefix=".state_", suffix=".json")
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(self._state, handle, ensure_ascii=False, indent=2)
        os.replace(tmp, self.state_path)

    def _job_state(self, name: str) -> Dict[str, Any]:
        return self._state["jobs"][name]

    # ------------------------------------------------------------------ checks
    def unavailable_reason(self, name: str) -> Optional[str]:
        spec = JOBS[name]
        if spec.requires_module and importlib.util.find_spec(spec.requires_module) is None:
            return f"{spec.requires_module} kurulu değil. Bir kez çalıştırın: {spec.install_hint}"
        return None

    def get_today_jitter_slots(
        self,
        name: str = "midas_portfolio_watch",
        now: Optional[datetime] = None,
    ) -> List[str]:
        spec = JOBS[name]
        if spec.kind != "hourly_jitter":
            return []
        ref_now = now or self.clock()
        start_h, end_h, _ = _resolve_jitter_config(spec)
        with self._lock:
            job = self._job_state(name)
            slots, changed = _get_or_create_day_jitter_slots(
                job,
                ref_now.date().isoformat(),
                start_h,
                end_h,
                spec.jitter_min,
                spec.jitter_max,
            )
            if changed:
                self._save()
        return [f"{h:02d}:{slots[h]:02d}" for h in sorted(slots)]

    def is_due(self, name: str, now: Optional[datetime] = None) -> bool:
        spec, job = JOBS[name], self._job_state(name)
        if spec.kind == "service" or not job.get("enabled") or name in self._running:
            return False
        if self.unavailable_reason(name):
            return False
        now = now or self.clock()
        last = job.get("last_run") or {}
        last_ok = _parse(last.get("finished_at")) if last.get("ok") else _parse(job.get("last_success_at"))
        last_attempt = _parse(last.get("started_at"))
        if spec.kind == "daily":
            slot = _latest_slot(now, spec.daily_at)
            if last_ok and last_ok >= slot:
                return False
            retry = FAILED_DAILY_RETRY_SECONDS
        elif spec.kind == "hourly_jitter":
            start_h, end_h, weekdays_only = _resolve_jitter_config(spec)
            with self._lock:
                slots, changed = _get_or_create_day_jitter_slots(
                    job,
                    now.date().isoformat(),
                    start_h,
                    end_h,
                    spec.jitter_min,
                    spec.jitter_max,
                )
                if changed:
                    self._save()
            latest_slot, _ = _latest_and_next_jitter_slot(now, slots, weekdays_only=weekdays_only)
            if latest_slot is None:
                return False
            if last_ok and last_ok >= latest_slot:
                return False
            retry = FAILED_HOURLY_RETRY_SECONDS
        else:
            if last_ok and now - last_ok < timedelta(days=7):
                return False
            retry = FAILED_WEEKLY_RETRY_SECONDS
        # After a failure wait before retrying, so a broken step does not loop every tick.
        if last_attempt and not last.get("ok") and (now - last_attempt).total_seconds() < retry:
            return False
        return True

    def next_run_text(self, name: str) -> str:
        spec, job = JOBS[name], self._job_state(name)
        if not job.get("enabled"):
            return "Otomatik çalışma kapalı"
        if spec.kind == "service":
            return "Sunucu açıkken sürekli"
        if spec.kind == "daily":
            return f"Her gün {spec.daily_at.replace(',', ', ')} (kaçırılırsa bilgisayar açılınca)"
        if spec.kind == "hourly_jitter":
            now = self.clock()
            start_h, end_h, weekdays_only = _resolve_jitter_config(spec)
            with self._lock:
                slots, changed = _get_or_create_day_jitter_slots(
                    job,
                    now.date().isoformat(),
                    start_h,
                    end_h,
                    spec.jitter_min,
                    spec.jitter_max,
                )
                if changed:
                    self._save()
            _, nxt = _latest_and_next_jitter_slot(now, slots, weekdays_only=weekdays_only)
            win_txt = f"{start_h:02d}:00-{end_h:02d}:00"
            prefix = "Hafta içi" if weekdays_only else "Her gün"
            if nxt is not None:
                return f"{prefix} {win_txt} rastgele saatlik · sıradaki: {nxt.strftime('%H:%M')}"
            return f"{prefix} {win_txt} rastgele saatlik · sıradaki iş günü {start_h:02d}:xx"
        last = _parse(job.get("last_success_at"))
        return f"Haftada bir; sıradaki en erken {_iso(last + timedelta(days=7))}" if last else "Haftada bir; ilk çalışma hemen"

    # ------------------------------------------------------------------ controls
    def set_enabled(self, name: str, enabled: bool) -> None:
        if name not in JOBS:
            raise KeyError(name)
        if enabled and self.unavailable_reason(name):
            raise ValueError(self.unavailable_reason(name))
        with self._lock:
            self._job_state(name)["enabled"] = bool(enabled)
            self._save()
        self.tick()

    def run_now(self, name: str) -> bool:
        """Start a scheduled job immediately; False if it is already running."""
        spec = JOBS.get(name)
        if spec is None:
            raise KeyError(name)
        if spec.kind == "service":
            raise ValueError("Sürekli çalışan görev açılıp kapatılarak yönetilir.")
        reason = self.unavailable_reason(name)
        if reason:
            raise ValueError(reason)
        return self._start_job(name, trigger="manual")

    def _start_job(self, name: str, trigger: str) -> bool:
        with self._lock:
            if name in self._running:
                return False
            thread = threading.Thread(target=self._run_job, args=(name, trigger), name=f"automation-{name}", daemon=True)
            self._running[name] = thread
        thread.start()
        return True

    def _command(self, args: Sequence[str]) -> List[str]:
        return [self.python, *args]

    def _env(self) -> Dict[str, str]:
        env = dict(os.environ)
        env.setdefault("PYTHONIOENCODING", "utf-8")
        env.setdefault("PYTHONUTF8", "1")
        return env

    def _run_job(self, name: str, trigger: str) -> None:
        spec = JOBS[name]
        started = self.clock()
        with self._lock:
            self._job_state(name)["last_run"] = {"started_at": _iso(started), "trigger": trigger, "running": True}
            self._save()
        steps: List[Dict[str, Any]] = []
        path = self.log_path(name)
        path.parent.mkdir(parents=True, exist_ok=True)
        try:
            with open(path, "a", encoding="utf-8") as log:
                log.write(f"\n===== {_iso(started)} {spec.label} ({'elle' if trigger == 'manual' else 'zamanlanmış'}) =====\n")
                for args in spec.commands:
                    log.write(f"$ python {' '.join(args)}\n")
                    log.flush()
                    t0 = time.monotonic()
                    try:
                        code = subprocess.run(self._command(args), cwd=str(self.root), stdout=log, stderr=subprocess.STDOUT,
                                              env=self._env(), timeout=JOB_TIMEOUT_SECONDS,
                                              creationflags=self._creationflags()).returncode
                    except subprocess.TimeoutExpired:
                        code = -1
                        log.write(f"[zaman aşımı] {JOB_TIMEOUT_SECONDS} sn içinde bitmedi\n")
                    steps.append({"command": " ".join(args), "exit_code": code, "seconds": round(time.monotonic() - t0, 1)})
                    log.write(f"[çıkış kodu {code}]\n")
        except OSError as exc:
            steps.append({"command": "log", "exit_code": -1, "error": str(exc)})
        finished = self.clock()
        ok = bool(steps) and all(s["exit_code"] == 0 for s in steps)
        with self._lock:
            job = self._job_state(name)
            job["last_run"] = {"started_at": _iso(started), "finished_at": _iso(finished), "trigger": trigger,
                               "ok": ok, "steps": steps, "running": False}
            if ok:
                job["last_success_at"] = _iso(finished)
            self._save()
            self._running.pop(name, None)
        self._trim_log(path)

    @staticmethod
    def _trim_log(path: Path) -> None:
        try:
            lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            return
        if len(lines) > LOG_KEEP_LINES:
            path.write_text("\n".join(lines[-LOG_KEEP_LINES:]) + "\n", encoding="utf-8")

    def _creationflags(self) -> int:
        return getattr(subprocess, "CREATE_NO_WINDOW", 0) if self.is_windows else 0

    # ------------------------------------------------------------------ services
    def _service_running(self, name: str) -> bool:
        svc = self._services[name]
        return svc.process is not None and svc.process.poll() is None

    def _start_service(self, name: str) -> None:
        svc = self._services[name]
        if svc.process is not None:
            svc.restarts += 1
        path = self.log_path(name)
        path.parent.mkdir(parents=True, exist_ok=True)
        self._trim_log(path)
        if svc.log_handle:
            svc.log_handle.close()
        svc.log_handle = open(path, "a", encoding="utf-8")
        svc.log_handle.write(f"\n===== {_iso(self.clock())} {JOBS[name].label} başlatıldı =====\n")
        svc.log_handle.flush()
        svc.process = subprocess.Popen(self._command(JOBS[name].commands[0]), cwd=str(self.root), stdout=svc.log_handle,
                                       stderr=subprocess.STDOUT, env=self._env(), creationflags=self._creationflags())
        svc.last_start = time.monotonic()

    def _stop_service(self, name: str) -> None:
        svc = self._services[name]
        if svc.process is not None and svc.process.poll() is None:
            svc.process.terminate()
            try:
                svc.process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                svc.process.kill()
        svc.process = None
        if svc.log_handle:
            svc.log_handle.write(f"===== {_iso(self.clock())} durduruldu =====\n")
            svc.log_handle.close()
            svc.log_handle = None

    # ------------------------------------------------------------------ supervisor
    def tick(self) -> None:
        """One supervisor pass: keep services in their switch state and start due jobs."""
        with self._lock:
            for name in self._services:
                enabled = bool(self._job_state(name).get("enabled"))
                if enabled and not self._service_running(name):
                    since = time.monotonic() - self._services[name].last_start
                    if self._services[name].process is None or since >= SERVICE_RESTART_BACKOFF_SECONDS:
                        try:
                            self._start_service(name)
                        except OSError as exc:
                            logger.error("[automation] %s başlatılamadı: %s", name, exc)
                elif not enabled and self._services[name].process is not None:
                    self._stop_service(name)
            due = [name for name in JOBS if self.is_due(name)]
        for name in due:
            self._start_job(name, trigger="schedule")

    def start(self) -> None:
        if self._thread is not None:
            return
        self._stop.clear()

        def loop() -> None:
            while not self._stop.is_set():
                try:
                    self.tick()
                except Exception:  # noqa: BLE001 - the supervisor must survive one bad pass; logged with stack
                    logger.exception("[automation] denetleyici turu başarısız")
                self._stop.wait(TICK_SECONDS)

        self._thread = threading.Thread(target=loop, name="automation-supervisor", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=5)
            self._thread = None
        with self._lock:
            for name in self._services:
                self._stop_service(name)

    # ------------------------------------------------------------------ windows
    def _schtask_exists(self, task: str) -> bool:
        if not self.is_windows:
            return False
        try:
            return subprocess.run(["schtasks", "/Query", "/TN", task], capture_output=True, timeout=15,
                                  creationflags=self._creationflags()).returncode == 0
        except (OSError, subprocess.TimeoutExpired):
            return False

    def windows_status(self) -> Dict[str, Any]:
        if not self.is_windows:
            return {"available": False}
        cached = getattr(self, "_windows_cache", None)
        # The page polls every few seconds; schtasks is queried at most once a minute.
        if cached and time.monotonic() - cached[0] < 60:
            return cached[1]
        result = {"available": True, "logon_task": self._schtask_exists(LOGON_TASK),
                  "legacy_daily_task": self._schtask_exists(LEGACY_DAILY_TASK)}
        self._windows_cache = (time.monotonic(), result)
        return result

    def windows_action(self, action: str) -> Dict[str, Any]:
        scripts = {
            "register_logon": ("scripts/windows/start.ps1", "-RegisterAtLogon"),
            "remove_legacy_daily_task": ("scripts/windows/daily_paper_step.ps1", "-Unregister"),
        }
        if action not in scripts:
            raise KeyError(action)
        if not self.is_windows:
            raise ValueError("Bu işlem yalnızca Windows'ta çalışır.")
        script, flag = scripts[action]
        result = subprocess.run(
            ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(self.root / script), flag],
            cwd=str(self.root), capture_output=True, text=True, timeout=60, creationflags=self._creationflags(),
        )
        self._windows_cache = None
        return {"ok": result.returncode == 0, "output": (result.stdout + result.stderr).strip()[-2000:]}

    # ------------------------------------------------------------------ status
    def _tail(self, name: str) -> List[str]:
        try:
            lines = self.log_path(name).read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            return []
        return lines[-LOG_TAIL_LINES:]

    def status(self) -> Dict[str, Any]:
        windows = self.windows_status()
        with self._lock:
            jobs = []
            for name, spec in JOBS.items():
                job = self._job_state(name)
                running = self._service_running(name) if spec.kind == "service" else name in self._running
                jobs.append({
                    "name": name,
                    "label": spec.label,
                    "description": spec.description,
                    "kind": spec.kind,
                    "enabled": bool(job.get("enabled")),
                    "running": running,
                    "unavailable_reason": self.unavailable_reason(name),
                    "schedule": self.next_run_text(name),
                    "last_run": job.get("last_run"),
                    "last_success_at": job.get("last_success_at"),
                    "restarts": self._services[name].restarts if spec.kind == "service" else None,
                    "log_tail": self._tail(name),
                })
        warnings = []
        daily_on = bool(self._job_state("daily_paper_step").get("enabled"))
        if daily_on and windows.get("legacy_daily_task"):
            warnings.append("Eski Windows görevi (DailyStockAnalysis-DailyPaperStep) de kayıtlı: günlük adım iki kez "
                            "çalışabilir. 'Eski günlük görevi kaldır' düğmesine basın.")
        return {"supervisor_active": self._thread is not None, "jobs": jobs, "windows": windows, "warnings": warnings}
