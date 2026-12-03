import argparse
import json
import sys
import time
import traceback

from . import __version__
from .config import DEFAULT_START_TIMEOUT, DEFAULT_STOP_TIMEOUT, DEFAULT_UP_TIMEOUT, timeout_for
from .errors import SSHNotReadyError, TimeoutWaitingError, VblvmError
from .models import VMState, ensure_state
from . import ssh, vbox


def _progress(vm: str, state: str, started: float) -> None:
    if sys.stdout.isatty():
        elapsed = int(time.monotonic() - started)
        print(f"waiting for {vm} to {state}... {elapsed}s", end="\r", flush=True)


def _clear_progress() -> None:
    if sys.stdout.isatty():
        print("\033[2K", end="\r", flush=True)


def _wait_state(vm: str, target: VMState, timeout: int, verbose: bool) -> None:
    started = time.monotonic()
    while time.monotonic() - started < timeout:
        if vbox.vm_state(vbox.show_vm_info(vm, verbose)) == target:
            _clear_progress()
            return
        _progress(vm, target.value, started)
        time.sleep(0.2)
    _clear_progress()
    raise TimeoutWaitingError(f"timed out waiting for '{vm}' to reach {target.value}")


def _state(vm: str, verbose: bool) -> tuple[dict[str, str], VMState]:
    vbox.require_vm(vm, verbose)
    info = vbox.show_vm_info(vm, verbose)
    return info, vbox.vm_state(info)


def _list(args) -> None:
    rows = []
    for vm in vbox.list_vms(args.verbose):
        info = vbox.show_vm_info(vm, args.verbose)
        state = vbox.vm_state(info).value
        alias = ssh.resolve_alias(vm)
        forwarding = vbox.ssh_forward_port(info)
        rows.append({"name": vm, "state": state, "ssh_host": alias,
                     "ssh_port": forwarding[1] if forwarding else None})
    if args.running:
        rows = [row for row in rows if row["state"] == "running"]
    if args.json:
        print(json.dumps(rows, ensure_ascii=False))
        return
    headers = ["NAME", "STATE", "SSH"]
    display = [[row["name"], row["state"], row["ssh_host"] or "-"] for row in rows]
    widths = [max([len(headers[i]), *(len(row[i]) for row in display)]) for i in range(3)]
    print("  ".join(headers[i].ljust(widths[i]) for i in range(3)))
    for row in display:
        state = row[1]
        colors = {"running": "32", "paused": "33", "saved": "36",
                  "poweroff": "90", "aborted": "31"}
        state_cell = state.ljust(widths[1])
        if sys.stdout.isatty() and state in colors:
            state_cell = f"\033[{colors[state]}m{state_cell}\033[0m"
        print(f"{row[0].ljust(widths[0])}  {state_cell}  {row[2].ljust(widths[2])}")


def _status(args) -> None:
    info, state = _state(args.vm, args.verbose)
    if args.raw:
        sys.stdout.write(vbox.raw_vm_info(args.vm, args.verbose))
        return
    forwarding = vbox.ssh_forward_port(info)
    alias = ssh.resolve_alias(args.vm)
    pairs = [("name", args.vm), ("state", state.value),
             ("ssh", f"{alias}:{forwarding[1]}" if forwarding else "-"),
             ("memory", info.get("memory", "-")), ("cpus", info.get("cpus", "-")),
             ("network", info.get("nic1", "-")),
             ("ip", (forwarding[0] if forwarding else info.get("GuestIP", "-"))),
             ("config", info.get("CfgFile", "-")),
             ("date", info.get("RegisterDate", info.get("LastStateChange", "-")))]
    pairs.extend((f"disk {key}", value) for key, value in info.items()
                 if key.startswith(("SATA-", "IDE-")))
    for key, value in pairs:
        print(f"{key}: {value}")


def _start(vm: str, timeout: int, no_wait: bool, verbose: bool, announce: bool = True) -> None:
    _, current = _state(vm, verbose)
    ensure_state(vm, current, "start")
    vbox.run(["startvm", vm, "--type", "headless"], verbose)
    if not no_wait:
        _wait_state(vm, VMState.RUNNING, timeout, verbose)
    if announce:
        print(f"{vm} started")


def _stop(vm: str, timeout: int, force: bool, no_fallback: bool, no_wait: bool,
          verbose: bool, announce: bool = True) -> None:
    _, current = _state(vm, verbose)
    ensure_state(vm, current, "stop")
    if force:
        vbox.run(["controlvm", vm, "poweroff"], verbose)
        if announce:
            print(f"{vm} stopped")
        return
    vbox.run(["controlvm", vm, "acpipowerbutton"], verbose)
    if not no_wait:
        try:
            _wait_state(vm, VMState.POWEROFF, timeout, verbose)
        except TimeoutWaitingError:
            if no_fallback:
                raise
            print(f"VM did not shut down gracefully within {timeout}s, forcing poweroff.", file=sys.stderr)
            vbox.run(["controlvm", vm, "poweroff"], verbose)
    if announce:
        print(f"{vm} stopped")


