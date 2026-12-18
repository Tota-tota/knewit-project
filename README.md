# KnewIT

[![Django tests](https://github.com/Tota-tota/knewit-project/actions/workflows/django-tests.yml/badge.svg?branch=main&event=push)](https://github.com/Tota-tota/knewit-project/actions/workflows/django-tests.yml) [![License: MIT](https://img.shields.io/badge/license-MIT-blue)](LICENSE)

KnewIT — веб-платформа для учебных групп. Она объединяет курсы, уроки, задания и онлайн-аудиторию.

## Что я сделал

- Реализовал роли и права доступа для учеников, преподавателей и сотрудников, а также привязку пользователей к учебным группам.
- Собрал учебный сценарий от публикации материалов и заданий до сдачи работы и обратной связи преподавателя.
- Интегрировал онлайн-аудиторию на LiveKit с проверкой доступа, заметками и записью занятий. Добавил автоматические тесты для учебных сценариев и прав доступа.

**Стек** — Python 3.13, Django, Django REST Framework, PostgreSQL, Redis, Django Channels и Daphne. Для интерфейса использовал Django Templates, JavaScript, Tiptap и esbuild. Медиасервисы запускаются через Docker Compose.

## Как запустить локально

Понадобятся Python 3.13, PostgreSQL, Redis и Node.js с npm. Создайте пустую базу PostgreSQL и роль с доступом к ней. Создайте `.env` рядом с `manage.py`. Подставьте собственный секрет Django и реквизиты локальной базы.

```dotenv
SECRET_KEY=replace_with_long_random_secret
DB_NAME=knewit
DB_USER=knewit
DB_PASSWORD=replace_with_local_postgres_password
DB_HOST=127.0.0.1
DB_PORT=5432
REDIS_URL=redis://127.0.0.1:6379/0
```

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
npm ci
npm run build
.\.venv\Scripts\python.exe manage.py migrate
.\.venv\Scripts\python.exe manage.py createsuperuser
.\.venv\Scripts\python.exe manage.py runserver
```

Откройте [вход в приложение](http://127.0.0.1:8000/login/) или [админку Django](http://127.0.0.1:8000/admin/). Для видеозанятий, записи и демонстрационных учётных записей есть [инструкция по запуску полного стенда](infra/classroom/README.md).

Для прогона тестов выполните `python manage.py test --noinput` в активированном окружении. Роль PostgreSQL должна иметь право создать тестовую базу.
