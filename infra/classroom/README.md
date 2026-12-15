# Запуск демонстрационного стенда KnewIT

На Windows проверены запуск через Docker Desktop, локальный TLS, синтетические медиа в браузерах, Egress и воспроизведение MP4. Актуальный статус длительного прогона указан в DEMO_ACCEPTANCE.md.

## 1. Подготовка владельцем

Начните в корне репозитория с `git status --short --branch`. Ветка развёртывания `feature/demo-infrastructure` основана на main `d2ce9f2`. Просмотрите `git diff` и список новых файлов через `git ls-files --others --exclude-standard`. Закрытые файлы окружения держите вне Git.

1. Установите WSL2 через `wsl --install` в PowerShell с правами администратора. Перезагрузитесь при запросе Windows. Установите Docker Desktop с движком WSL2 и Linux-контейнерами и проверьте `docker compose version`. Для другого Docker-движка уточните адрес доступа к хосту. [Microsoft WSL](https://learn.microsoft.com/windows/wsl/install) · [Docker Desktop WSL2](https://docs.docker.com/desktop/features/wsl/)
2. В корне проекта выполните `.\.venv\Scripts\python.exe -m pip install -r requirements.txt`, затем `npm ci` и `npm run build`. TipTap и подсветка собираются локально. Браузерный LiveKit SDK загружается с jsDelivr по закреплённой версии с проверкой SRI. Проверьте доступ к CDN с устройств пилота.
3. Скопируйте `infra/classroom/.env.example` в `infra/classroom/.env`. Сверьте корневой закрытый `.env` с `.env.demo.example`, сохранив действующие параметры PostgreSQL. Используйте случайные значения из букв и цифр для ключа и паролей, секрет LiveKit должен содержать минимум 32 символа. Укажите одинаковые пары ключа и секрета в обоих файлах. Используйте пароль Redis в `REDIS_URL`.
4. Создайте абсолютный каталог записей на SSD, например `C:/KnewIT/private_recordings`. Укажите его в `RECORDINGS_DIR` для Compose и в `RECORDINGS_ROOT` для Django. В контейнере он доступен как `/recordings`. Предоставьте Egress право записи, а процессу Django право чтения. Ограничьте доступ к папке средствами NTFS и проверьте запись в неё контейнером до пилота. Публикуемый Caddy каталог ограничен `staticfiles`.

## 2. PostgreSQL и миграции

Перед изменением базы выберите подтверждённые владельцем сервер и имя БД. Выполните резервную копию рабочей БД и проверьте, что архив читается. Для первого запуска создайте **пустую** PostgreSQL-базу `knewit_demo` с отдельной ролью в DBeaver или через `createdb`. Укажите её реквизиты в закрытом корневом `.env`. Подставьте свои имя роли, имя БД, адрес и путь. Пароль вводится по запросу.

```powershell
pg_dump -h 127.0.0.1 -U <role> -Fc -f <absolute-backup-path> <database>
pg_restore --list <absolute-backup-path>
.\.venv\Scripts\python.exe manage.py check
.\.venv\Scripts\python.exe manage.py makemigrations --check --dry-run
.\.venv\Scripts\python.exe manage.py migrate --plan
```

После проверки резервной копии и плана владелец запускает `manage.py migrate` для выбранной БД. Старые задания без группы сохраняются. Привязывайте их только при наличии подтверждённых сведений.

Для подготовки синтетических учётных записей выполните в PowerShell:

```powershell
.\.venv\Scripts\python.exe manage.py seed_classroom_demo --confirm-demo-database knewit_demo --credentials-file "$env:LOCALAPPDATA\knewit-demo-credentials.json"
```

Команда проверяет реальное имя подключённой базы. Она создаёт преподавателя, девять учеников основной группы и ученика другой группы, курс, опубликованный урок и задание. Пароли генерируются отдельно и сохраняются один раз в закрытый JSON за пределами репозитория. Проверьте ACL папки и передавайте каждому участнику только его собственные данные. При совпадении имени с существующей записью команда прерывается. Повторный запуск успешно созданного набора оставляет данные и файл паролей прежними.

## 3. Запуск на ноутбуке

Docker Desktop должен быть запущен. Для штатной работы используйте из корня проекта:

```powershell
pwsh -NoProfile -File infra/classroom/knewit.ps1 Start
pwsh -NoProfile -File infra/classroom/knewit.ps1 Status
pwsh -NoProfile -File infra/classroom/knewit.ps1 Diagnostics
pwsh -NoProfile -File infra/classroom/knewit.ps1 Reconcile
pwsh -NoProfile -File infra/classroom/knewit.ps1 Stop
```

Запуск проверяет фактическую БД `knewit_demo` и отклоняет привязку портов вне loopback. Сценарий не выполняет миграции и не удаляет volumes. Перед остановкой завершите урок и дождитесь обработки записи. Daphne, запущенный вручную, нужно остановить в его собственном окне.

Порт `127.0.0.1:7880` теперь обслуживает Caddy и пропускает только POST к RoomService и Egress RPC. Сигналинг браузера идёт через TLS-порт 8443 и повторно проверяет подпись JWT, занятие, зачисление и согласие. Контейнеры продолжают обращаться к LiveKit внутри Docker. При развёртывании в любой другой сети не публикуйте исходный HTTP-порт LiveKit.

После перезагрузки Windows дождитесь запуска существующей службы PostgreSQL с подключённым внешним диском и откройте Docker Desktop. Выполните `Start` и `Diagnostics` в новом терминале. Диагностика покажет активные занятия, последние статусы записи и свободное место. Если занятие осталось активным после аварии, завершите его из кабинета преподавателя, затем выполните `Reconcile`. Эта команда сверяет имеющиеся записи с LiveKit, а запуск и остановка её автоматически не вызывают.

### Альтернатива для личного пилота

Приватный Tailscale позволяет использовать **node sharing** ноутбука в индивидуальные tailnet учеников. Прямые приглашения на Personal ограничены шестью пользователями, а node sharing не увеличивает счётчик. У каждого ученика должен быть собственный аккаунт. Personal предназначен для допустимого личного использования. Для официального учебного подразделения заранее подтвердите применимость условий у Tailscale либо используйте существующую VPN учреждения. ZeroTier Personal ограничен 10 устройствами и личным некоммерческим использованием. NetBird Cloud Free ограничен 5 пользователями, а self-hosted потребует доступной инфраструктуры управления и relay. Прямой вариант годится при уже имеющейся разрешённой публичной инфраструктуре, а за CGNAT не гарантирован.

После отдельного согласования: поднять overlay на ноутбуке и клиентских устройствах, поделиться только ноутбуком, ограничить ACL портами TCP 443/8443, UDP 50000–50100 и резервным TCP 7881. Переопределить привязку Caddy/медиапортов на адрес overlay и рекламируемый ICE-адрес LiveKit. Для `https` и `wss` использовать одно полное имя узла и доверенный сертификат, например сертификат `tailscale cert` для `.ts.net`. Имя попадёт в публичный журнал CT. Узлы подключать по HTTPS, а прохождение RTP проверять отдельно по `tailscale ping` и WebRTC stats. Relay может увеличить задержку. PostgreSQL, Redis, Daphne и административный RPC оставлять на loopback или внутри Docker. Текущий локальный запускатель намеренно отклоняет этот внешний профиль.

Источники: [Tailscale sharing](https://tailscale.com/docs/reference/inviting-vs-sharing), [Tailscale Free](https://tailscale.com/docs/account/manage-plans/free-plans-discounts), [Tailscale HTTPS](https://tailscale.com/docs/how-to/set-up-https-certificates), [LiveKit ports](https://docs.livekit.io/transport/self-hosting/ports-firewall/), [ZeroTier pricing](https://www.zerotier.com/pricing.md), [NetBird plans](https://docs.netbird.io/manage/settings/plans-and-billing).

Для текущего локального стенда `start-demo-daphne.ps1` подставляет настройки Compose в отдельный процесс, проверяет `SELECT current_database()` и запускает Daphne только с `knewit_demo`. Корневой `.env` сохраняет параметры доступа PostgreSQL. Режим `-PrepareOnly` создаёт отсутствующий закрытый Compose env со случайными ключами. Уже существующий файл сохраняется.

```powershell
pwsh -NoProfile -File infra/classroom/start-demo-daphne.ps1 -PrepareOnly
pwsh -NoProfile -File infra/classroom/start-demo-daphne.ps1
```

Сначала остановите обычный Django на порту 8000. Следующие команды ручного запуска нужны, только если используете другую конфигурацию.

В корне проекта из PowerShell:

```powershell
.\.venv\Scripts\python.exe manage.py collectstatic --noinput --settings=knewitproject.settings_demo
$env:DJANGO_SETTINGS_MODULE = 'knewitproject.settings_demo'
.\.venv\Scripts\daphne.exe -b 127.0.0.1 -p 8000 knewitproject.asgi:application
```

В отдельном терминале из `infra/classroom`:

```powershell
docker compose config --quiet
docker compose pull
docker compose up -d
docker compose ps
```

Откройте `https://localhost/login/`. Для локального TLS Caddy использует собственный ЦС. Владелец может извлечь **публичный** корневой сертификат из контейнера через `docker compose cp caddy:/data/caddy/pki/authorities/local/root.crt ./knewit-local-ca.crt` и добавить доверие на тестовых устройствах. Ключ ЦС остаётся в закрытом томе.

- Caddy на 443 отдаёт собранную статику и передаёт HTTP и WebSocket в Daphne на `host.docker.internal:8000`. Если локальный Docker-движок не может достичь Windows loopback и Caddy возвращает 502, проверьте доступность бэкенда с контейнерной стороны. Используйте отдельный интерфейс, доступный только Docker, или перенесите ASGI в приватную Compose-сеть. Daphne доверяет заголовку прокси и должен находиться за Caddy.
- LiveKit в контейнере отправляет подписанный POST на `http://caddy:8081/api/classroom/webhooks/livekit/`. Порт 8081 существует внутри Docker. Caddy на 443 закрывает внешний webhook URL. Подпись проверяется в Django по исходному телу запроса.
- Браузер подключается по `LIVEKIT_URL=wss://localhost:8443`. Django обращается к серверному API по `LIVEKIT_INTERNAL_URL=http://127.0.0.1:7880`. Redis на Windows доступен через `127.0.0.1:6379` с паролем. Контейнеры обращаются к `redis:6379`. PostgreSQL остаётся на Windows. [LiveKit ports](https://docs.livekit.io/transport/self-hosting/ports-firewall/)
- У Redis и LiveKit ожидается состояние healthy. Проверьте отдельно загрузку login, соединение WebSocket блокнота и доставку подписанного события входа. Посмотрите `docker compose logs --tail=100 livekit egress caddy` локально и сверяйте ошибки авторизации, маршрутизации и прав на каталог.
- Проверьте Egress из приватной сети через `docker compose exec caddy wget -q -O - http://egress:8080/`. Затем запросите `curl.exe --fail https://localhost/login/` с установленным доверием к ЦС и проверьте WebSocket браузером. В ответе на `Test-NetConnection 127.0.0.1 -Port 6379` ожидается успешный TCP. Работа Redis с паролем дополнительно проверяется средствами Compose healthcheck. [Проверка Egress в официальном Helm-чарте](https://github.com/livekit/livekit-helm/blob/master/egress/templates/deployment.yaml)
- Для RoomComposite установлен лимит 5 CPU и 4 ГБ RAM на Egress. Стандартная стоимость задания в Egress 1.15 равна 4 CPU, а порог допуска по умолчанию составляет 80%. Убедитесь, что VM Docker имеет достаточно ресурсов, затем измерьте работу на ноутбуке. [Настройки Egress 1.15](https://github.com/livekit/egress/blob/v1.15.0/pkg/config/service.go)
- После перезапуска Django для сверки незавершённых записей запустите `manage.py reconcile_recordings --settings=knewitproject.settings_demo`. Команда запрашивает операции Egress и сверяет файл по заранее сохранённому ключу. При неоднозначном сетевом отказе она не запускает вторую запись. Для нового пробного запуска завершите сессию и создайте другую.

## 4. Проверка сценария

### Внешний пилот через Cloudflare Mesh Free

Для учебной группы из десяти человек первый кандидат — Cloudflare Zero Trust Free с Mesh. Free рассчитан на команды до 50 пользователей, Mesh доступен в beta и передаёт TCP и UDP между Windows-клиентами через сеть Cloudflare. Дополнительный Linux-хост, внешний IP и входящий проброс на маршрутизаторе для варианта «два клиентских устройства» не нужны. Для институционального пилота владелец проверяет условия организации и правила обработки данных учеников. [Тариф Free](https://www.cloudflare.com/plans/) · [Платформа Mesh](https://developers.cloudflare.com/mesh/platform/) · [Путь трафика](https://developers.cloudflare.com/mesh/concepts/)

После согласования начните с двух устройств. Эти действия требуют разрешения на установку клиента, приватные правила firewall и доверие сертификату на тестовом устройстве.

1. Создайте Zero Trust организацию Free, включите уникальные адреса устройств и доступ device-to-device. Ограничьте регистрацию конкретными тестовыми учётными записями. Установите Cloudflare One Client на ноутбук и один клиентский компьютер. В профиле Traffic and DNS включите Mesh-диапазон в маршрутизацию. Запишите назначенные Mesh-IP. [Настройка Mesh](https://developers.cloudflare.com/mesh/guides/connect-client-devices/)
2. После проверки назначения IP используйте режим Mesh из подраздела «Запуск пилота для одного ученика». MESH_IP означает Mesh IPv4 ноутбука из реестра Cloudflare. Обычный Start выбирает локальный профиль. Перед сменой режима завершите занятие и сохраните исходные настройки.

   | Где | Параметры |
   |---|---|
   | Compose | `PUBLIC_HOST=MESH_IP`, `BIND_ADDRESS=MESH_IP`, `RTC_NODE_IP=MESH_IP`, `RTC_USE_EXTERNAL_IP=false` |
   | Django | `DB_NAME=knewit_demo`, `ALLOWED_HOSTS=MESH_IP`, `CSRF_TRUSTED_ORIGINS=https://MESH_IP`, `LIVEKIT_URL=wss://MESH_IP:8443`, `LIVEKIT_INTERNAL_URL=http://127.0.0.1:7880` |

3. Ограничьте доступ к TCP 443, 8443, 7881 и UDP 50000–50100 с IP согласованного участника. Примените ограничения на Windows и в политиках организации. PostgreSQL, Redis, Daphne, LiveKit RPC 7880 и внутренний webhook остаются на loopback или в Docker. Проверьте фактические привязки перед тестом.
4. Через сайт по `https://MESH_IP` используйте сертификат Caddy с IP SAN. На каждом тестовом устройстве отдельно подтвердите проверенный отпечаток публичного корня Caddy и получите разрешение на доверие. Проверка TLS в браузере обязательна. Сессию проверяйте из мобильной или другой внешней сети. Подтвердите выбранную ICE-пару, звук, экран, запись и ограничение доступа. Для сети с недоступным UDP проверьте ICE/TCP 7881 отдельно. Достижимость TURN и качество транспорта через Mesh требуют измерения.
5. Для остальных учеников повторите выдачу доступа по явному списку после успешной приёмки одного устройства.

Пример ограничений Windows. `$meshHost` и `$meshPeer` — два подтверждённых IPv4 устройcтв, `$meshAdapter` — имя интерфейса Cloudflare One Client с адресом `$meshHost`. Выполняйте PowerShell с правами администратора только после сверки адресов в организации. Для стандартного профиля Mesh у обоих адресов диапазон 100.96.0.0/12.

```powershell
New-NetFirewallRule -Name 'KnewIT-Mesh-Pilot-TCP' -DisplayName 'KnewIT Mesh pilot TCP' -Direction Inbound -Action Allow -InterfaceAlias $meshAdapter -LocalAddress $meshHost -RemoteAddress $meshPeer -Protocol TCP -LocalPort 443,8443,7881
New-NetFirewallRule -Name 'KnewIT-Mesh-Pilot-UDP' -DisplayName 'KnewIT Mesh pilot UDP' -Direction Inbound -Action Allow -InterfaceAlias $meshAdapter -LocalAddress $meshHost -RemoteAddress $meshPeer -Protocol UDP -LocalPort 50000-50100
```

Полный откат пилота

1. Завершите занятие, дождитесь обработки записи, остановите Daphne и выполните `docker compose stop` для стенда пилота. Сохраните записи, тома и оба профиля окружения.
2. Удалите ровно правила `Remove-NetFirewallRule -Name KnewIT-Mesh-Pilot-TCP,KnewIT-Mesh-Pilot-UDP`, если они были применены. В Zero Trust отзовите регистрации устройств пилота, отвяжите правило `KnewIT Mesh pilot owner only`, отключите профиль `KnewIT Mesh pilot` и верните переключатель Mesh connectivity в Off. В клиенте отключите подключение, откройте «Settings → Account» и выйдите из Zero Trust. Для восстановления личного WARP Free выберите личный режим и пройдите его регистрацию заново. До пилота личный WARP на ноутбуке был отключён. Удалите клиент только с устройства, на котором он был установлен специально для пилота.
3. На тестовом устройстве удалите только публичный корень Caddy, который добавили для пилота, по проверенному отпечатку. На основном ноутбуке сохраните доверие, нужное для локального стенда.
4. Восстановите локальные конфигурации окружения и закройте процессы PowerShell с переменными Mesh. В новом терминале запустите `pwsh -NoProfile -File infra/classroom/knewit.ps1 Start` и `Diagnostics`. Проверьте HTTPS на localhost, loopback-привязки, Egress и `knewit_demo`.

### Запуск пилота для одного ученика

Подтверждённый Mesh IPv4 ноутбука — `100.96.0.1`. Достижимость проверяется со второго устройства. Локальный профиль остаётся режимом по умолчанию. Оба режима используют один Compose-проект и каталог записей, поэтому перед сменой режима завершите урок, дождитесь записи и выполните `Stop`.

1. В Devices подтвердите **ровно одну** согласованную активную регистрацию ученика, её Device ID, Mesh IPv4 и профиль `KnewIT Mesh student` с Split Tunnel Include `100.96.0.1/32`. Сразу после регистрации отвяжите отдельное правило `KnewIT pilot desktop enrollment` от Device enrollment. Проверьте, что регистрация остаётся активной, а новый вход с другого устройства отклоняется.
2. Перед открытием стенда добавьте выше `KnewIT pilot student default block` два разрешения Gateway. В каждом задайте точный email и Device ID ученика, исходный Mesh IPv4 ученика и назначение `100.96.0.1/32`. Одно разрешение для TCP 443, 8443, 7881, другое для UDP 50000–50100. Сохраните блокирующее правило включённым. Проверьте порядок и условия в деталях каждой политики.
3. Снимите актуальные правила Firewall и фильтры или сделайте `netsh advfirewall export` в повышенном PowerShell. Проверьте активные правила для интерфейса CloudflareWARP, включая правила программ и широкие диапазоны. Используйте два правила из предыдущего блока с `$meshHost = '100.96.0.1'`, `$meshAdapter = 'CloudflareWARP'` и точным подтверждённым `$meshPeer`. Убедитесь, что профили Firewall включены и входящая политика по умолчанию — Block.
4. В каталоге репозитория выполните следующие команды. На узле запуска действует проверка двух активных правил Windows Firewall. Для Windows PowerShell 5.1 используйте `powershell.exe -NoProfile -ExecutionPolicy RemoteSigned -File` перед путём скрипта.

```powershell
.\infra\classroom\knewit.ps1 CheckConfig -Mode Mesh -MeshHost $meshHost
.\infra\classroom\knewit.ps1 Stop
.\infra\classroom\knewit.ps1 Start -Mode Mesh -MeshHost $meshHost -MeshPeer $meshPeer
.\infra\classroom\knewit.ps1 Diagnostics -Mode Mesh -MeshHost $meshHost
```

5. На обоих ПК откройте `https://100.96.0.1/login/` с доверенным корнем Caddy и проверьте IP SAN. Передавайте только открытый корневой сертификат. На клиенте удостоверьтесь, что TCP 443, 8443 и 7881 доступны, попытки к 5432, 6379, 7880 и 8000 отклоняются. Сверьте WSS блокнота, отказ Caddy без JWT и отказ при снятом зачислении. С подтверждённым учащимся проверьте ICE-пару, голос, реальный показ экрана, его остановку и повторный запуск, заметки и MP4 с видео и звуком. Сверьте события Allow и Block в Gateway и обычный интернет на обоих ПК.

#### Немедленный отзыв и откат к состоянию перед подключением ученика

- Немедленно отключите разрешения ученика в Gateway и отключите оба правила Firewall `Disable-NetFirewallRule -Name KnewIT-Mesh-Pilot-TCP,KnewIT-Mesh-Pilot-UDP`. Блокирующее правило оставьте до завершения отзыва. Отвяжите правило регистрации ученика, если оно ещё применено, и отзовите его регистрацию в Devices. Проверьте прекращение доступа со стороны ученика.
- Завершите занятие на стороне владельца. Дождитесь обработки записи и выполните `Stop`. Удалите два именованных правила Windows Firewall и добавленные разрешения Gateway. Удалите добавленные профиль ученика и его блокирующее правило после отзыва регистраций. Профиль владельца и исходное выключенное правило Default deny остаются в исходном состоянии.
- Попросите друга выйти из организации и удалить добавленный открытый корневой сертификат из `Cert:\CurrentUser\Root` по отпечатку, указанному в инструкции. На ноутбуке оставьте исходный корень для localhost.
- Выполните `Start` и `Diagnostics` в режиме по умолчанию. Сверьте `knewit_demo`, HTTPS 200, loopback, Egress и обычный интернет. Для выхода владельца из ранее настроенного Cloudflare Mesh используйте полный откат из предыдущего блока.



### Локальная репетиция с одним телефоном по Wi-Fi

Режим Lan публикует приложение и медиапорты на IPv4 ноутбука в Wi-Fi. Задайте LAN IPv4 ноутбука и подтверждённый на телефоне IPv4 в подсети 192.168.0.0/24. Выключите Cloudflare One Agent на телефоне для этой проверки. Оба устройства должны быть в одной сети без изоляции клиентов. Проверка из другой сети требует отдельного пилота.

В повышенном PowerShell сохраните исходные настройки через netsh advfirewall export, затем создайте правила из примера Mesh с именами KnewIT-Lan-Pilot-TCP и KnewIT-Lan-Pilot-UDP, интерфейсом Wi-Fi и точными LAN адресами ноутбука и телефона. Start проверит оба правила. Redis, Daphne и LiveKit RPC сохраняют loopback-привязки.

```powershell
.\infra\classroom\knewit.ps1 CheckConfig -Mode Lan -LanHost $lanHost
.\infra\classroom\knewit.ps1 Stop
.\infra\classroom\knewit.ps1 Start -Mode Lan -LanHost $lanHost -LanPeer $lanPeer
.\infra\classroom\knewit.ps1 Diagnostics -Mode Lan -LanHost $lanHost
```

На Android установите открытый CA Caddy после сверки отпечатка. Откройте https://LAN_IPV4/login/ и проверьте доверие Chrome к сертификату и IP SAN. После репетиции выполните Stop, удалите два правила KnewIT-Lan-Pilot и пользовательский корень с телефона, затем выполните обычный Start.

Tailscale node sharing остаётся вариантом для допустимого личного пилота. ZeroTier Personal ограничивает бесплатное подключение десятью устройствами, NetBird Cloud Free — пятью пользователями. При наличии одобренной VPN учреждения она позволяет провести пилот без нового провайдера.

Прогон Edge с синтетическими микрофонами и canvas подтвердил медиатракт и содержимое MP4. На первом ручном уроке отдельно проверьте системное окно выбора экрана, реальные микрофоны, наушники и работу с устройств участников.

1. Используйте синтетический набор из предыдущего раздела. Заполняйте `DEMO_ACCEPTANCE.md` в корне репозитория.
2. Откройте кабинеты в двух профилях браузера. Преподаватель выбирает урок и группу, запускает занятие и принимает условия записи. Ученик своей группы принимает условия перед входом. Проверьте отказ без согласия и отсутствие доступа у второй группы.
3. Подтвердите голос в обе стороны. Запустите показ экрана после появления индикатора записи. Проверьте mute, переподключение после временного разрыва, блокнот и отсутствие дублей участников.
4. Деактивируйте тестовое зачисление при открытой аудитории. Проверьте закрытие блокнота и отключение медиа. Self-hosted LiveKit не аннулирует выданные JWT. Django запрещает новые токены. Caddy проверяет актуальные права перед новым браузерным рукопожатием, а порт 7880 принимает только административный RPC. Действующего участника отключает вызов RoomService, поэтому при сбое этого вызова уже открытое соединение может сохраниться до отключения или остановки комнаты. Внутренний сигналинг LiveKit остаётся доверенной зоной. [LiveKit token revocation](https://docs.livekit.io/frontends/reference/tokens-grants/#token-revocation)
5. Восстановите зачисление, продолжите занятие и завершите его. Проверьте переход статуса в «Запись доступна», непустой MP4, поздно начатый показ экрана, оба голоса и перемотку. RoomComposite использует браузерный шаблон с микшированием звука комнаты. [LiveKit composite recording](https://docs.livekit.io/transport/media/ingress-egress/egress/composite-recording/)
6. С другого устройства в LAN используйте доступное локальное имя, доверенный сертификат и адрес ноутбука для `BIND_ADDRESS` и `RTC_NODE_IP`. Обновите `PUBLIC_HOST`, `ALLOWED_HOSTS`, `CSRF_TRUSTED_ORIGINS` и `LIVEKIT_URL`. Проверьте TCP 443, 8443, 7881 и UDP 50000–50100.
7. Отдельно проверьте вход через мобильный интернет. Нужны подходящий публичный маршрут, DNS и доверенный TLS для браузеров. CGNAT обычно исключает прямой проброс входящих портов. TURN помогает при ограничениях транспорта, когда его endpoint доступен. Для включения перенесите блок из `livekit.turn.example.yaml` в аргумент `--config-body`, добавьте read-only mounts сертификатов и настройте публикацию TURN-портов. Возможность внешнего входа зависит от сети и может потребовать инфраструктуры, которой у пилота нет.
8. После двух клиентов подключите десять. Запишите время подключения, сбои, CPU, RAM, потери пакетов и размер файла за урок. Проверьте урок, заметки, воспроизведение и домашнее задание через кабинет.

Завершите занятие и дождитесь обработки записи, затем выполните `./infra/classroom/knewit.ps1 Stop`. При ручном запуске остановите Daphne через Ctrl+C и выполните `docker compose stop`. Служебные тома и записи сохранятся.

## 5. Диагностика первого запуска

| Симптом | Проверка |
|---|---|
| Caddy выдаёт 502 | В Compose проверьте доступность `host.docker.internal:8000` из контейнера Caddy. С Windows проверьте, что Daphne слушает порт 8000. Публикуется Caddy, а backend остаётся доступным с закрытого интерфейса. |
| Циклический redirect | Откройте страницу через HTTPS Caddy. Проверьте передачу `X-Forwarded-Proto: https` и совпадение `PUBLIC_HOST` с `ALLOWED_HOSTS`. |
| Нет webhook | Проверьте `docker compose logs livekit caddy`, совпадение ключей и внутренний маршрут `caddy:8081`. Код 401 на внутреннем POST с пустой подписью ожидаем. |
| HTTP работает, блокнот не обновляется | Проверьте WS-подключение в браузере, доверие к сертификату, Origin и команду `Test-NetConnection 127.0.0.1 -Port 6379` в Windows. Сверьте пароль Redis локально, без копирования значения в логи. |
| Статус Egress failed или MP4 отсутствует | Сверьте две настройки каталога, права записи, свободное место SSD, ошибку в логах Egress и состояние через `manage.py reconcile_recordings`. После подтверждённого отказа используйте новое занятие. При тайм-ауте сначала проведите сверку, поскольку запись могла уже стартовать. |
| Браузер сигнализируется, но экран и звук отсутствуют | Проверьте ICE-адрес и медиапорты. При CGNAT, фильтрации UDP и отсутствии достижимого TURN внешний доступ может оказаться недоступен в рамках нулевого бюджета. |

Django выдаёт исходные JWT на две минуты, LiveKit может обновлять их на десять минут. Compose запрещает автоматическое создание комнат, а Django создаёт их только при выдаче токена для активного занятия. После успешного `DeleteRoom` старый токен сам комнату не поднимет. Пока активная комната существует, подписанный webhook инициирует повторное отключение отозванной учётной записи. При задержке или исчерпании повторных доставок, либо при ошибке `DeleteRoom`, остаётся окно доступа до успешного отключения. Повторите завершение при предупреждении об ошибке закрытия. [LiveKit v1.13.11 config](https://github.com/livekit/livekit/blob/v1.13.11/config-sample.yaml) · [LiveKit token lifecycle](https://docs.livekit.io/frontends/reference/tokens-grants/)
