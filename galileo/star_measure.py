# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2025-2026 Gord Tulloch

"""Measuring the size of the stars in a frame: the half-flux radius (HFR), with its uncertainty (FOC-150).

One function, :func:`measure_stars`, for autofocus, manual focus, aberration inspection, the refocus trigger,
the session history and frame statistics. It never returns a stand-in number: a frame it cannot measure has
``hfr=None`` and a ``reason``.

It holds the GIL (SEP), so callers send it to the shared process pool (``galileo.core.compute``); it is
therefore module-level and takes only picklable arguments.
"""

from __future__ import annotations

import inspect
import logging
import math
from dataclasses import dataclass, replace

logger = logging.getLogger(__name__)

# A star's full width at half maximum is twice its half-flux radius (exactly, for a Gaussian).
FWHM_PER_HFR = 2.0

DETECT_SIGMA = 3.0
MIN_AREA = 10                  # more than the 3x3 filter can spread one bright pixel over
MAX_ELONGATION = 1.6
SATURATION_FRACTION = 0.98     # of the camera's largest value
MAX_STARS = 60                 # the best by signal-to-noise
MIN_STARS = 3
MIN_UNCERTAINTY = 0.03         # as a fraction of the HFR
# A faint, well-defocused ring is found only in pieces, each reading as a small star. When few stars are
# found, the frame is looked at again with its pixels averaged in blocks, where the whole ring stands out.
FEW_STARS = 10
COARSE = 4                     # block size of the second look
COARSE_MIN_HFR = 6.0           # frame pixels; below this the blocks are too big to measure the star
COARSE_RATIO = 1.3             # the second look replaces the first when it reads this much larger

PIXEL_BLUR = 0.17              # HFR squared that a pixel's own width adds to a star, in pixels squared
HOT_SIGMA = 4.0
HOT_NEIGHBOUR_FRACTION = 0.1   # a spike is isolated when its neighbours hold less than this of its height


@dataclass(frozen=True)
class StarMeasurement:
    """The stars of one frame. ``hfr`` and ``uncertainty`` are in pixels of the frame as captured, and are
    ``None`` together when there is no value, with ``reason`` saying why."""

    hfr: float | None = None
    uncertainty: float | None = None
    stars_used: int = 0
    stars_detected: int = 0
    reason: str = ""

    @property
    def fwhm(self) -> float | None:
        return None if self.hfr is None else self.hfr * FWHM_PER_HFR


def describe(hfr: float | None) -> str:
    """An HFR as screens and logs show it."""
    return "--" if hfr is None else f"{hfr:.2f}"


async def camera_measure_options(camera, *, binning: int = 1) -> dict:
    """The keyword arguments :func:`measure_stars` needs for *camera*'s frames: its Bayer pattern (none
    when it is binned, which has already mixed the colours) and the largest value it can report."""
    options: dict = {}
    for key, name in (("bayer_pattern", "get_bayer_pattern"), ("saturation", "get_max_adu")):
        getter = getattr(camera, name, None)
        if not callable(getter) or (key == "bayer_pattern" and binning > 1):
            continue
        try:
            value = getter()
            if inspect.isawaitable(value):
                value = await value
        except Exception:
            logger.debug("Camera did not answer %s", name, exc_info=True)
            continue
        if key == "bayer_pattern" and isinstance(value, str) and len(value) == 4:
            options[key] = value
        elif key == "saturation" and isinstance(value, (int, float)) and value > 0:
            options[key] = float(value)
    return options


def measure_stars(frame, *, bayer_pattern: str | None = None, saturation: float | None = None,
                  dark_path: str | None = None) -> StarMeasurement:
    """Measure the stars in *frame*.

    *bayer_pattern* marks a one-shot-colour mosaic: each 2x2 cell is averaged to one pixel, measured, and
    the radius doubled. *saturation* is the camera's largest value; stars reaching it are not used. *dark_path*
    is a dark master to subtract first."""
    try:
        return _measure(frame, bayer_pattern, saturation, dark_path)
    except Exception as exc:
        logger.exception("Star detection failed")
        return StarMeasurement(reason=f"star detection failed: {exc}")


