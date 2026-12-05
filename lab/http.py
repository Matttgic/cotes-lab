"""Client HTTP robuste avec retry, timeouts et support optionnel curl_cffi."""
from __future__ import annotations

import json
import logging
import time
from typing import Any

import requests

logger = logging.getLogger(__name__)

DEFAULT_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "fr-FR,fr;q=0.9,en;q=0.8",
}

try:
    from curl_cffi import requests as _cffi_requests  # type: ignore
    HAS_CURL_CFFI = True
except Exception:
    _cffi_requests = None
    HAS_CURL_CFFI = False


class HttpClient:
    """Client HTTP avec session réutilisable, retries et bascule curl_cffi optionnelle."""

    def __init__(self, timeout: float = 15.0, retries: int = 2) -> None:
        self.timeout = timeout
        self.retries = retries
        self._session = requests.Session()
        self._session.headers.update(DEFAULT_HEADERS)

    def get(
        self,
        url: str,
        *,
        params: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
        timeout: float | None = None,
        use_cffi: bool = False,
    ) -> tuple[int | None, bytes, dict[str, str], str | None]:
        t = timeout or self.timeout
        merged_headers = dict(DEFAULT_HEADERS)
        if headers:
            merged_headers.update(headers)

        last_err: str | None = None
        for attempt in range(self.retries + 1):
            try:
                if use_cffi and HAS_CURL_CFFI and _cffi_requests is not None:
                    r = _cffi_requests.get(
                        url,
                        params=params,
                        headers=merged_headers,
                        impersonate="chrome",
                        timeout=t,
                    )
                    hdrs = {str(k).lower(): str(v) for k, v in (r.headers or {}).items()}
                    return r.status_code, r.content, hdrs, None
                r = self._session.get(url, params=params, headers=merged_headers, timeout=t)
                hdrs = {str(k).lower(): str(v) for k, v in r.headers.items()}
                return r.status_code, r.content, hdrs, None
            except Exception as exc:
                last_err = f"{type(exc).__name__}: {str(exc)[:120]}"
                if attempt < self.retries:
                    time.sleep(0.6 * (attempt + 1))
        return None, b"", {}, last_err

    def get_json(
        self,
        url: str,
        *,
        params: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
        timeout: float | None = None,
        use_cffi: bool = False,
    ) -> tuple[int | None, Any, dict[str, str], str | None]:
        code, raw, hdrs, err = self.get(
            url,
            params=params,
            headers={"Accept": "application/json", **(headers or {})},
            timeout=timeout,
            use_cffi=use_cffi,
        )
        if err or code != 200:
            return code, None, hdrs, err or f"HTTP {code}"
        try:
            return code, json.loads(raw.decode("utf-8", "replace")), hdrs, None
        except (ValueError, TypeError) as exc:
            return code, None, hdrs, f"JSON invalide: {str(exc)[:80]}"

    def get_text(
        self,
        url: str,
        *,
        params: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
        timeout: float | None = None,
        use_cffi: bool = False,
    ) -> tuple[int | None, str, dict[str, str], str | None]:
        code, raw, hdrs, err = self.get(
            url, params=params, headers=headers, timeout=timeout, use_cffi=use_cffi
        )
        if err or code != 200:
            return code, "", hdrs, err or f"HTTP {code}"
        return code, raw.decode("utf-8", "replace"), hdrs, None

    def post_json(
        self,
        url: str,
        payload: dict[str, Any],
        *,
        headers: dict[str, str] | None = None,
        timeout: float | None = None,
    ) -> tuple[int | None, Any, str | None]:
        t = timeout or self.timeout
        merged = {**DEFAULT_HEADERS, "Content-Type": "application/json", **(headers or {})}
        try:
            r = self._session.post(url, json=payload, headers=merged, timeout=t)
            if r.status_code != 200:
                return r.status_code, None, f"HTTP {r.status_code}"
            return r.status_code, r.json(), None
        except Exception as exc:
            return None, None, f"{type(exc).__name__}: {str(exc)[:120]}"
