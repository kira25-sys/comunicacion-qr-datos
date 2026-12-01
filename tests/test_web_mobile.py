"""Pruebas del receptor móvil (/m): páginas, PWA, service worker y vectores."""

from __future__ import annotations

import json

import pytest

from qrcomm.web.app import create_app


@pytest.fixture
def client():
    app = create_app()
    app.config["TESTING"] = True
    return app.test_client()


def test_pagina_movil_se_sirve_sin_cdn(client) -> None:
    resp = client.get("/m")
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)
    assert "Empezar a recibir" in html
    assert "/static/vendor/jsQR.js" in html
    # Ningún recurso externo: todo sale del mismo servidor.
    assert "http://" not in html and "https://" not in html


def test_autotest_se_sirve(client) -> None:
    resp = client.get("/m/selftest")
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)
    assert "SELFTEST_RESULT" in html
    assert "/api/m/vectors" in html


def test_service_worker_content_type_y_alcance(client) -> None:
    resp = client.get("/m/sw.js")
    assert resp.status_code == 200
    assert resp.headers["Content-Type"].startswith("application/javascript")
    assert resp.headers["Service-Worker-Allowed"] == "/m"
    cuerpo = resp.get_data(as_text=True)
    assert "/static/m/qrproto.js" in cuerpo
    assert "/static/vendor/jsQR.js" in cuerpo


def test_manifest_es_json_valido(client) -> None:
    resp = client.get("/m/manifest.webmanifest")
    assert resp.status_code == 200
    assert "application/manifest+json" in resp.headers["Content-Type"]
    manifest = json.loads(resp.get_data(as_text=True))
    assert manifest["name"] == "Receptor QR"
    assert manifest["start_url"] == "/m"
    assert manifest["display"] == "standalone"
    assert manifest["icons"][0]["type"] == "image/svg+xml"


def test_vectores_tienen_las_claves(client) -> None:
    resp = client.get("/api/m/vectors")
    assert resp.status_code == 200
    datos = resp.get_json()
    claves = {"crc16", "base45", "mulberry32", "lt_seed", "select_blocks", "robust_soliton", "transmission"}
    assert claves <= set(datos.keys())
    assert datos["transmission"]["texts"]
    assert len(datos["robust_soliton"]["weights"]) == datos["robust_soliton"]["k"] + 1


def test_jsqr_se_sirve(client) -> None:
    resp = client.get("/static/vendor/jsQR.js")
    assert resp.status_code == 200
    assert b"jsQR" in resp.data


def test_rutas_anteriores_siguen_funcionando(client) -> None:
    assert client.get("/").status_code == 200
    assert client.get("/receiver").status_code == 200
