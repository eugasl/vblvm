# Промпт: реализация утилиты `vblvm`

## Роль и задача

Ты — Python-разработчик, которому нужно реализовать утилиту командной строки **`vblvm`** (VirtualBox Linux Virtual Machine) — lightweight-обёртку над `VBoxManage` для управления локальными VirtualBox VM на Linux-хосте.

Весь дизайн уже зафиксирован ниже. Твоя задача — **реализовать его в точности**, не добавляя фич сверх спеки и не меняя принятых решений. Если видишь противоречие или пробел — остановись и спроси, а не додумывай.

Стек: **Python `>=3.11`**, только stdlib. Никаких внешних зависимостей (`argparse`, `tomllib`, `subprocess`, `difflib`, `shutil`, `importlib.metadata`, `socket`, `os`, `sys`, `re`, `time`, `json`, `enum`, `dataclasses`).

---

## Что делает утилита

Управляет **уже созданными** локальными VM на Linux-хосте через `VBoxManage`:

- список VM и их состояний,
- запуск / остановка / перезагрузка / пауза / resume / savestate / poweroff,
- подробный статус одной VM,
- вход по SSH (через `~/.ssh/config`),
- `up` — старт + ожидание готовности SSH + заход одной командой.

**Чего НЕ делает:** не создаёт VM, не управляет снапшотами, сетью, пробросами портов; не работает с удалённым VirtualBox.

---

## CLI-поверхность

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

**Правила:**

- Ровно одна VM на команду (кроме `list`, `--version`). Мультивыбор не поддерживается.
- `-v` — глобальный, только до подкоманды (`vblvm -v start vm-...`). Печатает в **stderr** каждую команду `VBoxManage ...` и каждую попытку TCP/SSH в `up`. Не влияет на stdout и exit codes.
- `--version` / `-V` — печатает `vblvm <version>`, версия берётся из `importlib.metadata.version("vblvm")` с fallback `"dev"` при запуске из репо без установки.
- `-h/--help` — стандартный `argparse`, английский, exit 0.

---

## Поведение по командам

### `list`

- Источник имён: `VBoxManage list vms`.
- Состояние каждой: `VBoxManage showvminfo <vm> --machinereadable`, поле `VMState` (маппинг ниже).
- Колонки: `NAME`, `STATE`, `SSH` (алиас, если резолвится конвенцией/конфигом, иначе `-`).
- `--running` — фильтр по `running`.
- `--json` — массив объектов `{name, state, ssh_host, ssh_port}` в stdout, без выравнивания и ANSI.
- Выравнивание через `str.ljust` по максимальной ширине колонки. ANSI-цвета состояния только при `sys.stdout.isatty()`:
  - `running` — зелёный, `paused` — жёлтый, `saved` — голубой, `poweroff`/`aborted` — серый/красный.

### `status <vm>`

Человекочитаемые пары `ключ: значение`:

- name, state, ssh host:port (из конвенции/конфига + `Forwarding`),
- RAM (`memory` из `showvminfo`, МБ),
- CPU (`cpus`),
- сеть: тип (`nic1`), IP (`Forwarding` / `GuestIP` при наличии),
- диски: пути из `SATA-*` / `IDE-*` (все, что найдёт парсер),
- даты: `CfgFile`-путь, дата создания (`RegisterDate`/`LastStateChange` при наличии).

`--raw` — печатает полный вывод `showvminfo <vm> --machinereadable` как есть. JSON для `status` **не делаем**.

### `start <vm>`

1. `ensure_state(vm, allowed={poweroff, saved, aborted})`.
2. `VBoxManage startvm "<vm>" --type headless`.
3. Если `--no-wait` — вернуться сразу.
4. Иначе polling каждые ~200 мс `showvminfo` до `VMState == "running"`, таймаут `default_start_timeout` (60 с) или `--timeout N`. На таймауте — exit 6.
5. Печать `waiting for <vm> to start... Ns` в `\r` при `isatty()`, тишина в не-TTY, строка гасится перед финалом.
6. Успех: `<vm> started`.

### `stop <vm>`

