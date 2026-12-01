"""Vectores de prueba del protocolo v2 para la página de autotest del celular.

``build_vectors()`` devuelve un dict serializable a JSON con casos de CRC-16,
Base45, Mulberry32, semillas LT, selección de bloques, la distribución robust
soliton y una transmisión completa del archivo de ejemplo. La implementación
JavaScript los compara contra sus propios resultados (ARQUITECTURA 4.12).
"""

from __future__ import annotations

import hashlib
import random
from pathlib import Path

from qrcomm.base45 import b45encode
from qrcomm.crc16 import crc16_ccitt
from qrcomm.fountain import Mulberry32, lt_seed, robust_soliton, select_blocks
from qrcomm.pipeline import Sender

_RAIZ = Path(__file__).resolve().parent.parent
SAMPLE_PATH: Path = _RAIZ / "samples" / "sendero_info.txt"

_KS = (1, 2, 5, 10, 37, 100, 500)
_LT_SEED_CASOS = ((1, 0), (2, 3), (5, 7), (10, 17), (37, 0), (50, 77), (100, 150), (500, 10000))


def _crc_vectors() -> list[dict]:
    entradas = [
        b"123456789",
        b"",
        b"\x00",
        b"hello",
        bytes(range(256)),
        random.Random(2).randbytes(64),
    ]
    return [{"hex": d.hex(), "crc": crc16_ccitt(d)} for d in entradas]


def _base45_vectors() -> list[dict]:
    entradas = [b"AB", b"Hello!!", b"base-45"]
    rng = random.Random(1)
    entradas += [rng.randbytes(largo) for largo in (1, 2, 7, 16, 33)]
    return [{"hex": d.hex(), "text": b45encode(d)} for d in entradas]


def _mulberry_vectors() -> list[dict]:
    semillas = [0, 1, 0xFFFFFFFF, 123456789, lt_seed(50, 77)]
    casos = []
    for semilla in semillas:
        gen = Mulberry32(semilla)
        casos.append({"seed": semilla, "outputs": [gen.next_u32() for _ in range(10)]})
    return casos


def _lt_seed_vectors() -> list[dict]:
    return [{"k": k, "id": sid, "seed": lt_seed(k, sid)} for k, sid in _LT_SEED_CASOS]


def _select_vectors() -> list[dict]:
    casos = []
    for k in _KS:
        ids = [0, k - 1, k, k + 1, k + 7, 3 * k + 11, 10000]
        for sid in dict.fromkeys(ids):  # sin repetidos, orden conservado
            casos.append({"k": k, "id": sid, "blocks": select_blocks(k, sid)})
    return casos


def _transmission() -> dict:
    data = SAMPLE_PATH.read_bytes()
    nombre = SAMPLE_PATH.name
    sender = Sender(nombre, data, block_size=200, repair_ratio=1.0)
    return {
        "name": nombre,
        "sha256": hashlib.sha256(data).hexdigest(),
        "size": len(data),
        "k": sender.k,
        "block_size": sender.block_size,
        "texts": sender.loop_texts(),
    }


def build_vectors() -> dict:
    """Arma todos los vectores de prueba del protocolo v2.

    Returns:
        Dict serializable con ``json.dumps``.
    """
    return {
        "crc16": _crc_vectors(),
        "base45": _base45_vectors(),
        "mulberry32": _mulberry_vectors(),
        "lt_seed": _lt_seed_vectors(),
        "select_blocks": _select_vectors(),
        "robust_soliton": {"k": 37, "weights": robust_soliton(37)},
        "transmission": _transmission(),
    }
