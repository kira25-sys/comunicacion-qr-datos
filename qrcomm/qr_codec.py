"""Codificación y decodificación de códigos QR (capa de imagen).

Usa segno para generar el QR (matriz de módulos, sin archivos temporales) y
OpenCV (cv2.QRCodeDetector) para leerlo de una imagen. Las imágenes son
arreglos uint8 en escala de grises: 0 = módulo oscuro, 255 = módulo claro.

Causa de las fallas medidas: el detector de OpenCV falla con algunas
combinaciones de máscara y margen blanco (quiet zone) aunque el QR sea válido.
Por eso el decodificador reintenta con variantes de la imagen, y el
codificador verifica que el QR se pueda leer y elige otra máscara si hace falta.
"""

from __future__ import annotations

from collections.abc import Iterator

import segno
import numpy as np
import cv2

# Alfabeto del modo alfanumérico del QR (5,5 bits por carácter).
ALPHANUMERIC_CHARS = frozenset("0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ $%*+-./:")

_LEVELS = ("L", "M", "Q", "H")
_MASKS = range(8)


def _make_qr(text: str, error: str, mask: int | None = None) -> segno.QRCode:
    """Genera el QR de `text` con el nivel de corrección `error` (L, M, Q o H).

    Usa modo alfanumérico si todos los caracteres están en ALPHANUMERIC_CHARS;
    si no, deja que segno elija el modo. No fuerza el aumento automático del nivel.
    Si `mask` es None, segno elige la máscara por defecto.
    """
    level = error.upper()
    if level not in _LEVELS:
        raise ValueError(f"Nivel de corrección inválido: {error!r}")
    mode = "alphanumeric" if all(c in ALPHANUMERIC_CHARS for c in text) else None
    kwargs = {} if mask is None else {"mask": mask}
    return segno.make_qr(text, error=level.lower(), mode=mode, boost_error=False, **kwargs)


def _render(qr: segno.QRCode, scale: int, border: int) -> np.ndarray:
    """Convierte la matriz de un QR en imagen uint8 (0 oscuro, 255 claro)."""
    rows = qr.matrix_iter(scale=scale, border=border, verbose=False)
    # matrix_iter entrega 0x1 para módulo oscuro y 0x0 para claro.
    modules = np.array([np.frombuffer(bytes(row), dtype=np.uint8) for row in rows])
    return np.where(modules == 1, 0, 255).astype(np.uint8)


def text_to_qr_image(
    text: str,
    error: str = "M",
    scale: int = 8,
    border: int = 4,
    verify: bool = True,
) -> np.ndarray:
    """Convierte `text` en una imagen QR en escala de grises.

    Args:
        text: texto a codificar.
        error: nivel de corrección de errores de Reed-Solomon ("L", "M", "Q" o "H").
        scale: píxeles por módulo.
        border: módulos de margen blanco alrededor del código.
        verify: si es True, comprueba con decode_qr_image que el QR se lea. Si no
            se lee, prueba las máscaras 0..7 y devuelve la primera que sí se lee.
            Si ninguna se lee, devuelve la máscara por defecto de segno.

    Returns:
        Arreglo 2D uint8 con 0 en módulos oscuros y 255 en claros.
    """
    img = _render(_make_qr(text, error), scale, border)
    if not verify or text in decode_qr_image(img):
        return img
    for mask in _MASKS:
        candidata = _render(_make_qr(text, error, mask=mask), scale, border)
        if text in decode_qr_image(candidata):
            return candidata
    return img


def qr_version(text: str, error: str = "M") -> int:
    """Devuelve la versión (1..40) del QR que se usa para codificar `text`."""
    return int(_make_qr(text, error).version)


def _variantes(gray: np.ndarray) -> Iterator[np.ndarray]:
    """Imágenes a probar, en orden: original, margen extra, x2 y binarizada (Otsu)."""
    yield gray

    h, w = gray.shape[:2]
    pad = max(1, int(round(0.10 * max(h, w))))
    yield cv2.copyMakeBorder(gray, pad, pad, pad, pad, cv2.BORDER_CONSTANT, value=255)

    yield cv2.resize(gray, None, fx=2, fy=2, interpolation=cv2.INTER_NEAREST)

    _, binaria = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    yield binaria


def _decodificar_una(gray: np.ndarray) -> list[str]:
    """Intenta detectAndDecodeMulti y, si no da nada, detectAndDecode."""
    detector = cv2.QRCodeDetector()
    textos: list[str] = []

    ok, decoded, _points, _straight = detector.detectAndDecodeMulti(gray)
    if ok:
        textos.extend(d for d in decoded if d)

    if not textos:
        single, _points, _straight = detector.detectAndDecode(gray)
        if single:
            textos.append(single)
    return textos


def decode_qr_image(img: np.ndarray) -> list[str]:
    """Decodifica todos los QR de una imagen (gris o BGR).

    Prueba en cascada (cortando en el primer resultado no vacío): la imagen tal
    cual, con margen blanco extra (10% del lado), agrandada x2 con INTER_NEAREST
    y binarizada con Otsu. En cada variante usa detectAndDecodeMulti y, si no da
    nada, detectAndDecode. Devuelve los textos no vacíos, sin repetir y en orden.
    Nunca lanza excepción: ante cualquier error devuelve lista vacía.
    """
    try:
        gray = img
        if gray.ndim == 3:
            gray = cv2.cvtColor(gray, cv2.COLOR_BGR2GRAY)
        if gray.dtype != np.uint8:
            gray = np.clip(gray, 0, 255).astype(np.uint8)
    except Exception:
        return []

    for variante in _variantes(gray):
        try:
            textos = _decodificar_una(variante)
        except Exception:
            continue
        vistos: list[str] = []
        for t in textos:
            if t and t not in vistos:
                vistos.append(t)
        if vistos:
            return vistos
    return []
