"""HTTP helpers shared by the vendors."""

import re
from urllib.parse import quote, quote_plus

import requests


def get_scrubbed(url: str, *, params: dict, timeout: float, secret: str, passthrough=()):
    """``requests.get`` plus ``raise_for_status``, with ``secret`` kept out of errors.

    Vendors that authenticate with a query parameter put the key in the URL, and
    requests quotes the full URL in HTTP, connection and timeout errors, so any
    log or traceback that records one would carry the key (#1324). A requests
    error is re-raised as the same class with the key replaced. No request,
    response or exception chain is retained because they may hold the URL.
    Only a validated numeric HTTP status survives for recovery classification.
    Raising after the ``except`` block avoids attaching the original exception.
    Statuses in ``passthrough`` are returned for the caller to handle.
    """
    try:
        response = requests.get(url, params=params, timeout=timeout)
        if response.status_code not in passthrough:
            response.raise_for_status()
        return response
    except requests.RequestException as exc:
        if secret:
            message = str(exc)
            variants = {secret, quote(secret), quote(secret, safe=""), quote_plus(secret, safe="")}
            for variant in sorted(variants, key=len, reverse=True):
                flags = re.IGNORECASE if "%" in variant else 0
                message = re.sub(re.escape(variant), "***", message, flags=flags)
            error = type(exc)(message)
            if isinstance(exc, requests.HTTPError):
                status = getattr(getattr(exc, "response", None), "status_code", None)
                if type(status) is int and 100 <= status <= 599:
                    # Retain only the safe status used by recovery policy. The
                    # request, response and chain may expose the secret URL.
                    error.status_code = status
        else:
            error = exc
    raise error


def vendor_reachable(url: str, timeout: float = 5.0) -> bool:
    """Whether the vendor answers at all, for telling silence from an outage.

    A client that returns an empty result instead of raising leaves those two
    cases indistinguishable. Called only when a result is empty.
    """
    try:
        requests.head(url, timeout=timeout, allow_redirects=True)
        return True
    except requests.RequestException:
        return False
