"""Tests de Base45 (RFC 9285)."""

import random

import pytest

from qrcomm.base45 import ALPHABET, b45decode, b45encode


@pytest.mark.parametrize(
    "crudo, codificado",
    [
        (b"AB", "BB8"),
        (b"Hello!!", "%69 VD92EX0"),
        (b"base-45", "UJCLQE7W581"),
        (b"", ""),
        (b"\xff", "U5"),
        (b"\x00\x00", "000"),
    ],
)
def test_vectores_del_rfc(crudo: bytes, codificado: str) -> None:
    assert b45encode(crudo) == codificado
    assert b45decode(codificado) == crudo


def test_roundtrip_aleatorio() -> None:
    rng = random.Random(45)
    for largo in range(0, 60):
        datos = rng.randbytes(largo)
        texto = b45encode(datos)
        assert set(texto) <= set(ALPHABET)
        assert b45decode(texto) == datos


def test_largo_con_resto_uno_falla() -> None:
    with pytest.raises(ValueError):
        b45decode("A")
    with pytest.raises(ValueError):
        b45decode("ABCD")


def test_caracter_fuera_del_alfabeto_falla() -> None:
    with pytest.raises(ValueError):
        b45decode("abc")
    with pytest.raises(ValueError):
        b45decode("BB!")


def test_grupo_de_tres_mayor_a_ffff_falla() -> None:
    # "ZZZ" = 35 + 35*45 + 35*2025 = 72485 > 65535
    with pytest.raises(ValueError):
        b45decode("ZZZ")


def test_grupo_de_dos_mayor_a_ff_falla() -> None:
    # "GG" = 16 + 16*45 = 736 > 255
    with pytest.raises(ValueError):
        b45decode("GG")