1. `ensure_state(vm, allowed={running, paused})`.
2. Если `--force` — сразу `poweroff` (без ожидания, без вопросов, exit при успехе 0).
3. Иначе `VBoxManage controlvm "<vm>" acpipowerbutton`.
4. Если `--no-wait` — вернуться.
5. Иначе polling до `poweroff` с таймаутом `default_stop_timeout` (30 с) или `--timeout N`.
6. Если таймаут и **не** `--no-fallback` — выполнить `poweroff` без вопросов (пользователь сказал `stop`, fallback — часть контракта). Сообщить в stderr: `VM did not shut down gracefully within Ns, forcing poweroff.`
7. Если `--no-fallback` — вернуть exit 6 с сообщением.

### `poweroff <vm>`

1. `ensure_state(vm, allowed={running, paused, saved})`.
2. Если не `-y/--yes`:
   - если `stdin` не TTY — ошибка `poweroff: refusing to run without confirmation in non-interactive mode; pass -y` (exit 1, в stderr);
   - иначе спросить `Power off <vm>? [y/N] `, дефолт — нет. Ответ ≠ `y`/`yes` (регистронезависимо) → exit 0 без действий (пользователь передумал).
3. `VBoxManage controlvm "<vm>" poweroff`.

### `reboot <vm>`

- Soft по умолчанию: `stop` (полный цикл: ACPI + ожидание + fallback в poweroff) → `start` (полный цикл с ожиданием `running`). `--timeout` применяется к обеим фазам. `--no-wait` — вернуться после `startvm` без ожидания `running`.
- `--hard` — `VBoxManage controlvm "<vm>" reset`, без ожидания и подтверждений.

### `pause` / `resume` / `savestate`

- `pause`: `ensure_state(allowed={running})` → `controlvm pause`.
- `resume`: `ensure_state(allowed={paused})` → `controlvm resume`.
- `savestate`: `ensure_state(allowed={running, paused})` → `controlvm savestate`, затем polling до `saved` с тем же таймаутом, что `stop` (30 с).

### `ssh <vm> [-- <args...>]`

1. Резолв SSH-алиаса: конвенция (имя VM == `Host` в `~/.ssh/config`) или override из `[vms."<vm>"] ssh_host`.
2. `os.execvp("ssh", ["ssh", alias, *args_after_double_dash])` — заменяем процесс, не `subprocess`. Сигналы, TTY, exit code — нативно.
3. Если после имени VM есть аргументы без `--` — ошибка: `ssh: unexpected arguments after VM name; use '--' to pass them to ssh` (exit 2).
4. Не проверяем состояние (можно зайти в paused? — нет, но `ssh` сам скажет `connection refused`; не мешаем).

### `up <vm>`

1. `ensure_state(vm, allowed={poweroff, saved, aborted, running})`. Если уже `running` — пропустить `start`.
2. Если не `running`: `start` с ожиданием `running` (как в `start`).
3. Найти SSH-порт: парсим `Forwarding(*)` из `showvminfo --machinereadable` (см. парсер ниже). Если правил нет — ошибка `no SSH port forwarding configured for <vm>; add a NAT rule like ssh,tcp,127.0.0.1,2222,,22` (exit 7).
4. **Фаза 1:** `socket.create_connection((host, port), timeout=1)` каждые ~400 мс, пока не откроется.
5. **Фаза 2:** `ssh -o BatchMode=yes -o ConnectTimeout=2 -o StrictHostKeyChecking=accept-new <alias> true` до exit 0, интервал ~500 мс.
6. Общий таймаут: `default_up_timeout` (120 с) или `--timeout N`. На таймауте — exit 6 (если порт так и не открылся) или exit 7 (порт открыт, но SSH не ответил).
7. Если порт из `Forwarding` не совпадает с `Port` в ssh-алиасе (`ssh -G <alias>` — парсить) — предупредить в stderr, не блокировать.
8. После успеха — `os.execvp("ssh", ["ssh", alias])`.

---

## Внутренняя архитектура

```
vblvm/
├── __init__.py       # __version__ fallback "dev"
├── __main__.py       # python -m vblvm → cli.main()
├── cli.py            # argparse, dispatch, -v, -V, маппинг исключений в exit codes
├── vbox.py           # subprocess-обёртки + парсеры (list, showvminfo, Forwarding)
├── ssh.py            # resolve alias (convention + config), exec, wait_ready
├── config.py         # XDG load, tomllib, defaults
├── models.py         # VMState enum, TRANSITIONS, ensure_state()
└── errors.py         # кастомные исключения → exit codes
```

