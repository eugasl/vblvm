import difflib
import re
import subprocess
import sys

from .errors import VMNotFoundError, VblvmError, VBoxManageError
from .models import VMState

VM_RE = re.compile(r'^"(.*)"\s+\{[^}]+\}$')
INFO_RE = re.compile(r'^([^=]+)="(.*)"$')
FWD_RE = re.compile(r'^Forwarding\(\d+\)="(.*)"$')


def run(args: list[str], verbose: bool = False) -> subprocess.CompletedProcess:
    command = ["VBoxManage", *args]
    if verbose:
        print(" ".join(command), file=sys.stderr)
    try:
        result = subprocess.run(command, check=False, capture_output=True, text=True)
    except FileNotFoundError as exc:
        raise VblvmError("VBoxManage not found in PATH") from exc
    if result.returncode:
        detail = result.stderr.strip().splitlines()
        tail = detail[-1] if detail else "unknown error"
        raise VBoxManageError(f"VBoxManageError: {' '.join(command)}: {tail}")
    return result


def run_external(args: list[str], verbose: bool = False) -> subprocess.CompletedProcess:
    """Run a non-VBoxManage local command without raising on its exit status."""
    if verbose:
        print(" ".join(args), file=sys.stderr)
    try:
        return subprocess.run(args, check=False, capture_output=True, text=True)
    except FileNotFoundError as exc:
        raise VblvmError(f"{args[0]} not found in PATH") from exc


def list_vms(verbose: bool = False) -> list[str]:
    names = []
    for line in run(["list", "vms"], verbose).stdout.splitlines():
        match = VM_RE.match(line)
        if match:
            names.append(match.group(1))
    return names


def list_running(verbose: bool = False) -> list[str]:
    names = []
    for line in run(["list", "runningvms"], verbose).stdout.splitlines():
        match = VM_RE.match(line)
        if match:
            names.append(match.group(1))
    return names


def show_vm_info(vm: str, verbose: bool = False) -> dict[str, str]:
    result = run(["showvminfo", vm, "--machinereadable"], verbose)
    info = {}
    for line in result.stdout.splitlines():
        match = INFO_RE.match(line)
        if match:
            info[match.group(1)] = match.group(2).replace('\\"', '"').replace('\\\\', '\\')
    return info


def raw_vm_info(vm: str, verbose: bool = False) -> str:
    return run(["showvminfo", vm, "--machinereadable"], verbose).stdout


def vm_state(info: dict[str, str]) -> VMState:
    try:
        return VMState(info.get("VMState", "unknown").lower())
    except ValueError:
        return VMState.UNKNOWN


def require_vm(vm: str, verbose: bool = False) -> None:
    names = list_vms(verbose)
    if vm in names:
        return
    close = difflib.get_close_matches(vm, names, n=3, cutoff=0.7)
    message = f"VM '{vm}' not found."
    if close:
        message += "\nDid you mean:\n" + "\n".join(f"  {name}" for name in close)
    else:
        message += " See 'vblvm list'."
    raise VMNotFoundError(message)


def ssh_forward_port(info: dict[str, str]) -> tuple[str, int] | None:
    rules = []
    for key, value in info.items():
        if not key.startswith("Forwarding("):
            continue
        match = FWD_RE.match(f'{key}="{value}"')
        if not match:
            continue
        fields = match.group(1).split(",")
        if len(fields) != 6 or fields[1].lower() != "tcp":
            continue
        name, _, host_ip, host_port, _, guest_port = fields
        try:
            port = int(host_port.split("-")[0])
            guest = int(guest_port.split("-")[0])
        except ValueError:
            continue
        rules.append((name, host_ip or "127.0.0.1", port, guest))
    if not rules:
        return None
    chosen = next((r for r in rules if r[3] == 22), None)
    if chosen is None:
        chosen = next((r for r in rules if "ssh" in r[0].lower()), None)
    if chosen is None:
        return None
    return chosen[1], chosen[2]
