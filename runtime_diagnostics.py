"""Small, read-only production probes and bounded private error notifications."""

import asyncio
from collections import OrderedDict, deque
from datetime import datetime, timedelta, timezone
from hashlib import blake2s
import logging
import os
from pathlib import Path, PurePosixPath
import re
import time

from aiogram.exceptions import TelegramAPIError
from aiogram.types import BufferedInputFile

MEMORY_LOG = logging.getLogger("runtime.memory")
ERROR_LOG = logging.getLogger("runtime.errors")
_PROJECT_DIR = Path(__file__).resolve().parent
_ERROR_MSK = timezone(timedelta(hours=3))
_TOKEN_TEXT = re.compile(r'(?<![\w])\d{5,}:[A-Za-z0-9_-]{16,}')
_URL_TEXT = re.compile(r'\b\w[\w+.-]*://[^\s<>"\']+', re.I)
_PRIVATE_TEXT = re.compile(r'\b(?:init[\s_-]?data|authorization|(?:set-)?cookie|password|secret|token|api[\s_-]?key|access[\s_-]?token|refresh[\s_-]?token)\b', re.I)


def _read(path):
    try:
        return path.read_text(encoding="utf-8")
    except (OSError, UnicodeError):
        return ""


def _number(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _size(path):
    try:
        return path.stat().st_size
    except FileNotFoundError:
        return 0
    except OSError:
        return None


def _windows_memory():
    # PrivateUsage is commit, not resident anonymous pages; expose separately.
    import ctypes
    from ctypes import wintypes

    class Counters(ctypes.Structure):
        _fields_ = [("cb", wintypes.DWORD), ("page_faults", wintypes.DWORD)] + [
            (name, ctypes.c_size_t) for name in (
                "peak_working", "working", "peak_paged", "paged",
                "peak_nonpaged", "nonpaged", "pagefile", "peak_pagefile", "private")
        ]

    try:
        self_handle = ctypes.windll.kernel32.GetCurrentProcess
        self_handle.argtypes = []
        self_handle.restype = wintypes.HANDLE
        get_info = ctypes.windll.psapi.GetProcessMemoryInfo
        get_info.argtypes = [wintypes.HANDLE, ctypes.POINTER(Counters), wintypes.DWORD]
        get_info.restype = wintypes.BOOL
        counters = Counters()
        counters.cb = ctypes.sizeof(counters)
        if get_info(self_handle(), ctypes.byref(counters), counters.cb):
            return dict(rss=counters.working, private_commit=counters.private)
    except (AttributeError, OSError):
        pass
    return {}


def _fields(text, *, proc=False):
    result = {}
    for line in text.splitlines():
        parts = line.split()
        if len(parts) >= 2 and (number := _number(parts[1])) is not None:
            result[parts[0].rstrip(":")] = number * (1024 if proc else 1)
    return result


def _cgroup_memory(proc, root):
    for line in _read(proc / "cgroup").splitlines():
        parts = line.split(":", 2)
        if len(parts) != 3:
            continue
        hierarchy, controllers, member = parts
        path = PurePosixPath(member)
        if not path.is_absolute() or ".." in path.parts:
            continue
        if hierarchy == "0" and not controllers:
            base, version = root, 2
        elif "memory" in controllers.split(","):
            base, version = root / "memory", 1
        else:
            continue
        nested = base.joinpath(*path.parts[1:])
        if _read(nested / "memory.stat"):
            return nested, version
        if nested != base and _read(base / "memory.stat"):
            # A delegated mount can present the process's cgroup as its root.
            if str(os.getpid()) in _read(base / "cgroup.procs").split():
                return base, version
    return None, None


class MemoryProbe:
    def __init__(self, proc=Path("/proc/self"), cgroup=Path("/sys/fs/cgroup"), *, database=None):
        self.proc = proc
        self.cgroup, self.version = _cgroup_memory(proc, cgroup)
        self.database = Path(database) if database is not None else None
        self.started = time.monotonic()
        self.initial = {}
        self.peaks = {}

    def sample(self):
        status = _fields(_read(self.proc / "status"), proc=True)
        result = dict(rss=status.get("VmRSS"), rss_anon=status.get("RssAnon"))
        if result["rss"] is None and os.name == "nt" and self.proc == Path("/proc/self"):
            result.update(_windows_memory())
        if self.database is not None:
            result.update(db_size=_size(self.database),
                          db_wal_size=_size(self.database.with_name(self.database.name + "-wal")))
        if self.cgroup is None:
            return result
        base = self.cgroup
        stats = _fields(_read(base / "memory.stat"))
        if self.version == 2:
            result.update(cg_anon=stats.get("anon"), cg_file=stats.get("file"),
                          cg_shmem=stats.get("shmem"), cg_file_inactive=stats.get("inactive_file"),
                          cg_file_dirty=stats.get("file_dirty"),
                          cg_current=_number(_read(base / "memory.current").strip()),
                          cg_limit=_number(_read(base / "memory.max").strip()))
        else:
            limit = _number(_read(base / "memory.limit_in_bytes").strip())
            result.update(cg_anon=stats.get("total_rss", stats.get("rss")),
                          cg_file=stats.get("total_cache", stats.get("cache")),
                          cg_shmem=stats.get("total_shmem", stats.get("shmem")),
                          cg_file_inactive=stats.get("total_inactive_file", stats.get("inactive_file")),
                          cg_file_dirty=stats.get("total_dirty", stats.get("dirty")),
                          cg_current=_number(_read(base / "memory.usage_in_bytes").strip()),
                          cg_limit=limit if limit is not None and limit < (1 << 60) else None)
        events = _fields(_read(base / ("memory.events" if self.version == 2 else "memory.oom_control")))
        if result["cg_current"] is not None and result["cg_file_inactive"] is not None:
            result["cg_working_estimate"] = max(0, result["cg_current"] - result["cg_file_inactive"])
        result.update(cg_oom=events.get("oom"), cg_oom_kill=events.get("oom_kill"),
                      cg_limit_events=events.get("max"))
        return result

    def capture(self):
        values = self.sample()
        for key in ("rss", "rss_anon", "private_commit", "cg_current", "cg_anon", "cg_file",
                    "db_size", "db_wal_size"):
            if (value := values.get(key)) is not None:
                self.initial.setdefault(key, value)
                self.peaks[key] = max(value, self.peaks.get(key, value))
        return values

    def telegram_summary(self):
        values = self.capture()
        minutes, seconds = divmod(int(time.monotonic() - self.started), 60)
        lines = ["📊 Память Гнида-бота", f"После запуска: {minutes} мин {seconds} с"]
        scale = 1024 * 1024

        def metric(key, label, *, peak=False):
            value = values.get(key)
            if value is None:
                return
            line = f"{label}: {value / scale:.1f} МиБ"
            if key in self.initial:
                line += f" ({(value - self.initial[key]) / scale:+.1f} со старта)"
            if peak:
                line += f" · пик по замерам {self.peaks[key] / scale:.1f}"
            lines.append(line)

        metric("rss", "Процесс Python (RSS)", peak=True)
        metric("rss_anon", "Анонимная память Python")
        metric("private_commit", "Частная выделенная память Python (Windows)")
        metric("cg_current", "Всего в контейнере", peak=True)
        metric("cg_anon", "Анонимная память контейнера")
        metric("cg_file", "Память файлов контейнера (включая кэш)")
        metric("cg_file_inactive", "Неактивная файловая память")
        metric("cg_shmem", "tmpfs / общая память (входит в файловую)")
        metric("cg_file_dirty", "Не записанные на диск файловые страницы")
        metric("cg_working_estimate", "Контейнер без неактивных файловых страниц (оценка)")
        metric("cg_limit", "Лимит контейнера")
        if (hits := values.get("cg_limit_events")) is not None:
            lines.append(f"Попыток выделения памяти на границе лимита: {hits}")
        if (kills := values.get("cg_oom_kill")) is not None:
            lines.append(f"Завершений из-за нехватки памяти (OOM): {kills}")
        if len(lines) == 2:
            lines.append("Хостинг не открыл системные счётчики памяти.")
        elif values.get("cg_current") is None and values.get("private_commit") is None:
            lines.append("Общий счётчик контейнера недоступен.")
        metric("db_size", "Файл SQLite на диске")
        metric("db_wal_size", "Журнал SQLite WAL на диске")
        lines.append(f"Задач asyncio: {len(asyncio.all_tasks())}")
        return "\n".join(lines)

    def log(self, stage):
        fields = []
        for name, value in self.capture().items():
            if value is None:
                continue
            if name in ("cg_oom", "cg_oom_kill", "cg_limit_events"):
                fields.append(f"{name}={value}")
            else:
                fields.append(f"{name}_mib={value / (1024 * 1024):.1f}")
        MEMORY_LOG.info("MEMORY stage=%s pid=%d uptime_sec=%d tasks=%d %s", stage, os.getpid(),
                        time.monotonic() - self.started, len(asyncio.all_tasks()),
                        " ".join(fields) if fields else "memory_counters=unavailable")

    async def run(self, interval):
        # Sample early enough to catch warm-up/catch-up steps in the first minute.
        last = 0
        for second in (10, 30):
            if second >= interval:
                break
            await asyncio.sleep(second - last)
            self.log("warmup")
            last = second
        await asyncio.sleep(interval - last)
        while True:
            self.log("periodic")
            await asyncio.sleep(interval)


def memory_log_interval(raw):
    interval = _number(raw or "60")
    if interval == 0 or interval is not None and 10 <= interval <= 3600:
        return interval
    MEMORY_LOG.warning("Invalid MEMORY_LOG_INTERVAL_SECONDS; using 60")
    return 60


def _error_frames(error):
    """Collect bounded frame labels without storing source lines or local values."""
    head, tail, total = [], deque(maxlen=28), 0
    origin = None
    frame = error.__traceback__
    while frame is not None:
        code = frame.tb_frame.f_code
        path = Path(code.co_filename)
        label = path.name
        if path.is_absolute() and path.is_relative_to(_PROJECT_DIR):
            relative = path.relative_to(_PROJECT_DIR)
            if not {'.venv', 'venv', 'site-packages'}.intersection(relative.parts):
                label = relative.as_posix()
                if code.co_name.isidentifier():
                    origin = code.co_name
        info = f'{label[:180]}:{frame.tb_lineno} · {code.co_name[:100]}'
        if total < 8:
            head.append(info)
        tail.append(info)
        total += 1
        frame = frame.tb_next
    if total <= len(tail):
        visible = list(tail)
    elif total <= len(head) + len(tail):
        visible = head[:total - len(tail)] + list(tail)
    else:
        visible = head + [f'… пропущено кадров: {total - len(head) - len(tail)} …'] + list(tail)
    return visible, list(tail)[-4:], origin


def _error_detail(error, bot_token):
    # Arbitrary exception text can contain update bodies, DB rows, or raw user input.
    # Relay only an API description or a system error reason, never the method payload.
    if isinstance(error, TelegramAPIError):
        operation = type(error.method).__name__
        detail = error.message
        lines = [f'Метод Telegram: {operation}']
        label = 'Ответ Telegram'
    elif isinstance(error, OSError) and isinstance(error.strerror, str):
        detail, lines, label = error.strerror, [], 'Системная причина'
    elif isinstance(error, ConnectionResetError):
        return ['Причина: соединение было сброшено.']
    else:
        return ['Текст ошибки не приложен: в нём могут быть данные запроса.']
    if isinstance(detail, str) and detail:
        if len(detail) > 4096:
            detail = '[скрыто: слишком длинный ответ]'
        elif _PRIVATE_TEXT.search(detail):
            detail = '[скрыто: возможны секреты или данные авторизации]'
        else:
            if isinstance(bot_token, str) and bot_token:
                detail = detail.replace(bot_token, '[скрыто]')
            detail = _TOKEN_TEXT.sub('[скрыто]', detail)
            detail = _URL_TEXT.sub('[ссылка скрыта]', detail)
            detail = ' '.join(detail.split())[:1000]
        lines.append(f'{label}: {detail}')
    return lines


class ErrorNotifier:
    """Queue bounded, redacted reports; do not retain updates or traceback objects."""

    def __init__(self, bot, owner_id, *, enabled=True, clock=time.monotonic):
        self.bot = bot
        self.owner_id = owner_id
        self.enabled = enabled
        self.clock = clock
        self.queue = asyncio.Queue(maxsize=8)
        self.recent = OrderedDict()
        self.next_send = 0
        self.suppressed = 0

    def report(self, source, error):
        frames, signature, origin = _error_frames(error)
        error_type = type(error).__name__
        # Same IDs as the log-only notices: fingerprint the last four basename labels.
        basename_labels = [entry.rsplit('/', 1)[-1] for entry in signature]
        key = blake2s("\n".join((source, error_type, *basename_labels)).encode(), digest_size=5).hexdigest()
        ERROR_LOG.error("Unhandled error [%s] %s", key, source,
                        exc_info=(type(error), error, error.__traceback__))
        if not self.enabled:
            return
        now = self.clock()
        if self.recent.get(key, float("-inf")) + 900 > now or self.queue.full():
            self.suppressed += 1
            return
        self.recent[key] = now
        self.recent.move_to_end(key)
        if len(self.recent) > 128:
            self.recent.popitem(last=False)
        stamp = datetime.now(_ERROR_MSK).strftime('%d.%m.%Y %H:%M:%S МСК')
        name = re.sub(r'[^a-zA-Z0-9_-]', '_', origin or error_type)[:48]
        caption = f'⚠️ Ошибка бота: {name}.txt\n{error_type} · {key}'
        token = getattr(self.bot, 'token', None)
        lines = [f'Ошибка Гнида-бота · {key}', f'Время: {stamp}', f'Источник: {source[:200]}',
                 f'Тип: {error_type}', *_error_detail(error, token), '', 'Стек вызовов:', *(frames or ['(недоступен)'])]
        seen = {id(error)}
        previous = error
        for _ in range(2):
            cause = previous.__cause__ or (None if previous.__suppress_context__ else previous.__context__)
            if cause is None or id(cause) in seen:
                break
            seen.add(id(cause))
            cause_frames, _, _ = _error_frames(cause)
            lines.extend(('', f'Связанная ошибка: {type(cause).__name__}', *_error_detail(cause, token), *cause_frames))
            previous = cause
        self.queue.put_nowait((f'{name}.txt', caption, '\n'.join(lines)))

    async def run(self):
        while True:
            name, caption, text = await self.queue.get()
            try:
                delay = self.next_send - self.clock()
                if delay > 0:
                    await asyncio.sleep(delay)
                self.next_send = self.clock() + 60
                if self.suppressed:
                    text += f"\nПовторных/лишних уведомлений пропущено: {self.suppressed}."
                    self.suppressed = 0
                document = BufferedInputFile(text.encode('utf-8', errors='replace'), filename=name)
                await asyncio.wait_for(self.bot.send_document(self.owner_id, document, caption=caption, parse_mode=None), timeout=10)
            except Exception as error:
                # A blocked DM or broken Telegram connection must not recurse.
                ERROR_LOG.warning("Private error notification not delivered (%s)", type(error).__name__)
            finally:
                self.queue.task_done()
