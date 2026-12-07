"""Deploy AgriproPlus (AgriAI) onto Raspberry Pi 3B+ over SSH/SFTP."""

from __future__ import annotations

import argparse
import io
import os
import tarfile
from pathlib import Path

import paramiko

ROOT = Path(__file__).resolve().parent.parent
INCLUDE_ITEMS = ("agri_out", "config", "docs", "scripts", "tests", "requirements.txt", "README.md")
EXCLUDE_PARTS = {"__pycache__", ".pytest_cache", ".venv", "data", "build"}


def build_bundle() -> bytes:
    """Create a clean in-memory tar.gz bundle with Unix LF line endings on shell scripts."""
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        for rel in INCLUDE_ITEMS:
            path = ROOT / rel
            if not path.exists():
                continue
            if path.is_file():
                tar.add(path, arcname=rel)
                continue
            for dirpath, dirnames, filenames in os.walk(path):
                dirnames[:] = [d for d in dirnames if d not in EXCLUDE_PARTS]
                for fname in filenames:
                    fpath = Path(dirpath) / fname
                    if fpath.suffix == ".pyc":
                        continue
                    arc = fpath.relative_to(ROOT).as_posix()
                    if fpath.suffix == ".sh":
                        raw = fpath.read_bytes().replace(b"\r\n", b"\n")
                        info = tarfile.TarInfo(name=arc)
                        info.size = len(raw)
                        info.mode = 0o755
                        tar.addfile(info, io.BytesIO(raw))
                    else:
                        tar.add(fpath, arcname=arc)
    return buf.getvalue()


def run_ssh(client: paramiko.SSHClient, cmd: str) -> tuple[int, str, str]:
    stdin, stdout, stderr = client.exec_command(cmd)
    out = stdout.read().decode("utf-8", errors="replace")
    err = stderr.read().decode("utf-8", errors="replace")
    rc = stdout.channel.recv_exit_status()
    return rc, out, err


def deploy(host: str, user: str, password: str, remote_dir: str = "/home/pi/sms") -> None:
    bundle = build_bundle()
    print(f"Prepared deployment bundle ({len(bundle) / 1024:.1f} KB). Connecting to {user}@{host}...")

    client = paramiko.SSHClient()
    client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    client.connect(hostname=host, username=user, password=password, timeout=10.0)

    try:
        sftp = client.open_sftp()
        remote_tar = f"/tmp/agriproplus_bundle.tar.gz"
        with sftp.file(remote_tar, "wb") as rf:
            rf.write(bundle)
        sftp.close()

        rc, out, err = run_ssh(
            client,
            f"mkdir -p {remote_dir} && tar -xzf {remote_tar} -C {remote_dir} && chmod +x {remote_dir}/scripts/*.sh && rm -f {remote_tar}",
        )
        if rc != 0:
            raise RuntimeError(f"Extract failed ({rc}): {err}")
        print(f"Extracted project to {remote_dir}. Running install_pi.sh...")

        # Stream install_pi.sh output
        channel = client.get_transport().open_session()
        channel.exec_command(f"cd {remote_dir} && ./scripts/install_pi.sh 2>&1")
        while True:
            if channel.recv_ready():
                print(channel.recv(4096).decode("utf-8", errors="replace"), end="", flush=True)
            if channel.exit_status_ready():
                while channel.recv_ready():
                    print(channel.recv(4096).decode("utf-8", errors="replace"), end="", flush=True)
                break
        rc = channel.recv_exit_status()
        if rc != 0:
            raise RuntimeError(f"install_pi.sh exited with code {rc}")

        rc, out, err = run_ssh(client, "systemctl is-active agriproplus.service && curl -s http://127.0.0.1:8000/api/health")
        print("\nService check:", out.strip(), err.strip())
    finally:
        client.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Deploy AgriproPlus onto Raspberry Pi via SSH")
    parser.add_argument("--host", required=True)
    parser.add_argument("--user", default="pi")
    parser.add_argument("--password", required=True)
    parser.add_argument("--remote-dir", default="/home/pi/sms")
    args = parser.parse_args()
    deploy(args.host, args.user, args.password, args.remote_dir)