**Правила слоёв:**

- `vbox.py` — единственное место, где вызывается `subprocess.run`. Все команды — списком, без `shell=True`.
- `models.py` — единственное место, где описана стейт-машина.
- `errors.py` — единственное место, где описаны exit codes.
- `cli.py` — `try/except` вокруг dispatch, маппинг исключений в коды.

### `models.py`

```python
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
    # прочее из VMState маппится в UNKNOWN

TRANSITIONS = {
    "start":     {VMState.POWEROFF, VMState.SAVED, VMState.ABORTED},
    "stop":      {VMState.RUNNING, VMState.PAUSED},
    "poweroff":  {VMState.RUNNING, VMState.PAUSED, VMState.SAVED},
    "reboot":    {VMState.RUNNING},
    "pause":     {VMState.RUNNING},
    "resume":    {VMState.PAUSED},
    "savestate": {VMState.RUNNING, VMState.PAUSED},
}

def ensure_state(vm: str, current: VMState, action: str) -> None:
    """Raise InvalidStateError if action not allowed in current state."""
```

### `vbox.py` — ключевые функции

```python
def list_vms() -> list[str]:
    """VBoxManage list vms → имена (парсим 'name {uuid}')."""

def list_running() -> list[str]:
    """VBoxManage list runningvms → имена."""

def show_vm_info(vm: str) -> dict[str, str]:
    """VBoxManage showvminfo <vm> --machinereadable →
    dict из строк формата key="value". Значения без кавычек."""

def vm_state(info: dict[str, str]) -> VMState:
    """Поле VMState → VMState, неизвестное → UNKNOWN."""

def run(args: list[str], verbose: bool = False) -> subprocess.CompletedProcess:
    """Обёртка subprocess.run с check=False, capture_output=True, text=True.
    При verbose — print(' '.join(['VBoxManage'] + args), file=sys.stderr).
    При returncode != 0 — raise VBoxManageError."""
```

### Парсер `Forwarding`

```python
FWD_RE = re.compile(r'^Forwarding\(\d+\)="(.*)"$')

def ssh_forward_port(info: dict[str, str]) -> tuple[str, int] | None:
    """Приоритет: guestport == "22", иначе имя правила содержит 'ssh'.
    hostip пустой → "127.0.0.1". hostport с диапазоном "2222-2225" → 2222.
    None, если правил нет."""
```

Работает по уже распарсенному `info` из `show_vm_info` — не надо парсить сырой вывод второй раз.

### `config.py`

- Путь: `$XDG_CONFIG_HOME/vblvm/config.toml`, fallback `~/.config/vblvm/config.toml`.
- Нет файла → дефолты, **не создавать**.
- Дефолты:

  ```python
  DEFAULT_START_TIMEOUT = 60
  DEFAULT_STOP_TIMEOUT = 30
  DEFAULT_UP_TIMEOUT = 120
  ```

- Ключи в файле: `default_start_timeout`, `default_stop_timeout`, `default_up_timeout`, `[vms."<name>"] ssh_host = "..."`.
- Парсинг — `tomllib.loads`, ошибки TOML — понятное сообщение (exit 1).
- Функция `ssh_host_for(vm: str) -> str` — override из конфига, иначе `vm` (конвенция).

### `ssh.py`

```python
def resolve_alias(vm: str) -> str:
    """config.ssh_host_for(vm) — по сути."""

def exec_ssh(alias: str, extra_args: list[str]) -> NoReturn:
    """os.execvp('ssh', ['ssh', alias, *extra_args])."""

def wait_ready(host: str, port: int, alias: str,
               timeout: int, verbose: bool) -> None:
    """Фаза 1 TCP → фаза 2 ssh true. Прогресс при isatty().
    Raise TimeoutError(port/ssh) — cli маппит в 6/7."""
```

### `errors.py`

```python
class VblvmError(Exception): exit_code = 1
class VMNotFoundError(VblvmError): exit_code = 3
class InvalidStateError(VblvmError): exit_code = 4
class VBoxManageError(VblvmError): exit_code = 5
class TimeoutWaitingError(VblvmError): exit_code = 6
class SSHNotReadyError(VblvmError): exit_code = 7
```

`cli.main()` — `try/except VblvmError as e: print(e, file=sys.stderr); sys.exit(e.exit_code)`. Непредвиденное — `traceback` в stderr, exit 1.

