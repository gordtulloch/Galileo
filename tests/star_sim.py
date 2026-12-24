# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch

"""A synthetic camera frame of stars: a disc or ring (the defocused aperture) blurred by seeing, with sky,
read and shot noise, hot pixels, saturation and an optional Bayer mosaic.

``true_hfr`` is the radius holding half the light of the noiseless, unpixelated profile, computed from the
same image the stars are drawn from, so a measurement is judged against optics rather than another estimator.
"""

from __future__ import annotations

from functools import lru_cache

import numpy as np
from scipy.ndimage import gaussian_filter

OVERSAMPLE = 8
SKY = 500.0
READ_NOISE = 8.0
MAX_ADU = 65535
BAYER_GAIN = {"R": 0.55, "G": 1.0, "B": 0.75}      # how much of the light each colour passes


@lru_cache(maxsize=64)
def _profile(radius: float, seeing_sigma: float, obstruction: float) -> np.ndarray:
    """The star on a grid OVERSAMPLE times finer than the pixels, summing to 1, centred on the middle cell."""
    half = int((radius + 4 * seeing_sigma + 2) * OVERSAMPLE)
    r = np.hypot(*np.mgrid[-half:half + 1, -half:half + 1]) / OVERSAMPLE
    aperture = (((r <= radius) & (r >= obstruction * radius)) if radius > 0 else (r == 0)).astype(float)
    image = gaussian_filter(aperture, seeing_sigma * OVERSAMPLE, mode="constant")
    return image / image.sum()


def true_hfr(radius: float, seeing_sigma: float = 1.3, obstruction: float = 0.35) -> float:
    profile = _profile(radius, seeing_sigma, obstruction)
    half = profile.shape[0] // 2
    r = (np.hypot(*np.mgrid[-half:half + 1, -half:half + 1]) / OVERSAMPLE).ravel()
    order = np.argsort(r)
    total = np.cumsum(profile.ravel()[order])
    return float(np.interp(0.5, total, r[order]))


class StarField:
    """A fixed set of stars that can be rendered at any defocus. *bright* stars saturate."""

    def __init__(self, seed: int = 1, *, size: int = 900, stars: int = 90, flux=(2e4, 4e5), bright: int = 0,
                 hot_pixels: int = 0, bayer: str | None = None) -> None:
        rng = np.random.default_rng(seed)
        margin = 50
        self.size, self.bayer = size, bayer
        # One star per cell of a grid, jittered, so that stars do not merge even well out of focus.
        cells = max(1, int(np.ceil(np.sqrt(stars + bright))))
        pitch = (size - 2 * margin) / cells
        picks = rng.permutation(cells * cells)[:stars + bright]
        self.x = margin + (picks % cells + rng.uniform(0.25, 0.75, len(picks))) * pitch
        self.y = margin + (picks // cells + rng.uniform(0.25, 0.75, len(picks))) * pitch
        self.flux = np.concatenate([np.exp(rng.uniform(*np.log(flux), stars)), np.full(bright, 3e7)])
        self.hot = [(int(rng.integers(0, size)), int(rng.integers(0, size)), float(rng.uniform(3000, MAX_ADU)))
                    for _ in range(hot_pixels)]
        self._seed = seed
        self._frames = 0

    def render(self, radius: float, *, seeing_sigma: float = 1.3, obstruction: float = 0.35,
               transparency: float = 1.0) -> np.ndarray:
        profile = _profile(round(float(radius), 2), seeing_sigma, obstruction)
        half = profile.shape[0] // 2
        reach = half // OVERSAMPLE + 2
        light = np.zeros((self.size, self.size))
        for x, y, flux in zip(self.x, self.y, self.flux, strict=True):
            ix, iy = int(x), int(y)
            fine = np.zeros(((2 * reach + 1) * OVERSAMPLE,) * 2)
            top = reach * OVERSAMPLE + int((y - iy) * OVERSAMPLE) - half
            left = reach * OVERSAMPLE + int((x - ix) * OVERSAMPLE) - half
            fine[top:top + profile.shape[0], left:left + profile.shape[1]] = profile
            pixels = fine.reshape(2 * reach + 1, OVERSAMPLE, 2 * reach + 1, OVERSAMPLE).sum(axis=(1, 3))
            y0, x0 = max(0, iy - reach), max(0, ix - reach)
            y1, x1 = min(self.size, iy + reach + 1), min(self.size, ix + reach + 1)
            light[y0:y1, x0:x1] += flux * pixels[y0 - iy + reach:y1 - iy + reach, x0 - ix + reach:x1 - ix + reach]
        light *= transparency
        sky = np.full_like(light, SKY)
        if self.bayer:
            gain = np.array([BAYER_GAIN[c] for c in self.bayer]).reshape(2, 2)
            tiled = np.tile(gain, (self.size // 2, self.size // 2))
            light, sky = light * tiled, sky * tiled
        self._frames += 1
        rng = np.random.default_rng((self._seed, self._frames))
        image = rng.poisson(light + sky).astype(float) + rng.normal(0, READ_NOISE, light.shape)
        for x, y, value in self.hot:
            image[y, x] = value
        return np.clip(np.rint(image), 0, MAX_ADU).astype(np.uint16)
