"""Classify transient cloud failures without retaining response details."""

from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from math import isfinite

from requests import RequestException


def classify_failure(error: BaseException) -> tuple[bool, float | None]:
    """Recover the HTTP status from requests or the SDK's exception cause."""
    cause: BaseException | None = error
    while cause is not None:
        if isinstance(cause, RequestException):
            response = cause.response
            if response is None:
                return True, None
            status = response.status_code
            transient = status in (408, 429) or 500 <= status < 600
            retry = (
                _retry_after(response.headers.get("Retry-After")) if transient else None
            )
            return transient, max(1.0, retry or 30.0) if status == 429 else retry
        cause = cause.__cause__
    return isinstance(error, OSError), None


def _retry_after(value: str | None) -> float | None:
    if not value:
        return None
    try:
        delay = float(value)
    except ValueError:
        try:
            date = parsedate_to_datetime(value)
            delay = (date - datetime.now(UTC)).total_seconds()
        except TypeError, ValueError, OverflowError:
            return None
    return max(1.0, delay) if isfinite(delay) else None
