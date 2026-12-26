"""Config-file support: check several gateways in one run.

Format is JSON (``.json``) or TOML (``.toml``, Python 3.11+ stdlib
``tomllib``). Example::

    {
      "defaults": {"timeout": 30, "retries": 1},
      "endpoints": [
        {"name": "prod", "base_url": "https://gw.example/v1",
         "models": ["auto"], "api_key_env": "PROD_KEY"},
        {"name": "local", "base_url": "http://localhost:11434/v1",
         "models": ["llama3"], "stream": true}
      ]
    }

API keys are never read from the config file: ``api_key_env`` names the
environment variable holding the key, so configs are safe to commit.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path


class ConfigError(ValueError):
    """Raised for any invalid config file; message is user-facing."""


@dataclass
class Endpoint:
    name: str
    base_url: str
    models: list[str] = field(default_factory=list)
    embedding_models: list[str] = field(default_factory=list)
    api_key_env: str = "OPENAI_API_KEY"
    timeout: float = 30.0
    retries: int = 0
    retry_delay: float = 1.0
    stream: bool = False
    check_catalog: bool = True


_ENDPOINT_KEYS = {"name", "base_url", "models", "embedding_models", "api_key_env",
                  "timeout", "retries", "retry_delay", "stream", "check_catalog"}
_DEFAULT_KEYS = _ENDPOINT_KEYS - {"name", "base_url"}


def _str_list(value, where):
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, list) or not all(isinstance(v, str) and v.strip() for v in value):
        raise ConfigError(f"{where}: expected a string or list of non-empty strings")
    out = []
    for v in value:
        for part in v.split(","):
            part = part.strip()
            if part and part not in out:
                out.append(part)
    return out


def _coerce(raw: dict, defaults: dict, index: int) -> Endpoint:
    where = f"endpoints[{index}]"
    if not isinstance(raw, dict):
        raise ConfigError(f"{where}: expected an object")
    if "api_key" in raw:
        raise ConfigError(
            f"{where}: 'api_key' is not allowed in config files (they get committed); "
            "use 'api_key_env' to name an environment variable instead")
    unknown = set(raw) - _ENDPOINT_KEYS
    if unknown:
        raise ConfigError(f"{where}: unknown key(s) {sorted(unknown)}; "
                          f"allowed: {sorted(_ENDPOINT_KEYS)}")
    merged = {**defaults, **raw}
    base_url = merged.get("base_url")
    if not isinstance(base_url, str) or not base_url.strip():
        raise ConfigError(f"{where}: 'base_url' is required (e.g. https://gw.example/v1)")
    name = merged.get("name") or f"endpoint-{index + 1}"
    if not isinstance(name, str) or not name.strip():
        raise ConfigError(f"{where}: 'name' must be a non-empty string")
    try:
        timeout = float(merged.get("timeout", 30.0))
        retries = int(merged.get("retries", 0))
        retry_delay = float(merged.get("retry_delay", 1.0))
    except (TypeError, ValueError):
        raise ConfigError(f"{where}: timeout/retries/retry_delay must be numbers") from None
    if timeout <= 0 or retries < 0 or retry_delay < 0:
        raise ConfigError(f"{where}: timeout must be > 0, retries/retry_delay >= 0")
    for flag in ("stream", "check_catalog"):
        if flag in merged and not isinstance(merged[flag], bool):
            raise ConfigError(f"{where}: '{flag}' must be true or false")
    api_key_env = merged.get("api_key_env", "OPENAI_API_KEY")
    if not isinstance(api_key_env, str) or not api_key_env.strip():
        raise ConfigError(f"{where}: 'api_key_env' must name an environment variable")
    return Endpoint(
        name=name.strip(), base_url=base_url.strip(),
        models=_str_list(merged.get("models", []), f"{where}.models"),
        embedding_models=_str_list(merged.get("embedding_models", []),
                                   f"{where}.embedding_models"),
        api_key_env=api_key_env.strip(), timeout=timeout, retries=retries,
        retry_delay=retry_delay, stream=bool(merged.get("stream", False)),
        check_catalog=bool(merged.get("check_catalog", True)))


def parse_config(data) -> list[Endpoint]:
    """Validate already-parsed config data -> list[Endpoint]. Pure, testable."""
    if not isinstance(data, dict):
        raise ConfigError("config root must be an object with an 'endpoints' list")
    unknown = set(data) - {"defaults", "endpoints"}
    if unknown:
        raise ConfigError(f"unknown top-level key(s) {sorted(unknown)}; "
                          "allowed: ['defaults', 'endpoints']")
    defaults = data.get("defaults", {})
    if not isinstance(defaults, dict):
        raise ConfigError("'defaults' must be an object")
    if "api_key" in defaults:
        raise ConfigError("'defaults': 'api_key' is not allowed; use 'api_key_env'")
    bad = set(defaults) - _DEFAULT_KEYS
    if bad:
        raise ConfigError(f"'defaults': unknown key(s) {sorted(bad)}; "
                          f"allowed: {sorted(_DEFAULT_KEYS)}")
    raw_endpoints = data.get("endpoints")
    if not isinstance(raw_endpoints, list) or not raw_endpoints:
        raise ConfigError("'endpoints' must be a non-empty list")
    endpoints = [_coerce(raw, defaults, i) for i, raw in enumerate(raw_endpoints)]
    names = [e.name for e in endpoints]
    dupes = sorted({n for n in names if names.count(n) > 1})
    if dupes:
        raise ConfigError(f"duplicate endpoint name(s) {dupes}; names must be unique "
                          "(they label checks in output)")
    return endpoints


def load_config(path) -> list[Endpoint]:
    """Load a .json or .toml config file -> list[Endpoint]."""
    p = Path(path)
    try:
        text = p.read_text(encoding="utf-8")
    except OSError as e:
        raise ConfigError(f"cannot read config {p}: {e.strerror or e}") from None
    suffix = p.suffix.lower()
    if suffix == ".json":
        try:
            data = json.loads(text)
        except json.JSONDecodeError as e:
            raise ConfigError(f"{p}: invalid JSON: {e}") from None
    elif suffix == ".toml":
        try:
            import tomllib
        except ModuleNotFoundError:
            raise ConfigError("TOML config needs Python 3.11+ (tomllib); "
                              "use a .json config on older Python") from None
        try:
            data = tomllib.loads(text)
        except Exception as e:
            raise ConfigError(f"{p}: invalid TOML: {e}") from None
    else:
        raise ConfigError(f"{p}: unsupported config extension {suffix!r}; use .json or .toml")
    return parse_config(data)
