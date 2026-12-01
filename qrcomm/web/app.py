"""Aplicación Flask: cartel emisor (/) y receptor por webcam (/receiver).

Todo el estado vive en memoria (diccionarios). Las subidas están limitadas a 2 MB.
"""

from __future__ import annotations

import io
import threading
import uuid
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np
from flask import Flask, Response, jsonify, render_template, request, send_file

from qrcomm import qr_codec
from qrcomm.cli import reparaciones_por_vuelta, sanear_nombre
from qrcomm.framing import frame_to_text
from qrcomm.pipeline import Receiver, Sender

RAIZ = Path(__file__).resolve().parents[2]
ARCHIVO_EJEMPLO = RAIZ / "samples" / "sendero_info.txt"
MAX_SUBIDA = 2 * 1024 * 1024
FPS_RANGO = (1, 30)
BLOCK_RANGO = (50, 1500)
REPAIR_RANGO = (0.0, 3.0)
NIVELES_EC = ("L", "M", "Q", "H")
ESCALA_WEB = 8  # píxeles por módulo de los cuadros que se muestran en pantalla
ID_MAXIMO = 2**32 - 1  # id de símbolo: campo de 32 bits de la trama
CARPETA_WEB = Path(__file__).resolve().parent
# Archivos que el service worker guarda para abrir /m sin conexión.
PRECACHE_ARCHIVOS = (
    "templates/m.html",
    "static/m/qrproto.js",
    "static/m/scanner.js",
    "static/m/app.js",
    "static/m/m.css",
    "static/m/icon.svg",
    "static/vendor/jsQR.js",
)
PRECACHE_RUTAS = (
    "/m",
    "/m/manifest.webmanifest",
    "/static/m/qrproto.js",
    "/static/m/scanner.js",
    "/static/m/app.js",
    "/static/m/m.css",
    "/static/m/icon.svg",
    "/static/vendor/jsQR.js",
)
MANIFEST = {
    "name": "Receptor QR",
    "short_name": "Receptor QR",
    "lang": "es",
    "start_url": "/m",
    "scope": "/m",
    "display": "standalone",
    "background_color": "#0e1940",
    "theme_color": "#0e1940",
    "icons": [
        {"src": "/static/m/icon.svg", "sizes": "any", "type": "image/svg+xml", "purpose": "any"},
    ],
}


@dataclass
class _Emision:
    """Un archivo preparado para emitir en loop desde el cartel."""

    sender: Sender
    ec: str
    frames: int
    qr_version: int


def _entero(valor: str | None, defecto: int, rango: tuple[int, int], nombre: str) -> int:
    """Lee un entero del formulario y valida que esté dentro de `rango`."""
    if valor is None or valor.strip() == "":
        return defecto
    try:
        n = int(valor)
    except ValueError:
        raise ValueError(f"{nombre} debe ser un número entero") from None
    if not rango[0] <= n <= rango[1]:
        raise ValueError(f"{nombre} debe estar entre {rango[0]} y {rango[1]}")
    return n


def _flotante(valor: str | None, defecto: float, rango: tuple[float, float], nombre: str) -> float:
    """Lee un número real del formulario y valida que esté dentro de `rango`."""
    if valor is None or valor.strip() == "":
        return defecto
    try:
        x = float(valor)
    except ValueError:
        raise ValueError(f"{nombre} debe ser un número") from None
    if not rango[0] <= x <= rango[1]:
        raise ValueError(f"{nombre} debe estar entre {rango[0]} y {rango[1]}")
    return x


def _nivel(valor: str | None) -> str:
    """Valida el nivel de corrección del QR (L, M, Q o H)."""
    nivel = (valor or "M").strip().upper()
    if nivel not in NIVELES_EC:
        raise ValueError("ec debe ser L, M, Q o H")
    return nivel


def _error(mensaje: str, codigo: int) -> tuple[Response, int]:
    """Respuesta de error en JSON."""
    return jsonify({"error": mensaje}), codigo


def _version_cache() -> str:
    """Huella de los archivos precacheados: cambia el nombre de caché si cambia cualquier archivo."""
    import hashlib

    digest = hashlib.sha256()
    for ruta in PRECACHE_ARCHIVOS:
        digest.update(ruta.encode("utf-8"))
        digest.update((CARPETA_WEB / ruta).read_bytes())
    return digest.hexdigest()[:16]


