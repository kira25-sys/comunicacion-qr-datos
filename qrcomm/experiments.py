"""Experimentos del TFI: simulación de transferencias y barridos de parámetros.

``simulate_transfer`` hace de punta a punta, en memoria, el recorrido del cartel
al receptor: tramas -> QR -> canal óptico -> decodificación -> Receiver.

Cada barrido escribe ``<nombre>.csv`` y ``<nombre>.png`` (matplotlib, backend Agg)
en ``out_dir`` y devuelve las filas como ``list[dict]``. El azar se controla con
``seed``: misma semilla, mismos resultados.
"""

from __future__ import annotations

import csv
import itertools
import math
import string
from collections.abc import Iterator, Sequence
from pathlib import Path

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt  # noqa: E402  (el backend debe fijarse antes de importar pyplot)
import numpy as np  # noqa: E402

from qrcomm import hamming, qr_codec  # noqa: E402
from qrcomm.channel import (  # noqa: E402
    ChannelConfig,
    OpticalChannel,
    gaussian_mtf,
    module_frequency,
)
from qrcomm.pipeline import Receiver, Sender  # noqa: E402

BLOCK_SWEEP = 200  # tamaño de bloque de los barridos: pocos bloques, QR chico, corridas rápidas
QR_SCALE = 4  # píxeles por módulo en los barridos
DATOS_BYTES = 3000  # tamaño del archivo de prueba de los barridos
DATOS_SEED = 0  # el archivo de prueba es fijo; el seed de los barridos controla solo el canal
BLUR_MAX_FRAMES = 60  # tope de cuadros por corrida en el barrido de desenfoque
PRUEBA_NOMBRE = "prueba.txt"


# ---------------------------------------------------------------------------
# Fórmulas
# ---------------------------------------------------------------------------


def shannon_capacity(bandwidth_hz: float, snr_db: float) -> float:
    """Capacidad de Shannon C = B * log2(1 + SNR), en bits/s.

    Args:
        bandwidth_hz: ancho de banda B en Hz.
        snr_db: relación señal/ruido en dB (SNR lineal = 10^(dB/10)).
    """
    snr = 10.0 ** (snr_db / 10.0)
    return float(bandwidth_hz * math.log2(1.0 + snr))


def throughput_estimate(bytes_per_frame: int, fps: float, success_rate: float) -> float:
    """Throughput útil estimado en bytes/s: bytes por cuadro x cuadros/s x tasa de cuadros válidos."""
    return float(bytes_per_frame * fps * success_rate)


# ---------------------------------------------------------------------------
# Simulación de punta a punta
# ---------------------------------------------------------------------------


def _datos_prueba(seed: int, n: int = DATOS_BYTES) -> bytes:
    """Texto pseudoaleatorio reproducible (letras y espacios) de `n` bytes."""
    rng = np.random.default_rng(seed)
    alfabeto = np.array(list(string.ascii_lowercase + "     \n"))
    indices = rng.integers(0, len(alfabeto), size=n)
    return "".join(alfabeto[indices]).encode("utf-8")


def _flujo_textos(sender: Sender) -> Iterator[str]:
    """Textos que emite el cartel.

    Con ``repair_ratio == 0`` el emisor repite en loop el bloque sistemático
    (repetición pura). Si no, emite el flujo LT infinito.
    """
    if sender.repair_ratio <= 0:
        return itertools.cycle(sender.loop_texts())
    return sender.stream_texts()


def simulate_transfer(
    data: bytes,
    name: str,
    cfg: ChannelConfig,
    block_size: int = 400,
    ec: str = "M",
    scale: int = 4,
    repair_ratio: float = 0.5,
    max_frames: int | None = None,
) -> dict:
    """Simula la transferencia completa de `data` por el canal óptico.

    Args:
        data: contenido del archivo.
        name: nombre del archivo (se guarda en la trama).
        cfg: parámetros del canal (desenfoque, ruido, pérdida, etc.).
        block_size: bytes por trama.
        ec: nivel de corrección del QR ("L", "M", "Q" o "H").
        scale: píxeles por módulo de cada QR.
        repair_ratio: fracción de reparación; 0 = repetición pura del loop sistemático.
        max_frames: cuadros máximos a emitir. Por defecto 20*K + 50.

    Returns:
        Diccionario con ok, frames_sent (cuadros emitidos, incluidos los perdidos),
        frames_decoded (cuadros en los que se leyó algún QR), k, overhead
        (frames_sent / k), qr_version, bytes_per_frame, stats del receptor y
        result_matches (los datos recibidos son idénticos a los originales).
    """
    sender = Sender(name, data, block_size=block_size, repair_ratio=repair_ratio)
    limite = max_frames if max_frames is not None else 20 * sender.k + 50
    canal = OpticalChannel(cfg)
    receptor = Receiver()

    enviados = 0
    decodificados = 0
    version: int | None = None
    for texto in itertools.islice(_flujo_textos(sender), limite):
        enviados += 1
        if version is None:
            version = qr_codec.qr_version(texto, ec)
        imagen = qr_codec.text_to_qr_image(texto, error=ec, scale=scale)
        recibida = canal.transmit(imagen)
        if recibida is None:  # cuadro perdido por el canal
            continue
        textos = qr_codec.decode_qr_image(recibida)
        if textos:
            decodificados += 1
        for t in textos:
            receptor.feed_text(t)
        if receptor.is_complete():
            break

    resultado = receptor.result()
    ok = resultado is not None
    return {
        "ok": ok,
        "frames_sent": enviados,
        "frames_decoded": decodificados,
        "k": sender.k,
        "overhead": enviados / sender.k,
        "qr_version": version if version is not None else 0,
        "bytes_per_frame": block_size,
        "stats": receptor.stats.to_dict(),
        "result_matches": resultado is not None and resultado[1] == data,
    }


