"""Pruebas de la aplicación web (Flask test client), sin servidor real."""

from __future__ import annotations

import io
import math
from pathlib import Path

import cv2
import numpy as np
import pytest

from qrcomm import qr_codec
from qrcomm.cli import ids_de_vuelta
from qrcomm.framing import text_to_frame
from qrcomm.pipeline import Receiver
from qrcomm.web.app import create_app

SAMPLE = Path(__file__).resolve().parents[1] / "samples" / "sendero_info.txt"


@pytest.fixture
def client():
    app = create_app()
    app.config["TESTING"] = True
    return app.test_client()


def _crear_emision(client, **params) -> dict:
    datos = {"use_example": "1", "block_size": "400", "repair": "0.5", "fps": "10", "ec": "M"}
    datos.update(params)
    resp = client.post("/api/tx", data=datos)
    assert resp.status_code == 200, resp.get_json()
    return resp.get_json()


def test_tx_cuadro_png_se_decodifica(client) -> None:
    emision = _crear_emision(client)
    assert emision["k"] >= 1
    assert emision["frames"] >= emision["k"]

    resp = client.get(f"/api/tx/{emision['id']}/frame/0.png")
    assert resp.status_code == 200
    assert resp.mimetype == "image/png"
    img = cv2.imdecode(np.frombuffer(resp.data, dtype=np.uint8), cv2.IMREAD_COLOR)
    textos = qr_codec.decode_qr_image(img)
    assert textos, "el cuadro 0 no se pudo decodificar"
    trama = text_to_frame(textos[0])
    assert trama.symbol_id == 0
    assert trama.k == emision["k"]


def test_rx_reconstruye_el_archivo_desde_jpeg(client) -> None:
    emision = _crear_emision(client)
    resp = client.post("/api/rx")
    assert resp.status_code == 201
    sesion = resp.get_json()["id"]

    completo = False
    for n in range(emision["frames"]):
        png = client.get(f"/api/tx/{emision['id']}/frame/{n}.png").data
        img = cv2.imdecode(np.frombuffer(png, dtype=np.uint8), cv2.IMREAD_COLOR)
        ok, jpeg = cv2.imencode(".jpg", img)
        assert ok
        resp = client.post(
            f"/api/rx/{sesion}/frame",
            data=jpeg.tobytes(),
            content_type="image/jpeg",
        )
        assert resp.status_code == 200, resp.get_json()
        completo = resp.get_json()["complete"]
        if completo:
            break
    assert completo is True

    descarga = client.get(f"/api/rx/{sesion}/file")
    assert descarga.status_code == 200
    assert descarga.data == SAMPLE.read_bytes()
    assert "sendero_info.txt" in descarga.headers["Content-Disposition"]


def test_rx_archivo_incompleto_devuelve_409(client) -> None:
    sesion = client.post("/api/rx").get_json()["id"]
    resp = client.get(f"/api/rx/{sesion}/file")
    assert resp.status_code == 409
    assert "error" in resp.get_json()


def test_404_en_ids_inexistentes(client) -> None:
    resp = client.get("/api/tx/no-existe/frame/0.png")
    assert resp.status_code == 404
    assert "error" in resp.get_json()

    resp = client.post("/api/rx/no-existe/frame", data=b"x", content_type="image/jpeg")
    assert resp.status_code == 404
    assert "error" in resp.get_json()

    resp = client.get("/api/rx/no-existe/file")
    assert resp.status_code == 404


def test_ids_de_32_bits_200_y_404_fuera_de_rango(client) -> None:
    emision = _crear_emision(client)
    assert client.get(f"/api/tx/{emision['id']}/frame/1000000.png").status_code == 200
    assert client.get(f"/api/tx/{emision['id']}/frame/{2**32 - 1}.png").status_code == 200
    assert client.get(f"/api/tx/{emision['id']}/frame/{2**32}.png").status_code == 404


def test_respuesta_trae_k_y_reparaciones_por_vuelta(client) -> None:
    emision = _crear_emision(client, repair="0.5")
    assert emision["repair_per_pass"] == math.ceil(emision["k"] * 0.5)
    assert emision["frames"] == emision["k"] + emision["repair_per_pass"]


def test_vueltas_con_perdidas_fijas_completan(client) -> None:
    """Pierde SIEMPRE las posiciones 2 y 5 de cada vuelta: igual tiene que completar."""
    emision = _crear_emision(client, repair="0.5")
    k = emision["k"]
    assert k + emision["repair_per_pass"] > 5
    rx = Receiver()
    vuelta_final = None
    for vuelta in range(6):
        for i, id_simbolo in enumerate(ids_de_vuelta(k, 0.5, vuelta)):
            if i in (2, 5):
                continue  # cuadro perdido por fase, en todas las vueltas
            png = client.get(f"/api/tx/{emision['id']}/frame/{id_simbolo}.png").data
            img = cv2.imdecode(np.frombuffer(png, dtype=np.uint8), cv2.IMREAD_COLOR)
            for texto in qr_codec.decode_qr_image(img):
                rx.feed_text(texto)
        if rx.is_complete():
            vuelta_final = vuelta + 1
            break
    assert vuelta_final is not None, "no completó en 6 vueltas"
    assert rx.result()[1] == SAMPLE.read_bytes()
    assert vuelta_final <= 6


@pytest.mark.parametrize(
    "params",
    [
        {"fps": "99"},
        {"fps": "0"},
        {"ec": "X"},
        {"block_size": "10"},
        {"block_size": "5000"},
        {"repair": "5"},
        {"fps": "diez"},
    ],
)
def test_400_en_parametros_fuera_de_rango(client, params) -> None:
    datos = {"use_example": "1", **params}
    resp = client.post("/api/tx", data=datos)
    assert resp.status_code == 400
    assert "error" in resp.get_json()


def test_400_sin_archivo_ni_ejemplo(client) -> None:
    resp = client.post("/api/tx", data={"use_example": "0"})
    assert resp.status_code == 400


def test_400_si_la_imagen_no_se_lee(client) -> None:
    sesion = client.post("/api/rx").get_json()["id"]
    resp = client.post(f"/api/rx/{sesion}/frame", data=b"no es una imagen", content_type="image/jpeg")
    assert resp.status_code == 400


def test_413_si_la_subida_supera_2_mb(client) -> None:
    grande = io.BytesIO(b"a" * (2 * 1024 * 1024 + 1))
    resp = client.post("/api/tx", data={"file": (grande, "grande.txt")}, content_type="multipart/form-data")
    assert resp.status_code == 413
    assert "error" in resp.get_json()


def test_paginas_se_sirven(client) -> None:
    assert client.get("/").status_code == 200
    assert client.get("/receiver").status_code == 200
