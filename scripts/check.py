#!/usr/bin/env python3
import argparse
import re
import subprocess
import sys
import time
from pathlib import Path

from lab import guest


def read(*args):
    return guest(*args, capture=True).strip()


def require(condition, message):
    if not condition:
        raise ValueError(message)


def saved(path):
    try:
        return read("cat", path)
    except subprocess.CalledProcessError:
        raise ValueError(f"Файл {path} пока не читается") from None


def probe(run, timeout=12):
    job = run("queuectl", "submit")
    deadline = time.monotonic() + timeout
    while True:
        lines = run("queuectl", "receipt", job).splitlines()
        if lines:
            require(len(lines) == 1 and lines[0].endswith(" pong"),
                    f"Для {job} ожидалась одна квитанция pong, получено {lines}")
            return job, lines[0]
        require(time.monotonic() < deadline, f"У {job} за {timeout} с не появилась квитанция")
        time.sleep(.25)


HOME = Path("/home/ubuntu")
SEED = "/opt/practice/events.log"
URL = "http://127.0.0.1:8080/health"
QUEUE_STATE = Path("/var/lib/lab-queue")
LAB_DISK = "/mnt/linux-cli-lab-disk"


def note(filename):
    return saved(str(HOME / filename))


def digest(path):
    return read("sha256sum", path).split()[0]


def web_ready():
    try:
        response = read("curl", "-sS", "--max-time", "4", "-w", "\n%{http_code}", URL)
    except subprocess.CalledProcessError:
        raise ValueError(f"HTTP-сервис не ответил по адресу {URL}") from None
    body, _, status = response.rpartition("\n")
    require(status == "200" and body.rstrip("\n") == "ready",
            f"От /health ожидались HTTP 200 и строка ready, получено {response!r}")


def incident_value(n):
    return saved(str(QUEUE_STATE / f"incident-{n}"))


def receipt(job):
    lines = read("queuectl", "receipt", job).splitlines()
    require(len(lines) == 1 and lines[0].endswith(" pong"),
            f"Для {job} ожидалась одна квитанция pong")


