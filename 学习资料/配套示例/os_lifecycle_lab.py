"""Linux/WSL: observe S -> T -> S -> Z -> reaped for one owned child."""
import os
from pathlib import Path
import select
import signal
import subprocess
import sys
import time


def state_of(pid):
    try:
        text = Path(f"/proc/{pid}/status").read_text()
    except FileNotFoundError:
        return None
    return next(line.split()[1] for line in text.splitlines()
                if line.startswith("State:"))


def expect_state(pid, expected):
    deadline = time.monotonic() + 4
    while time.monotonic() < deadline:
        actual = state_of(pid)
        if actual == expected:
            return
        time.sleep(0.02)
    raise RuntimeError(f"PID {pid}: expected {expected}, observed {actual}")


def worker():
    # Even if its parent fails, this small worker has a finite lifetime.
    signal.alarm(15)
    print("READY", flush=True)
    command = sys.stdin.readline().strip()
    return 0 if command == "exit" else 2


def main():
    if sys.platform != "linux":
        print("SKIP: this experiment uses Linux /proc and signals; use WSL.")
        return 0
    child = subprocess.Popen(
        [sys.executable, "-u", str(Path(__file__).resolve()), "--worker"],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True,
    )
    try:
        print(f"Parent PID={os.getpid()}, child PID={child.pid}", flush=True)
        ready, _, _ = select.select([child.stdout], [], [], 4)
        if not ready or child.stdout.readline().strip() != "READY":
            raise RuntimeError("Child did not become ready")
        expect_state(child.pid, "S")
        print("1. S: child waits for pipe input; it is not busy-spinning")
        child.send_signal(signal.SIGSTOP)
        expect_state(child.pid, "T")
        print("2. T: stopped; its address space is still retained")
        child.send_signal(signal.SIGCONT)
        expect_state(child.pid, "S")
        print("3. S: resumed, but still waiting for pipe input")
        child.stdin.write("exit\n")
        child.stdin.flush()
        # Do not call poll()/wait() before this observation: they may reap it.
        expect_state(child.pid, "Z")
        print("4. Z: execution ended; exit information awaits wait()")
        result = child.wait(timeout=4)
        if result != 0:
            raise RuntimeError(f"Unexpected child exit code: {result}")
        print(f"5. wait(): exit={result}, /proc entry={state_of(child.pid)}")
        print("PASS lifecycle: S -> T -> S -> Z -> reaped")
        return 0
    finally:
        # Only ever signal this direct, unreaped child, never arbitrary PIDs.
        if child.poll() is None:
            try:
                child.send_signal(signal.SIGCONT)
                child.terminate()
            except ProcessLookupError:
                pass
            try:
                child.wait(timeout=2)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait(timeout=2)
        child.stdin.close()
        child.stdout.close()


if __name__ == "__main__":
    try:
        sys.exit(worker() if "--worker" in sys.argv else main())
    except (RuntimeError, OSError, subprocess.SubprocessError) as error:
        print(f"ERROR: {error}", file=sys.stderr)
        sys.exit(1)