def _to_2d(array):
    """One plane from a colour image (``(height, width, 3)`` from Alpaca, plane-first from a FITS cube)."""
    if array.ndim <= 2:
        return array
    if array.shape[-1] in (3, 4):
        colour_axis = array.ndim - 1
    elif array.shape[0] in (3, 4):
        colour_axis = 0
    else:
        colour_axis = min(range(array.ndim), key=lambda axis: array.shape[axis])
    return array.mean(axis=colour_axis)


def _without_pixel_blur(radii):
    """Take the width of a pixel out of the measured radii, so that barely sampled stars do not read large.
    Continuous and increasing, so a smaller star never reads bigger than a larger one."""
    import numpy as np
    return np.sqrt(np.maximum(radii ** 2 - PIXEL_BLUR, 0.5 * radii ** 2))


def _replace_hot_pixels(data, rms: float, saturated) -> None:
    """Replace isolated spikes, in place, with the median of the 3x3 pixels around them. A star's peak is
    left alone because its neighbours are well above the background too."""
    import numpy as np
    if min(data.shape) < 3:
        return
    ys, xs = np.nonzero(data[1:-1, 1:-1] > HOT_SIGMA * rms)
    if not len(ys):
        return
    ys, xs = ys + 1, xs + 1
    around = np.stack([data[ys + dy, xs + dx] for dy in (-1, 0, 1) for dx in (-1, 0, 1) if dy or dx])
    values = data[ys, xs]
    isolated = np.median(around, axis=0) < np.maximum(3.0 * rms, HOT_NEIGHBOUR_FRACTION * values)
    if not isolated.any():
        return
    ys, xs = ys[isolated], xs[isolated]
    data[ys, xs] = np.median(np.vstack([around[:, isolated], values[isolated]]), axis=0)
    if saturated is not None:
        saturated[ys, xs] = False


def _measure(frame, bayer_pattern, saturation, dark_path) -> StarMeasurement:
    import numpy as np

    raw = np.asarray(frame)
    colour_planes = raw.ndim > 2
    array = _to_2d(raw)
    if array.ndim != 2 or min(array.shape) < 16:
        return StarMeasurement(reason="the frame is not an image")
    if array.min() == array.max():
        return StarMeasurement(reason="no stars detected (the frame is blank)")

    if saturation is None and raw.dtype.kind in "ui" and raw.dtype.itemsize <= 2:
        saturation = float(np.iinfo(raw.dtype).max)
    saturated = None
    if saturation:
        saturated = array >= SATURATION_FRACTION * saturation

    data = np.array(array, dtype=np.float32, order="C")
    if dark_path:
        from galileo.dark_master import load_master_data
        dark = load_master_data(dark_path)
        if dark.shape == data.shape:
            data -= dark

    scale = 1
    if bayer_pattern and not colour_planes:
        data = _block_mean(data, 2)
        if saturated is not None:
            saturated = _block_mean(saturated.astype(np.float32), 2) > 0
        scale = 2

    data, rms = _subtract_background(data)
    if rms is None:
        return StarMeasurement(reason="no stars detected")
    _replace_hot_pixels(data, rms, saturated)

    result = _measure_plane(data, rms, saturated)
    if result.stars_used < FEW_STARS and min(data.shape) >= 16 * COARSE:
        coarse, coarse_rms = _subtract_background(_block_mean(data, COARSE))
        if coarse_rms is not None:
            coarse_saturated = None
            if saturated is not None:
                coarse_saturated = _block_mean(saturated.astype(np.float32), COARSE) > 0
            second = _scaled(_measure_plane(coarse, coarse_rms, coarse_saturated), COARSE)
            if (second.hfr is not None and second.hfr * scale >= COARSE_MIN_HFR
                    and (result.hfr is None or second.hfr > COARSE_RATIO * result.hfr)):
                result = second
    return _scaled(result, scale)


