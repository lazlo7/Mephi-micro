# Высоконагруженные системы. ДЗ №2

Выполнил Смагин М. С.

Сервис управления пользователями на Python 3.12, FastAPI и Granian.
Пользователи хранятся в памяти одного процесса. После перезапуска API список
очищается, а нумерация снова начинается с 1. В MinIO сохраняется только журнал
изменений.

## Запуск в Docker

Понадобятся Docker с Compose и `curl` с поддержкой `--json`. Команды выполняются
из корня проекта в Bash.

```bash
docker compose up -d --build
docker compose ps
curl -fsS --retry 20 --retry-delay 1 --retry-all-errors http://localhost:8080/api/users
```

При первом запуске запрос вернёт `[]`. Доступны [Swagger UI](http://localhost:8080/docs)
и [метрики Prometheus](http://localhost:8080/metrics). Порты API (8080) и MinIO
(9000) опубликованы только на локальном интерфейсе.

## Проверка API

После создания пользователя подставьте в `id` значение из ответа. Для первого
пользователя это `1`. При обновлении передайте оба поля.

```bash
u=http://localhost:8080/api/users
curl -i --json '{"name":"Anna","email":"anna@example.com"}' "$u"  # 201
id=1
curl -i "$u"                                                      # 200
curl -i "$u/$id"                                                  # 200
curl -i -X PUT --json '{"name":"Ana","email":"ana@example.com"}' "$u/$id"  # 200
curl -i -X DELETE "$u/$id"                                        # 204
curl -i "$u/$id"                                                  # 404
curl -i --json '{"name":"Anna","email":"invalid"}' "$u"           # 422
```

После успешных POST, PUT и DELETE фоновая задача выводит уведомление в лог
и записывает в бакет `audit` действие, ID пользователя и время UTC. Запись
происходит после отправки ответа. При сбое MinIO ошибка попадёт в лог и счётчик
`audit_errors_total`.

```bash
docker compose logs api | grep Notification
docker compose exec -T minio mc ls local/audit
curl -fsS http://localhost:8080/metrics |
  grep -E '^(http_requests_total|http_request_duration_seconds_count|audit_errors_total)'
```

## Локальный запуск API через uv

Для разработки можно запустить API на порту 8081, оставив MinIO в Docker.
Нужны Python 3.12 и `uv`. Учётные данные ниже предназначены для локального
стенда. Если вы меняли их в Compose, укажите те же значения в оболочке.

```bash
export MINIO_ROOT_USER=labadmin
export MINIO_ROOT_PASSWORD=local-lab-only
docker compose up -d --wait minio
uv sync --frozen
uv run --frozen granian --interface asgi --host 127.0.0.1 --port 8081 app.main:app
```

У локального процесса свой список пользователей. Для проверки замените порт
в запросах на 8081. Остановить процесс можно сочетанием Ctrl+C.

## Нагрузочное тестирование

Установите `wrk` на хосте и запустите стенд в Docker. По умолчанию для всех
маршрутов `/api/` действует общий лимит 1000 запросов в секунду с запасом
до 5000 запросов. При исчерпании запаса сервис возвращает HTTP 429.

Следующие команды **пересоздают API и очищают список пользователей**.
В каждом прогоне создаётся один пользователь. После 20 запросов для прогрева
пауза в 6 секунд позволяет полностью восстановить запас. В конце скрипт
снова включает ограничение.

```bash
(
  set -e
  trap 'RATE_LIMIT_ENABLED=true docker compose up -d --no-deps api' EXIT
  u=http://localhost:8080/api/users
  m=http://localhost:8080/metrics
  for enabled in true false; do
    RATE_LIMIT_ENABLED=$enabled docker compose up -d --force-recreate --no-deps api
    curl -fsS --retry 20 --retry-delay 1 --retry-all-errors "$m" -o /dev/null
    docker compose exec -T api printenv RATE_LIMIT_ENABLED
    curl -fsS --json '{"name":"Anna","email":"anna@example.com"}' "$u"
    echo
    for i in {1..20}; do curl -fsS "$u" -o /dev/null; done
    sleep 6
    curl -fsS "$m" | grep '^http_requests_total'
    wrk -t12 -c500 -d60s http://localhost:8080/api/users
    sleep 1
    curl -fsS "$m" | grep '^http_requests_total'
  done
)
```

### Результаты для Granian 2.8.10

| Ограничение | Всего запросов/с | Успешных запросов/с | Средняя задержка | Ответы 429 | Тайм-ауты |
|---|---:|---:|---:|---:|---:|
| [Включено](report/results/granian-on.txt) | 22 189 | 1 083 | 27,12 мс | 1 267 032 | 0 |
| [Выключено](report/results/granian-off.txt) | 11 420 | 11 420 | 48,39 мс | 0 | 0 |

`wrk` включает ответы 429 в `Requests/sec`. Чтобы получить число успешных
запросов в секунду, умножили этот показатель на долю ответов 200. В обоих
прогонах удалось превысить 1000 успешных запросов в секунду. Средняя задержка
в обоих случаях превысила целевые 10 мс.

[Скриншоты](report/images/) и [вывод wrk с метриками](report/results/)
содержат также исходные замеры на Uvicorn (файлы `wrk-*`).

## Остановка

```bash
docker compose down
```

Журнал аудита сохранится в томе Docker `audit-data`.
