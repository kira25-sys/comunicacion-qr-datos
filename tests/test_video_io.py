"""Tests de qrcomm.video_io: escritura/lectura de MP4 y GIF."""

import numpy as np
from PIL import Image

from qrcomm.qr_codec import decode_qr_image, text_to_qr_image
from qrcomm.video_io import read_video_frames, video_info, write_gif, write_video


def test_video_ida_y_vuelta_10_qr(tmp_path):
    textos = [f"QR NUMERO {i:02d} SENDERO" for i in range(10)]
    cuadros = [text_to_qr_image(t, error="M", scale=8, border=4) for t in textos]
    ruta = str(tmp_path / "qrs.mp4")

    escritos = write_video(cuadros, ruta, fps=5, repeat_each=2)
    assert escritos == 20

    info = video_info(ruta)
    assert info["frames"] >= 1
    assert info["width"] > 0 and info["height"] > 0

    decodificados: list[str] = []
    for frame in read_video_frames(ruta, step=2):
        for t in decode_qr_image(frame):
            if t not in decodificados:
                decodificados.append(t)
    assert sorted(decodificados) == sorted(textos)


def test_video_sin_cuadros_devuelve_cero(tmp_path):
    assert write_video([], str(tmp_path / "vacio.mp4"), fps=5) == 0


def test_write_video_acepta_grises_y_los_convierte(tmp_path):
    grises = [np.full((64, 64), v, dtype=np.uint8) for v in (0, 128, 255)]
    ruta = str(tmp_path / "grises.mp4")
    assert write_video(grises, ruta, fps=10) == 3
    frames = list(read_video_frames(ruta))
    assert len(frames) == 3
    assert frames[0].ndim == 3 and frames[0].shape[2] == 3


def test_read_video_step_toma_uno_de_cada_n(tmp_path):
    cuadros = [np.zeros((32, 32, 3), dtype=np.uint8) for _ in range(9)]
    ruta = str(tmp_path / "step.mp4")
    write_video(cuadros, ruta, fps=10)
    total = len(list(read_video_frames(ruta, step=1)))
    tomados = len(list(read_video_frames(ruta, step=3)))
    assert tomados == (total + 2) // 3


def test_write_gif_crea_animacion(tmp_path):
    cuadros = [text_to_qr_image(f"GIF {i}", scale=4) for i in range(3)]
    ruta = str(tmp_path / "anim.gif")
    write_gif(cuadros, ruta, fps=2)
    with Image.open(ruta) as gif:
        assert gif.n_frames == 3
        assert gif.info.get("loop") == 0
        assert gif.info.get("duration") == 500
