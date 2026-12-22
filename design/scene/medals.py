"""Чеканит украшения сайта: медали достижений, раму портрета, таблички кнопок.

Каждая вещь описана картой высот. Свет лампы падает сверху слева, металл темнеет
в углублениях, а потом всё проходит тем же мазком, что и фоны.
"""
import math

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from paint import OUT, blur, kuwahara

rng = np.random.default_rng(5)
BRASS = [(0, (30, 13, 6)), (.25, (96, 52, 19)), (.5, (170, 106, 42)), (.75, (222, 163, 82)), (1, (255, 232, 172))]
WOOD = [(0, (16, 7, 6)), (.4, (54, 24, 16)), (.75, (98, 45, 26)), (1, (146, 78, 44))]


def ramp(t, stops):
    return np.dstack([np.interp(t, [s[0] for s in stops], [s[1][c] / 255 for s in stops]) for c in range(3)])


def soft(a, r):
    return blur(np.dstack([a] * 3), r)[..., 0]


def noise(h, w, ry, rx):
    n = Image.fromarray((rng.random((h // ry + 2, w // rx + 2)) * 255).astype('uint8')).resize((w, h), Image.BICUBIC)
    return np.asarray(n, float) / 255 - .5


def light(height, strength):
    """Освещённость рельефа 0..1: рассеянный свет, блик и тень в углублениях."""
    gy, gx = np.gradient(height * strength)
    n = np.dstack([-gx, -gy, np.ones_like(gx)])
    n /= np.linalg.norm(n, axis=2, keepdims=True)
    sun = np.array([-.5, -.62, .6])
    diffuse = np.clip(n @ (sun / np.linalg.norm(sun)), 0, 1)
    half = sun / np.linalg.norm(sun) + np.array([0, 0, 1])
    shine = np.clip(n @ (half / np.linalg.norm(half)), 0, 1) ** 34
    hollow = np.clip(soft(height, 9) - height, 0, 1)
    return .1 + .62 * diffuse + .34 * shine - .75 * hollow


def save(rgb, alpha, name, size):
    rgb = kuwahara(np.clip(rgb, 0, 1), 3)
    img = Image.fromarray((np.dstack([np.clip(rgb, 0, 1), np.clip(alpha, 0, 1)]) * 255).astype('uint8'))
    img.resize(size, Image.LANCZOS).save(OUT / name, quality=90)


# ---------- Рисунки на медалях: координаты от -1 до 1 ----------
S = 520


class Pen:
    def __init__(self, zoom=.62):
        self.k, self.zoom = 3, zoom
        self.im = Image.new('L', (S * self.k, S * self.k))
        self.d = ImageDraw.Draw(self.im)

    def p(self, pts):
        return [((x * self.zoom + 1) * S * self.k / 2, (y * self.zoom + 1) * S * self.k / 2) for x, y in pts]

    def poly(self, *pts, fill=255):
        self.d.polygon(self.p(pts), fill=fill)

    def line(self, *pts, w=.1, fill=255):
        px = self.p(pts)
        r = w * .62 * S * self.k / 4
        self.d.line(px, fill=fill, width=int(r * 2), joint='curve')
        for x, y in px:
            self.d.ellipse((x - r, y - r, x + r, y + r), fill=fill)

    def dot(self, x, y, r, fill=255):
        (a, b), (c, e) = self.p([(x - r, y - r), (x + r, y + r)])
        self.d.ellipse((a, b, c, e), fill=fill)

    def mask(self):
        return np.asarray(self.im.resize((S, S), Image.LANCZOS), float) / 255


def turn(pts, deg, at=(0, 0)):
    c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    return [(x * c - y * s + at[0], x * s + y * c + at[1]) for x, y in pts]


def box(w, h):
    return [(-w, -h), (w, -h), (w, h), (-w, h)]


def star(cx, cy, r):
    return [(cx + (r if i % 2 == 0 else r * .42) * math.sin(i * math.pi / 5),
             cy - (r if i % 2 == 0 else r * .42) * math.cos(i * math.pi / 5)) for i in range(10)]


def first(p):      # молоток судьи
    p.poly(*turn(box(.09, .72), -48, (.18, .12)))
    p.poly(*turn(box(.3, .24), 42, (-.28, -.32)))
    for side in (-1, 1):
        p.poly(*turn(box(.08, .31), 42, (-.28 + side * .3, -.32 + side * .27)))
    p.poly((-.85, .72), (.1, .72), (.18, .9), (-.93, .9))


def ten(p):        # римская десятка
    font = ImageFont.truetype('timesbd.ttf', int(S * p.k * .66))
    p.d.text((S * p.k / 2, S * p.k / 2), 'X', font=font, anchor='mm', fill=255)


def guess(p):      # глаз
    lid = [(x / 20, -.6 * math.cos(x / 20 * math.pi / 2)) for x in range(-20, 21)]
    p.poly(*lid, *[(x, -y) for x, y in reversed(lid)])
    p.poly(*[(x * .82, y * .76) for x, y in lid], *[(x * .82, -y * .76) for x, y in reversed(lid)], fill=0)
    p.dot(0, 0, .36); p.dot(0, 0, .16, 0); p.dot(-.1, -.12, .08)
    for x in (-.6, 0, .6):
        p.line((x, -.78 + .2 * abs(x)), (x * 1.22, -1 + .22 * abs(x)), w=.09)


def streak(p):     # три звезды подряд
    p.poly(*star(0, -.3, .62)); p.poly(*star(-.62, .5, .42)); p.poly(*star(.62, .5, .42))


def player(p):     # речь: облачко с репликой
    pts = [(-.95, -.7), (.95, -.7), (.95, .38), (-.1, .38), (-.5, .86), (-.46, .38), (-.95, .38)]
    p.poly(*pts); p.line(*pts, pts[0], w=.12)
    for y, x in ((-.44, .62), (-.16, .62), (.12, .2)):
        p.line((-.62, y), (x, y), w=.1, fill=0)


def event(p):      # молния
    p.poly((.28, -1), (-.62, .14), (-.08, .14), (-.3, 1), (.62, -.22), (.06, -.22))


def chaos(p):      # спираль
    p.line(*[(t * .062 * math.cos(t), t * .062 * math.sin(t)) for t in np.linspace(.6, 15.2, 150)], w=.17)


def modes(p):      # портик с пятью колоннами
    p.poly((-1, -.42), (0, -.98), (1, -.42)); p.dot(0, -.6, .1, 0)
    p.poly((-.92, -.34), (.92, -.34), (.92, -.2), (-.92, -.2))
    for i in range(-2, 3):
        p.poly(*[(x + i * .38, y + .2) for x, y in box(.1, .34)])
    p.poly((-.92, .6), (.92, .6), (.92, .72), (-.92, .72)); p.poly((-1, .78), (1, .78), (1, .92), (-1, .92))


def author(p):     # перо
    edge = [(math.sin(t * math.pi) * .3 * (1 - .3 * t), -1.05 + 1.45 * t) for t in np.linspace(0, 1, 30)]
    p.poly(*turn(edge + [(-x, y) for x, y in reversed(edge)], 34, (.06, .02)))
    p.line(*turn([(0, -.8), (0, .98)], 34, (.06, .02)), w=.05, fill=0)
    p.line(*turn([(0, .34), (0, .98)], 34, (.06, .02)), w=.08)
    for t in (-.3, .02):
        p.line(*turn([(0, t), (.3, t - .16)], 34, (.06, .02)), w=.04, fill=0)
    p.line((-.62, .92), (.7, .92), w=.08)


def liked(p):      # сердце
    p.poly(*[(16 * math.sin(t) ** 3 / 17, -(13 * math.cos(t) - 5 * math.cos(2 * t) - 2 * math.cos(3 * t)
             - math.cos(4 * t)) / 17) for t in np.linspace(0, 2 * math.pi, 90)])


yy, xx = np.mgrid[-1:1:S * 1j, -1:1:S * 1j]
R, A = np.hypot(xx, yy), np.arctan2(yy, xx)
step = lambda a, b: np.clip((R - a) / (b - a), 0, 1)
bump = lambda at, width: np.exp(-((R - at) / width) ** 2)
edge_alpha = np.clip((.985 - R) * S / 3, 0, 1)
patina = .1 * noise(S, S, 60, 60) + .07 * noise(S, S, 14, 14)


def medal(draw):
    pen = Pen(.55 if draw is modes else .62)
    draw(pen)
    m = pen.mask()
    beads = np.clip(1 - np.hypot(R - .83, (np.mod(A * 44 / (2 * math.pi), 1) - .5) * .118) / .036, 0, 1) ** .5
    height = .9 * bump(.93, .045) + .35 * bump(.745, .014) + .42 * beads + .12 * np.clip(R, 0, .73)
    height += .8 * soft(m, 2.4) + .3 * soft(m, 7)
    # Поле за рисунком темнее самого рисунка, иначе в мелком размере его не разобрать
    tone = light(height, 15) + patina - .16 * (R < .73) * (1 - m) + .1 * m
    save(ramp(tone, BRASS), edge_alpha, f'medal-{draw.__name__}.webp', (208, 208))


def frame():
    """Круглая рама: внутри пусто, туда ложится портрет."""
    leaves = .5 + .5 * np.cos(A * 36 + 9 * (R - .86) * np.sign(np.cos(A * 18)))
    height = .9 * bump(.95, .03) + .7 * bump(.765, .022) + .5 * bump(.86, .06) * (.55 + .45 * leaves)
    for deg in (45, 135, 225, 315):
        d = np.hypot(xx - .86 * math.cos(math.radians(deg)), yy - .86 * math.sin(math.radians(deg)))
        height = np.where(d < .085, .35 + .9 * np.sqrt(np.clip(1 - (d / .085) ** 2, 0, 1)), height)
    save(ramp(light(height, 15) + patina, BRASS), edge_alpha * np.clip((R - .735) * S / 3, 0, 1), 'frame.webp', (416, 416))


def plate(name, kind, w=480, h=200, notch=26):
    """Табличка с вогнутыми углами. Режется на девять частей через border-image."""
    y, x = np.mgrid[0:h, 0:w].astype(float)
    cx, cy = np.minimum(x, w - 1 - x), np.minimum(y, h - 1 - y)     # до ближайших сторон
    # Расстояние до края таблички с учётом круглых вырезов по углам
    d = np.minimum(np.minimum(cx, cy), np.hypot(cx, cy) - notch)
    alpha = np.clip(d - 1, 0, 1)
    lip = np.clip(d / 7, 0, 1)
    groove = np.exp(-((d - 14) / 2.4) ** 2)
    if kind == 'brass':
        tone = light(lip + -.5 * groove, 5) - .24 * (y / h) - .07 * (x / w) + .17
        tone += .09 * noise(h, w, 8, 90) + .06 * noise(h, w, 10, 14)
        rgb = ramp(tone, BRASS)
    else:
        tone = light(lip * .8, 5) - .1 + .2 * noise(h, w, 6, 200) + .13 * noise(h, w, 3, 90) - .1 * (y / h)
        rgb = ramp(tone, WOOD)
        # Инкрустация: тонкая латунная нить по контуру
        inlay = np.exp(-((d - 13) / 1.9) ** 2)[..., None]
        metal = ramp(.72 - .3 * (y / h) + .5 * noise(h, w, 30, 60), BRASS)
        rgb = rgb * (1 - inlay * .92) + metal * inlay * .92
        rgb *= (1 - .45 * np.exp(-((d - 18) / 2) ** 2))[..., None]
    save(rgb, alpha, name, (w, h))


if __name__ == '__main__':
    for d in (first, ten, guess, streak, player, event, chaos, modes, author, liked):
        medal(d)
    frame()
    plate('plate.webp', 'brass')
    plate('plank.webp', 'wood')
