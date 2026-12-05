"""Run sfs_rag.embed.main() unchanged and measure CUDA, peak VRAM, peak process RAM, throughput and output shape.
Env: PYTHONPATH=<worktree>/src, SFS_ARTIFACTS=<separate dir>, SFS_EMBED_MODEL=<model>. Prints numbers only."""
import ctypes
import ctypes.wintypes as wt
import json
import subprocess
import threading
import time


class PMC(ctypes.Structure):
    _fields_ = [("cb", wt.DWORD), ("PageFaultCount", wt.DWORD), ("PeakWorkingSetSize", ctypes.c_size_t),
                ("WorkingSetSize", ctypes.c_size_t), ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPagedPoolUsage", ctypes.c_size_t), ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                ("QuotaNonPagedPoolUsage", ctypes.c_size_t), ("PagefileUsage", ctypes.c_size_t),
                ("PeakPagefileUsage", ctypes.c_size_t)]


def peak_rss_mb():
    c = PMC()
    c.cb = ctypes.sizeof(PMC)
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.GetCurrentProcess.restype = wt.HANDLE
    k.K32GetProcessMemoryInfo.argtypes = [wt.HANDLE, ctypes.POINTER(PMC), wt.DWORD]
    k.K32GetProcessMemoryInfo.restype = wt.BOOL
    assert k.K32GetProcessMemoryInfo(k.GetCurrentProcess(), ctypes.byref(c), c.cb), ctypes.get_last_error()
    return round(c.PeakWorkingSetSize / 2**20), round(c.PeakPagefileUsage / 2**20)


def gpu_used():
    r = subprocess.run(["nvidia-smi", "--query-gpu=memory.used", "--format=csv,noheader,nounits"], capture_output=True, text=True)
    return int(r.stdout.strip().splitlines()[0])


def main():
    import numpy as np
    import torch
    from sfs_rag import config, embed
    base = gpu_used()
    peak = [base]
    stop = threading.Event()

    def poll():
        while not stop.is_set():
            peak[0] = max(peak[0], gpu_used())
            time.sleep(0.25)
    th = threading.Thread(target=poll, daemon=True)
    th.start()
    t0 = time.time()
    embed.main()
    total = time.time() - t0
    stop.set()
    th.join()
    meta = json.load(open(config.EMBED_META))
    E = np.load(config.EMBEDDINGS)
    norms = np.linalg.norm(E, axis=1)
    ws, pf = peak_rss_mb()
    print(json.dumps({
        "model": meta["model"], "records": len(meta["ids"]), "dim": meta["dim"], "shape": list(E.shape),
        "finite": bool(np.isfinite(E).all()), "norm_min": round(float(norms.min()), 4), "norm_max": round(float(norms.max()), 4),
        "cuda": torch.cuda.get_device_name(0), "torch": torch.__version__, "capability": list(torch.cuda.get_device_capability(0)),
        "torch_peak_alloc_mb": round(torch.cuda.max_memory_allocated() / 2**20), "torch_peak_reserved_mb": round(torch.cuda.max_memory_reserved() / 2**20),
        "nvidia_smi_peak_mb": peak[0], "nvidia_smi_baseline_mb": base, "process_peak_ram_mb": ws, "process_peak_commit_mb": pf,
        "wall_seconds_incl_load": round(total, 1)}))


if __name__ == "__main__":
    main()
