import os
import socket
import time

from .config import ssh_host_for
from .errors import SSHNotReadyError, TimeoutWaitingError, VblvmError
from . import vbox


def resolve_alias(vm: str) -> str:
    return ssh_host_for(vm)


def exec_ssh(alias: str, extra_args: list[str]) -> None:
    os.execvp("ssh", ["ssh", alias, *extra_args])


def ssh_config_port(alias: str, verbose: bool = False) -> int | None:
    try:
        result = vbox.run_external(["ssh", "-G", alias], verbose)
    except VblvmError:
        return None
    if result.returncode:
        return None
    for line in result.stdout.splitlines():
        parts = line.split(None, 1)
        if len(parts) == 2 and parts[0].lower() == "port":
            try:
                return int(parts[1])
            except ValueError:
                return None
    return None


def wait_ready(host: str, port: int, alias: str, timeout: int, verbose: bool) -> None:
    deadline = time.monotonic() + timeout
    tcp_ready = False
    while time.monotonic() < deadline and not tcp_ready:
        if verbose:
            print(f"TCP {host}:{port}", file=sys.stderr)
        try:
            with socket.create_connection((host, port), timeout=1):
                tcp_ready = True
        except OSError:
            time.sleep(min(0.4, max(0, deadline - time.monotonic())))
    if not tcp_ready:
        raise TimeoutWaitingError(f"timed out waiting for SSH port {host}:{port}")

    while time.monotonic() < deadline:
        if verbose:
            print(f"ssh {alias} true", file=sys.stderr)
        result = vbox.run_external(
            ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=2",
             "-o", "StrictHostKeyChecking=accept-new", alias, "true"], verbose
        )
        if result.returncode == 0:
            return
        time.sleep(min(0.5, max(0, deadline - time.monotonic())))
    raise SSHNotReadyError(f"timed out waiting for SSH on {alias}")
