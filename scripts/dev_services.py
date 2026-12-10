"""Run and stop the Honcho supervisor from the current checkout."""

import fcntl
import os
import re
import signal
import socket
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, suppress
from pathlib import Path

LOG_DIR = Path("logs")
RECEIPT = LOG_DIR / "dev.sock"
LOCK = LOG_DIR / "dev.lock"
ANSI_COLOR = re.compile(rb"\x1b\[[0-9;]*m")
STOP_TIMEOUT = 10


def clear_receipts():
    RECEIPT.unlink(missing_ok=True)
    # Old recipes wrote a shell PID here. Its value is never used for signaling.
    (LOG_DIR / "dev.pid").unlink(missing_ok=True)


def stop():
    if not LOG_DIR.exists():
        return
    deadline = time.monotonic() + STOP_TIMEOUT + 2
    with LOCK.open("a") as lock, socket.socket(socket.AF_UNIX) as client:
        while True:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                try:
                    client.connect(str(RECEIPT))
                except (FileNotFoundError, ConnectionRefusedError):
                    # The lock can outlive the socket briefly during startup and shutdown.
                    if time.monotonic() >= deadline:
                        raise TimeoutError("timed out waiting for the checkout supervisor") from None
                    time.sleep(0.05)
                else:
                    client.settimeout(max(0.1, deadline - time.monotonic()))
                    client.recv(1)  # EOF after the supervisor releases the checkout lock.
                    return
            else:
                clear_receipts()
                return


def tee_output(source, log):
    with source:
        for line in source:
            sys.stdout.buffer.write(line)
            sys.stdout.buffer.flush()
            log.write(ANSI_COLOR.sub(b"", line))
            log.flush()


def supervise(server, connections, log, services):
    interrupt = None

    def request_stop(signum, _frame):
        nonlocal interrupt
        interrupt = signum

    for signum in (signal.SIGINT, signal.SIGTERM):
        signal.signal(signum, request_stop)

    with ThreadPoolExecutor(max_workers=1) as executor:
        child = subprocess.Popen(
            ["uvx", "honcho", "start", *services],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )
        output = executor.submit(tee_output, child.stdout, log)
        try:
            server.settimeout(0.1)
            while child.poll() is None and interrupt is None:
                try:
                    connection, _ = server.accept()
                except TimeoutError:
                    continue
                connections.enter_context(connection)
                interrupt = signal.SIGTERM
        finally:
            if child.poll() is None:
                # The child is in its own group. Honcho handles shutdown of its Procfile processes.
                with suppress(ProcessLookupError):
                    os.killpg(child.pid, interrupt or signal.SIGTERM)
                try:
                    child.wait(timeout=STOP_TIMEOUT)
                except subprocess.TimeoutExpired:
                    with suppress(ProcessLookupError):
                        os.killpg(child.pid, signal.SIGKILL)
                    child.wait()
        try:
            output.result()
        except OSError as error:
            print(f"Development logging failed: {error}", file=sys.stderr)
            return child.returncode or 1
        return child.returncode


def start(services):
    LOG_DIR.mkdir(exist_ok=True)
    with ExitStack() as connections, LOCK.open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            sys.exit("Development services already running in this checkout. Run 'just cleanup' first.")
        clear_receipts()
        # Start a new file instead of truncating the old one in place: a
        # `just logs-follow` (tail -F) sees the replacement and reads it from
        # the start, while a truncated file that regrew past tail's offset
        # before tail noticed would lose its first lines.
        (LOG_DIR / "dev.log").unlink(missing_ok=True)
        with socket.socket(socket.AF_UNIX) as server, (LOG_DIR / "dev.log").open("wb") as log:
            try:
                server.bind(str(RECEIPT))
                server.listen()
                return supervise(server, connections, log, services)
            finally:
                clear_receipts()


if __name__ == "__main__":
    try:
        if sys.argv[1] == "stop":
            stop()
        else:
            status = start(sys.argv[2:])
            sys.exit(status if status >= 0 else 128 - status)
    except OSError as error:
        sys.exit(f"Development services: {error}")
