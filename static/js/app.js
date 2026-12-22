/* ==========================================================================
   BinaryClash — общий скрипт
   Подключается в <head> без defer: объявляет window.BC и showToast сразу,
   а всё, что трогает DOM, запускает по DOMContentLoaded.
   ========================================================================== */
(function () {
    'use strict';

    var root = document.documentElement;
    root.classList.add('js');

    var BC = window.BC = {};
    BC.reduceMotion = !!(window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches);
    BC.finePointer = !!(window.matchMedia && window.matchMedia('(hover: hover) and (pointer: fine)').matches);

    /* ---------- Рукописные фигуры (красная ручка) ---------- */
    BC.HAND = {
        circle: 'M24 38C14 18 96 4 168 10c34 3 38 30 2 42-46 14-138 10-160-12C0 22 40 6 92 5',
        underline: 'M3 9c30-5 62-6 96-3 30 2 62 1 98-4',
        tick: 'M4 14l7 8L26 3'
    };

    BC.hand = function (kind, cls) {
        var svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
        var vb = { circle: '0 0 200 60', underline: '0 0 200 14', tick: '0 0 30 26' }[kind];
        svg.setAttribute('viewBox', vb);
        svg.setAttribute('preserveAspectRatio', 'none');
        svg.setAttribute('aria-hidden', 'true');
        svg.setAttribute('class', 'hand hand--' + kind + (cls ? ' ' + cls : ''));
        var p = document.createElementNS('http://www.w3.org/2000/svg', 'path');
        p.setAttribute('d', BC.HAND[kind]);
        p.setAttribute('pathLength', '1');
        svg.appendChild(p);
        return svg;
    };

    /* ---------- Уведомления: бумажная записка сверху ---------- */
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
            t.classList.add('fade-out');
            t.addEventListener('animationend', function () { t.remove(); }, { once: true });
            if (BC.reduceMotion) t.remove();
        }, delay);
    }

    BC.toast = function (message, type, title) {
        var ok = type === 'success';
        var t = document.createElement('div');
        t.className = 'toast-message' + (ok ? ' toast-success' : '');
        t.setAttribute('role', ok ? 'status' : 'alert');

        var head = document.createElement('div');
        head.className = 'toast-title';
        head.textContent = title || (ok ? 'Принято' : 'Отказано');
        var text = document.createElement('div');
        text.className = 'toast-text';
        text.textContent = message;

        t.appendChild(head);
        t.appendChild(text);
        toastContainer().appendChild(t);
        t.addEventListener('click', function () { dismissToast(t, 0); });
        dismissToast(t, 4200);
        return t;
    };
    window.showToast = function (message, type) { return BC.toast(message, type); };

    /* ---------- Печатная машинка ---------- */
    BC.type = function (el, text, speed) {
        speed = speed || 22;
        return new Promise(function (resolve) {
            if (BC.reduceMotion) { el.textContent = text; resolve(); return; }
            var i = 0;
            el.textContent = '';
            el.classList.add('is-typing');
            (function tick() {
                if (document.hidden) { setTimeout(tick, 400); return; }
                i++;
                el.textContent = text.slice(0, i);
                if (i >= text.length) { el.classList.remove('is-typing'); resolve(); return; }
                var ch = text.charAt(i - 1);
                var pause = /[.!?…]/.test(ch) ? speed * 9 : /[,:;—]/.test(ch) ? speed * 4 : speed;
                setTimeout(tick, pause + Math.random() * speed * 0.8);
            })();
        });
    };

    /* ---------- Штрихкод из строки (детерминированный) ---------- */
    BC.barcode = function (el, seed) {
        var s = String(seed || 'binaryclash'), h = 2166136261;
        for (var i = 0; i < s.length; i++) { h ^= s.charCodeAt(i); h = Math.imul(h, 16777619); }
        function rnd() { h ^= h << 13; h ^= h >>> 17; h ^= h << 5; return ((h >>> 0) % 1000) / 1000; }
        var x = 0, W = 140, rects = '';
        while (x < W) {
            var bw = rnd() < 0.62 ? 1 : (rnd() < 0.7 ? 2 : 3);
            rects += '<rect x="' + x + '" y="0" width="' + bw + '" height="40"/>';
            x += bw + (rnd() < 0.55 ? 1 : 2);
        }
        el.innerHTML = '<svg viewBox="0 0 ' + x + ' 40" preserveAspectRatio="none" aria-hidden="true">' + rects + '</svg>';
    };

    /* ---------- Ячейки «почтового индекса» для кода подтверждения ---------- */
    var SEG = {
        t: [3, 3, 21, 3], tl: [3, 3, 3, 21], tr: [21, 3, 21, 21], m: [3, 21, 21, 21],
        bl: [3, 21, 3, 39], br: [21, 21, 21, 39], b: [3, 39, 21, 39],
        d1: [21, 3, 3, 21], d2: [21, 21, 3, 39]
    };
    var DIGITS = {
        '0': ['t', 'tl', 'tr', 'bl', 'br', 'b'],
        '1': ['d1', 'tr', 'br'],
        '2': ['t', 'tr', 'd2', 'b'],
        '3': ['t', 'd1', 'm', 'br', 'b'],
        '4': ['tl', 'm', 'tr', 'br'],
        '5': ['t', 'tl', 'm', 'br', 'b'],
        '6': ['d1', 'bl', 'm', 'br', 'b'],
        '7': ['t', 'd1', 'bl'],
        '8': ['t', 'tl', 'tr', 'm', 'bl', 'br', 'b'],
        '9': ['t', 'tl', 'tr', 'm', 'd2']
    };

    BC.indexCells = function (scope) {
        var cells = (scope || document).querySelectorAll('.index-cell');
        cells.forEach(function (cell) {
            if (cell.querySelector('svg')) return;
            var ns = 'http://www.w3.org/2000/svg';
            var svg = document.createElementNS(ns, 'svg');
            svg.setAttribute('viewBox', '0 0 24 42');
            svg.setAttribute('aria-hidden', 'true');
            Object.keys(SEG).forEach(function (k) {
                ['guide', 'ink'].forEach(function (layer) {
                    var l = document.createElementNS(ns, 'line');
                    var c = SEG[k];
                    l.setAttribute('x1', c[0]); l.setAttribute('y1', c[1]);
                    l.setAttribute('x2', c[2]); l.setAttribute('y2', c[3]);
                    l.setAttribute('pathLength', '1');
                    l.setAttribute('class', 'seg seg--' + layer);
                    l.dataset.seg = k;
                    svg.appendChild(l);
                });
            });
            cell.appendChild(svg);
        });

        function paint() {
            cells.forEach(function (cell) {
                var input = cell.querySelector('input');
                var on = DIGITS[(input.value || '').slice(-1)] || [];
                cell.classList.toggle('is-filled', on.length > 0);
                cell.querySelectorAll('.seg--ink').forEach(function (l) {
                    l.classList.toggle('on', on.indexOf(l.dataset.seg) !== -1);
                });
            });
        }
        cells.forEach(function (cell) {
            var input = cell.querySelector('input');
            input.addEventListener('input', paint);
            input.addEventListener('paste', function () { setTimeout(paint, 0); });
        });
        paint();
        return paint;
    };

    /* ---------- Весы: пружинная физика коромысла ---------- */
    BC.scales = function (svg) {
        var beam = svg.querySelector('[data-beam]');
        var panL = svg.querySelector('[data-pan="l"]');
        var panR = svg.querySelector('[data-pan="r"]');
        var pivot = (svg.getAttribute('data-pivot') || '200,90').split(',').map(Number);
        var arm = Number(svg.getAttribute('data-arm') || 120);
        var angle = 0, vel = 0, target = 0, nudge = 0, last = 0, raf = 0;

        function place() {
            var a = angle * Math.PI / 180, cos = Math.cos(a), sin = Math.sin(a);
            beam.setAttribute('transform', 'rotate(' + angle.toFixed(3) + ' ' + pivot[0] + ' ' + pivot[1] + ')');
            panL.setAttribute('transform', 'translate(' + (pivot[0] - arm * cos).toFixed(2) + ' ' + (pivot[1] - arm * sin).toFixed(2) + ')');
            panR.setAttribute('transform', 'translate(' + (pivot[0] + arm * cos).toFixed(2) + ' ' + (pivot[1] + arm * sin).toFixed(2) + ')');
        }

        function frame(now) {
            var dt = last ? Math.min((now - last) / 1000, 0.05) : 0.016;
            last = now;
            var goal = target + nudge;
            vel += (-(angle - goal) * 38 - vel * 5.2) * dt;
            angle += vel * dt;
            place();
            if (Math.abs(vel) > 0.01 || Math.abs(angle - goal) > 0.01) raf = requestAnimationFrame(frame);
            else { raf = 0; last = 0; }
        }
        function kick() { if (!raf) raf = requestAnimationFrame(frame); }

        if (BC.finePointer && !BC.reduceMotion) {
            svg.addEventListener('pointermove', function (e) {
                var r = svg.getBoundingClientRect();
                nudge = ((e.clientX - r.left) / r.width - 0.5) * 7;
                kick();
            });
            svg.addEventListener('pointerleave', function () { nudge = 0; kick(); });
        }

        place();
        return {
            lean: function (deg) {
                target = Math.max(-15, Math.min(15, deg));
                if (BC.reduceMotion) { angle = target; place(); } else kick();
            },
            shake: function (power) { vel += (Math.random() < 0.5 ? -1 : 1) * (power || 40); kick(); }
        };
    };

    /* ---------- Звуки ---------- */
    function play(id, volume) {
        var a = document.getElementById(id);
        if (!a) return;
        a.volume = volume;
        try { a.currentTime = 0; } catch (e) {}
        var p = a.play();
        if (p && p.catch) p.catch(function () {});
    }
    BC.play = play;

    /* ======================================================================
       Инициализация страницы
       ====================================================================== */
    document.addEventListener('DOMContentLoaded', function () {
        initTheme();
        initProfileMenu();
        initHands();
        initReveal();
        initServerToasts();
        initTilt();
        initSounds();
        initEasterEgg();
        var ready = function () { document.body.classList.add('is-ready'); };
        requestAnimationFrame(ready);
        setTimeout(ready, 120);
    });

    function initTheme() {
        var btn = document.getElementById('themeToggle');
        if (!btn) return;
        function label() {
            var dark = root.getAttribute('data-theme') === 'dark';
            btn.setAttribute('aria-label', dark ? 'Включить дневную тему' : 'Включить ночную тему');
        }
        window.toggleTheme = function () {
            var next = root.getAttribute('data-theme') === 'dark' ? 'light' : 'dark';
            root.classList.add('theme-anim');
            root.setAttribute('data-theme', next);
            try { localStorage.setItem('theme', next); } catch (e) {}
            label();
            setTimeout(function () { root.classList.remove('theme-anim'); }, 500);
        };
        btn.addEventListener('click', window.toggleTheme);
        label();
    }

    function initProfileMenu() {
        var menu = document.getElementById('profileMenu');
        var trigger = document.getElementById('profileTrigger');
        if (!menu || !trigger) return;
        function set(open) {
            menu.classList.toggle('is-open', open);
            trigger.setAttribute('aria-expanded', open ? 'true' : 'false');
        }
        window.toggleProfile = function () { set(!menu.classList.contains('is-open')); };
        trigger.addEventListener('click', window.toggleProfile);
        document.addEventListener('click', function (e) { if (!menu.contains(e.target)) set(false); });
        document.addEventListener('keydown', function (e) { if (e.key === 'Escape') set(false); });
    }

    // Элементы с data-hand получают нарисованный от руки круг или подчёркивание
    function initHands() {
        document.querySelectorAll('[data-hand]').forEach(function (el) {
            if (el.querySelector(':scope > .hand')) return;
            el.classList.add('has-hand');
            el.appendChild(BC.hand(el.getAttribute('data-hand')));
        });
    }

    function initReveal() {
        var els = document.querySelectorAll('[data-reveal], [data-stamp], [data-draw], .hand, .signature, [data-marker]');
        if (!('IntersectionObserver' in window) || BC.reduceMotion) {
            els.forEach(function (el) { el.classList.add('is-in'); });
            return;
        }
        var io = new IntersectionObserver(function (entries) {
            entries.forEach(function (en) {
                if (!en.isIntersecting) return;
                var el = en.target;
                var delay = parseInt(el.getAttribute('data-delay') || '0', 10);
                setTimeout(function () {
                    el.classList.add('is-in');
                    if (el.hasAttribute('data-stamp') && el.getAttribute('data-stamp') === 'loud') play('gavelClick', 0.18);
                }, delay);
                io.unobserve(el);
            });
        }, { threshold: 0.18, rootMargin: '0px 0px -6% 0px' });
        els.forEach(function (el) { io.observe(el); });
    }

    function initServerToasts() {
        document.querySelectorAll('.toast-message').forEach(function (t, i) {
            t.addEventListener('click', function () { dismissToast(t, 0); });
            dismissToast(t, 4600 + i * 400);
        });
    }

    // Лёгкий наклон «бумаги» за курсором
    function initTilt() {
        if (!BC.finePointer || BC.reduceMotion) return;
        document.querySelectorAll('[data-tilt]').forEach(function (el) {
            el.addEventListener('pointermove', function (e) {
                var r = el.getBoundingClientRect();
                var x = (e.clientX - r.left) / r.width - 0.5;
                var y = (e.clientY - r.top) / r.height - 0.5;
                el.style.setProperty('--tilt', (x * 1.6).toFixed(2) + 'deg');
                el.style.setProperty('--lift', (-4 - y * 3).toFixed(1) + 'px');
            });
            el.addEventListener('pointerleave', function () {
                el.style.removeProperty('--tilt');
                el.style.removeProperty('--lift');
            });
        });
    }

    function initSounds() {
        play('doorSound', 0.3);
        document.addEventListener('click', function (e) {
            if (e.target.closest('button, .btn, .folder, .seat, .card-cat, .opt-card')) play('gavelClick', 0.2);
        });
    }

    // Пасхалка: 15 быстрых кликов по логотипу — Верховный суд
    function initEasterEgg() {
        var logo = document.getElementById('logo');
        if (!logo) return;
        var count = 0, timer = null;
        logo.addEventListener('click', function (e) {
            e.preventDefault();
            count++;
            clearTimeout(timer);
            timer = setTimeout(function () { count = 0; }, 2000);
            logo.style.setProperty('--egg', Math.min(count / 15, 1));
            if (count < 15) return;
            count = 0;
            if (document.body.classList.contains('supreme-court')) return;
            document.body.classList.add('supreme-court');
            var name = logo.querySelector('.brand__name');
            if (name) name.textContent = 'ВЕРХОВНЫЙ БОРАВКО';
            var seal = document.createElement('div');
            seal.className = 'supreme-seal';
            seal.setAttribute('aria-hidden', 'true');
            seal.innerHTML = '<span class="stamp stamp--xl">Верховный суд<small>решение окончательное</small></span>';
            document.body.appendChild(seal);
            requestAnimationFrame(function () { seal.classList.add('is-in'); });
            play('organSound', 0.5);
        });
    }
})();
