class VblvmError(Exception):
    exit_code = 1


class VMNotFoundError(VblvmError):
    exit_code = 3


class InvalidStateError(VblvmError):
    exit_code = 4


class VBoxManageError(VblvmError):
    exit_code = 5


class TimeoutWaitingError(VblvmError):
    exit_code = 6


class SSHNotReadyError(VblvmError):
    exit_code = 7
