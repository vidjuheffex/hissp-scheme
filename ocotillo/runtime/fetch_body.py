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
    """Serialize reads and buffer chunks only for branches that fall behind."""

    def __init__(self, read, close):
        self.read = read
        self.close = close
        self.changed = threading.Condition()
        self.reading = False
        self.buffers = weakref.WeakKeyDictionary()
        self.error = None

    def finish(self):
        if self.read is not None:
            self.read = None
            self.close()

    def discard(self, error):
        """Release the interrupted transport and any bytes held for clones."""
        with self.changed:
            # Do not wait for a reader while aborting a dependency graph.
            # The interrupted reader performs deferred cleanup in its finally.
            for port, buffer in self.buffers.items():
                buffer.clear()
                ports._take_pending(port)
            self.error = error
            if not self.reading:
                self.finish()
            self.changed.notify_all()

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
        try:
            chunk = self.read(min(size, CHUNK))
            with self.changed:
                if self.error is not None:
                    raise self.error
                if chunk:
                    for other in self.buffers.values():
                        if other is not buffer:
                            other.append(chunk)
                else:
                    self.finish()
            return chunk
        except BaseException as error:
            with self.changed:
                if self.error is None:
                    self.error = error
                self.finish()
            raise
        finally:
            with self.changed:
                self.reading = False
                if self.error is not None:
                    self.finish()
                self.changed.notify_all()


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
    def open(cls, read, close, replay=None, signal=None, multipart_type=None):
        return cls(_Source(read, close), deque(), replay, signal, multipart_type)

    def readable(self):
        return True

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
                    self.source.finish()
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
                data = self.source.chunk(self.buffer, size)
                if not data:
                    self.at_eof = True
                return data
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
