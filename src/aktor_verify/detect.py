"""Hardware detection. Reads names and memory sizes only.

Never reads, prints or stores clock settings. No hostname, username, paths or addresses.
"""
from __future__ import annotations

import math
import platform
import re
import subprocess
from typing import Any


def _run(cmd: list[str], timeout: float = 5.0) -> str | None:
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, check=True).stdout
    except Exception:
        return None


def _num(s: str) -> float | None:
    try:
        return float(s.strip())
    except (ValueError, AttributeError):
        return None


def short_gpu_name(name: str) -> str:
    n = re.sub(r"^NVIDIA\s+", "", name.strip())
    n = re.sub(r"^GeForce\s+", "", n)
    n = n.replace(" Blackwell", "").replace(" Workstation Edition", "").replace(" Max-Q", "")
    return re.sub(r"\s+", " ", n).strip()


def nvidia_gpus() -> list[dict[str, Any]]:
    out = _run(["nvidia-smi", "--query-gpu=name,memory.total,driver_version", "--format=csv,noheader,nounits"])
    gpus = []
    for line in (out or "").splitlines():
        parts = [p.strip() for p in line.split(",")]
        if len(parts) < 3 or not parts[0]:
            continue
        mib = _num(parts[1])
        gpus.append({"name": parts[0], "vram_mib": int(mib) if mib else None, "driver": parts[2]})
    return gpus


def meminfo_kib() -> dict[str, int]:
    out = {}
    try:
        with open("/proc/meminfo", encoding="utf-8") as fh:
            for line in fh:
                k, _, v = line.partition(":")
                out[k.strip()] = int(v.strip().split()[0])
    except Exception:
        pass
    return out


def _linux_cpu() -> str | None:
    try:
        with open("/proc/cpuinfo", encoding="utf-8") as fh:
            for line in fh:
                if line.lower().startswith("model name"):
                    return line.split(":", 1)[1].strip()
    except Exception:
        pass
    out = _run(["lscpu"])
    for line in (out or "").splitlines():
        if line.lower().startswith("model name"):
            return line.split(":", 1)[1].strip()
    return None


def _linux_os() -> str:
    try:
        with open("/etc/os-release", encoding="utf-8") as fh:
            for line in fh:
                if line.startswith("PRETTY_NAME="):
                    return line.split("=", 1)[1].strip().strip('"')
    except Exception:
        pass
    return f"Linux {platform.release()}"


def detect(local: bool = True, label: str | None = None, gpu_override: str | None = None,
           port: int | None = None) -> dict[str, Any]:
    """Describe the machine the server runs on. Only meaningful when the server is local."""
    hw: dict[str, Any] = {
        "detected": bool(local),
        "kind": "unknown",
        "display": label or "Hardware not detected",
        "label_source": "user" if label else "detected",
        "gpus": [],
        "apple_chip": None,
        "cpu": None,
        "os": None,
        "system_memory_gib": None,
        "memory_kind": "not measured",
        "gpu_selection": None,
    }
    if not local:
        hw["note"] = "server is not on this machine, hardware not detected"
        return hw
    system = platform.system()
    if system == "Darwin":
        chip = (_run(["sysctl", "-n", "machdep.cpu.brand_string"]) or "").strip() or None
        mem = _num(_run(["sysctl", "-n", "hw.memsize"]) or "")
        ver = platform.mac_ver()[0]
        hw.update(os=f"macOS {ver}".strip(), cpu=chip, apple_chip=chip if chip and chip.startswith("Apple") else None)
        if mem:
            hw["system_memory_gib"] = round(mem / 2**30, 1)
        if hw["apple_chip"]:
            hw["kind"] = "apple"
            if not label:
                hw["display"] = f'{chip.replace("Apple ", "")} {int(round(mem / 2**30))} GB' if mem else chip
        return hw
    if system == "Linux":
        hw["os"] = _linux_os()
        hw["cpu"] = _linux_cpu() or platform.machine()
        mi = meminfo_kib()
        if mi.get("MemTotal"):
            hw["system_memory_gib"] = round(mi["MemTotal"] / 2**20, 1)
    else:
        hw["os"] = f"{system} {platform.release()}".strip()
        hw["cpu"] = platform.processor() or platform.machine()
    from . import gpus as gpumod
    host = gpumod.list_gpus()
    chosen, how = gpumod.select(host, override=gpu_override, port=port)
    gpus = [g for g in host if g["index"] in chosen]
    if host:
        hw["gpu_selection"] = {"indices": chosen, "method": how, "gpus_on_host": len(host)}
    hw["gpus"] = [
        {"index": g["index"], "name": g["name"], "vram_gib": round(g["vram_mib"] / 1024, 1) if g["vram_mib"] else None,
         "driver": g["driver"]}
        for g in gpus
    ]
    if any("GB10" in g["name"] for g in gpus):
        hw["kind"] = "dgx_spark"
        hw["memory_kind"] = "system"
        if not label:
            hw["display"] = "DGX Spark (GB10)" if len(gpus) == 1 else f"{len(gpus)}x DGX Spark (GB10)"
    elif gpus:
        hw["kind"] = "nvidia"
        hw["memory_kind"] = "gpu"
        if not label:
            names = sorted({short_gpu_name(g["name"]) for g in gpus})
            first = gpus[0]
            gb = math.ceil(first["vram_mib"] / 1024) if first["vram_mib"] else None
            base = f"{names[0]} {gb} GB" if gb else names[0]
            hw["display"] = base if len(gpus) == 1 and len(names) == 1 else (
                f"{len(gpus)}x {base}" if len(names) == 1 else " + ".join(names))
    else:
        hw["kind"] = "cpu"
        if not label:
            hw["display"] = hw["cpu"] or "CPU"
    return hw
