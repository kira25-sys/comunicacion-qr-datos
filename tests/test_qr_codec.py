"""Tests de qrcomm.qr_codec: ida y vuelta de QR con OpenCV."""

import random

import numpy as np
import pytest

from qrcomm.pipeline import Sender
from qrcomm.qr_codec import decode_qr_image, qr_version, text_to_qr_image


def test_ida_y_vuelta_alfanumerico_600_caracteres():
    texto = "QC" + ("ABC123 $%*+-./:" * 60)[:598]
    assert len(texto) == 600
    img = text_to_qr_image(texto, error="M")
    assert decode_qr_image(img) == [texto]


def test_ida_y_vuelta_con_minusculas():
    texto = "Sendero: alerta de lluvia, cuidado con el barro 12/10"
    img = text_to_qr_image(texto, error="M")
    assert decode_qr_image(img) == [texto]


@pytest.mark.parametrize("nivel", ["L", "M", "Q", "H"])
def test_ida_y_vuelta_todos_los_niveles(nivel):
    texto = "QC" + "ABC123 $%*+-./:" * 5
    img = text_to_qr_image(texto, error=nivel)
    assert decode_qr_image(img) == [texto]


def test_imagen_en_blanco_devuelve_lista_vacia():
    blanco = np.full((300, 300), 255, dtype=np.uint8)
    assert decode_qr_image(blanco) == []


def test_bgr_tambien_se_decodifica():
    texto = "HOLA MUNDO"
    gris = text_to_qr_image(texto, error="M")
    bgr = np.stack([gris, gris, gris], axis=-1)
    assert decode_qr_image(bgr) == [texto]


def test_imagen_es_uint8_2d_en_blanco_y_negro():
    img = text_to_qr_image("HOLA", error="M", scale=8, border=4)
    assert img.dtype == np.uint8
    assert img.ndim == 2
    assert set(np.unique(img).tolist()) <= {0, 255}
    assert img.shape[0] == img.shape[1]


def test_qr_version_es_entero_en_rango():
    v = qr_version("HOLA", error="M")
    assert isinstance(v, int)
    assert 1 <= v <= 40


def test_qr_version_crece_con_el_largo():
    assert qr_version("A" * 10) < qr_version("A" * 600)


def test_grilla_tramas_reales_todos_los_niveles_sin_fallas():
    """Tramas reales del Sender (block_size y nivel EC), escala 4: ninguna debe fallar."""
    datos = random.Random(0).randbytes(3000)
    fallas: list[tuple[int, str, int]] = []
    for bs in (100, 200, 300, 400, 600, 800):
        textos = Sender("p.txt", datos, block_size=bs, repair_ratio=1.0).loop_texts()
        for ec in "LMQH":
            for i, texto in enumerate(textos):
                if decode_qr_image(text_to_qr_image(texto, error=ec, scale=4)) != [texto]:
                    fallas.append((bs, ec, i))
    assert fallas == []
