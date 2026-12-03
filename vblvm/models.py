from enum import Enum

from .errors import InvalidStateError


class VMState(str, Enum):
    RUNNING = "running"
    PAUSED = "paused"
    SAVED = "saved"
    POWEROFF = "poweroff"
    ABORTED = "aborted"
    STARTING = "starting"
    STOPPING = "stopping"
    SAVING = "saving"
    RESTORING = "restoring"
    UNKNOWN = "unknown"


TRANSITIONS = {
    "start": {VMState.POWEROFF, VMState.SAVED, VMState.ABORTED},
    "stop": {VMState.RUNNING, VMState.PAUSED},
    "poweroff": {VMState.RUNNING, VMState.PAUSED, VMState.SAVED},
    "reboot": {VMState.RUNNING},
    "pause": {VMState.RUNNING},
    "resume": {VMState.PAUSED},
    "savestate": {VMState.RUNNING, VMState.PAUSED},
}


def ensure_state(vm: str, current: VMState, action: str) -> None:
    allowed = TRANSITIONS[action]
    if current not in allowed:
        expected = ", ".join(sorted(state.value for state in allowed))
        raise InvalidStateError(
            f"cannot {action} '{vm}': state is {current.value}, expected one of {expected}"
        )
