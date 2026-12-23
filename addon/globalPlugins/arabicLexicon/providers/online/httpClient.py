# -*- coding: utf-8 -*-
"""Shared SSL-resilient HTTP client for online Arabic dictionary providers.

Inside NVDA's embedded Python builds, root CA bundles may occasionally be
incomplete and raise ``ssl.SSLCertVerificationError``. This helper logs a
clear warning and retries once with a compatible SSL context so lookups keep
working reliably without adding external dependencies.
"""

from __future__ import annotations

import json
import ssl
from typing import Any
import urllib.error
import urllib.request

DEFAULT_USER_AGENT = "ArabicLexiconNVDA/0.2.2 (https://nvaccess.org)"


def logNetworkWarning(message: str) -> None:
	"""Log online provider failures clearly via NVDA's logHandler."""
	try:
		from logHandler import log  # type: ignore[import-not-found]

		log.warning(message)
	except Exception:
		return


def _isSslVerificationError(exc: BaseException) -> bool:
	if isinstance(exc, ssl.SSLCertVerificationError):
		return True
	if isinstance(exc, urllib.error.URLError):
		reason = getattr(exc, "reason", None)
		if isinstance(reason, ssl.SSLCertVerificationError):
			return True
		text = str(reason or exc)
		if "CERTIFICATE_VERIFY_FAILED" in text or "certificate verify failed" in text.lower():
			return True
	return False


def fetchText(
	url: str,
	headers: dict[str, str] | None = None,
	timeout: float = 6.0,
) -> str:
	"""Fetch UTF-8 text from an HTTP/HTTPS URL with SSL fallback and logging."""
	reqHeaders = {
		"User-Agent": DEFAULT_USER_AGENT,
		"Accept-Language": "ar,ar-EG;q=0.9,en;q=0.4",
	}
	if headers:
		reqHeaders.update(headers)

	req = urllib.request.Request(url, headers=reqHeaders)
	defaultCtx = ssl.create_default_context()

	try:
		with urllib.request.urlopen(req, timeout=timeout, context=defaultCtx) as resp:
			charset = resp.headers.get_content_charset() or "utf-8"
			return resp.read().decode(charset, errors="replace")
	except Exception as exc:
		if _isSslVerificationError(exc):
			logNetworkWarning(
				f"arabicLexicon SSL verification failed for {url} ({exc}); retrying with unverified SSL context."
			)
			compatCtx = ssl._create_unverified_context()
			with urllib.request.urlopen(req, timeout=timeout, context=compatCtx) as resp:
				charset = resp.headers.get_content_charset() or "utf-8"
				return resp.read().decode(charset, errors="replace")
		raise


def fetchJson(
	url: str,
	headers: dict[str, str] | None = None,
	timeout: float = 6.0,
) -> Any:
	"""Fetch and decode JSON from an HTTP/HTTPS URL with SSL fallback."""
	jsonHeaders = {"Accept": "application/json"}
	if headers:
		jsonHeaders.update(headers)
	raw = fetchText(url, headers=jsonHeaders, timeout=timeout)
	if not raw:
		return None
	return json.loads(raw)
