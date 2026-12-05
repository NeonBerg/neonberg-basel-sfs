"""Download one Hugging Face model into HF_HOME with a stall watchdog: the download runs in a child process; if no
.incomplete/blob growth for STALL seconds, the child is killed and restarted (huggingface_hub resumes .incomplete files).
  python fetch_model.py Qwen/Qwen3-Embedding-0.6B"""
import os
import subprocess
import sys
import time
from pathlib import Path

STALL = 45


def size(root: Path) -> int:
    return sum(f.stat().st_size for f in root.rglob("*") if f.is_file())


def main():
    repo = sys.argv[1]
    root = Path(os.environ["HF_HOME"])
    code = f"from huggingface_hub import snapshot_download; print(snapshot_download({repo!r}))"
    for attempt in range(1, 21):
        p = subprocess.Popen([sys.executable, "-c", code], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
        last, t_last, t0, s0 = size(root), time.time(), time.time(), size(root)
        while p.poll() is None:
            time.sleep(5)
            s = size(root)
            if s != last:
                last, t_last = s, time.time()
            elif time.time() - t_last > STALL:
                p.kill()
                break
        rate = (last - s0) / max(1, time.time() - t0) / 2**20
        print(f"attempt {attempt}: exit {p.returncode}, cache {last / 2**20:.0f} MB, {rate:.1f} MB/s", flush=True)
        if p.returncode == 0:
            print("done:", p.stdout.read().strip().splitlines()[-1])
            return
    sys.exit("download did not complete")


if __name__ == "__main__":
    main()
