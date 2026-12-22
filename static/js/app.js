/* BinaryClash: общий скрипт.
   Подключается в <head> без defer: window.BC и showToast нужны скриптам страниц сразу,
   а всё, что трогает DOM, запускается по DOMContentLoaded. */
(function () {
    'use strict';

    var BC = window.BC = {};
    // Настройки игрока лежат в атрибутах <html>
    var prefs = document.documentElement.dataset;
    var SPEEDS = { slow: 1.8, normal: 1, fast: 0.4, instant: 0 };
    var speedFactor = prefs.speed in SPEEDS ? SPEEDS[prefs.speed] : 1;
    var volumeFactor = (prefs.volume === undefined ? 60 : +prefs.volume) / 60;
    // Английские подписи для строк этого файла, их кладёт base.html
    function say(text) { return (window.BC_TEXT || {})[text] || text; }

    BC.reduceMotion = !!(window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches);

    /* ---------- Уведомления ---------- */
    function toastContainer() {
        var c = document.querySelector('.toast-container');
        if (!c) {
            c = document.createElement('div');
            c.className = 'toast-container';
            document.body.appendChild(c);
        }
        c.setAttribute('aria-live', 'polite');
        return c;
    }

    function dismissToast(t, delay) {
        setTimeout(function () {
            if (!t.isConnected) return;
            if (BC.reduceMotion) { t.remove(); return; }
            t.classList.add('fade-out');
            t.addEventListener('animationend', function () { t.remove(); }, { once: true });
        }, delay);
    }

    BC.toast = function (message, type, title) {
        var ok = type === 'success';
        var t = document.createElement('div');
        t.className = 'toast-message' + (ok ? ' toast-success' : '');
        t.setAttribute('role', ok ? 'status' : 'alert');
        [['toast-title', title || say(ok ? 'Готово' : 'Не получилось')], ['toast-text', message]].forEach(function (part) {
            var el = document.createElement('div');
            el.className = part[0];
            el.textContent = part[1];
            t.appendChild(el);
        });
        toastContainer().appendChild(t);
        t.addEventListener('click', function () { dismissToast(t, 0); });
        dismissToast(t, 4200);
        return t;
    };
    window.showToast = function (message, type) { return BC.toast(message, type); };

    BC.achievements = function (names) {
        (names || []).forEach(function (name) { BC.toast(name, 'success', say('Новое достижение')); });
    };

    /* ---------- Печать реплики по буквам. Клик по залу или тексту показывает её сразу ---------- */
    var skip = false;
    BC.skip = function () { skip = true; };
    BC.type = function (el, text, speed) {
        speed = (speed || 22) * speedFactor;
        skip = false;
        return new Promise(function (resolve) {
            var i = 0;
            el.textContent = '';
            el.classList.add('is-typing');
            (function tick() {
                if (document.hidden && !skip) { setTimeout(tick, 400); return; }
                i = BC.reduceMotion || skip || !speed ? text.length : i + 1;
                el.textContent = text.slice(0, i);
                if (i >= text.length) { el.classList.remove('is-typing'); resolve(); return; }
                var ch = text.charAt(i - 1);
                var pause = /[.!?…]/.test(ch) ? speed * 9 : /[,:;—]/.test(ch) ? speed * 4 : speed;
                setTimeout(tick, pause + Math.random() * speed * 0.8);
            })();
        });
    };

    /* ---------- «Прислать код ещё раз» с таймером на две минуты ---------- */
    BC.resend = function (button, url) {
        function lock(left) {
            button.disabled = true;
            button.textContent = say('Ещё раз через') + ' ' + Math.floor(left / 60) + ':' + String(left % 60).padStart(2, '0');
            if (left > 0) { setTimeout(function () { lock(left - 1); }, 1000); return; }
            unlock();
        }
        function unlock() {
            button.disabled = false;
            button.textContent = say('Прислать ещё раз');
        }
        button.addEventListener('click', function () {
            button.disabled = true;
            button.textContent = say('Отправляем…');
            fetch(url, { method: 'POST', headers: { 'Content-Type': 'application/json' } })
                .then(function (r) { return r.json(); })
                .then(function (data) {
                    if (!data.success) throw new Error(data.error || 'Ошибка отправки');
                    lock(120);
                    BC.toast(say('Код отправлен ещё раз'), 'success');
                })
                .catch(function (e) {
                    unlock();
                    BC.toast(e instanceof TypeError ? say('Нет связи с сервером') : e.message);
                });
        });
        lock(120);
    };

    /* ---------- Звуки ---------- */
    BC.play = function (id, volume) {
        var a = document.getElementById(id);
        if (!a) return;
        if (!volumeFactor) return;
        a.volume = Math.min(1, volume * volumeFactor);
        try { a.currentTime = 0; } catch (e) {}
        var p = a.play();
        if (p && p.catch) p.catch(function () {});
    };

    document.addEventListener('DOMContentLoaded', function () {
        document.querySelectorAll('.toast-message').forEach(function (t, i) {
            t.addEventListener('click', function () { dismissToast(t, 0); });
            dismissToast(t, 4600 + i * 400);
        });
        BC.play('doorSound', 0.3);
        document.addEventListener('click', function (e) {
            if (e.target.closest('button, .go, .alt, .first, .soon a')) BC.play('gavelClick', 0.2);
        });
        initEasterEgg();
    });

    // Пасхалка: 15 быстрых кликов по логотипу. Обычный клик ведёт на главную
    function initEasterEgg() {
        var logo = document.getElementById('logo');
        var count = 0, timer = null;
        logo.addEventListener('click', function (e) {
            if (e.ctrlKey || e.metaKey || e.shiftKey) return;
            e.preventDefault();
            count++;
            clearTimeout(timer);
            if (count < 15) {
                timer = setTimeout(function () {
                    if (count === 1) location.href = logo.href;
                    count = 0;
                }, 350);
                return;
            }
            count = 0;
            document.body.classList.add('supreme-court');
            logo.textContent = 'ВЕРХОВНЫЙ БОРАВКО';
            BC.play('organSound', 0.5);
        });
    }
})();
