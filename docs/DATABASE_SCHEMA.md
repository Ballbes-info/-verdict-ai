# Схема базы данных

## Таблица users_table

| Колонка | Тип | Описание |
| :--- | :--- | :--- |
| id | INTEGER | Первичный ключ, автоинкремент |
| email | STRING | Уникальный, не null |
| password | STRING | Хэш пароля |
| user_name | STRING | Имя пользователя, уникальное |

## Таблица processes_table
Судебные процессы игроков (`data/court_process.py`).

| Колонка | Тип | Описание |
| :--- | :--- | :--- |
| id | INTEGER | Первичный ключ |
| user_id | INTEGER | Внешний ключ к users_table |
| mode | STRING | Режим игры (`classic`) |
| topic | STRING | Название дела |
| case_text | TEXT | Материалы дела после фильтра тем |
| prompt_version | STRING | FULL / MEDIUM / COMPACT |
| prosecutor_model, advocate_model, judge_model | STRING | Модели участников |
| prosecutor_personality, advocate_personality, judge_personality | STRING | Характеры участников |
| prediction | STRING | Прогноз игрока: prosecutor / advocate / NULL |
| winner | STRING | Победитель; NULL — процесс не завершён |
| created_at | DATETIME | Дата создания |

## Таблица process_messages_table
Стенограмма процесса. Пара (process_id, position) уникальна.

| Колонка | Тип | Описание |
| :--- | :--- | :--- |
| id | INTEGER | Первичный ключ |
| process_id | INTEGER | Внешний ключ к processes_table |
| position | INTEGER | Номер реплики |
| role | STRING | prosecutor / advocate / judge |
| kind | STRING | opening / speech / remark / verdict |
| text | TEXT | Текст реплики |
| tokens | INTEGER | Оценка расхода токенов |
| propose | BOOLEAN | Судья предлагает закончить и ждёт ответа игрока |