def _dispatch(args) -> None:
    command = args.command
    if command == "list":
        _list(args)
    elif command == "status":
        _status(args)
    elif command == "start":
        _start(args.vm, args.timeout or timeout_for("default_start_timeout", DEFAULT_START_TIMEOUT),
               args.no_wait, args.verbose)
    elif command == "stop":
        _stop(args.vm, args.timeout or timeout_for("default_stop_timeout", DEFAULT_STOP_TIMEOUT),
              args.force, args.no_fallback, args.no_wait, args.verbose)
    elif command == "poweroff":
        _, current = _state(args.vm, args.verbose)
        ensure_state(args.vm, current, "poweroff")
        if not args.yes:
            if not sys.stdin.isatty():
                raise VblvmError("poweroff: refusing to run without confirmation in non-interactive mode; pass -y")
            if input(f"Power off {args.vm}? [y/N] ").strip().lower() not in {"y", "yes"}:
                return
        vbox.run(["controlvm", args.vm, "poweroff"], args.verbose)
        print(f"{args.vm} powered off")
    elif command in {"pause", "resume", "savestate"}:
        _, current = _state(args.vm, args.verbose)
        ensure_state(args.vm, current, command)
        vbox.run(["controlvm", args.vm, command], args.verbose)
        if command == "savestate":
            _wait_state(args.vm, VMState.SAVED, timeout_for("default_stop_timeout", DEFAULT_STOP_TIMEOUT), args.verbose)
        print(f"{args.vm} {'saved' if command == 'savestate' else command + 'd'}")
    elif command == "reboot":
        if args.hard:
            _, current = _state(args.vm, args.verbose)
            ensure_state(args.vm, current, "reboot")
            vbox.run(["controlvm", args.vm, "reset"], args.verbose)
            print(f"{args.vm} rebooted")
        else:
            timeout = args.timeout or timeout_for("default_stop_timeout", DEFAULT_STOP_TIMEOUT)
            _stop(args.vm, timeout, False, False, False, args.verbose, False)
            _start(args.vm, args.timeout or timeout_for("default_start_timeout", DEFAULT_START_TIMEOUT),
                   args.no_wait, args.verbose, False)
            print(f"{args.vm} rebooted")
    elif command == "ssh":
        ssh.exec_ssh(ssh.resolve_alias(args.vm), args.ssh_args)
    elif command == "up":
        info, current = _state(args.vm, args.verbose)
        allowed = {VMState.POWEROFF, VMState.SAVED, VMState.ABORTED, VMState.RUNNING}
        if current not in allowed:
            ensure_state(args.vm, current, "start")
        timeout = args.timeout or timeout_for("default_up_timeout", DEFAULT_UP_TIMEOUT)
        if current != VMState.RUNNING:
            _start(args.vm, timeout, False, args.verbose, False)
            info = vbox.show_vm_info(args.vm, args.verbose)
        forwarding = vbox.ssh_forward_port(info)
        if forwarding is None:
            raise SSHNotReadyError(f"no SSH port forwarding configured for {args.vm}; add a NAT rule like ssh,tcp,127.0.0.1,2222,,22")
        host, port = forwarding
        alias = ssh.resolve_alias(args.vm)
        configured_port = ssh.ssh_config_port(alias, args.verbose)
        if configured_port is not None and configured_port != port:
            print(f"Warning: SSH alias {alias} uses port {configured_port}, but VM forwarding uses port {port}.", file=sys.stderr)
        ssh.wait_ready(host, port, alias, timeout, args.verbose)
        ssh.exec_ssh(alias, [])


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="vblvm", description="Manage local VirtualBox VMs")
    parser.add_argument("-v", dest="verbose", action="store_true", help="show VBoxManage and SSH readiness commands")
    parser.add_argument("--version", "-V", action="version", version=f"vblvm {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("list", help="list virtual machines")
    p.add_argument("--running", action="store_true")
    p.add_argument("--json", action="store_true")
    p = sub.add_parser("status", help="show VM details")
    p.add_argument("vm"); p.add_argument("--raw", action="store_true")
    p = sub.add_parser("start", help="start a VM")
    p.add_argument("vm"); p.add_argument("--timeout", type=int); p.add_argument("--no-wait", action="store_true")
    p = sub.add_parser("stop", help="gracefully stop a VM")
    p.add_argument("vm"); p.add_argument("--force", action="store_true"); p.add_argument("--no-fallback", action="store_true")
    p.add_argument("--timeout", type=int); p.add_argument("--no-wait", action="store_true")
    p = sub.add_parser("poweroff", help="force power off a VM")
    p.add_argument("vm"); p.add_argument("-y", "--yes", action="store_true")
    p = sub.add_parser("reboot", help="reboot a VM")
    p.add_argument("vm"); p.add_argument("--hard", action="store_true"); p.add_argument("--timeout", type=int); p.add_argument("--no-wait", action="store_true")
    for name in ("pause", "resume", "savestate"):
        p = sub.add_parser(name, help=f"{name} a VM"); p.add_argument("vm")
    p = sub.add_parser("ssh", help="connect to a VM")
    p.add_argument("vm"); p.add_argument("ssh_args", nargs=argparse.REMAINDER)
    p = sub.add_parser("up", help="start a VM and connect over SSH")
    p.add_argument("vm"); p.add_argument("--timeout", type=int)
    return parser


def main() -> None:
    parser = _parser()
    raw_args = sys.argv[1:]
    command_index = 1 if raw_args and raw_args[0] == "-v" else 0
    if len(raw_args) > command_index and raw_args[command_index] == "ssh":
        ssh_args = raw_args[command_index + 1:]
        if len(ssh_args) > 1 and "--" not in ssh_args:
            print("vblvm: ssh: unexpected arguments after VM name; use '--' to pass them to ssh", file=sys.stderr)
            raise SystemExit(2)
    args = parser.parse_args()
    args.verbose = args.verbose
    try:
        _dispatch(args)
    except VblvmError as exc:
        print(f"vblvm: {exc}", file=sys.stderr)
        raise SystemExit(exc.exit_code)
    except Exception:
        traceback.print_exc(file=sys.stderr)
        raise SystemExit(1)