---

## Поведение при ошибках и краевые случаи

- **VM не найдена** — `difflib.get_close_matches(vm, all_vms, n=3, cutoff=0.7)`. Если есть кандидаты:

  ```
  VM 'vm-ubuntu-server-2605' not found.
  Did you mean:
    vm-ubuntu-server-2604
  ```

  Если нет — `VM '<vm>' not found. See 'vblvm list'.`
  Всё в stderr, exit 3.

- **Неверное состояние** — `cannot <action> '<vm>': state is <current>, expected one of <allowed>` в stderr, exit 4.
- **`VBoxManage` упал** — stderr `VBoxManageError: <command>: <last stderr line>` с кодом 5.
- **Имена VM с пробелами** — везде списком в `subprocess.run`, никогда строкой.
- **VBoxManage не установлен** — при `run()` поймать `FileNotFoundError`, выдать `VBoxManage not found in PATH` (exit 1).
- **`stop` fallback** — печатать в stderr явно (`VM did not shut down gracefully within Ns, forcing poweroff.`), не молча.
- **Несколько SSH-правил** — берём первое по приоритету; опционально предупредить в `-v`-режиме.
- **`--no-wait` + состояние так и не изменилось** — это норма, exit 0. Пользователь сам зовёт `status`/`list`.
- **Concurrent changes** (кто-то снаружи запустил VM) — не паниковать, пере-читать состояние на следующем poll-е; `ensure_state` выполняется один раз в начале команды, дальше не перепроверяем.

---

## Оформление и установка

**`pyproject.toml`** (hatchling):

```toml
[build-system]
requires = ["hatchling"]
build-backend = "hatchling.build"

[project]
name = "vblvm"
version = "0.1.0"
description = "Lightweight utility for managing local VirtualBox VMs on Linux"
requires-python = ">=3.11"
dependencies = []

[project.scripts]
vblvm = "vblvm.cli:main"

[tool.hatch.build.targets.wheel]
packages = ["vblvm"]
```

Установка: `pipx install -e .`. Разработка: `python -m vblvm ...`.

---

## Сообщения и язык

- Весь UI (stdout, stderr, `--help`, ошибки) — **английский**.
- Докстринги и комментарии в коде — **английский**.
- Формат ошибок — `vblvm: <short error>` (нижний регистр, без точки в конце для односложных; многострочные — как в примере «did you mean»).
- Формат успеха — `<vm> <action>ed` (например `vm-ubuntu-server-2604 started`), одна строка в stdout.
- Прогресс при `isatty()` — `waiting for <vm> to <state>... Ns`, обновляется `\r`, гасится перед финалом.

---

## Порядок реализации (вертикальный срез)

1. **`errors.py` + `models.py`** — фундамент. Без них ничего не пишется.
2. **`vbox.py`** (парсеры + обёртки) + **`cli.py`** с `list` и `status` — первое, что можно запустить и проверить на реальных VM.
3. **`start` / `stop` / `poweroff` / `pause` / `resume` / `savestate`** — почти механически, стейт-машина уже есть.
4. **`config.py` + `ssh.py`** → `ssh` / `up` / `reboot` — самая содержательная часть (гибридное ожидание).
5. **`-v` / `-V` / `--json`** + полировка сообщений и `--help`.

---

## Критерии готовности v1

- Все команды из CLI-поверхности работают на реальном Linux-хосте с VirtualBox.
- `vblvm list` показывает состояния всех VM, `--json` парсится `jq`.
- `vblvm up vm-...` одной командой поднимает VM и заводит в шелл; при отсутствии SSH-проброса — понятная ошибка (exit 7).
- `vblvm stop` корректно откатывается в `poweroff` по таймауту, `--no-fallback` — нет.
- Все exit codes соответствуют таблице; скрипт `vblvm start vm-x || case $? in 3) ... esac` работает.
- Нет внешних зависимостей: `pip install .` ставит только сам пакет.
- `pipx install -e .` → `vblvm` в `PATH`.

**Тестов не пишем** (зафиксировано). Если по ходу поймёшь, что парсер `Forwarding` или стейт-машина ведут себя не так — вернись и перечитай спеку, а не додумывай.

---

Начинай с шага 1 и показывай код по модулям по мере готовности, а не всё разом. При неясностях — спрашивай, а не угадывай.