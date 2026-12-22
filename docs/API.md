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
Параметры: email, pass

## GET /court
Страница суда (в разработке).

## GET /select_mode
Страница выбора режима.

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
verdict / continue (ответ на предложение судьи закончить).
Возвращает состояние процесса в JSON; 502 — модель не ответила.

## POST /classic_court/process/{id}/model
Замена модели участника. Параметры: role, model.
