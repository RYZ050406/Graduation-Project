"""Finite memory labs: isolation/sharing on all OSs, demand/COW on Linux."""
import argparse
import ctypes
import mmap
import multiprocessing as mp
from multiprocessing import shared_memory
import os
from pathlib import Path
import re
import select
import signal
import sys
import time


def isolated_worker(private, shared_name, result):
    memory = shared_memory.SharedMemory(name=shared_name)
    try:
        private[0] = 99
        memory.buf[0] = 99
        result.send((os.getpid(), private[0], memory.buf[0]))
    finally:
        result.close()
        memory.close()


def isolation_lab():
    """Explicit spawn keeps the teaching behavior the same on all platforms."""
    context = mp.get_context("spawn")
    private = [10]
    memory = shared_memory.SharedMemory(create=True, size=1)
    receiver, sender = context.Pipe(duplex=False)
    child = context.Process(target=isolated_worker,
                            args=(private, memory.name, sender))
    started = False
    try:
        memory.buf[0] = 10
        child.start()
        started = True
        sender.close()
        if not receiver.poll(8):
            raise RuntimeError("Child response timed out")
        pid, private_value, shared_value = receiver.recv()
        child.join(4)
        if child.exitcode != 0:
            raise RuntimeError(f"Child did not finish normally: {child.exitcode}")
        print(f"Child PID={pid}: private={private_value}, shared={shared_value}")
        print(f"Parent PID={os.getpid()}: private={private[0]}, shared={memory.buf[0]}")
        if private[0] != 10 or memory.buf[0] != 99:
            raise RuntimeError("Unexpected private/shared result")
        print("PASS isolation: private stays 10, shared changes to 99")
    finally:
        if started:
            if child.is_alive():
                child.terminate()
                child.join(2)
                if child.is_alive():
                    child.kill()
                    child.join(2)
            child.close()
        receiver.close()
        sender.close()
        memory.close()
        memory.unlink()


def mapping_stats(address):
    """Read this virtual memory area's accounting, not the whole process RSS."""
    stats = None
    header = re.compile(r"^([0-9a-f]+)-([0-9a-f]+)\s")
    for line in Path("/proc/self/smaps").read_text().splitlines():
        match = header.match(line)
        if match:
            if stats is not None:
                return stats
            if int(match[1], 16) <= address < int(match[2], 16):
                stats = {}
        elif stats is not None:
            parts = line.split()
            if len(parts) >= 3 and parts[2] == "kB":
                stats[parts[0].rstrip(":")] = int(parts[1])
    if stats is None:
        raise RuntimeError("Mapping missing from /proc/self/smaps")
    return stats


def show_mapping(label, address):
    stats = mapping_stats(address)
    print(f"{label}: VMA_Size={stats['Size']} KiB, Rss={stats['Rss']} KiB, "
          f"Pss={stats['Pss']} KiB, Private_Dirty={stats['Private_Dirty']} KiB",
          flush=True)
    return stats


def private_mapping(size):
    region = mmap.mmap(-1, size, flags=mmap.MAP_PRIVATE | mmap.MAP_ANONYMOUS,
                       prot=mmap.PROT_READ | mmap.PROT_WRITE)
    address = ctypes.addressof(ctypes.c_char.from_buffer(region))
    # Keep accounting simple where this advisory operation is supported.
    if hasattr(region, "madvise") and hasattr(mmap, "MADV_NOHUGEPAGE"):
        region.madvise(mmap.MADV_NOHUGEPAGE)
    return region, address