def _codigo_service_worker() -> str:
    """Código del service worker: cache-first para la página y sus archivos, red para lo demás."""
    import json

    return (
        '"use strict";\n'
        f"const CACHE = {json.dumps('receptor-qr-' + _version_cache())};\n"
        f"const PRECACHE = {json.dumps(list(PRECACHE_RUTAS))};\n"
        "const RUTAS = new Set(PRECACHE);\n"
        'self.addEventListener("install", function (evento) {\n'
        "  evento.waitUntil(\n"
        "    caches.open(CACHE).then(function (c) { return c.addAll(PRECACHE); })\n"
        '      .then(function () { return self.skipWaiting(); })\n'
        "  );\n"
        "});\n"
        'self.addEventListener("activate", function (evento) {\n'
        "  evento.waitUntil(\n"
        "    caches.keys()\n"
        "      .then(function (claves) {\n"
        "        return Promise.all(claves.filter(function (c) { return c !== CACHE; })\n"
        "          .map(function (c) { return caches.delete(c); }));\n"
        "      })\n"
        '      .then(function () { return self.clients.claim(); })\n'
        "  );\n"
        "});\n"
        'self.addEventListener("fetch", function (evento) {\n'
        "  const peticion = evento.request;\n"
        '  if (peticion.method !== "GET") { return; }\n'
        "  const url = new URL(peticion.url);\n"
        "  if (url.origin !== self.location.origin || !RUTAS.has(url.pathname)) { return; }\n"
        "  evento.respondWith(\n"
        "    caches.match(peticion).then(function (hit) { return hit || fetch(peticion); })\n"
        "  );\n"
        "});\n"
    )


