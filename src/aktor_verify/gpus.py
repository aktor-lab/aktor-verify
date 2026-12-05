"""Which NVIDIA GPUs serve the model. Read-only nvidia-smi and /proc queries, never a CUDA context.

Order: --gpu override; GPUs holding the local server's process tree (PID listening on the port);
CUDA_VISIBLE_DEVICES of the server process, then of this process (indices in PCI bus order);
else all GPUs.
"""
from __future__ import annotations

import os
import re
import subprocess
from typing import Any


def _run(cmd: list[str], timeout: float = 5.0) -> str | None:
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, check=True).stdout
    except Exception:
        return None


def list_gpus() -> list[dict[str, Any]]:
    out = _run(["nvidia-smi", "--query-gpu=index,uuid,pci.bus_id,name,memory.total,driver_version",
                "--format=csv,noheader,nounits"])
    gpus = []
    for line in (out or "").splitlines():
        p = [x.strip() for x in line.split(",")]
        if len(p) < 6 or not p[0].isdigit():
            continue
        try:
            mib = int(float(p[4]))
        except ValueError:
            mib = None
        gpus.append({"index": int(p[0]), "uuid": p[1], "bus_id": p[2], "name": p[3], "vram_mib": mib, "driver": p[5]})
    # nvidia-smi index is PCI bus order by default; keep that order explicit
    return sorted(gpus, key=lambda g: g["bus_id"])


def listening_pid(port: int) -> int | None:
    out = _run(["ss", "-ltnpH", f"sport = :{port}"])
    m = re.search(r"pid=(\d+)", out or "")
    if m:
        return int(m.group(1))
    out = _run(["lsof", "-nP", f"-iTCP:{port}", "-sTCP:LISTEN", "-t"])
    for line in (out or "").split():
        if line.isdigit():
            return int(line)
    return None


def _ppid_map() -> dict[int, int]:
    m = {}
    try:
        for d in os.listdir("/proc"):
            if d.isdigit():
                try:
                    with open(f"/proc/{d}/stat", encoding="utf-8") as fh:
                        st = fh.read()
                    m[int(d)] = int(st[st.rindex(")") + 2:].split()[1])
                except Exception:
                    pass
    except Exception:
        pass
    return m


def process_tree(pid: int) -> set[int]:
    """pid, its ancestors (below init) and all its descendants."""
    pp = _ppid_map()
    tree = {pid}
    cur = pid
    while pp.get(cur, 1) > 1:
        cur = pp[cur]
        tree.add(cur)
    changed = True
    while changed:
        changed = False
        for c, p in pp.items():
            if p in tree and c not in tree:
                tree.add(c)
                changed = True
    return tree


def _cvd_to_indices(cvd: str, gpus: list[dict[str, Any]]) -> list[int]:
    out = []
    by_pos = [g["index"] for g in gpus]  # PCI bus order
    for tok in [t.strip() for t in cvd.split(",") if t.strip()]:
        if tok.isdigit() and int(tok) < len(by_pos):
            out.append(by_pos[int(tok)])
        elif tok.startswith(("GPU-", "MIG-")):
            out += [g["index"] for g in gpus if g["uuid"].startswith(tok)]
        else:
            break  # CUDA stops at the first invalid entry
    return out


def _env_of(pid: int) -> dict[str, str]:
    try:
        with open(f"/proc/{pid}/environ", "rb") as fh:
            raw = fh.read().split(b"\0")
        return dict(x.decode("utf-8", "replace").split("=", 1) for x in raw if b"=" in x)
    except Exception:
        return {}


def select(gpus: list[dict[str, Any]], *, override: str | None, port: int | None) -> tuple[list[int], str]:
    if not gpus:
        return [], "no NVIDIA GPU"
    all_idx = [g["index"] for g in gpus]
    if override:
        want = [int(x) for x in override.split(",") if x.strip().isdigit()]
        bad = [i for i in want if i not in all_idx]
        if bad or not want:
            raise ValueError(f"--gpu {override}: no such GPU index (have {all_idx})")
        return want, "--gpu"
    if len(gpus) == 1:
        return all_idx, "only GPU"
    pid = listening_pid(port) if port else None
    if pid:
        tree = process_tree(pid)
        out = _run(["nvidia-smi", "--query-compute-apps=pid,gpu_uuid", "--format=csv,noheader"])
        uuids = set()
        for line in (out or "").splitlines():
            p = [x.strip() for x in line.split(",")]
            if len(p) == 2 and p[0].isdigit() and int(p[0]) in tree:
                uuids.add(p[1])
        idx = [g["index"] for g in gpus if g["uuid"] in uuids]
        if idx:
            return idx, "server process"
        cvd = _env_of(pid).get("CUDA_VISIBLE_DEVICES")
        if cvd:
            idx = _cvd_to_indices(cvd, gpus)
            if idx:
                return idx, "CUDA_VISIBLE_DEVICES of the server process (PCI bus order)"
    cvd = os.environ.get("CUDA_VISIBLE_DEVICES")
    if cvd:
        idx = _cvd_to_indices(cvd, gpus)
        if idx:
            return idx, "CUDA_VISIBLE_DEVICES (PCI bus order)"
    return all_idx, "all GPUs (server GPU not found)"
