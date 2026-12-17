#!/bin/sh
set -e
python manage.py migrate --noinput
# konta testowe tylko przy pierwszym uruchomieniu (pusta baza użytkowników)
python manage.py create_test_users --if-empty
# jeden proces gunicorna: prostsza diagnostyka; Chroma jest osobnym serwerem (CHROMA_HOST), więc to nie jest wymóg
exec gunicorn config.wsgi:application -b 0.0.0.0:8000 --workers 1 --threads 8 --timeout 600
