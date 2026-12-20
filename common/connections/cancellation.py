"""Cooperative cancellation for one transport call, without task ownership."""
import subprocess
import time
from .errors import StructuredCompletionError

class CompletionCancelledError(StructuredCompletionError):
    """The caller cancelled a single transport operation."""

def check_cancelled(cancel_event):
    if cancel_event is not None and cancel_event.is_set():
        raise CompletionCancelledError('请求已取消')

def communicate(process, prompt, timeout, cancel_event=None):
    if cancel_event is None:
        return process.communicate(input=prompt, timeout=timeout)
    deadline = time.monotonic() + timeout
    first = True
    while True:
        check_cancelled(cancel_event)
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise subprocess.TimeoutExpired(process.args, timeout)
        try:
            result = process.communicate(input=prompt if first else None,
                                         timeout=min(0.1, remaining))
            check_cancelled(cancel_event)
            return result
        except subprocess.TimeoutExpired:
            first = False
