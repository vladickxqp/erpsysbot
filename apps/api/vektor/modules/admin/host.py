"""How the machine that runs VEKTOR is doing: CPU, memory, disk (of the Docker VM on the laptop), the delay to
Bybit and the download speed. Measured by the worker, stored as a heartbeat, shown on the work dashboard.
"""

import shutil
import time
from datetime import UTC, datetime

from sqlalchemy.orm import Session

from vektor.modules.admin.models import Heartbeat

NAME = "host"
EVERY_SECONDS = 60
SPEED_EVERY_SECONDS = 900
SPEED_URL = "https://speed.cloudflare.com/__down?bytes=5000000"  # 5 MB, a public speed-test endpoint
BYBIT_URL = "https://api.bybit.com/v5/market/time"
_last_cpu: tuple[int, int] | None = None


def cpu_percent() -> float | None:
    """Busy share of all CPUs since the previous call, from /proc/stat (Linux; None elsewhere or at first call)."""
    global _last_cpu
    try:
        with open("/proc/stat", encoding="ascii") as f:
            fields = [int(x) for x in f.readline().split()[1:]]
    except OSError:
        return None
    idle, total = fields[3] + (fields[4] if len(fields) > 4 else 0), sum(fields)
    prev, _last_cpu = _last_cpu, (idle, total)
    if prev is None or total == prev[1]:
        return None
    return round(100 * (1 - (idle - prev[0]) / (total - prev[1])), 1)


def memory() -> tuple[float, float] | None:
    """(used GB, total GB) from /proc/meminfo."""
    try:
        info = {}
        with open("/proc/meminfo", encoding="ascii") as f:
            for line in f:
                key, value = line.split(":", 1)
                info[key] = int(value.split()[0])
        total, available = info["MemTotal"], info["MemAvailable"]
        return round((total - available) / 1048576, 2), round(total / 1048576, 2)
    except (OSError, KeyError, ValueError):
        return None


def disk(path: str = "/") -> tuple[float, float]:
    u = shutil.disk_usage(path)
    return round(u.used / 1e9, 1), round(u.total / 1e9, 1)


def bybit_ms() -> float | None:
    import httpx

    try:
        start = time.perf_counter()
        httpx.get(BYBIT_URL, timeout=10).raise_for_status()
        return round((time.perf_counter() - start) * 1000)
    except httpx.HTTPError:
        return None


def download_mbps() -> float | None:
    import httpx

    try:
        start = time.perf_counter()
        r = httpx.get(SPEED_URL, timeout=30)
        r.raise_for_status()
        seconds = time.perf_counter() - start
        return round(len(r.content) * 8 / seconds / 1e6, 1) if seconds > 0 else None
    except httpx.HTTPError:
        return None


def record(db: Session, measure_speed: bool, now: datetime | None = None) -> dict:
    now = now or datetime.now(UTC)
    row = db.get(Heartbeat, NAME) or Heartbeat(name=NAME, beat_at=now, info={})
    db.add(row)
    old = dict(row.info or {})
    mem = memory()
    used, total = disk()
    info = {
        "cpu": cpu_percent(),
        "mem_used": mem[0] if mem else None,
        "mem_total": mem[1] if mem else None,
        "disk_used": used,
        "disk_total": total,
        "bybit_ms": bybit_ms(),
        "down_mbps": old.get("down_mbps"),
        "speed_at": old.get("speed_at"),
    }
    if measure_speed:
        info["down_mbps"] = download_mbps()
        info["speed_at"] = now.isoformat()
    row.beat_at, row.info = now, info
    return info


def latest(db: Session) -> dict | None:
    row = db.get(Heartbeat, NAME)
    return None if row is None else {**(row.info or {}), "at": row.beat_at.isoformat()}