def _block_mean(data, block: int):
    """*data* with each *block* x *block* square averaged into one pixel."""
    import numpy as np
    height, width = data.shape[0] // block, data.shape[1] // block
    cropped = data[:height * block, :width * block]
    return np.ascontiguousarray(cropped.reshape(height, block, width, block).mean(axis=(1, 3)), dtype=np.float32)


def _scaled(result: StarMeasurement, scale: int) -> StarMeasurement:
    if scale == 1 or result.hfr is None:
        return result
    return replace(result, hfr=scale * result.hfr, uncertainty=scale * result.uncertainty)


def _subtract_background(data):
    """Take the background off *data*, in place, and return ``(data, the noise)``; the noise is ``None``
    for a blank frame."""
    import numpy as np
    import sep
    background = sep.Background(data)
    background.subfrom(data)
    rms = float(background.globalrms)
    if not math.isfinite(rms) or rms <= 0:
        spread = float(np.std(data))
        if spread <= 0:
            return data, None
        rms = 1e-3 * spread
    return data, rms


def _measure_plane(data, rms: float, saturated) -> StarMeasurement:
    """The measurement of one background-subtracted image, in that image's pixels."""
    import numpy as np
    import sep

    sep.set_extract_pixstack(max(sep.get_extract_pixstack(), 2_000_000))
    kernel = np.array([[1.0, 2.0, 1.0], [2.0, 4.0, 2.0], [1.0, 2.0, 1.0]])
    objects = sep.extract(data, DETECT_SIGMA, err=rms, filter_kernel=kernel, minarea=MIN_AREA,
                          deblend_cont=1.0)
    detected = len(objects)
    if not detected:
        return StarMeasurement(reason="no stars detected")

    height, width = data.shape
    x, y = objects["x"], objects["y"]
    size = np.sqrt(objects["npix"] / math.pi)                      # radius of a disc of the detected area
    aperture = np.clip(3.0 * size, 6.0, 150.0)
    keep = (objects["a"] <= MAX_ELONGATION * np.maximum(objects["b"], 1e-3)) & (objects["flux"] > 0)
    keep &= (x > 1.5 * size) & (y > 1.5 * size) & (x < width - 1 - 1.5 * size) & (y < height - 1 - 1.5 * size)
    keep &= (objects["flag"] & sep.OBJ_TRUNC) == 0
    snr = objects["flux"] / (rms * np.sqrt(objects["npix"]))

    chosen: list[int] = []
    for i in np.argsort(snr)[::-1]:
        if not keep[i] or len(chosen) >= MAX_STARS:
            continue
        if saturated is not None:
            r = int(size[i]) + 2
            y0, x0 = max(0, int(y[i]) - r), max(0, int(x[i]) - r)
            if saturated[y0:int(y[i]) + r + 1, x0:int(x[i]) + r + 1].any():
                continue
        # A neighbour close enough to put a real share of its light in this star's aperture.
        near = np.hypot(x - x[i], y - y[i]) < 1.5 * (size + size[i])
        near[i] = False
        if np.any(objects["flux"][near] > 0.1 * objects["flux"][i]):
            continue
        chosen.append(int(i))

    radii = np.empty(0)
    if chosen:
        radii, _flags = sep.flux_radius(data, x[chosen], y[chosen], aperture[chosen], 0.5, subpix=5)
        radii = _without_pixel_blur(radii[np.isfinite(radii) & (radii > 0)])
    if len(radii) < MIN_STARS:
        return StarMeasurement(stars_used=len(radii), stars_detected=detected,
                               reason=f"only {len(radii)} usable star(s) of {detected} detected")
    hfr = float(np.median(radii))
    spread = 1.4826 * float(np.median(np.abs(radii - hfr)))
    uncertainty = max(spread / math.sqrt(len(radii)), MIN_UNCERTAINTY * hfr)
    return StarMeasurement(hfr=hfr, uncertainty=uncertainty, stars_used=len(radii), stars_detected=detected)