def create_app() -> Flask:
    """Crea la aplicación Flask con sus rutas y el estado en memoria."""
    app = Flask(__name__)
    app.config["MAX_CONTENT_LENGTH"] = MAX_SUBIDA

    emisiones: dict[str, _Emision] = {}
    receptores: dict[str, Receiver] = {}
    bloqueo = threading.Lock()

    @app.errorhandler(413)
    def _demasiado_grande(_exc: Exception) -> tuple[Response, int]:
        return _error("El archivo supera el límite de 2 MB", 413)

    @app.get("/")
    def inicio() -> str:
        """Página del cartel emisor."""
        return render_template(
            "index.html",
            fps_rango=FPS_RANGO,
            block_rango=BLOCK_RANGO,
            repair_rango=REPAIR_RANGO,
            ejemplo=ARCHIVO_EJEMPLO.name,
        )

    @app.get("/receiver")
    def receptor_pagina() -> str:
        """Página del receptor por webcam."""
        return render_template("receiver.html")

    @app.post("/api/tx")
    def crear_emision() -> tuple[Response, int] | Response:
        """Prepara un archivo (subido o el ejemplo) para emitir en loop."""
        try:
            fps = _entero(request.form.get("fps"), 10, FPS_RANGO, "fps")
            ec = _nivel(request.form.get("ec"))
            block = _entero(request.form.get("block_size"), 400, BLOCK_RANGO, "block_size")
            repair = _flotante(request.form.get("repair"), 0.5, REPAIR_RANGO, "repair")

            if request.form.get("use_example") in ("1", "true", "on"):
                nombre = ARCHIVO_EJEMPLO.name
                datos = ARCHIVO_EJEMPLO.read_bytes()
            else:
                archivo = request.files.get("file")
                if archivo is None or not archivo.filename:
                    raise ValueError("Falta el archivo: subí uno o elegí el ejemplo")
                nombre = sanear_nombre(archivo.filename)
                datos = archivo.read()
            if not datos:
                raise ValueError("El archivo está vacío")

            sender = Sender(nombre, datos, block_size=block, repair_ratio=repair)
        except ValueError as exc:
            return _error(str(exc), 400)

        reparaciones = reparaciones_por_vuelta(sender.k, repair)
        total = sender.k + reparaciones
        version = qr_codec.qr_version(frame_to_text(sender.frame(0)), ec)
        id_emision = uuid.uuid4().hex
        emisiones[id_emision] = _Emision(sender=sender, ec=ec, frames=total, qr_version=version)
        return jsonify(
            {
                "id": id_emision,
                "k": sender.k,
                "frames": total,
                "repair_per_pass": reparaciones,
                "qr_version": version,
                "name": nombre,
                "bytes": len(datos),
                "fps": fps,
                "ec": ec,
                "block_size": block,
            }
        )

    @app.get("/api/tx/<tx_id>/frame/<int:n>.png")
    def cuadro_emision(tx_id: str, n: int) -> tuple[Response, int] | Response:
        """PNG del símbolo de id `n` (0..2**32-1) de la emisión `tx_id`.

        El id lo elige el cliente según la regla de vueltas (ver ids_de_vuelta).
        """
        emision = emisiones.get(tx_id)
        if emision is None:
            return _error("Emisión inexistente", 404)
        if not 0 <= n <= ID_MAXIMO:
            return _error("Id de símbolo fuera de rango", 404)
        texto = frame_to_text(emision.sender.frame(n))
        imagen = qr_codec.text_to_qr_image(texto, error=emision.ec, scale=ESCALA_WEB)
        ok, buf = cv2.imencode(".png", imagen)
        if not ok:
            return _error("No se pudo generar el cuadro", 500)
        respuesta = Response(buf.tobytes(), mimetype="image/png")
        respuesta.headers["Cache-Control"] = "private, max-age=3600"
        return respuesta

    @app.post("/api/rx")
    def crear_sesion_rx() -> tuple[Response, int]:
        """Crea una sesión de recepción vacía."""
        id_sesion = uuid.uuid4().hex
        with bloqueo:
            receptores[id_sesion] = Receiver()
        return jsonify({"id": id_sesion}), 201

    @app.post("/api/rx/<rx_id>/frame")
    def recibir_cuadro(rx_id: str) -> tuple[Response, int] | Response:
        """Recibe un JPEG/PNG de la cámara, decodifica sus QR y alimenta el receptor."""
        receptor = receptores.get(rx_id)
        if receptor is None:
            return _error("Sesión inexistente", 404)
        datos = request.get_data(cache=False)
        if not datos:
            return _error("Falta la imagen del cuadro", 400)
        imagen = cv2.imdecode(np.frombuffer(datos, dtype=np.uint8), cv2.IMREAD_COLOR)
        if imagen is None:
            return _error("La imagen no se pudo leer", 400)

        textos = qr_codec.decode_qr_image(imagen)
        with bloqueo:
            for texto in textos:
                receptor.feed_text(texto)
            completo = receptor.is_complete()
            stats = receptor.stats.to_dict()
        return jsonify({"stats": stats, "complete": completo, "qr_en_cuadro": len(textos)})

    @app.get("/api/rx/<rx_id>/file")
    def descargar_archivo(rx_id: str) -> tuple[Response, int] | Response:
        """Descarga el archivo reconstruido, con el nombre saneado."""
        receptor = receptores.get(rx_id)
        if receptor is None:
            return _error("Sesión inexistente", 404)
        resultado = receptor.result()
        if resultado is None:
            return _error("La transferencia todavía no está completa", 409)
        nombre, datos = resultado
        return send_file(
            io.BytesIO(datos),
            mimetype="application/octet-stream",
            as_attachment=True,
            download_name=sanear_nombre(nombre),
        )

    @app.get("/m")
    def receptor_movil() -> str:
        """Receptor para celular: decodifica todo en el navegador."""
        return render_template("m.html")

    @app.get("/m/selftest")
    def autotest_movil() -> str:
        """Autotest del protocolo en JavaScript contra los vectores de Python."""
        return render_template("m_selftest.html")

    @app.get("/m/manifest.webmanifest")
    def manifiesto_movil() -> Response:
        """Manifiesto PWA del receptor móvil."""
        import json

        respuesta = Response(json.dumps(MANIFEST, ensure_ascii=False), mimetype="application/manifest+json")
        respuesta.headers["Content-Type"] = "application/manifest+json; charset=utf-8"
        return respuesta

    @app.get("/m/sw.js")
    def service_worker() -> Response:
        """Service worker: alcance /m, permite abrir la página sin conexión."""
        respuesta = Response(_codigo_service_worker())
        respuesta.headers["Content-Type"] = "application/javascript; charset=utf-8"
        respuesta.headers["Service-Worker-Allowed"] = "/m"
        respuesta.headers["Cache-Control"] = "no-cache"
        return respuesta

    @app.get("/api/m/vectors")
    def vectores_movil() -> Response:
        """Vectores de prueba generados en Python para el autotest del celular."""
        from qrcomm.vectors import build_vectors  # import tardío: el módulo lo escribe el Agente A

        return jsonify(build_vectors())

    return app
