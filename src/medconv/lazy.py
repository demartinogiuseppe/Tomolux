"""Lazily decoded slice stacks, so large series open instantly and use little memory.

A ``LazyStack`` stands in for the ``(N, H, W)`` float32 array of a single-frame DICOM
series. Indexing one slice (``stack[i]``, ``stack[i, r, c]``, iteration) decodes just
that file and keeps the most recent slices in a small cache. Operations that need the
whole volume (MPR reformats, slicing, ``np.asarray``) build the full array on demand,
after the usual memory check.
"""

from __future__ import annotations

import os
import warnings
from collections import OrderedDict
from collections.abc import Callable, Iterator
from pathlib import Path

import numpy as np

from .security import check_size

DEFAULT_LAZY_MB = 256
CACHE_SLICES = 64


def lazy_threshold_bytes() -> int:
    """Series larger than this are loaded lazily (env MEDCONV_LAZY_MB, default 256 MB)."""
    try:
        mb = int(os.environ.get("MEDCONV_LAZY_MB", DEFAULT_LAZY_MB))
    except ValueError:
        mb = DEFAULT_LAZY_MB
    return max(0, mb) * 1024 * 1024


class LazyStack:
    ndim = 3
    dtype = np.dtype(np.float32)

    def __init__(
        self,
        files: list[Path],
        rows: int,
        cols: int,
        decode: Callable[[Path], np.ndarray],
        cache_size: int = CACHE_SLICES,
    ):
        self.files = list(files)
        self.shape = (len(self.files), rows, cols)
        self._decode = decode
        self._cache: OrderedDict[int, np.ndarray] = OrderedDict()
        self._cache_size = max(1, cache_size)
        self._full: np.ndarray | None = None

    # ------------------------------------------------------------------ single slices

    def __len__(self) -> int:
        return self.shape[0]

    @property
    def size(self) -> int:
        return int(np.prod(self.shape))

    def frame(self, index: int) -> np.ndarray:
        n = self.shape[0]
        if index < 0:
            index += n
        if not 0 <= index < n:
            raise IndexError(index)
        if self._full is not None:
            return self._full[index]
        cached = self._cache.get(index)
        if cached is not None:
            self._cache.move_to_end(index)
            return cached
        try:
            arr = np.asarray(self._decode(self.files[index]), dtype=np.float32)
            if arr.shape != self.shape[1:]:
                raise ValueError(f"slice size {arr.shape} differs from the series {self.shape[1:]}")
        except Exception as exc:  # noqa: BLE001 - one bad slice must not break the series
            warnings.warn(f"{self.files[index].name}: {exc}; shown as a blank slice", stacklevel=2)
            arr = np.zeros(self.shape[1:], np.float32)
        self._cache[index] = arr
        while len(self._cache) > self._cache_size:
            self._cache.popitem(last=False)
        return arr

    def __getitem__(self, key):
        if isinstance(key, (int, np.integer)):
            return self.frame(int(key))
        if isinstance(key, tuple) and key and isinstance(key[0], (int, np.integer)):
            return self.frame(int(key[0]))[key[1:]]
        return self.materialize()[key]

    def __iter__(self) -> Iterator[np.ndarray]:
        for i in range(self.shape[0]):
            yield self.frame(i)

    # ------------------------------------------------------------------ whole volume

    def materialize(self) -> np.ndarray:
        """Full (N, H, W) array, built once and kept (e.g. for MPR)."""
        if self._full is None:
            check_size(float(self.size) * 4, "series")
            out = np.empty(self.shape, np.float32)
            for i in range(self.shape[0]):
                out[i] = self.frame(i)
            self._full = out
            self._cache.clear()
        return self._full

    def __array__(self, dtype=None, copy=None):
        arr = self.materialize()
        return arr.astype(dtype) if dtype is not None else arr

    def astype(self, dtype, **kwargs) -> np.ndarray:
        return self.materialize().astype(dtype, **kwargs)

    def min(self) -> float:
        return float(min(f.min() for f in self))

    def max(self) -> float:
        return float(max(f.max() for f in self))

    def sample(self, count: int = 16) -> np.ndarray:
        """A few evenly spaced slices, enough for an automatic window."""
        idx = np.unique(np.linspace(0, self.shape[0] - 1, min(count, self.shape[0])).round().astype(int))
        return np.stack([self.frame(int(i)) for i in idx])


def sample_frames(frames, count: int = 16) -> np.ndarray:
    """Array of (a sample of) the frames, without forcing a lazy stack to load fully."""
    return frames.sample(count) if isinstance(frames, LazyStack) else frames


def frame_min_max(frames) -> tuple[float, float]:
    if isinstance(frames, LazyStack):
        return frames.min(), frames.max()
    return float(frames.min()), float(frames.max())
