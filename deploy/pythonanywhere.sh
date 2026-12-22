#!/bin/bash
# Установка и обновление сайта на PythonAnywhere. Запускать в Bash-консоли хостинга:
#   bash ~/verdict/deploy/pythonanywhere.sh
# Повторный запуск безопасен: .env и базу игроков скрипт не перезаписывает.
set -e

PROJECT="$(cd "$(dirname "$0")/.." && pwd)"
VENV="$HOME/venv-verdict"
DATA="$HOME/verdict-data"
WSGI="$(ls /var/www/"${USER,,}"_*pythonanywhere_com_wsgi.py 2>/dev/null | head -1)"
WSGI="${WSGI_FILE:-$WSGI}"

if [ -z "$WSGI" ]; then
    echo "Сначала создайте сайт: вкладка Web -> Add a new web app -> Manual configuration -> Python 3.13"
    exit 1
fi

cd "$PROJECT"
echo "1/4 Код"
git pull --ff-only

echo "2/4 Библиотеки (в первый раз несколько минут)"
[ -d "$VENV" ] || python3.13 -m venv "$VENV"
"$VENV/bin/pip" install --quiet --no-cache-dir -r requirements.txt

echo "3/4 Настройки и папка базы"
# База лежит вне проекта: иначе обновление кода конфликтовало бы с играми на сайте
mkdir -p "$DATA"
if [ ! -f .env ]; then
    cp .env.example .env
    SECRET="$("$VENV/bin/python" -c 'import secrets; print(secrets.token_hex(32))' | tr -d '\r')"
    sed -i "s/^SECRET_KEY=.*/SECRET_KEY=$SECRET/" .env
    printf '\nDB_PATH=%s\nBEHIND_PROXY=1\n' "$DATA/blogs.db" >> .env
    NEW_ENV=1
fi
chmod 600 .env

echo "4/4 Запуск"
# Изменение этого файла перезапускает сайт
sed "s|__PROJECT__|$PROJECT|" deploy/pythonanywhere_wsgi.py > "$WSGI"

echo
echo "Готово."
if [ -n "$NEW_ENV" ]; then
    echo "Теперь на вкладке Files откройте $PROJECT/.env и впишите ключи,"
    echo "а на вкладке Web укажите:"
    echo "  Source code: $PROJECT"
    echo "  Virtualenv:  $VENV"
    echo "  Static files: URL /static/  папка $PROJECT/static"
    echo "  Force HTTPS: Enabled"
    echo "и нажмите Reload."
fi
