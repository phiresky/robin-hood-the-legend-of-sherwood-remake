"""Machine-wide pool limiting concurrent Blender renders and bakes.

Every map and shared tool acquires from the same lock directory, so the limit
holds across Lincoln, Nottingham and lossy-derivative jobs. Waiters are served
in FIFO order; a slot is one exclusive ``flock`` on ``<pool>/<index>.lock``,
which stays compatible with older per-map copies that lock the same files.
Pure Python (no bpy), so it is never part of a frozen Blender tooling snapshot.
"""
from contextlib import ExitStack, contextmanager
import fcntl
import os
from pathlib import Path
import time
import uuid

POOL = Path(__file__).resolve().parents[1] / 'work/needs-review/lincoln-refinement/render-slots'
SLOTS = 4
_lease = None


def acquire(slots=SLOTS, *, directory=None):
    """Hold one process-scoped render lease until exit; repeated calls are safe."""
    global _lease
    if _lease is not None:
        return
    root = Path(directory) if directory is not None else POOL
    _lease, _ = _take_slot(root, slots, 'Render')


def _take_slot(root, slots, label):
    selected = None
    root.mkdir(parents=True, exist_ok=True)
    handles = [(root / f'{i}.lock').open('a+') for i in range(slots)]
    queue = (root / 'queue.lock').open('a+')
    fcntl.flock(queue, fcntl.LOCK_EX)
    try:
        ticket_path = root / f'{time.time_ns():020d}-{uuid.uuid4().hex}.ticket'
        ticket = ticket_path.open('x+')
        fcntl.flock(ticket, fcntl.LOCK_EX)
        ticket.write(str(os.getpid()) + '\n')
        ticket.flush()
    finally:
        fcntl.flock(queue, fcntl.LOCK_UN)
    started = time.monotonic()
    last_notice = -30.0
    try:
        while True:
            # The ticket's live flock, rather than a PID lookup, identifies a
            # waiter across process namespaces and cleans up interrupted jobs.
            fcntl.flock(queue, fcntl.LOCK_EX)
            try:
                live = []
                for path in sorted(root.glob('*.ticket')):
                    if path == ticket_path:
                        live.append(path)
                        continue
                    try:
                        candidate = path.open('r+')
                    except FileNotFoundError:
                        continue
                    with candidate:
                        try:
                            fcntl.flock(candidate, fcntl.LOCK_EX | fcntl.LOCK_NB)
                        except BlockingIOError:
                            live.append(path)
                        else:
                            path.unlink(missing_ok=True)
                if live and live[0] == ticket_path:
                    for index, handle in enumerate(handles):
                        try:
                            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
                        except BlockingIOError:
                            continue
                        selected = handle
                        handle.seek(0)
                        handle.truncate()
                        handle.write(str(os.getpid()) + '\n')
                        handle.flush()
                        ticket_path.unlink()
                        print(f'{label} slot {index} acquired by {os.getpid()}', flush=True)
                        return handle, index
            finally:
                fcntl.flock(queue, fcntl.LOCK_UN)
            elapsed = time.monotonic() - started
            if elapsed - last_notice >= 30:
                print(f'Waiting for {label.lower()} slot ({elapsed:.0f}s)', flush=True)
                last_notice = elapsed
            time.sleep(0.2)
    finally:
        ticket_path.unlink(missing_ok=True)
        ticket.close()
        queue.close()
        for handle in handles:
            if handle is not selected:
                handle.close()


def release():
    """Release the current asset's lease so queued work can run between bakes."""
    global _lease
    if _lease is not None:
        fcntl.flock(_lease, fcntl.LOCK_UN)
        _lease.close()
        _lease = None
        return True
    return False


@contextmanager
def browser_slot(*outputs, directory=None):
    """Reserve one of two read-only browsers and one global render slot.

    The shared lock spans a whole comparison so publications cannot change
    the library between views. Legacy exclusive jobs still run alone. Use
    the slot index for distinct server ports and a private profile per run.
    Lock output directories in stable order before joining the slot queue.
    """
    if _lease is not None:
        raise RuntimeError('Acquire browser_slot before taking any render lease')
    root = Path(directory) if directory is not None else POOL
    with ExitStack() as resources:
        for output in sorted({Path(path).resolve() for path in outputs}):
            output.mkdir(parents=True, exist_ok=True)
            fd = os.open(output, os.O_RDONLY | os.O_DIRECTORY)
            resources.callback(os.close, fd)
            fcntl.flock(fd, fcntl.LOCK_EX)
        slot, index = _take_slot(root / 'browsers', 2, 'Browser')
        resources.enter_context(slot)
        lock = resources.enter_context((root / 'browser.lock').open('a+'))
        fcntl.flock(lock, fcntl.LOCK_SH)
        acquire(directory=root)
        try:
            yield index
        finally:
            release()
