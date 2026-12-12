"""One-shot Scheme binary ports with lazy, independently readable clones."""

from __future__ import annotations

import io
import threading
import weakref
from collections import deque
from contextlib import contextmanager

from ocotillo.runtime import ports


CHUNK = 64 * 1024


class FetchError(Exception):
    """A network, redirect, or body consumption error."""


class _Source:
    """One reader with shared lookahead and independently buffered branches."""

    def __init__(self, read, close, ready, interrupt):
        self.read = read
        self.close = close
        self.ready_now = ready
        self.interrupt = interrupt
        self.changed = threading.Condition()
        self.reading = False
        self.buffers = weakref.WeakKeyDictionary()
        self.error = None

    def finish(self):
        if self.read is not None:
            self.read = None
            self.close()

    def abandon(self):
        # A readiness probe may be waiting on the network. Interrupt it, but
        # let that reader release its resources after returning from the read.
        if self.reading:
            if self.interrupt is not None:
                self.interrupt()
        else:
            self.finish()

    def discard(self, error):
        """Invalidate unread bytes, including pending peeks on every branch."""
        with self.changed:
            for port, buffer in self.buffers.items():
                buffer.clear()
                ports._take_pending(port)
            self.error = error
            self.abandon()
            self.changed.notify_all()

    def _pull(self, buffer, size):
        try:
            data = self.read(min(size, CHUNK))
            with self.changed:
                if self.error is not None:
                    raise self.error
                if data:
                    for other in self.buffers.values():
                        if other is not buffer:
                            other.append(data)
                else:
                    self.finish()
            return data
        except BaseException as error:
            with self.changed:
                if self.error is None:
                    self.error = error
                self.finish()
            raise
        finally:
            with self.changed:
                self.reading = False
                if self.error is not None or not self.buffers:
                    self.finish()
                self.changed.notify_all()

    def _lookahead(self):
        # _pull stores failures for the next actual read on any branch.
        try:
            self._pull(None, 1)
        except BaseException:
            pass

    def ready(self, buffer):
        if not self.changed.acquire(blocking=False):
            return False
        try:
            if buffer or self.error is not None or self.read is None:
                return True
            if self.reading:
                return False
            if self.ready_now is not None and self.ready_now():
                return True
            self.reading = True
            try:
                threading.Thread(target=self._lookahead, daemon=True).start()
            except BaseException:
                self.reading = False
                self.changed.notify_all()
                raise
            return False
        finally:
            self.changed.release()

    def chunk(self, buffer, size):
        with self.changed:
            self.changed.wait_for(lambda: buffer or self.error is not None or not self.reading)
            if buffer:
                chunk = buffer.popleft()
                if len(chunk) > size:
                    buffer.appendleft(memoryview(chunk)[size:])
                    return bytes(chunk[:size])
                return bytes(chunk)
            if self.error is not None:
                raise self.error
            if self.read is None:
                return b""
            self.reading = True
        return self._pull(buffer, size)


class BodyPort(io.BufferedIOBase):
    """One branch of a Fetch body, shared by direct reads and body helpers."""

    def __init__(self, source, buffer, replay, signal, multipart_type):
        super().__init__()
        self.source = source
        self.buffer = buffer
        self.replay = replay
        self.multipart_type = multipart_type
        self.signal = signal
        self.used = False
        self.at_eof = False
        self.lock = threading.RLock()
        source.buffers[self] = buffer

    @classmethod
    def open(cls, read, close, replay=None, signal=None, multipart_type=None,
             ready=None, interrupt=None):
        if replay is not None:
            ready = lambda: True
        return cls(_Source(read, close, ready, interrupt), deque(), replay, signal,
                   multipart_type)

    def readable(self):
        return True

    def _scheme_ready(self):
        if self.at_eof or self.closed or (self.signal is not None and self.signal.aborted):
            return True
        return self.source.ready(self.buffer)

    def _scheme_check_read(self):
        # The generic Scheme port layer may return a peeked byte without
        # calling read(). Cancellation must also govern those reads.
        if self.signal is not None and not self.at_eof:
            try:
                self.signal.check()
            except BaseException:
                self.close()
                raise

    def _require_unused(self):
        if self.closed or self.used:
            raise FetchError("body has already been consumed or closed")

    def clone(self):
        with self.lock, self.source.changed:
            self._require_unused()
            return BodyPort(self.source, self.buffer.copy(), self.replay, self.signal,
                            self.multipart_type)

    def close(self):
        with self.lock, self.source.changed:
            if not self.closed:
                self.source.buffers.pop(self, None)
                self.buffer.clear()
                ports._take_pending(self)
                if not self.source.buffers:
                    self.source.abandon()
                super().close()

    def read(self, size=-1):
        with self.lock:
            if self.closed:
                raise FetchError("body port is closed")
            if size == 0:
                return b""
            self.used = True
            if self.at_eof:
                return b""
            try:
                if self.signal is not None:
                    self.signal.check()
                if size is None or size < 0:
                    data = b"".join(
                        iter(lambda: self.source.chunk(self.buffer, CHUNK), b"")
                    )
                    self.at_eof = True
                    return data
                data = bytearray()
                while len(data) < size:
                    chunk = self.source.chunk(self.buffer, size - len(data))
                    if not chunk:
                        self.at_eof = True
                        break
                    data.extend(chunk)
                return bytes(data)
            except BaseException:
                self.close()
                raise

    def consume(self):
        with self.lock:
            self._require_unused()
            with self:
                return self.read()

    @contextmanager
    def upload(self):
        """Claim the body so concurrent callers cannot read bytes being sent."""
        with self.lock:
            self._require_unused()
            stream = self.clone() if self.replay is None else None
            self.used = True
            self.close()
        if stream is None:
            yield self.replay
        else:
            with stream:
                yield iter(lambda: stream.read(CHUNK), b"")