# ---------------------------------------------------------------------------
# Utilidades de los barridos
# ---------------------------------------------------------------------------


def _fila_transferencia(res: dict) -> dict:
    """Resume el resultado de `simulate_transfer` en una fila tabular."""
    enviados = res["frames_sent"]
    return {
        "ok": res["ok"],
        "k": res["k"],
        "cuadros_enviados": enviados,
        "cuadros_decodificados": res["frames_decoded"],
        "tasa_decodificacion": round(res["frames_decoded"] / enviados, 4) if enviados else 0.0,
        "overhead": round(res["overhead"], 4),
        "qr_version": res["qr_version"],
    }


def _escribir(nombre: str, filas: list[dict], out_dir: str | Path, figura: plt.Figure) -> list[dict]:
    """Escribe el CSV y el PNG del barrido y devuelve las filas."""
    carpeta = Path(out_dir)
    carpeta.mkdir(parents=True, exist_ok=True)
    with (carpeta / f"{nombre}.csv").open("w", newline="", encoding="utf-8") as archivo:
        if filas:
            escritor = csv.DictWriter(archivo, fieldnames=list(filas[0].keys()))
            escritor.writeheader()
            escritor.writerows(filas)
    figura.savefig(carpeta / f"{nombre}.png", dpi=120, bbox_inches="tight")
    plt.close(figura)
    return filas


# ---------------------------------------------------------------------------
# Barridos
# ---------------------------------------------------------------------------


def sweep_blur(
    out_dir: str | Path,
    seed: int = 0,
    sigmas: Sequence[float] = (0.0, 0.5, 1.0, 1.5, 2.0, 3.0),
) -> list[dict]:
    """Barrido de desenfoque: tasa de cuadros decodificados vs sigma (px)."""
    datos = _datos_prueba(DATOS_SEED)
    filas: list[dict] = []
    for sigma in sigmas:
        cfg = ChannelConfig(blur_sigma=sigma, seed=seed)
        # Con mucho desenfoque ningún QR se lee y la corrida nunca completa:
        # se corta en BLUR_MAX_FRAMES cuadros para que el barrido no tarde de más.
        res = simulate_transfer(
            datos, PRUEBA_NOMBRE, cfg, block_size=BLOCK_SWEEP, scale=QR_SCALE, max_frames=BLUR_MAX_FRAMES
        )
        filas.append({"blur_sigma": sigma, **_fila_transferencia(res)})

    figura, ax = plt.subplots(figsize=(7, 4.5))
    ax.plot([f["blur_sigma"] for f in filas], [f["tasa_decodificacion"] for f in filas], marker="o")
    ax.set(
        xlabel="desenfoque sigma (píxeles)",
        ylabel="cuadros decodificados / enviados",
        title="Desenfoque del canal óptico",
        ylim=(0, 1.05),
    )
    ax.grid(True, alpha=0.3)
    return _escribir("blur", filas, out_dir, figura)


