#!/bin/sh
set -eu

state=/var/lib/lab-queue
mode=/etc/lab-queue/mode
override=/etc/systemd/system/lab-worker.service.d/linux-cli-lab.conf
disk=/mnt/linux-cli-lab-disk
holder=linux-cli-lab-disk-holder.service
health=/srv/lab-web/health

health_status() {
    curl -sS --max-time 5 -o /dev/null -w '%{http_code}' http://127.0.0.1:8080/health
}

release_disk() {
    if systemctl is-active --quiet "$holder"; then
        systemctl stop "$holder"
    fi
    if systemctl is-failed --quiet "$holder"; then
        systemctl reset-failed "$holder"
    fi
    umount "$disk"
}

case "${1:-}" in
    recover)
        if [ -f "$override" ]; then
            rm "$override"
            systemctl daemon-reload
            systemctl reset-failed lab-worker
            systemctl restart lab-worker
        fi
        if findmnt -rn --mountpoint "$disk" >/dev/null; then
            release_disk
        fi
        ;;
    13)
        rm -f "$state/incident-13"
        install -o root -g root -m600 /opt/practice/health "$health"
        status=$(health_status)
        if [ "$status" = 200 ]; then
            echo 'HTTP по-прежнему возвращает 200' >&2
            exit 1
        fi
        printf '%s\n' "$status" > "$state/incident-13"
        echo "Мониторинг: /health вернул HTTP $status."
        ;;
    14)
        rm -f "$state/incident-14"
        systemctl stop lab-worker
        printf 'serve\n' > "$mode"
        mkdir -p "${override%/*}"
        printf '[Service]\nEnvironment=LAB_QUEUE_CONFIG=/etc/lab-queue/worker.conf\n' > "$override"
        systemctl daemon-reload
        systemctl reset-failed lab-worker
        sudo -u ubuntu queuectl submit > "$state/incident-14"
        systemctl start --no-block lab-worker
        echo 'После изменения конфигурации обработчик перестал выдавать квитанции.'
        ;;
    15)
        rm -f "$state/incident-15"
        install -d "$disk"
        if findmnt -rn --mountpoint "$disk" >/dev/null; then
            release_disk
        fi
        mount -t tmpfs -o size=16m,mode=0755 linux-cli-lab "$disk"
        systemd-run --unit="$holder" /bin/sh -eu -c '
            file=$1/worker.log
            dd if=/dev/zero of="$file" bs=1M count=15 status=none
            exec 3<"$file"
            rm "$file"
            exec sleep infinity
        ' sh "$disk"
        for attempt in 1 2 3 4 5; do
            used=$(df -B1 --output=used "$disk" | tail -n 1)
            if [ "$used" -ge 15728640 ] && [ ! -e "$disk/worker.log" ]; then
                printf '%s\n' "$used" > "$state/incident-15"
                echo "Мониторинг: на $disk почти закончилось место."
                exit 0
            fi
            sleep 1
        done
        echo 'Не удалось подготовить учебную файловую систему' >&2
        exit 1
        ;;
    16)
        systemctl stop lab-worker
        printf 'pause\n' > "$mode"
        systemctl start lab-worker
        {
            systemctl show -p InvocationID --value lab-worker
            date -u +%Y-%m-%dT%H:%M:%S.%3N+00:00
        } > "$state/incident-16"
        echo 'Обработка приостановлена. Можно отправлять задания для контрольной партии.'
        ;;
    17)
        if [ "$(health_status)" != 200 ]; then
            echo 'Перед заданием 17 восстановите HTTP-сервис' >&2
            exit 1
        fi
        systemctl stop lab-worker
        printf 'pause\n' > "$mode"
        systemctl start lab-worker
        sudo -u ubuntu queuectl submit > "$state/incident-17"
        echo "HTTP отвечает 200, ожидает заявка $(cat "$state/incident-17")."
        ;;
    check-probe)
        script=$2
        if [ ! -x "$script" ]; then
            echo "Нужен исполняемый файл $script" >&2
            exit 1
        fi
        fixture=$(mktemp -d)
        worker=
        cleanup() {
            if [ -n "$worker" ]; then
                kill "$worker" 2>/dev/null || true
                wait "$worker" 2>/dev/null || true
            fi
            rm -rf "$fixture"
        }
        trap cleanup EXIT
        export LAB_QUEUE_CONFIG=$fixture/mode
        export LAB_QUEUE_STATE=$fixture/paused
        mkdir "$fixture/paused" "$fixture/ready"
        printf 'pause\n' > "$LAB_QUEUE_CONFIG"
        code=0
        timeout --kill-after=1s 7s "$script" 2>"$fixture/probe.err" || code=$?
        if [ "$code" -ne 1 ] || ! job=$(queuectl queue | awk 'END {
            if (NR != 1 || $NF != "pending") exit 1
            print $2
        }'); then
            echo "Без квитанции скрипт должен отправить одну заявку и вернуть 1. Получен код $code." >&2
            exit 1
        fi
        if ! grep -qF "$job" "$fixture/probe.err"; then
            echo 'При тайм-ауте скрипт должен указать ID заявки в stderr' >&2
            exit 1
        fi
        export LAB_QUEUE_STATE=$fixture/ready
        printf 'serve\n' > "$LAB_QUEUE_CONFIG"
        queuectl worker > "$fixture/worker.log" 2>&1 &
        worker=$!
        if ! timeout --kill-after=1s 7s "$script"; then
            echo 'С работающим обработчиком скрипт должен вернуть 0' >&2
            exit 1
        fi
        if ! queuectl queue | awk 'END {exit !(NR == 1 && $NF == "pong")}'; then
            echo 'Скрипт должен отправить одну новую заявку и дождаться pong' >&2
            exit 1
        fi
        ;;
    *)
        exit 2
        ;;
esac
