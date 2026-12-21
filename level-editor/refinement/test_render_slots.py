import fcntl
import multiprocessing
import os
from pathlib import Path
import tempfile
import time
import unittest

import render_slots


def worker(directory, index, events):
    render_slots.acquire(2, directory=directory)
    events.put(('start', index, time.monotonic()))
    time.sleep(.1)
    events.put(('end', index, time.monotonic()))
    render_slots.release()


def browser_worker(directory, name, ready, finish):
    with render_slots.browser_slot(Path(directory) / name, directory=directory) as index:
        ready.send(index)
        if not finish.wait(10):
            raise TimeoutError('browser not released')


class BrowserSlotsTest(unittest.TestCase):
    def test_two_readers_and_exclusive_publication(self):
        ctx = multiprocessing.get_context('spawn')
        with tempfile.TemporaryDirectory() as directory:
            workers = []

            def start(name):
                reader, sender = ctx.Pipe(duplex=False)
                finish = ctx.Event()
                child = ctx.Process(target=browser_worker, args=(directory, name, sender, finish))
                child.start()
                workers.append((child, finish))
                return reader

            def stop(index):
                child, finish = workers[index]
                finish.set()
                child.join(5)
                self.assertEqual(child.exitcode, 0)

            try:
                with (Path(directory) / 'browser.lock').open('a+') as publisher:
                    first, second = start('first'), start('second')
                    self.assertTrue(first.poll(5) and second.poll(5))
                    slot = first.recv()
                    self.assertEqual({slot, second.recv()}, {0, 1})
                    third = start('third')
                    self.assertFalse(third.poll(.4))
                    with self.assertRaises(BlockingIOError):
                        fcntl.flock(publisher, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    stop(0)
                    self.assertTrue(third.poll(5))
                    self.assertEqual(third.recv(), slot)
                    stop(1)
                    with self.assertRaises(BlockingIOError):
                        fcntl.flock(publisher, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    stop(2)
                    fcntl.flock(publisher, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    fourth = start('fourth')
                    self.assertFalse(fourth.poll(.4))
                    fcntl.flock(publisher, fcntl.LOCK_UN)
                    self.assertTrue(fourth.poll(5))
                    stop(3)
            finally:
                for child, finish in workers:
                    finish.set()
                    child.join(5)
                    if child.is_alive():
                        child.terminate()
                        child.join()

    def test_failed_capture_releases_output_and_render_lease(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / 'same'
            with self.assertRaisesRegex(ValueError, 'capture'):
                with render_slots.browser_slot(output, output, directory=directory):
                    with self.assertRaises(BlockingIOError):
                        fd = os.open(output, os.O_RDONLY)
                        try:
                            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                        finally:
                            os.close(fd)
                    raise ValueError('capture')
            self.assertFalse(render_slots.release())
            with render_slots.browser_slot(output, directory=directory):
                pass


class RenderSlotsTest(unittest.TestCase):
    def test_fifo_capacity_and_stale_ticket(self):
        context = multiprocessing.get_context('spawn')
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            holders = [(root / f'{i}.lock').open('a+') for i in range(2)]
            for handle in holders:
                fcntl.flock(handle, fcntl.LOCK_EX)
            stale = root / '00000000000000000000-dead.ticket'
            stale.write_text('999999\n')
            events = context.Queue()
            workers = []
            try:
                for index in range(6):
                    process = context.Process(target=worker, args=(directory, index, events))
                    process.start()
                    workers.append(process)
                    deadline = time.monotonic() + 5
                    while len(list(root.glob('*.ticket'))) != index + 1 or stale.exists():
                        if time.monotonic() > deadline:
                            self.fail('Worker failed to join FIFO queue')
                        time.sleep(.01)
                for handle in holders:
                    handle.close()
                for process in workers:
                    process.join(10)
                    self.assertEqual(process.exitcode, 0)
                records = sorted([events.get(timeout=1) for _ in range(12)], key=lambda row: row[2])
                active = peak = 0
                starts = []
                for kind, index, _ in records:
                    active += 1 if kind == 'start' else -1
                    peak = max(peak, active)
                    if kind == 'start':
                        starts.append(index)
                self.assertEqual(starts, list(range(6)))
                self.assertEqual(peak, 2)
                self.assertEqual(active, 0)
                self.assertFalse(list(root.glob('*.ticket')))
            finally:
                for handle in holders:
                    handle.close()
                for process in workers:
                    if process.is_alive():
                        process.terminate()
                        process.join()


if __name__ == '__main__':
    unittest.main()
