"""Simulador del canal óptico entre la pantalla y la cámara.

Modela, en orden: pérdida de cuadro (drop), distancia (downscale), desenfoque
(filtro gaussiano pasa-bajos), brillo/contraste y ruido. Todas las funciones
reciben y devuelven imágenes uint8.
"""

from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np


def _to_uint8(arr: np.ndarray) -> np.ndarray:
    """Recorta a 0..255 y convierte a uint8."""
    return np.clip(np.rint(arr), 0, 255).astype(np.uint8)


def gaussian_blur(img: np.ndarray, sigma: float) -> np.ndarray:
    """Desenfoque gaussiano con `sigma` en píxeles. Si sigma <= 0 no cambia la imagen."""
    if sigma <= 0:
        return img.copy()
    return _to_uint8(cv2.GaussianBlur(img, (0, 0), sigma))


def add_noise(img: np.ndarray, std: float, rng: np.random.Generator) -> np.ndarray:
    """Suma ruido gaussiano de desvío `std` (en niveles de gris) y recorta a 0..255."""
    if std <= 0:
        return img.copy()
    noise = rng.normal(0.0, std, size=img.shape)
    return _to_uint8(img.astype(np.float64) + noise)


def adjust_brightness(img: np.ndarray, factor: float) -> np.ndarray:
    """Multiplica la intensidad por `factor` (luz/contraste) y recorta a 0..255."""
    return _to_uint8(img.astype(np.float64) * factor)


def downscale(img: np.ndarray, factor: float) -> np.ndarray:
    """Simula distancia: reduce la imagen por `factor` y la vuelve al tamaño original.

    La reducción usa INTER_AREA (promedia los píxeles perdidos) y la vuelta usa
    INTER_LINEAR. Con factor >= 1 la imagen no cambia.
    """
    if factor >= 1.0:
        return img.copy()
    h, w = img.shape[:2]
    small_w = max(1, int(round(w * factor)))
    small_h = max(1, int(round(h * factor)))
    small = cv2.resize(img, (small_w, small_h), interpolation=cv2.INTER_AREA)
    back = cv2.resize(small, (w, h), interpolation=cv2.INTER_LINEAR)
    return _to_uint8(back)


def gaussian_mtf(sigma: float, freqs: np.ndarray) -> np.ndarray:
    """Función de transferencia de modulación del desenfoque gaussiano.

    H(f) = exp(-2 * pi^2 * sigma^2 * f^2), con f en ciclos por píxel.
    """
    f = np.asarray(freqs, dtype=np.float64)
    return np.exp(-2.0 * np.pi**2 * sigma**2 * f**2)


def module_frequency(module_px: float) -> float:
    """Frecuencia fundamental de un patrón de módulos de `module_px` píxeles: 1/(2*module_px)."""
    return 1.0 / (2.0 * module_px)


@dataclass
class ChannelConfig:
    """Parámetros del canal óptico. Los valores por defecto no alteran la imagen."""

    blur_sigma: float = 0.0
    noise_std: float = 0.0
    brightness: float = 1.0
    scale: float = 1.0
    drop_prob: float = 0.0
    seed: int = 0


class OpticalChannel:
    """Aplica en orden: pérdida de cuadro -> distancia -> desenfoque -> brillo -> ruido."""

    def __init__(self, cfg: ChannelConfig) -> None:
        """Guarda la configuración y crea el generador aleatorio con `cfg.seed`."""
        self.cfg = cfg
        self.rng = np.random.default_rng(cfg.seed)

    def transmit(self, img: np.ndarray) -> np.ndarray | None:
        """Transmite un cuadro por el canal. Devuelve None si el cuadro se pierde."""
        if self.rng.random() < self.cfg.drop_prob:
            return None
        out = downscale(img, self.cfg.scale)
        out = gaussian_blur(out, self.cfg.blur_sigma)
        out = adjust_brightness(out, self.cfg.brightness)
        out = add_noise(out, self.cfg.noise_std, self.rng)
        return out