def sweep_drop(
    out_dir: str | Path,
    seed: int = 0,
    drops: Sequence[float] = (0.0, 0.1, 0.2, 0.3, 0.5),
    trials: int = 3,
) -> list[dict]:
    """Cuadros necesarios hasta completar vs tasa de pérdida, repetición pura contra LT.

    Cada punto promedia `trials` corridas con semillas distintas.
    """
    datos = _datos_prueba(DATOS_SEED)
    filas: list[dict] = []
    for modo, repair in (("repeticion", 0.0), ("lt", 0.5)):
        for p in drops:
            envios: list[int] = []
            completados = 0
            k = 0
            for t in range(trials):
                cfg = ChannelConfig(drop_prob=p, seed=seed + t)
                res = simulate_transfer(
                    datos,
                    PRUEBA_NOMBRE,
                    cfg,
                    block_size=BLOCK_SWEEP,
                    scale=QR_SCALE,
                    repair_ratio=repair,
                )
                k = res["k"]
                envios.append(res["frames_sent"])
                completados += int(res["ok"])
            filas.append(
                {
                    "modo": modo,
                    "drop": p,
                    "k": k,
                    "cuadros_necesarios": round(float(np.mean(envios)), 2),
                    "completados": completados,
                    "pruebas": trials,
                }
            )

    figura, ax = plt.subplots(figsize=(7, 4.5))
    for modo, etiqueta in (("repeticion", "repetición pura"), ("lt", "LT (flujo infinito)")):
        sub = [f for f in filas if f["modo"] == modo]
        ax.plot([f["drop"] for f in sub], [f["cuadros_necesarios"] for f in sub], marker="o", label=etiqueta)
    ax.axhline(filas[0]["k"], color="gray", ls="--", label="K (mínimo teórico)")
    ax.set(
        xlabel="probabilidad de cuadro perdido",
        ylabel="cuadros emitidos hasta completar",
        title="Pérdida de cuadros: repetición contra LT",
    )
    ax.grid(True, alpha=0.3)
    ax.legend()
    return _escribir("drop", filas, out_dir, figura)


def sweep_size(
    out_dir: str | Path,
    seed: int = 0,
    block_sizes: Sequence[int] = (100, 200, 400, 800),
) -> list[dict]:
    """Tamaño de bloque: K, versión del QR y cuadros necesarios sin pérdidas."""
    datos = _datos_prueba(DATOS_SEED)
    filas: list[dict] = []
    for bloque in block_sizes:
        res = simulate_transfer(
            datos,
            PRUEBA_NOMBRE,
            ChannelConfig(seed=seed),
            block_size=bloque,
            scale=QR_SCALE,
        )
        fila = _fila_transferencia(res)
        filas.append(
            {
                "block_size": bloque,
                **fila,
                "throughput_bytes_s": round(throughput_estimate(bloque, 10, res["frames_decoded"] / res["frames_sent"]), 2),
            }
        )

    figura, ax = plt.subplots(figsize=(7, 4.5))
    xs = [f["block_size"] for f in filas]
    ax.plot(xs, [f["cuadros_enviados"] for f in filas], marker="o", label="cuadros emitidos")
    ax.plot(xs, [f["k"] for f in filas], marker="s", ls="--", label="K")
    for f in filas:
        ax.annotate(f"QR v{f['qr_version']}", (f["block_size"], f["cuadros_enviados"]), textcoords="offset points", xytext=(0, 8), ha="center")
    ax.set(xlabel="tamaño de bloque (bytes)", ylabel="cuadros", title="Tamaño de bloque y tamaño del QR")
    ax.grid(True, alpha=0.3)
    ax.legend()
    return _escribir("size", filas, out_dir, figura)


def sweep_ec(
    out_dir: str | Path,
    seed: int = 0,
    niveles: Sequence[str] = ("L", "M", "Q", "H"),
    blur_sigma: float = 1.0,
) -> list[dict]:
    """Nivel de corrección (L/M/Q/H) con desenfoque fijo: cuadros legibles y versión del QR."""
    datos = _datos_prueba(DATOS_SEED)
    filas: list[dict] = []
    for nivel in niveles:
        cfg = ChannelConfig(blur_sigma=blur_sigma, seed=seed)
        res = simulate_transfer(datos, PRUEBA_NOMBRE, cfg, block_size=BLOCK_SWEEP, ec=nivel, scale=QR_SCALE)
        filas.append({"ec": nivel, "blur_sigma": blur_sigma, **_fila_transferencia(res)})

    figura, ax = plt.subplots(figsize=(7, 4.5))
    barras = ax.bar([f["ec"] for f in filas], [f["tasa_decodificacion"] for f in filas], color="#4c72b0")
    for barra, f in zip(barras, filas):
        ax.annotate(f"v{f['qr_version']}", (barra.get_x() + barra.get_width() / 2, barra.get_height()), textcoords="offset points", xytext=(0, 3), ha="center")
    ax.set(xlabel="nivel de corrección", ylabel="cuadros decodificados / enviados", title=f"Nivel de corrección con desenfoque sigma={blur_sigma}", ylim=(0, 1.1))
    ax.grid(True, axis="y", alpha=0.3)
    return _escribir("ec", filas, out_dir, figura)


