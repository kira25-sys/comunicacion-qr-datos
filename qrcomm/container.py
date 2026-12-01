"""Contenedor del archivo: nombre y hash SHA-256 antes de comprimir.

Formato: 1 byte con el largo del nombre (UTF-8, máximo 255), el nombre, 32 bytes
de SHA-256 de los datos y los datos.
"""

from __future__ import annotations

import hashlib

_DIGEST_SIZE = 32


def pack(name: str, data: bytes) -> bytes:
    """Empaqueta nombre y datos con su sha256.

    Raises:
        ValueError: si el nombre en UTF-8 supera los 255 bytes.
    """
    nombre = name.encode("utf-8")
    if len(nombre) > 255:
        raise ValueError("el nombre ocupa más de 255 bytes en UTF-8")
    digest = hashlib.sha256(data).digest()
    return bytes([len(nombre)]) + nombre + digest + bytes(data)


def unpack(blob: bytes) -> tuple[str, bytes]:
    """Desempaqueta y verifica el sha256.

    Returns:
        Tupla ``(nombre, datos)``.

    Raises:
        ValueError: si el blob está truncado, el nombre no es UTF-8 válido o el
            sha256 no coincide.
    """
    if len(blob) < 1:
        raise ValueError("blob vacío")
    largo = blob[0]
    fin_nombre = 1 + largo
    fin_digest = fin_nombre + _DIGEST_SIZE
    if len(blob) < fin_digest:
        raise ValueError("blob truncado")
    nombre = bytes(blob[1:fin_nombre]).decode("utf-8")
    digest = bytes(blob[fin_nombre:fin_digest])
    datos = bytes(blob[fin_digest:])
    if hashlib.sha256(datos).digest() != digest:
        raise ValueError("sha256 no coincide")
    return nombre, datos
