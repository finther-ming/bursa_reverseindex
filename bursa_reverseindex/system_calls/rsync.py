import subprocess
from pathlib import Path


def pull(remote: str, remote_path: str, local_dir: Path) -> int:
    local_dir.mkdir(parents=True, exist_ok=True)
    command = ["rsync", "-a", "--partial", f"{remote}:{remote_path}", str(local_dir) + "/"]
    print("$ " + " ".join(command), flush=True)
    return subprocess.run(command).returncode