def hamming_bsc(
    out_dir: str | Path,
    seed: int = 0,
    probs: Sequence[float] = (0.001, 0.002, 0.005, 0.01, 0.02, 0.05, 0.1),
    n_bytes: int = 4000,
) -> list[dict]:
    """Canal binario simétrico: tasa de error de bit sin código y con Hamming(7,4).

    Sin código cada byte viaja en 8 bits. Con Hamming cada byte viaja en 14 bits
    (dos palabras de 7 bits), así que la tasa de código es 1/2.
    """
    rng = np.random.default_rng(seed)
    datos = rng.integers(0, 256, size=n_bytes, dtype=np.uint8)
    codificado = np.frombuffer(hamming.encode_bytes(datos.tobytes()), dtype=np.uint8)
    total_bits = 8 * n_bytes

    filas: list[dict] = []
    for p in probs:
        # Sin código: se invierte cada uno de los 8 bits con probabilidad p.
        mascara = _mascara_bsc(rng, n_bytes, 8, p)
        ber_sin = _bits_distintos(mascara, np.zeros_like(mascara)) / total_bits

        # Con Hamming: se invierte cada uno de los 7 bits útiles de cada palabra.
        ruido = _mascara_bsc(rng, codificado.size, 7, p)
        recibido = (codificado ^ ruido).tobytes()
        decodificado, _ = hamming.decode_bytes(recibido)
        errores = _bits_distintos(np.frombuffer(decodificado, dtype=np.uint8), datos)
        ber_ham = errores / total_bits

        filas.append(
            {
                "p": p,
                "ber_sin_codigo": ber_sin,
                "ber_hamming": ber_ham,
                "tasa_codigo": 0.5,
            }
        )

    figura, ax = plt.subplots(figsize=(7, 4.5))
    ps = [f["p"] for f in filas]
    ax.loglog(ps, [f["ber_sin_codigo"] for f in filas], marker="o", label="sin código")
    ax.loglog(ps, [f["ber_hamming"] for f in filas], marker="s", label="Hamming(7,4)")
    ax.loglog(ps, ps, color="gray", ls="--", label="BER = p")
    ax.set(xlabel="probabilidad de error por bit p", ylabel="tasa de error de bit", title="Canal binario simétrico")
    ax.grid(True, which="both", alpha=0.3)
    ax.legend()
    return _escribir("hamming", filas, out_dir, figura)


def _mascara_bsc(rng: np.random.Generator, n: int, nbits: int, p: float) -> np.ndarray:
    """Máscara de `n` bytes donde cada uno de los `nbits` bits menos significativos se invierte con probabilidad p."""
    inversiones = rng.random((n, nbits)) < p
    mascara = np.zeros(n, dtype=np.uint8)
    for j in range(nbits):
        mascara |= inversiones[:, j].astype(np.uint8) << j
    return mascara


def _bits_distintos(a: np.ndarray, b: np.ndarray) -> int:
    """Cantidad de bits distintos entre dos arreglos uint8 del mismo largo."""
    return int(np.unpackbits(np.bitwise_xor(a, b)).sum())


def mtf_curve(
    out_dir: str | Path,
    seed: int = 0,
    sigmas: Sequence[float] = (0.5, 1.0, 2.0, 3.0),
    module_pxs: Sequence[float] = (2, 4, 8),
) -> list[dict]:
    """Curva MTF del desenfoque gaussiano, con la frecuencia fundamental de los QR marcada.

    `seed` se acepta por uniformidad con los demás barridos; la curva es determinista.
    """
    del seed  # no hay azar en la curva
    frecuencias = np.linspace(0.0, 0.5, 201)
    filas: list[dict] = []
    for sigma in sigmas:
        for f, h in zip(frecuencias, gaussian_mtf(sigma, frecuencias)):
            filas.append({"sigma": sigma, "frecuencia_ciclos_px": round(float(f), 5), "mtf": round(float(h), 6)})

    figura, ax = plt.subplots(figsize=(7, 4.5))
    for sigma in sigmas:
        sub = [f for f in filas if f["sigma"] == sigma]
        ax.plot([f["frecuencia_ciclos_px"] for f in sub], [f["mtf"] for f in sub], label=f"sigma={sigma}")
    for px in module_pxs:
        f0 = module_frequency(px)
        ax.axvline(f0, color="gray", ls="--", lw=1)
        ax.text(f0, 1.02, f"{px} px/módulo", rotation=90, va="bottom", ha="right", fontsize=8)
    ax.set(
        xlabel="frecuencia (ciclos/píxel)",
        ylabel="MTF H(f)",
        title="Desenfoque gaussiano: MTF y frecuencia de los módulos del QR",
        ylim=(0, 1.1),
    )
    ax.grid(True, alpha=0.3)
    ax.legend()
    return _escribir("mtf", filas, out_dir, figura)
