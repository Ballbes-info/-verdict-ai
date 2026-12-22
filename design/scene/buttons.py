"""Рисует фактуры кнопок (латунь и дерево) тем же мазком, что и фоны."""
import numpy as np
from PIL import Image

from paint import OUT, blur, kuwahara

rng = np.random.default_rng(11)
H, W = 160, 720
y, x = np.mgrid[0:1:H * 1j, 0:1:W * 1j]


def streaks(rx, ry):
    n = Image.fromarray((rng.random((H // ry + 2, W // rx + 2)) * 255).astype('uint8')).resize((W, H), Image.BICUBIC)
    return np.asarray(n, float) / 255 - .5


def ramp(t, stops):
    pos = [s[0] for s in stops]
    return np.dstack([np.interp(t, pos, [s[1][c] / 255 for s in stops]) for c in range(3)])


def save(img, name):
    img = kuwahara(kuwahara(np.clip(img, 0, 1), 4), 2)
    Image.fromarray((np.clip(img, 0, 1) * 255).astype('uint8')).save(OUT / name, quality=90)


# Латунь: свет лампы падает сверху слева, к правому краю металл темнеет
light = .78 - .42 * y - .2 * x + .2 * np.exp(-((x - .22) / .16) ** 2) + .16 * streaks(60, 9) + .12 * streaks(14, 12)
save(ramp(light, [(0, (92, 50, 18)), (.35, (164, 98, 38)), (.65, (214, 150, 68)), (1, (250, 212, 136))]), 'brass.webp')
# Дерево: длинные волокна, тёплый отсвет слева
grain = .42 + .3 * streaks(180, 5) + .18 * streaks(90, 3) - .16 * x - .12 * y
save(ramp(grain, [(0, (22, 10, 8)), (.4, (58, 26, 17)), (.8, (104, 48, 27)), (1, (140, 70, 38))]), 'wood.webp')
