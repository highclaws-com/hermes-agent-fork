"""Exact-value redaction of secrets that transited a server-side vault fill (browser_vault).

Re-exported by ``agent.redact``; moved out of it unchanged.
"""

from __future__ import annotations

import os
import threading

# ---------------------------------------------------------------------------
# Vault-value redaction registry (profile-scoped, bounded)
# ---------------------------------------------------------------------------
# Exact secret values that transited a server-side vault fill (browser_vault). Generic
# credential-shaped regexes cannot catch an arbitrary user password, so the fill path registers
# the exact bytes and every browser_* tool result (including browser_cdp Runtime.evaluate
# passthrough) is scrubbed against them before it can reach the model. Memory only: never
# persisted or logged. Keyed by profile home so a multiplex gateway never scrubs profile B's
# output with profile A's passwords (which would also confirm to B that the bytes exist), and
# bounded per profile: a fill-heavy session evicts its oldest entries rather than growing forever.
_VAULT_REDACTION_MAX_PER_PROFILE = 64
REDACTED_VAULT_VALUE = "«redacted-vault-secret»"
_VAULT_REDACTION_VALUES: dict = {}  # profile home → ordered {value: None}
_VAULT_REDACTION_LOCK = threading.Lock()


def vault_scope() -> str:
    from hermes_constants import get_hermes_home
    return str(get_hermes_home())


def register_vault_redaction_value(value) -> None:
    """Register an exact vault secret value for model-facing redaction.

    Called by the vault fill path BEFORE the injection happens, so no later browser tool result
    can echo the value back into model context. Also registers the form a text input normalizes
    it to (CR/LF stripped), since that is what the page holds.
    """
    if not isinstance(value, str) or not value:
        return
    normalized = value.replace("\r", "").replace("\n", "")
    with _VAULT_REDACTION_LOCK:
        bucket = _VAULT_REDACTION_VALUES.setdefault(vault_scope(), {})
        for v in (value, normalized):
            if v:
                bucket.pop(v, None)  # re-registering refreshes recency
                bucket[v] = None
        while len(bucket) > _VAULT_REDACTION_MAX_PER_PROFILE:
            del bucket[next(iter(bucket))]


def clear_vault_redaction_values() -> None:
    """Drop the current profile's registered values (profile teardown / explicit lock)."""
    with _VAULT_REDACTION_LOCK:
        _VAULT_REDACTION_VALUES.pop(vault_scope(), None)


def vault_values(scope: str) -> tuple[str, ...]:
    """The vault values registered for the profile home *scope*, longest first (a substring never
    shadows its superstring)."""
    with _VAULT_REDACTION_LOCK:
        bucket = _VAULT_REDACTION_VALUES.get(scope)
        return tuple(sorted(bucket, key=len, reverse=True)) if bucket else ()


# Sandbox fork: the password-manager credentials the console's Passwords tab writes into a profile
# .env are scrubbed as exact values too. Read from the profile's own .env file, cached by mtime,
# so a reload is picked up without a restart.
_PASSWORD_MANAGER_ENV_KEYS = ("BW_SESSION", "OP_SERVICE_ACCOUNT_TOKEN")
_PASSWORD_MANAGER_ENV_CACHE: dict = {}  # profile home → (mtime_ns, values)


def _password_manager_env_values(scope: str) -> tuple:
    path = os.path.join(scope, ".env")
    try:
        mtime = os.stat(path).st_mtime_ns
    except OSError:
        return ()
    cached = _PASSWORD_MANAGER_ENV_CACHE.get(scope)
    if cached and cached[0] == mtime:
        return cached[1]
    values = []
    try:
        with open(path, encoding="utf-8") as f:
            for line in f:
                name, _, value = line.partition("=")
                value = value.strip()
                if name in _PASSWORD_MANAGER_ENV_KEYS and value:
                    values.append(value)
    except OSError:
        return ()
    _PASSWORD_MANAGER_ENV_CACHE[scope] = (mtime, tuple(values))
    return tuple(values)


def redact_registered_vault_values(text: str) -> str:
    """Exact-substring scrub of every vault secret value registered for the current profile."""
    if not isinstance(text, str) or not text:
        return text
    scope = vault_scope()
    values = set(vault_values(scope)) | set(_password_manager_env_values(scope))
    for value in sorted(values, key=len, reverse=True):  # longest first: a substring never shadows its superstring
        if value in text:
            text = text.replace(value, REDACTED_VAULT_VALUE)
    return text
