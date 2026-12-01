"""Tests de CRC-16/CCITT-FALSE."""

from qrcomm.crc16 import crc16_ccitt


def test_vector_de_referencia() -> None:
    assert crc16_ccitt(b"123456789") == 0x29B1


def test_datos_vacios_devuelven_init() -> None:
    assert crc16_ccitt(b"") == 0xFFFF
    assert crc16_ccitt(b"", init=0x0000) == 0x0000


def test_init_cambia_el_resultado() -> None:
    assert crc16_ccitt(b"abc", init=0x0000) != crc16_ccitt(b"abc")


def test_resultado_es_de_16_bits() -> None:
    for largo in range(0, 64):
        assert 0 <= crc16_ccitt(bytes(range(largo))) <= 0xFFFF