def check(n):
    if n == 1:
        require(note("host.txt") == read("hostname"), "В ~/host.txt ожидается имя текущей VM")
    elif n == 2:
        require(digest(str(HOME / "work/events.log")) == digest(SEED),
                "Копия ~/work/events.log отличается от исходного журнала")
    elif n == 3:
        errors = read("grep", " ERROR ", SEED)
        require(note("work/errors.txt") == errors, "Нужны все строки ERROR в исходном порядке")
    elif n == 4:
        path = str(HOME / "work/private.log")
        require(read("stat", "-c", "%a %U", path) == "600 ubuntu",
                "У private.log должны быть права 600 и владелец ubuntu")
        require(digest(path) == digest(SEED), "В private.log нужна полная копия исходного журнала")
    elif n == 5:
        archive = str(HOME / "logs.tgz")
        require(read("tar", "-tzf", archive).removeprefix("./") == "events.log",
                "В ~/logs.tgz ожидается один файл events.log")
        require(read("tar", "-xOzf", archive) == saved(SEED), "Журнал внутри архива отличается от исходного")
        require(digest(str(HOME / "restore/events.log")) == digest(SEED),
                "Восстановленный журнал отличается от исходного")
    elif n == 6:
        sizes = read("find", "/opt/practice/cache", "-type", "f", "-printf", "%s %f\n")
        expected = max((int(size), name) for size, name in (line.split() for line in sizes.splitlines()))
        require(note("largest.txt").split() == [str(expected[0]), expected[1]],
                "В ~/largest.txt нужны размер в байтах и имя самого большого файла кэша")
    elif n == 7:
        require(note("shift.txt") == "ERROR upload timeout",
                "В ~/shift.txt нужны уровень и сообщение первой ошибки")
    elif n == 8:
        require("127.0.0.1:8080" in note("listener.txt"), "В ~/listener.txt нужна строка слушающего сокета")
        require("127.0.0.1:8080" in read("ss", "-ltn"), "На loopback отсутствует слушающий порт 8080")
        web_ready()
    elif n == 9:
        panes = read("sh", "-c", "tmux list-panes -a -F '#{session_name} #{pane_current_command}' 2>/dev/null || true")
        require("watch journalctl" in panes.splitlines(), "В сессии tmux watch должен работать journalctl")
    elif n == 10:
        job = note("sample.id")
        require(read("queuectl", "receipt", job).endswith(" pong"), f"У запроса {job} отсутствует ответ pong")
    elif n == 11:
        case = saved("/var/lib/lab-queue/incident-11")
        report = note("incident-11.txt")
        require(any(case in line and "404" in line and re.search(r"\d\d:\d\d:\d\d", line)
                    for line in report.splitlines()), f"В отчёте нужна строка события {case} с временем и HTTP 404")
        web_ready()
        return "контрольный GET /health вернул HTTP 200 и ready"
    elif n == 12:
        job = saved("/var/lib/lab-queue/incident-12")
        queued = read("queuectl", "queue", job).split()
        require(queued and queued[-1] == "pong", f"Исходный запрос {job} ещё не получил pong")
        require(f"{queued[0]} {job} pending" in note("incident-12.txt"),
                f"В отчёте нужна исходная строка pending для {job} с временем постановки")
        state = read("sh", "-c", "systemctl is-active lab-worker || true")
        require(state == "active", f"Обработчик сейчас {state}")
        key, result = probe(read)
        return f"контрольный запрос {key}, одна квитанция {result}"
    elif n == 13:
        incident_value(n)
        web_ready()
        try:
            guest("sudo", "-u", "www-data", "sh", "-c",
                  'test -r "$1" && ! test -w "$1"', "sh", "/srv/lab-web/health")
        except subprocess.CalledProcessError:
            raise ValueError("www-data должен читать /health без права записи") from None
        return "HTTP 200 и ready, у www-data есть доступ на чтение"
    elif n == 14:
        receipt(incident_value(n))
        require(read("systemctl", "is-active", "lab-worker") == "active",
                "Обработчик должен оставаться активным")
        key, _ = probe(read)
        return f"исходная заявка обработана, контрольная {key} получила pong"
    elif n == 15:
        before = int(incident_value(n))
        filesystem = read("findmnt", "-rn", "--mountpoint", LAB_DISK, "-o", "SOURCE,FSTYPE")
        require(filesystem.split() == ["linux-cli-lab", "tmpfs"],
                "Учебная файловая система должна оставаться смонтированной")
        used = int(read("df", "-B1", "--output=used", LAB_DISK).splitlines()[-1])
        require(before - used >= 15 * 1024 * 1024,
                "Нужно освободить 15 МиБ, занятых удалённым файлом")
        guest("sudo", "sh", "-c",
              'file=$(mktemp "$1/check.XXXXXX") || exit; trap \'rm -f -- "$file"\' EXIT; '
              'dd if=/dev/zero of="$file" bs=4096 count=1 status=none', "sh", LAB_DISK)
        return "место освобождено, запись на учебную файловую систему работает"
    elif n == 16:
        before, started = incident_value(n).splitlines()
        current = read("systemctl", "show", "-p", "InvocationID", "--value", "lab-worker")
        require(current and current != before and read("systemctl", "is-active", "lab-worker") == "active",
                "Нужен работающий обработчик с новым InvocationID")
        jobs = note("batch-16.ids").splitlines()
        require(len(jobs) == 20 and len(set(jobs)) == 20
                and all(re.fullmatch(r"[a-f0-9]{32}", job) for job in jobs),
                "В ~/batch-16.ids нужны 20 уникальных ID, по одному на строку")
        for job in jobs:
            row = read("queuectl", "queue", job).split()
            require(row and row[0] >= started, f"Заявка {job} старше текущей попытки")
            receipt(job)
        return "обработчик перезапущен, все 20 заявок получили по одной квитанции"
    elif n == 17:
        receipt(incident_value(n))
        web_ready()
        guest("/usr/local/bin/lab-advanced", "check-probe", str(HOME / "queue-health.sh"))
        return "исходная заявка обработана, скрипт различил работающую и остановившуюся обработку"
    return "условие выполнено"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Проверка заданий Linux CLI")
    numbers = range(1, 13)
    advanced = range(13, 18)
    parser.add_argument("number", choices=[str(i) for i in (*numbers, *advanced)] + ["all", "advanced"])
    selection = parser.parse_args().number
    failures = 0
    groups = {"all": numbers, "advanced": advanced}
    selected = groups[selection] if selection in groups else [int(selection)]
    for number in selected:
        try:
            print(f"PASS {number} — {check(number)}")
        except (ValueError, OSError, subprocess.CalledProcessError) as exc:
            print(f"FAIL {number} — {exc}")
            failures += 1
    sys.exit(int(bool(failures)))
