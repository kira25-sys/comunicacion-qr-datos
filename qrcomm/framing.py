"""Trama de transporte: cabecera binaria, payload y CRC-16.

Formato big-endian (struct ">2sBBHHHII"):

    offset  bytes  campo
    0       2      magic = b"QC"
    2       1      version = 2
    3       1      flags (bit0 = comprimido con zlib)
    4       2      file_id
    6       2      k (cantidad de bloques fuente)
    8       2      block_size
    10      4      data_len (largo real antes de rellenar el último bloque)
    14      4      symbol_id
    18      N      payload (N == block_size)
    18+N    2      CRC-16 de los bytes 0..18+N-1
"""

from __future__ import annotations

import struct
from dataclasses import dataclass

from qrcomm.base45 import b45encode, b45decode
from qrcomm.crc16 import crc16_ccitt

MAGIC = b"QC"
VERSION = 2  # v2: select_blocks con Mulberry32 (ARQUITECTURA 4.12)
HEADER_SIZE = 18
_HEADER = struct.Struct(">2sBBHHHII")
_CRC = struct.Struct(">H")


class FrameError(ValueError):
    """Trama inválida: magic, versión, largo, CRC o Base45 incorrectos."""


@dataclass(frozen=True)
class Frame:
    """Trama decodificada con su cabecera y payload."""

    file_id: int
    k: int
    block_size: int
    data_len: int
    symbol_id: int
    payload: bytes
    flags: int = 0


def encode_frame(f: Frame) -> bytes:
    """Serializa una trama y le agrega el CRC-16.

    Raises:
        ValueError: si un campo no entra en su tamaño o el payload no mide
            ``block_size``.
    """
    if len(f.payload) != f.block_size:
        raise ValueError("el payload debe medir block_size")
    try:
        cabecera = _HEADER.pack(
            MAGIC, VERSION, f.flags, f.file_id, f.k, f.block_size, f.data_len, f.symbol_id
        )
    except struct.error as exc:
        raise ValueError(f"campo fuera de rango: {exc}") from None
    cuerpo = cabecera + f.payload
    return cuerpo + _CRC.pack(crc16_ccitt(cuerpo))


def decode_frame(raw: bytes) -> Frame:
    """Valida y decodifica una trama binaria.

    Raises:
        FrameError: si el largo, el magic, la versión o el CRC no son válidos.
    """
    if len(raw) < HEADER_SIZE + _CRC.size:
        raise FrameError("trama demasiado corta")
    magic, version, flags, file_id, k, block_size, data_len, symbol_id = _HEADER.unpack_from(raw, 0)
    if magic != MAGIC:
        raise FrameError("magic inválido")
    if version != VERSION:
        raise FrameError(f"versión no soportada: {version}")
    if len(raw) != HEADER_SIZE + block_size + _CRC.size:
        raise FrameError("largo de trama inconsistente con block_size")
    (crc_guardado,) = _CRC.unpack_from(raw, len(raw) - _CRC.size)
    if crc16_ccitt(raw[:-_CRC.size]) != crc_guardado:
        raise FrameError("CRC-16 inválido")
    payload = bytes(raw[HEADER_SIZE:HEADER_SIZE + block_size])
    return Frame(
        file_id=file_id,
        k=k,
        block_size=block_size,
        data_len=data_len,
        symbol_id=symbol_id,
        payload=payload,
        flags=flags,
    )


def frame_to_text(f: Frame) -> str:
    """Trama en texto Base45 lista para generar un QR."""
    return b45encode(encode_frame(f))


def text_to_frame(text: str) -> Frame:
    """Decodifica el texto Base45 de una trama.

    Raises:
        FrameError: si el Base45 es inválido o la trama no pasa la validación.
    """
    try:
        raw = b45decode(text)
    except (ValueError, TypeError) as exc:
        raise FrameError(f"Base45 inválido: {exc}") from None
    return decode_frame(raw)
