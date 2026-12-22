# Схема базы данных

## Таблица users_table

| Колонка | Тип | Описание |
| :--- | :--- | :--- |
| id | INTEGER | Первичный ключ, автоинкремент |
| email | STRING | Уникальный, не null |
| password | STRING | Хэш пароля |
| user_name | STRING | Имя пользователя, уникальное |
| settings | TEXT | Настройки в JSON |
| premium_until | DATETIME | До какого числа действует премиум |
| blocked_until, block_reason | DATETIME, STRING | Блокировка и её причина |
| admin | BOOLEAN | Назначен администратором (главный задаётся в CEO_EMAIL) |
| deleted_at | DATETIME | Когда игрок удалил аккаунт; через 5 дней запись стирается |

## Таблица processes_table
Судебные процессы игроков (`data/court_process.py`).

| Колонка | Тип | Описание |
| :--- | :--- | :--- |
| id | INTEGER | Первичный ключ |
| user_id | INTEGER | Внешний ключ к users_table |
| mode | STRING | Режим игры (`classic`, `intervention`, `player`, `debate`, `chaos`) |
| player_role | STRING | Роль игрока в режиме player |
| topic | STRING | Название дела |
| case_text | TEXT | Материалы дела после фильтра тем |
| prompt_version | STRING | FULL / MEDIUM / COMPACT |
| prosecutor_model, advocate_model, judge_model | STRING | Модели участников |
| prosecutor_personality, advocate_personality, judge_personality | STRING | Характеры участников |
| prediction | STRING | Прогноз игрока: prosecutor / advocate / NULL |
| winner | STRING | Победитель; NULL — процесс не завершён |
| share_key | STRING | Ключ ссылки /v/{key}; NULL — дело по ссылке не открыто |
| created_at | DATETIME | Дата создания |

## Таблица process_messages_table
Стенограмма процесса. Пара (process_id, position) уникальна.

| Колонка | Тип | Описание |
| :--- | :--- | :--- |
| id | INTEGER | Первичный ключ |
| process_id | INTEGER | Внешний ключ к processes_table |
| position | INTEGER | Номер реплики |
| role | STRING | prosecutor / advocate / judge / player / chaos |
| kind | STRING | opening / speech / remark / event (вмешательство) / ruling (решение судьи по нему) / verdict |
| text | TEXT | Текст реплики |
| tokens | INTEGER | Оценка расхода токенов |
| propose | BOOLEAN | Ждём ответа игрока: закончить ли суд или хочет ли он вмешаться |

## Остальные таблицы (`data/community.py`)

| Таблица | Что хранит |
| :--- | :--- |
| scenarios_table | Сценарии: автор, название, поля дела в JSON, виден ли всем |
| scenario_votes_table | Оценки сценариев: +1 или -1 от игрока |
| achievements_table | Полученные достижения |
| complaints_table | Тексты, которые не пропустил фильтр |
| appeals_table | Апелляции: open / accepted / rejected |
| mail_codes_table | Хэши кодов из писем: регистрация и сброс пароля. 10 минут, 5 попыток |
| sanctions_table | История предупреждений и блокировок |

Новые таблицы и колонки добавляются сами при запуске (`data/db_session.py`), старые данные не меняются.