def demand_lab():
    size = 16 * 1024 * 1024
    page_size = os.sysconf("SC_PAGE_SIZE")
    region, address = private_mapping(size)
    try:
        print(f"Requested mapping: 16 MiB, base page={page_size} bytes")
        show_mapping("1. Mapped, not touched", address)
        for offset in range(0, size // 2, page_size):
            region[offset] = 1
        show_mapping("2. Wrote one byte per page in first half", address)
        for offset in range(size // 2, size, page_size):
            region[offset] = 1
        show_mapping("3. Wrote one byte per page in second half", address)
        if region[0] != 1 or region[-page_size] != 1:
            raise RuntimeError("Unexpected mapped contents")
        print("PASS demand: observed before/after page residency; exact counts vary")
    finally:
        region.close()
    print("4. close(): this mapping is released; the Python process still runs")


def read_byte(fd, timeout=6):
    readable, _, _ = select.select([fd], [], [], timeout)
    if not readable or len(os.read(fd, 1)) != 1:
        raise RuntimeError("COW handshake timed out or peer closed")


def reap_owned_child(pid):
    """Wait with a deadline; on failure clean up only this still-owned child."""
    deadline = time.monotonic() + 4
    while time.monotonic() < deadline:
        ended, status = os.waitpid(pid, os.WNOHANG)
        if ended:
            return os.waitstatus_to_exitcode(status)
        time.sleep(0.02)
    os.kill(pid, signal.SIGKILL)
    os.waitpid(pid, 0)
    raise RuntimeError("COW child did not exit within the deadline")


def cow_lab():
    size = 8 * 1024 * 1024
    page_size = os.sysconf("SC_PAGE_SIZE")
    region, address = private_mapping(size)
    to_child_r, to_child_w = os.pipe()
    to_parent_r, to_parent_w = os.pipe()
    try:
        for offset in range(0, size, page_size):
            region[offset] = 10
        print("COW uses a single-threaded, standalone fork demo.", flush=True)
        pid = os.fork()
        if pid == 0:
            os.close(to_child_w)
            os.close(to_parent_r)
            code = 1
            try:
                signal.alarm(15)
                print(f"Child PID={os.getpid()}, virtual base={hex(address)}", flush=True)
                show_mapping("Child before writing", address)
                os.write(to_parent_w, b"R")
                read_byte(to_child_r)
                for offset in range(0, size, page_size):
                    region[offset] = 99
                show_mapping("Child after writing every page", address)
                print(f"Child first byte={region[0]}", flush=True)
                os.write(to_parent_w, b"W")
                read_byte(to_child_r)
                code = 0
            except BaseException as error:
                print(f"Child ERROR: {error}", file=sys.stderr, flush=True)
            finally:
                region.close()
                os.close(to_child_r)
                os.close(to_parent_w)
                os._exit(code)
        os.close(to_child_r)
        os.close(to_parent_w)
        # Mark descriptors as closed so the outer cleanup never closes twice.
        to_child_r = to_parent_w = None
        try:
            read_byte(to_parent_r)
            print(f"Parent PID={os.getpid()}, virtual base={hex(address)}", flush=True)
            show_mapping("Parent while child still shares original pages", address)
            os.write(to_child_w, b"G")
            read_byte(to_parent_r)
            show_mapping("Parent after child writes", address)
            print(f"Parent first byte={region[0]} (must stay 10)", flush=True)
            if region[0] != 10:
                raise RuntimeError("Private mapping changed in the parent")
            os.write(to_child_w, b"X")
        finally:
            result = reap_owned_child(pid)
        if result != 0:
            raise RuntimeError(f"COW child failed: {result}")
        print("PASS COW: same virtual address, private writes, changed accounting")
    finally:
        region.close()
        for fd in (to_child_r, to_child_w, to_parent_r, to_parent_w):
            if fd is not None:
                os.close(fd)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("experiment", choices=("isolation", "demand", "cow", "all"))
    chosen = parser.parse_args().experiment
    if chosen in ("isolation", "all"):
        isolation_lab()
    if chosen in ("demand", "cow", "all"):
        if sys.platform != "linux":
            print("SKIP demand/COW: Linux /proc + fork required; use WSL.")
            return
        if chosen in ("demand", "all"):
            demand_lab()
        if chosen in ("cow", "all"):
            cow_lab()


if __name__ == "__main__":
    try:
        main()
    except (RuntimeError, OSError, EOFError) as error:
        print(f"ERROR: {error}", file=sys.stderr)
        sys.exit(1)
