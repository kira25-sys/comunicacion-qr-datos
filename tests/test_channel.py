"""Tests de qrcomm.channel: simulador del canal óptico."""

import math

import numpy as np
import pytest

from qrcomm.channel import (
    ChannelConfig,
    OpticalChannel,
    adjust_brightness,
    add_noise,
    downscale,
    gaussian_blur,
    gaussian_mtf,
    module_frequency,
)
from qrcomm.qr_codec import decode_qr_image, text_to_qr_image


def test_mtf_sigma_cero_es_uno():
    f = np.linspace(0.0, 0.5, 20)
    assert np.allclose(gaussian_mtf(0, f), 1.0)


def test_mtf_decrece_con_la_frecuencia():
    f = np.linspace(0.01, 0.5, 50)
    h = gaussian_mtf(2.0, f)
    assert np.all(np.diff(h) < 0)


def test_mtf_valor_conocido():
    # H(0.1) con sigma=2: exp(-2*pi^2*4*0.01) ~= 0.4540
    valor = gaussian_mtf(2.0, np.array([0.1]))[0]
    assert valor == pytest.approx(math.exp(-2 * math.pi**2 * 4 * 0.01), abs=1e-12)
    assert valor == pytest.approx(0.4540, abs=1e-4)


def test_frecuencia_del_modulo():
    assert module_frequency(4) == pytest.approx(0.125)
    assert module_frequency(8) == pytest.approx(1 / 16)


def test_blur_cero_no_cambia_la_imagen():
    img = np.random.default_rng(1).integers(0, 256, (40, 40), dtype=np.uint8)
    assert np.array_equal(gaussian_blur(img, 0), img)


def test_blur_devuelve_uint8_y_suaviza():
    img = np.zeros((50, 50), dtype=np.uint8)
    img[:, 25:] = 255
    out = gaussian_blur(img, 3.0)
    assert out.dtype == np.uint8
    assert out.shape == img.shape
    # Al lado del borde (negro a la izquierda) el desenfoque deja pasar luz.
    assert out[25, 24] > 0
    assert out[25, 25] < 255


def test_downscale_mantiene_forma_y_tipo():
    img = np.random.default_rng(2).integers(0, 256, (64, 80), dtype=np.uint8)
    out = downscale(img, 0.5)
    assert out.shape == img.shape
    assert out.dtype == np.uint8


def test_brillo_y_ruido_recortan_a_rango_valido():
    img = np.full((10, 10), 200, dtype=np.uint8)
    claro = adjust_brightness(img, 2.0)
    assert claro.dtype == np.uint8 and claro.max() == 255
    oscuro = adjust_brightness(img, 0.0)
    assert oscuro.max() == 0
    ruidosa = add_noise(img, 50.0, np.random.default_rng(0))
    assert ruidosa.dtype == np.uint8 and ruidosa.shape == img.shape


def test_tasa_de_perdida_cercana_a_drop_prob():
    canal = OpticalChannel(ChannelConfig(drop_prob=0.3, seed=123))
    img = np.zeros((16, 16), dtype=np.uint8)
    perdidos = sum(canal.transmit(img) is None for _ in range(2000))
    tasa = perdidos / 2000
    assert 0.25 <= tasa <= 0.35


def test_canal_sin_efectos_devuelve_la_misma_imagen():
    img = np.random.default_rng(3).integers(0, 256, (30, 30), dtype=np.uint8)
    out = OpticalChannel(ChannelConfig()).transmit(img)
    assert out is not None
    assert np.array_equal(out, img)


def test_qr_con_desenfoque_chico_decodifica_y_con_enorme_no():
    texto = "SENDERO OK 42"
    scale = 8
    img = text_to_qr_image(texto, error="M", scale=scale, border=4)
    assert decode_qr_image(gaussian_blur(img, 1.0)) == [texto]
    assert decode_qr_image(gaussian_blur(img, 6 * scale)) == []
