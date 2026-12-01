"""Lectura y escritura de video (MP4 con OpenCV) y GIF (con Pillow).

Convención: los cuadros en color son BGR (como los entrega OpenCV). Los cuadros
en escala de grises (2D) se convierten a BGR al escribir el video.
"""

from __future__ import annotations

from collections.abc import Iterable, Iterator

import cv2
import numpy as np
from PIL import Image


def write_video(frames: Iterable[np.ndarray], path: str, fps: float, repeat_each: int = 1) -> int:
    """Escribe los cuadros en un MP4 (códec mp4v).

    Cada cuadro se escribe `repeat_each` veces. Los cuadros en gris se convierten
    a BGR y todos se redimensionan al tamaño del primero.

    Returns:
        Cantidad de cuadros escritos (contando repeticiones). 0 si no hay cuadros.
    """
    if repeat_each < 1:
        raise ValueError("repeat_each debe ser >= 1")

    writer: cv2.VideoWriter | None = None
    size: tuple[int, int] | None = None
    escritos = 0
    try:
        for frame in frames:
            img = np.asarray(frame)
            if img.dtype != np.uint8:
                img = np.clip(img, 0, 255).astype(np.uint8)
            if img.ndim == 2:
                img = cv2.cvtColor(img, cv2.COLOR_GRAY2BGR)

            if writer is None:
                h, w = img.shape[:2]
                size = (w, h)
                writer = cv2.VideoWriter(path, cv2.VideoWriter_fourcc(*"mp4v"), fps, size)
                if not writer.isOpened():
                    raise RuntimeError(f"No se pudo abrir el video para escribir: {path}")

            if (img.shape[1], img.shape[0]) != size:
                img = cv2.resize(img, size, interpolation=cv2.INTER_LINEAR)

            for _ in range(repeat_each):
                writer.write(img)
                escritos += 1
    finally:
        if writer is not None:
            writer.release()
    return escritos


def write_gif(frames: list[np.ndarray], path: str, fps: float) -> None:
    """Escribe una animación GIF con Pillow (duración 1000/fps ms por cuadro, loop infinito).

    Los cuadros en color se interpretan como BGR; los de gris como L.
    """
    if not frames:
        raise ValueError("No hay cuadros para escribir el GIF")

    imagenes: list[Image.Image] = []
    for frame in frames:
        arr = np.asarray(frame)
        if arr.dtype != np.uint8:
            arr = np.clip(arr, 0, 255).astype(np.uint8)
        if arr.ndim == 3:
            arr = arr[:, :, ::-1]  # BGR -> RGB
            imagenes.append(Image.fromarray(np.ascontiguousarray(arr), mode="RGB"))
        else:
            imagenes.append(Image.fromarray(arr, mode="L"))

    imagenes[0].save(
        path,
        save_all=True,
        append_images=imagenes[1:],
        duration=int(round(1000.0 / fps)),
        loop=0,
    )


def read_video_frames(path: str, step: int = 1) -> Iterator[np.ndarray]:
    """Itera los cuadros BGR de un video, tomando 1 de cada `step`.

    Libera el archivo al terminar o si el generador se cierra antes.
    Lanza FileNotFoundError si el video no se puede abrir.
    """
    if step < 1:
        raise ValueError("step debe ser >= 1")

    cap = cv2.VideoCapture(path)
    if not cap.isOpened():
        cap.release()
        raise FileNotFoundError(f"No se pudo abrir el video: {path}")
    try:
        idx = 0
        while True:
            ok, frame = cap.read()
            if not ok:
                break
            if idx % step == 0:
                yield frame
            idx += 1
    finally:
        cap.release()


def video_info(path: str) -> dict:
    """Devuelve {"fps", "frames", "width", "height"} del video en `path`."""
    cap = cv2.VideoCapture(path)
    try:
        if not cap.isOpened():
            raise FileNotFoundError(f"No se pudo abrir el video: {path}")
        return {
            "fps": float(cap.get(cv2.CAP_PROP_FPS)),
            "frames": int(cap.get(cv2.CAP_PROP_FRAME_COUNT)),
            "width": int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)),
            "height": int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT)),
        }
    finally:
        cap.release()
