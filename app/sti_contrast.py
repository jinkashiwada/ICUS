"""Shared contrast mapping for STI preview and publication exports."""
import numpy as np


def contrast_lut(pixels, valid):
    counts = np.bincount(pixels[valid != 0], minlength=256).cumsum()
    levels = np.arange(256, dtype=float)
    if not counts[-1]:
        return levels.astype(np.uint8)
    low, high = np.searchsorted(counts, counts[-1] * np.array([.02, .98]))
    # Limit amplification in nearly uniform regions.
    if high - low < 32:
        middle = (low + high) / 2
        low = np.clip(middle - 16, 0, 223)
        high = low + 32
    return np.rint(np.clip((levels - low) * (255 / (high - low)), 0, 255)).astype(np.uint8)
