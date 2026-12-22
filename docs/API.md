# API Endpoints

## GET /
Главная страница. Возвращает welcome.html. Вошедшего игрока отправляет на /select_mode.

## GET /login
Страница входа. Возвращает login.html.

## POST /login
Вход пользователя. При ошибке возвращает login.html с сообщением.
Параметры: email, password

## GET /register
Страница регистрации.

## POST /register
Создание нового пользователя.
Шаг 1 (action=first_step): email, user_name (можно пустой), pass, repid_pass. На почту уходит код.
Шаг 2 (action=second_step): full_code.

## GET, POST /reset_password
Сброс пароля: action=request (email), verify (full_code), set_new_password (password, confirm_password).
Новый пароль принимается только после верного кода.

## GET /demo
Запись настоящего суда для гостей, без входа.

## POST /quick
Быстрая игра: случайное готовое дело, модели и версия выбраны заранее. Ведёт сразу в зал суда.

## POST /classic_court/process/{id}/share
Ссылка на законченное дело. on=1 — создать, on=0 — закрыть. Возвращает {url}.

## GET /v/{key}
Запись суда по ссылке, без входа. Никнейм автора не показывается.

## GET /privacy, /healthz, /robots.txt
Правила и данные; проверка для хостинга; правила для поисковиков.

## Ошибки
403 — форма пришла с чужого сайта, 429 — слишком частые запросы. Скриптам отвечает JSON {error}, браузеру — страница.

## GET /select_mode
Страница выбора режима: classic, intervention, player, debate, chaos (только премиум).
Режим передаётся дальше как /classic_court/select_model?mode=...

## GET /about
Страница "О проекте".

## GET /contact
Страница контактов.

## GET /classic_court/process/{id}
Зал заседания. Чужой процесс не открывается.

## POST /classic_court/process/{id}/start
Открывает заседание. Параметр: prediction (prosecutor / advocate / пусто).

## POST /classic_court/process/{id}/step
Один ход суда. Параметр action: next (следующая реплика), judge (спросить судью),
verdict / continue (ответ на предложение судьи закончить), pass (не вмешиваться).
Возвращает состояние процесса в JSON; 502 — модель не ответила.

## POST /classic_court/process/{id}/intervene
Вмешательство игрока, только в режиме intervention и сразу после речи стороны.
Параметр: text (до 400 символов). 400 — текст не прошёл фильтр.

## POST /classic_court/process/{id}/speak
Речь игрока в режиме player. Параметр: text (до 1000 символов).

## GET /classic_court/process/{id}/export
Стенограмма в текстовом файле. Доступна хозяину процесса и администратору.

## POST /classic_court/process/{id}/model
Замена модели участника. Параметры: role, model.

## GET, POST /settings
Настройки. Параметры: lang, theme, speed, volume, model, personality, ask, autoskip.

## GET /lang/{ru|en}
Меняет язык интерфейса. Параметр back: страница внутри сайта, куда вернуться.

## GET /scenarios
Свои и общие сценарии.

## POST /scenarios/save
Сохраняет дело. Тело — JSON с теми же полями, что в topics.json.

## POST /scenarios/{id}/{action}
action: play, publish, hide, delete, up, down. Перед публикацией текст проходит фильтр.

## GET /rating
Таблица игроков по очкам и моделей по ELO.

## POST /account/delete
Удаление аккаунта. Параметр confirm: пароль, а для входа через Google никнейм.

## GET, POST /account/restore
Возврат аккаунта в течение 5 дней после удаления.

## GET /blocked, POST /appeal
Причина блокировки и апелляция (параметр text).

## GET /admin и POST /admin/...
Админка: игроки, жалобы, апелляции. Открыта главному администратору (его почта записана в CEO_EMAIL в файле .env) и тем, кому он выдал админку. Назначать и снимать администраторов может только главный.
Несколько адресов пишутся через запятую.
