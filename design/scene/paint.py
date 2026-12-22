"""Превращает кадры из raw/ в живописные фоны для сайта (static/img): мазок, свечение, цвет."""
from pathlib import Path
import sys

import numpy as np
from PIL import Image, ImageFilter

HERE = Path(__file__).resolve().parent
OUT = HERE.parent.parent / 'static' / 'img'


def box_mean(a, r):
    """Среднее по квадрату (r+1)x(r+1), левый верхний угол в пикселе."""
    c = np.pad(a, ((1, r), (1, r), (0, 0)), mode='edge').cumsum(0).cumsum(1)
    n = r + 1
    return (c[n:, n:] - c[:-n, n:] - c[n:, :-n] + c[:-n, :-n]) / (n * n)


def kuwahara(img, r):
    """Мазок кистью: каждый пиксель берёт цвет самого ровного из четырёх соседних пятен."""
    lum = img.mean(2, keepdims=True)
    p = np.pad(np.dstack([img, lum * lum, lum]), ((r, 0), (r, 0), (0, 0)), mode='edge')
    m = box_mean(p, r)
    h, w = img.shape[:2]
    var = m[..., 3] - m[..., 4] ** 2
    best, out = np.full((h, w), np.inf), np.zeros((h, w, 3))
    for dy, dx in ((0, 0), (0, r), (r, 0), (r, r)):
        y, x = np.minimum(np.arange(h) + dy, h + r - 1), np.minimum(np.arange(w) + dx, w + r - 1)
        v = var[np.ix_(y, x)]
        take = v < best
        best[take] = v[take]
        out[take] = m[np.ix_(y, x)][..., :3][take]
    return out


def blur(a, radius):
    im = Image.fromarray((np.clip(a, 0, 1) * 255).astype('uint8'))
    return np.asarray(im.filter(ImageFilter.GaussianBlur(radius)), float) / 255


def paint(name):
    img = np.asarray(Image.open(HERE / 'raw' / f'{name}.png').convert('RGB'), float) / 255
    h, w = img.shape[:2]
    rng = np.random.default_rng(4)
    # Неровность холста сбивает компьютерную гладкость, кисть собирает её в пятна
    noise = blur(np.repeat(rng.random((h, w, 1)), 3, 2), 2.2) - .5
    img = np.clip(img * (1 + noise * .8), 0, 1)
    art = kuwahara(kuwahara(img, 4), 3)
    art = art * .8 + img * .2
    glow = np.clip(art - .55, 0, 1)
    art = 1 - (1 - np.clip(art, 0, 1)) * (1 - blur(glow, 14) * .7) * (1 - blur(glow, 60) * .9)
    # Чёрный уводим в холодный, свет в тёплый
    lum = art.mean(2, keepdims=True)
    art = art + (1 - lum) ** 4 * np.array([.018, .026, .036]) + lum ** 2 * np.array([.02, .008, -.02])
    y, x = np.mgrid[-1:1:h * 1j, -1:1:w * 1j]
    art *= (1 - .32 * np.clip(x ** 2 * .7 + y ** 2 * .6, 0, 1) ** 1.5)[..., None]
    OUT.mkdir(exist_ok=True)
    Image.fromarray((np.clip(art, 0, 1) * 255).astype('uint8')).save(OUT / f'{name}.webp', quality=88)


for shot in sys.argv[1:] or [f.stem for f in (HERE / 'raw').glob('*.png')]:
    paint(shot)
