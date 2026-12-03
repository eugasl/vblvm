import os
import tomllib
from pathlib import Path

from .errors import VblvmError

DEFAULT_START_TIMEOUT = 60
DEFAULT_STOP_TIMEOUT = 30
DEFAULT_UP_TIMEOUT = 120


def _config_path() -> Path:
    root = os.environ.get("XDG_CONFIG_HOME")
    return (Path(root) if root else Path.home() / ".config") / "vblvm" / "config.toml"


def load_config() -> dict:
    path = _config_path()
    try:
        content = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return {}
    except OSError as exc:
        raise VblvmError(f"cannot read config {path}: {exc}") from exc
    try:
        data = tomllib.loads(content)
    except tomllib.TOMLDecodeError as exc:
        raise VblvmError(f"invalid TOML in {path}: {exc}") from exc
    return data


def timeout_for(key: str, default: int) -> int:
    value = load_config().get(key, default)
    if not isinstance(value, int) or isinstance(value, bool) or value <= 0:
        raise VblvmError(f"config {key} must be a positive integer")
    return value


def ssh_host_for(vm: str) -> str:
    entry = load_config().get("vms", {}).get(vm, {})
    host = entry.get("ssh_host") if isinstance(entry, dict) else None
    return host if isinstance(host, str) and host else vm
