# vblvm

**English** | [Русский](#русский)

---

## English

**vblvm** (VirtualBox Linux Virtual Machine) is a lightweight command-line utility for managing local VirtualBox virtual machines on a Linux host. It provides a simple and convenient way to control your VM environments — start, stop, reboot, pause, save state, and jump into SSH — without memorizing `VBoxManage` incantations.

Pure Python, stdlib only. No dependencies.

### Features

- **`list`** — all VMs with their state and SSH alias; human-readable table or `--json` for scripts
- **`status`** — detailed view of one VM: state, RAM, CPU, network, disks, dates, SSH forwarding; `--raw` for raw `showvminfo`
- **`start` / `stop` / `poweroff`** — with state validation, graceful shutdown (ACPI) and automatic fallback to `poweroff` on timeout
- **`reboot`** — soft (stop + start) or `--hard` (reset)
- **`pause` / `resume` / `savestate`**
- **`ssh <vm> [-- args]`** — drops you into the VM via your `~/.ssh/config` alias (`execvp`, full TTY/signals, native exit code)
- **`up <vm>`** — one command to start the VM, wait until SSH is actually ready (TCP probe → real SSH handshake), and land in a shell
- **State machine** — refuses to `pause` a powered-off VM, `start` an already-running one, etc.
- **Fuzzy VM name suggestions** — `did you mean: vm-ubuntu-server-2604`
- **Semantic exit codes** — scripts can distinguish "not found" from "wrong state" from "timeout"
- **`-v`** — verbose mode; prints every `VBoxManage` command and every readiness probe to stderr
- **XDG-compliant config** — optional `~/.config/vblvm/config.toml` for timeouts and SSH overrides

### Requirements

- Linux host with **VirtualBox** installed (`VBoxManage` available in `PATH`)
- **Python ≥ 3.11**

### Installation

Install `pipx` first if it is not already available on your system. From the repository root, install `vblvm` with:

```bash
pipx install -e .
```

Check that the command is available:

```bash
vblvm --help
```

For development (run directly from the repo):

```bash
python -m vblvm list
```

### Quick start

```bash
vblvm list                          # see what you have
vblvm start vm-ubuntu-server-2604   # start a VM (waits until running)
vblvm status vm-ubuntu-server-2604  # check on it
vblvm ssh vm-ubuntu-server-2604     # jump in
vblvm up vm-ubuntu-server-2604      # or do it all in one go
```

### Commands

```
vblvm [-v] <command> [args...]
vblvm --version | -V

Commands:
  list       [--running] [--json]
  status     <vm> [--raw]
  start      <vm> [--timeout N] [--no-wait]
  stop       <vm> [--force] [--no-fallback] [--timeout N] [--no-wait]
  poweroff   <vm> [-y/--yes]
  reboot     <vm> [--hard] [--timeout N] [--no-wait]
  pause      <vm>
  resume     <vm>
  savestate  <vm>
  ssh        <vm> [-- <ssh args...>]
  up         <vm> [--timeout N]
```

#### `list`

Shows all VMs with their state and the SSH alias they resolve to. `--running` filters to running VMs only. `--json` emits a machine-readable array for scripts.

```
$ vblvm list
NAME                      STATE      SSH
vm-ubuntu-server-2604     running    vm-ubuntu-server-2604
vm-debian-test            poweroff   -
```

#### `status <vm>`

Detailed view of one VM: state, memory, CPU count, network type and IP, attached disks, dates. `--raw` prints the full `VBoxManage showvminfo --machinereadable` output.

#### `start <vm>`

Starts the VM headless and waits until it reaches `running`. `--no-wait` returns immediately after issuing the command. `--timeout N` overrides the default (60s).

#### `stop <vm>`

Sends an ACPI shutdown signal and waits for the VM to power off. If the guest does not shut down within the timeout (30s by default), `vblvm` falls back to a forced `poweroff`. `--no-fallback` disables this behavior, and `--force` skips ACPI entirely.

#### `poweroff <vm>`

Forced power-off (as if pulling the plug). Asks for `[y/N]` confirmation unless `-y/--yes` is passed. Refuses to run without `-y` in non-interactive mode (e.g. from cron or CI).

#### `reboot <vm>`

Soft reboot: ACPI shutdown, wait, then start again. `--hard` performs a hard reset via `controlvm reset` instead.

#### `pause` / `resume` / `savestate`

Exactly what they sound like. `savestate` saves the VM's running state to disk so you can resume from the same point later.

#### `ssh <vm> [-- args]`

Opens an SSH session to the VM using its alias in `~/.ssh/config`. Everything after `--` is passed through to `ssh`:

```bash
vblvm ssh vm-ubuntu-server-2604 -- ls -la /tmp
vblvm ssh vm-ubuntu-server-2604 -- -L 8080:localhost:80
```

#### `up <vm>`

The one-command flow: start (if not already running) → wait for SSH port → wait for SSH to actually accept connections → `ssh` into the VM. The readiness check is two-phase: first a fast TCP probe (~400 ms interval), then a real `ssh ... true` handshake (~500 ms interval). This avoids the classic race where the port is open but `sshd` is not yet ready.

### SSH setup

`vblvm` does not manage SSH keys or port forwarding — those are one-time manual steps. The only expectation is a matching `Host` entry in `~/.ssh/config`.

**1. Configure port forwarding in VirtualBox**

Forward a host port to the guest's SSH port (e.g. `2222 → 22`):

```bash
VBoxManage modifyvm "vm-ubuntu-server-2604" --natpf1 "ssh,tcp,127.0.0.1,2222,,22"
```

**2. Add a `Host` alias to `~/.ssh/config`**

By convention, **the VM name equals the SSH alias**:

```
Host vm-ubuntu-server-2604
    HostName 127.0.0.1
    User eugene
    Port 2222
    IdentityFile ~/.ssh/vm_key
    IdentitiesOnly yes
```

**3. (Optional) Set up key-based authentication**

```bash
ssh-keygen -t ed25519 -f ~/.ssh/vm_key -C "vblvm key"
ssh-copy-id -i ~/.ssh/vm_key.pub vm-ubuntu-server-2604
```

Now `vblvm ssh vm-ubuntu-server-2604` is equivalent to `ssh vm-ubuntu-server-2604`, with no password prompts.

If a VM's name does not match its SSH alias, override it in the config file (see below).

### Configuration

Optional. If present, read from `$XDG_CONFIG_HOME/vblvm/config.toml` (or `~/.config/vblvm/config.toml`). If absent, all defaults apply and nothing is written to disk.

```toml
# Timeouts in seconds
default_start_timeout = 60
default_stop_timeout  = 30
default_up_timeout    = 120

# SSH alias overrides for VMs whose name does not match the Host in ~/.ssh/config
[vms."My Weird VM Name"]
ssh_host = "vm-weird"
```

The `ssh_host` override only affects `ssh` and `up`; it does not change the VM name used with `VBoxManage`.

### Exit codes

| Code | Meaning                                     |
|------|---------------------------------------------|
| `0`  | Success                                     |
| `1`  | General error (unexpected)                  |
| `2`  | Invalid arguments                           |
| `3`  | VM not found                                |
| `4`  | Invalid state for this action               |
| `5`  | `VBoxManage` returned a non-zero exit code  |
| `6`  | Timeout waiting for a state transition      |
| `7`  | SSH not ready (no forwarding / sshd not up) |

```bash
if ! vblvm start vm-ubuntu-server-2604; then
  case $? in
    3) echo "VM does not exist" ;;
    4) echo "Already running or wrong state" ;;
    6) echo "Timed out waiting for boot" ;;
  esac
fi
```

### Verbose mode

Pass `-v` before the command to see exactly what `vblvm` is doing under the hood:

```bash
vblvm -v up vm-ubuntu-server-2604
```

Every `VBoxManage` invocation and every readiness probe is printed to **stderr**. stdout stays clean, so `vblvm -v list --json | jq` still works.

### Design principles

- **Single responsibility** — `vblvm` manages existing VMs, nothing more. No VM creation, no snapshots, no network editing.
- **Honest state machine** — every action validates the current state first; no silent no-ops.
- **Predictable for scripts** — semantic exit codes, `--json` output, `--no-wait`, `-y`.
- **Pleasant interactively** — progress line with elapsed seconds when stdout is a TTY, quiet otherwise.
- **Zero dependencies** — stdlib only. `pip install .` pulls in nothing extra.
- **Native SSH** — `ssh` is delegated to your system's `ssh` via `execvp`; your `~/.ssh/config`, keys, and agent are all honored.

### License

MIT

---

## Русский

**vblvm** (VirtualBox Linux Virtual Machine) — легковесная утилита командной строки для управления локальными виртуальными машинами VirtualBox на Linux-хосте. Даёт простой и удобный способ управлять своими VM — запускать, останавливать, перезагружать, ставить на паузу, сохранять состояние и заходить по SSH, — не запоминая заклинания `VBoxManage`.

Чистый Python, только стандартная библиотека. Без зависимостей.

### Возможности

- **`list`** — все VM с их состоянием и SSH-алиасом; человекочитаемая таблица или `--json` для скриптов
- **`status`** — подробная информация об одной VM: состояние, RAM, CPU, сеть, диски, даты, SSH-проброс; `--raw` для сырого вывода `showvminfo`
- **`start` / `stop` / `poweroff`** — с валидацией состояния, корректным завершением (ACPI) и автоматическим fallback в `poweroff` по таймауту
- **`reboot`** — мягкая перезагрузка (stop + start) или `--hard` (reset)
- **`pause` / `resume` / `savestate`**
- **`ssh <vm> [-- args]`** — заход в VM через алиас из `~/.ssh/config` (`execvp`, полноценный TTY/сигналы, нативный exit code)
- **`up <vm>`** — одна команда: старт VM, ожидание реальной готовности SSH (TCP-проба → настоящий SSH-хендшейк), заход в шелл
- **Стейт-машина** — не даёт `pause` выключенной VM, `start` уже запущенной и т.п.
- **Подсказки по именам** — `did you mean: vm-ubuntu-server-2604`
- **Семантические exit codes** — скрипты различают «не найдена», «неверное состояние», «таймаут»
- **`-v`** — verbose; печатает в stderr каждую команду `VBoxManage` и каждую попытку проверки готовности
- **XDG-конфиг** — опциональный `~/.config/vblvm/config.toml` для таймаутов и SSH-override'ов

### Требования

- Linux-хост с установленным **VirtualBox** (`VBoxManage` в `PATH`)
- **Python ≥ 3.11**

### Установка

Если `pipx` ещё не установлен, сначала установите его пакетным менеджером своего дистрибутива. Затем из корня репозитория выполните:

```bash
pipx install -e .
```

Проверьте, что команда доступна:

```bash
vblvm --help
```

Для разработки (запуск прямо из репозитория):

```bash
python -m vblvm list
```

### Быстрый старт

```bash
vblvm list                          # посмотреть, что есть
vblvm start vm-ubuntu-server-2604   # запустить VM (ждёт перехода в running)
vblvm status vm-ubuntu-server-2604  # проверить состояние
vblvm ssh vm-ubuntu-server-2604     # зайти внутрь
vblvm up vm-ubuntu-server-2604      # или всё одной командой
```

### Команды

```
vblvm [-v] <command> [args...]
vblvm --version | -V

Commands:
  list       [--running] [--json]
  status     <vm> [--raw]
  start      <vm> [--timeout N] [--no-wait]
  stop       <vm> [--force] [--no-fallback] [--timeout N] [--no-wait]
  poweroff   <vm> [-y/--yes]
  reboot     <vm> [--hard] [--timeout N] [--no-wait]
  pause      <vm>
  resume     <vm>
  savestate  <vm>
  ssh        <vm> [-- <ssh args...>]
  up         <vm> [--timeout N]
```

#### `list`

Показывает все VM с их состоянием и SSH-алиасом, к которому они резолвятся. `--running` — только запущенные. `--json` — машиночитаемый массив для скриптов.

```
$ vblvm list
NAME                      STATE      SSH
vm-ubuntu-server-2604     running    vm-ubuntu-server-2604
vm-debian-test            poweroff   -
```

#### `status <vm>`

Подробная информация об одной VM: состояние, память, число CPU, тип сети и IP, подключённые диски, даты. `--raw` печатает полный вывод `VBoxManage showvminfo --machinereadable`.

#### `start <vm>`

Запускает VM в headless-режиме и ждёт перехода в `running`. `--no-wait` — вернуться сразу после отправки команды. `--timeout N` переопределяет дефолт (60 с).

#### `stop <vm>`

Посылает ACPI-сигнал выключения и ждёт выключения VM. Если гость не выключился за таймаут (30 с по умолчанию), `vblvm` откатывается в принудительный `poweroff`. `--no-fallback` отключает это поведение, `--force` пропускает ACPI сразу.

#### `poweroff <vm>`

Принудительное выключение (как выдернуть провод). Спрашивает подтверждение `[y/N]`, если не передан `-y/--yes`. В неинтерактивном режиме (cron, CI) без `-y` отказывается работать.

#### `reboot <vm>`

Мягкая перезагрузка: ACPI-выключение, ожидание, запуск заново. `--hard` вместо этого делает жёсткий reset через `controlvm reset`.

#### `pause` / `resume` / `savestate`

Ровно то, что написано. `savestate` сохраняет состояние запущенной VM на диск, чтобы потом продолжить с того же места.

#### `ssh <vm> [-- args]`

Открывает SSH-сессию к VM по её алиасу в `~/.ssh/config`. Всё после `--` передаётся в `ssh`:

```bash
vblvm ssh vm-ubuntu-server-2604 -- ls -la /tmp
vblvm ssh vm-ubuntu-server-2604 -- -L 8080:localhost:80
```

#### `up <vm>`

Всё одной командой: старт (если ещё не запущена) → ожидание SSH-порта → ожидание реального приёма соединений → `ssh` в VM. Проверка готовности двухфазная: сначала быстрая TCP-проба (~400 мс интервал), затем настоящий хендшейк `ssh ... true` (~500 мс интервал). Это обходит классическую гонку, когда порт уже открыт, а `sshd` ещё не готов.

### Настройка SSH

`vblvm` не управляет SSH-ключами и пробросом портов — это разовые ручные шаги. Единственное ожидание — совпадающий `Host` в `~/.ssh/config`.

**1. Настройте проброс портов в VirtualBox**

Пробросьте хост-порт на SSH-порт гостя (например, `2222 → 22`):

```bash
VBoxManage modifyvm "vm-ubuntu-server-2604" --natpf1 "ssh,tcp,127.0.0.1,2222,,22"
```

**2. Добавьте `Host` в `~/.ssh/config`**

По конвенции **имя VM совпадает с SSH-алиасом**:

```
Host vm-ubuntu-server-2604
    HostName 127.0.0.1
    User eugene
    Port 2222
    IdentityFile ~/.ssh/vm_key
    IdentitiesOnly yes
```

**3. (Опционально) Настройте авторизацию по ключам**

```bash
ssh-keygen -t ed25519 -f ~/.ssh/vm_key -C "vblvm key"
ssh-copy-id -i ~/.ssh/vm_key.pub vm-ubuntu-server-2604
```

Теперь `vblvm ssh vm-ubuntu-server-2604` эквивалентно `ssh vm-ubuntu-server-2604`, без запроса пароля.

Если имя VM не совпадает с SSH-алиасом — переопределите его в конфиге (см. ниже).

### Конфигурация

Опциональна. Если файл есть — читается из `$XDG_CONFIG_HOME/vblvm/config.toml` (или `~/.config/vblvm/config.toml`). Если файла нет — работают дефолты, ничего на диск не пишется.

```toml
# Таймауты в секундах
default_start_timeout = 60
default_stop_timeout  = 30
default_up_timeout    = 120

# SSH-override для VM, чьё имя не совпадает с Host в ~/.ssh/config
[vms."My Weird VM Name"]
ssh_host = "vm-weird"
```

`ssh_host` влияет только на `ssh` и `up`, имя VM для `VBoxManage` не меняется.

### Exit codes

| Код | Значение                                          |
|-----|---------------------------------------------------|
| `0` | Успех                                             |
| `1` | Общая ошибка (непредвиденное)                     |
| `2` | Неверные аргументы                                |
| `3` | VM не найдена                                     |
| `4` | Неверное состояние для этого действия             |
| `5` | `VBoxManage` вернул ненулевой код                 |
| `6` | Таймаут ожидания перехода состояния               |
| `7` | SSH не готов (нет проброса / sshd не поднялся)    |

```bash
if ! vblvm start vm-ubuntu-server-2604; then
  case $? in
    3) echo "VM does not exist" ;;
    4) echo "Already running or wrong state" ;;
    6) echo "Timed out waiting for boot" ;;
  esac
fi
```

### Verbose-режим

Передайте `-v` до команды, чтобы видеть, что именно `vblvm` делает под капотом:

```bash
vblvm -v up vm-ubuntu-server-2604
```

Каждый вызов `VBoxManage` и каждая попытка проверки готовности печатаются в **stderr**. stdout остаётся чистым, так что `vblvm -v list --json | jq` продолжает работать.

### Принципы дизайна

- **Одна ответственность** — `vblvm` управляет существующими VM и ничем больше. Не создаёт VM, не делает снапшоты, не правит сеть.
- **Честная стейт-машина** — каждое действие сначала валидирует текущее состояние; никаких тихих no-op.
- **Предсказуемость для скриптов** — семантические exit codes, `--json`, `--no-wait`, `-y`.
- **Приятно в интерактиве** — строка прогресса с секундами, когда stdout — TTY, тишина в остальных случаях.
- **Ноль зависимостей** — только stdlib. `pip install .` не тянет ничего лишнего.
- **Нативный SSH** — `ssh` делегируется системному `ssh` через `execvp`; `~/.ssh/config`, ключи и агент — всё уважается.

### Лицензия

MIT
