"""Initialize the checkout's local cluster before exposing it at its final path."""

import fcntl
import os
import subprocess
import sys
import tempfile
from pathlib import Path

DATA = Path("databases/postgres")


def existing_cluster():
    if not os.path.lexists(DATA):
        return False
    version = DATA / "PG_VERSION"
    control = DATA / "global/pg_control"
    if version.is_file() and version.read_bytes().strip().isdigit() and control.is_file() and control.stat().st_size:
        print(f"PostgreSQL data directory already exists at {DATA}")
        return True
    raise SystemExit(
        f"Incomplete PostgreSQL data directory at {DATA}. "
        "Move it aside after checking for data to recover, then rerun 'just db-init'."
    )


def initialize():
    DATA.parent.mkdir(exist_ok=True)
    with (DATA.parent / ".postgres-init.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if existing_cluster():
            return 0
        with tempfile.TemporaryDirectory(prefix=".postgres-init-", dir=DATA.parent) as stage:
            cluster = Path(stage) / "cluster"
            status = subprocess.run(["initdb", "-D", str(cluster)]).returncode
            if not status and not existing_cluster():
                cluster.rename(DATA)
            return status


if __name__ == "__main__":
    try:
        status = initialize()
    except OSError as error:
        sys.exit(f"PostgreSQL initialization failed: {error}")
    sys.exit(status if status >= 0 else 128 - status)
