#!/usr/bin/env python3
import json
import os
import re
import secrets
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STATE = ROOT / ".linux-cli-lab"


def call(*args, capture=False):
    return subprocess.run(args, check=True, text=True,
                          stdout=subprocess.PIPE if capture else None).stdout


def name():
    value = (STATE / "instance").read_text().strip()
    if not re.fullmatch(r"linuxlab-[0-9a-f]{16}", value):
        raise ValueError("Недействительное имя учебной VM")
    return value


def guest(*args, capture=False):
    return call("multipass", "exec", name(), "--", *args, capture=capture)


def machines():
    return {x["name"]: x for x in json.loads(call("multipass", "list", "--format", "json",
                                                  capture=True))["list"]}


def build():
    inventory = machines()
    STATE.mkdir(mode=0o700, exist_ok=True)
    marker = STATE / "instance"
    if not marker.exists():
        with marker.open("x") as f:
            f.write("linuxlab-" + secrets.token_hex(8))
    vm = name()
    if vm not in inventory:
        call("multipass", "launch", "24.04", "--name", vm, "--memory", "1G", "--disk", "5G")
    elif inventory[vm]["state"] != "Running":
        call("multipass", "start", vm)
    key = STATE / "key"
    if not key.exists():
        call("ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", str(key))
    for filename in ("queuectl", "lab-worker.service", "lab-web.service", "events.log",
                     "install.sh", "advanced.sh"):
        call("multipass", "transfer", str(ROOT / "guest" / filename), vm + ":/tmp/" + filename)
    call("multipass", "transfer", str(STATE / "key.pub"), vm + ":/tmp/lab.pub")
    guest("sudo", "sh", "/tmp/install.sh")
    print("Стенд готов.")


def reset():
    if not STATE.exists():
        return
    if (STATE / "instance").exists():
        vm = name()
        if vm in machines():
            call("multipass", "delete", "--purge", vm)
    for file in ("key", "key.pub", "known_hosts", "known_hosts.old", "instance"):
        (STATE / file).unlink(missing_ok=True)
    STATE.rmdir()


def incident(number):
    if number == "11":
        case = secrets.token_hex(4)
        guest("sudo", "rm", "-f", "/srv/lab-web/health")
        url = "http://127.0.0.1:8080/health?case=" + case
        status = guest("curl", "-sS", "--max-time", "5", "-o", "/dev/null",
                       "-w", "%{http_code}", url, capture=True).strip()
        if status != "404":
            raise ValueError(f"Ожидался HTTP 404 при подготовке инцидента, получен {status}")
        guest("sudo", "sh", "-c", 'echo "$1" > /var/lib/lab-queue/incident-11', "sh", case)
        print(f"Мониторинг: проверка /health не прошла. Номер события {case}.")
    elif number == "12":
        guest("sudo", "systemctl", "stop", "lab-worker")
        mode = secrets.choice(["pause", "serve"])
        guest("sudo", "sh", "-c", 'echo "$1" > /etc/lab-queue/mode', "sh", mode)
        if mode == "pause":
            guest("sudo", "systemctl", "start", "lab-worker")
        job = guest("queuectl", "submit", capture=True).strip()
        guest("sudo", "sh", "-c", 'echo "$1" > /var/lib/lab-queue/incident-12', "sh", job)
        print("Дежурному: запрос принят, ответа нет.")
    elif number in {"13", "14", "15", "16", "17"}:
        guest("sudo", "/usr/local/bin/lab-advanced", number)
    else:
        raise ValueError("Доступные инциденты: 11–17")


def main():
    args = sys.argv[1:]
    if args == ["build"]:
        build()
    elif args == ["reset"]:
        reset()
    elif args == ["ssh"]:
        ip = machines()[name()]["ipv4"][0]
        os.execvp("ssh", ["ssh", "-i", str(STATE / "key"), "-o", "IdentitiesOnly=yes",
                          "-o", "StrictHostKeyChecking=accept-new", "-o",
                          "UserKnownHostsFile=" + str(STATE / "known_hosts"), "ubuntu@" + ip])
    elif len(args) == 2 and args[0] == "incident":
        incident(args[1])
    else:
        raise ValueError("Команды: build | ssh | incident 11–17 | reset")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, IndexError, subprocess.CalledProcessError) as exc:
        sys.exit(f"Стенд: {exc}")
