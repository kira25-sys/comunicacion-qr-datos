"""Tests del contenedor (nombre + sha256)."""

import pytest

from qrcomm.container import pack, unpack


def test_ida_y_vuelta() -> None:
    nombre, datos = unpack(pack("sendero.txt", b"hola mundo"))
    assert nombre == "sendero.txt"
    assert datos == b"hola mundo"


def test_nombre_utf8_y_datos_vacios() -> None:
    assert unpack(pack("año-ñandú.txt", b"")) == ("año-ñandú.txt", b"")


def test_datos_binarios() -> None:
    datos = bytes(range(256)) * 4
    assert unpack(pack("bin.dat", datos)) == ("bin.dat", datos)


def test_datos_corruptos_fallan_por_sha256() -> None:
    blob = bytearray(pack("a.txt", b"contenido original"))
    blob[-1] ^= 0x01
    with pytest.raises(ValueError):
        unpack(bytes(blob))


def test_digest_corrupto_falla() -> None:
    blob = bytearray(pack("a.txt", b"x"))
    blob[1 + len("a.txt")] ^= 0xFF
    with pytest.raises(ValueError):
        unpack(bytes(blob))


def test_nombre_demasiado_largo_falla() -> None:
    with pytest.raises(ValueError):
        pack("n" * 256, b"")
    assert unpack(pack("n" * 255, b"x"))[0] == "n" * 255


def test_blob_truncado_falla() -> None:
    with pytest.raises(ValueError):
        unpack(b"")
    with pytest.raises(ValueError):
        unpack(pack("a.txt", b"x")[:10])
