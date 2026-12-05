"""Background sampling of peak memory and power draw, only where it can be read honestly.

NVIDIA: nvidia-smi memory.used and power.draw (summed over GPUs).
DGX Spark: system memory in use from /proc/meminfo (MemTotal - MemAvailable), power via nvidia-smi if it reports one, marked partial (a partial GB10 sensor, not system power).
Mac: not measured in v0.1. Never an estimate. Never any clock field.
"""
from __future__ import annotations

import subprocess
import threading
from typing import Any

from .detect import meminfo_kib


def _smi_mem_power(indices: list[int] | None = None) -> tuple[float | None, float | None]:
    cmd = ["nvidia-smi", "--query-gpu=memory.used,power.draw", "--format=csv,noheader,nounits"]
    if indices:
        cmd.insert(1, "--id=" + ",".join(str(i) for i in indices))
    try:
        out = subprocess.run(
            cmd,
            capture_output=True, text=True, timeout=3, check=True,
        ).stdout
    except Exception:
        return None, None
    mem = pw = 0.0
    got_mem = got_pw = False
    for line in out.splitlines():
        parts = [p.strip() for p in line.split(",")]
        if len(parts) < 2:
            continue
        try:
            mem += float(parts[0]); got_mem = True
        except ValueError:
            pass
        try:
            pw += float(parts[1]); got_pw = True
        except ValueError:
            pass
    return (mem if got_mem else None), (pw if got_pw else None)


class Sampler:
    def __init__(self, kind: str, interval: float = 1.0, indices: list[int] | None = None):
        self.kind = kind
        self.indices = indices
        self.interval = interval
        self._stop = threading.Event()
        self._t: threading.Thread | None = None
        self.mem_gib: list[float] = []
        self.power_w: list[float] = []

    def _sample(self) -> None:
        mem = pw = None
        if self.kind == "nvidia":
            m, pw = _smi_mem_power(self.indices)
            mem = m / 1024 if m is not None else None
        elif self.kind == "dgx_spark":
            mi = meminfo_kib()
            if mi.get("MemTotal") and mi.get("MemAvailable") is not None:
                mem = (mi["MemTotal"] - mi["MemAvailable"]) / 2**20
            _, pw = _smi_mem_power(self.indices)
        if mem is not None:
            self.mem_gib.append(mem)
        if pw is not None:
            self.power_w.append(pw)

    def _loop(self) -> None:
        while not self._stop.is_set():
            self._sample()
            self._stop.wait(self.interval)

    def __enter__(self) -> "Sampler":
        if self.kind in ("nvidia", "dgx_spark"):
            self._t = threading.Thread(target=self._loop, daemon=True)
            self._t.start()
        return self

    def __exit__(self, *exc: Any) -> None:
        self._stop.set()
        if self._t:
            self._t.join(timeout=5)

    def summary(self) -> dict[str, Any]:
        mem = round(max(self.mem_gib), 2) if self.mem_gib else None
        power: Any = "not measured"
        if self.power_w:
            power = {"peak_w": round(max(self.power_w), 1), "mean_w": round(sum(self.power_w) / len(self.power_w), 1),
                     "samples": len(self.power_w)}
            if self.kind == "dgx_spark":
                # GB10's nvidia-smi power.draw covers only part of the chip, not the whole system
                power.update(partial=True, scope="partial GB10 sensor via nvidia-smi, not full system power")
            else:
                power.update(partial=False, scope="GPU board power via nvidia-smi")
        return {
            "peak_memory_gib": mem if mem is not None else "not measured",
            "memory_kind": {"nvidia": "gpu memory in use (all processes)",
                            "dgx_spark": "system memory in use (unified)"}.get(self.kind, "not measured")
            if mem is not None else "not measured",
            "power": power,
        }
