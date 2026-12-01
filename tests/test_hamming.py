"""Tests de Hamming(7,4)."""

import pytest

from qrcomm.hamming import decode_bytes, decode_codeword, encode_bytes, encode_nibble


@pytest.mark.parametrize("nibble", range(16))
def test_sin_error_no_corrige_nada(nibble: int) -> None:
    palabra = encode_nibble(nibble)
    assert palabra < 128
    assert decode_codeword(palabra) == (nibble, 0)


@pytest.mark.parametrize("nibble", range(16))
def test_corrige_error_de_un_bit_en_cada_posicion(nibble: int) -> None:
    palabra = encode_nibble(nibble)
    for pos in range(1, 8):
        danada = palabra ^ (1 << (pos - 1))
        assert decode_codeword(danada) == (nibble, pos)


def test_encode_bytes_largo_doble() -> None:
    datos = bytes([0x00, 0xAB, 0xFF, 0x5A])
    codificado = encode_bytes(datos)
    assert len(codificado) == len(datos) * 2
    assert all(b < 128 for b in codificado)


def test_roundtrip_bytes_sin_error() -> None:
    datos = bytes(range(256))
    decodificado, corregidos = decode_bytes(encode_bytes(datos))
    assert decodificado == datos
    assert corregidos == 0


def test_roundtrip_bytes_con_un_error_por_palabra() -> None:
    datos = bytes(range(0, 256, 3))
    codificado = bytearray(encode_bytes(datos))
    for i in range(len(codificado)):
        codificado[i] ^= 1 << (i % 7)  # un bit distinto por palabra
    decodificado, corregidos = decode_bytes(bytes(codificado))
    assert decodificado == datos
    assert corregidos == len(codificado)


def test_decode_bytes_largo_impar_falla() -> None:
    with pytest.raises(ValueError):
        decode_bytes(b"\x01\x02\x03")


def test_nibble_fuera_de_rango_falla() -> None:
    with pytest.raises(ValueError):
        encode_nibble(16)
    with pytest.raises(ValueError):
        decode_codeword(128)
