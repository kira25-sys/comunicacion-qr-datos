"""Tests de la trama: ida y vuelta, CRC y errores de Base45."""

import pytest

from qrcomm.framing import HEADER_SIZE, Frame, FrameError, decode_frame, encode_frame
from qrcomm.framing import frame_to_text, text_to_frame


def _frame() -> Frame:
    return Frame(
        file_id=0xBEEF,
        k=3,
        block_size=8,
        data_len=21,
        symbol_id=4,
        payload=bytes(range(8)),
        flags=1,
    )


def test_ida_y_vuelta_binaria() -> None:
    f = _frame()
    raw = encode_frame(f)
    assert len(raw) == HEADER_SIZE + f.block_size + 2
    assert decode_frame(raw) == f


def test_ida_y_vuelta_texto() -> None:
    f = _frame()
    assert text_to_frame(frame_to_text(f)) == f


def test_alterar_cualquier_byte_da_frame_error() -> None:
    raw = encode_frame(_frame())
    for i in range(len(raw)):
        danada = bytearray(raw)
        danada[i] ^= 0x01
        with pytest.raises(FrameError):
            decode_frame(bytes(danada))


def test_alterar_cualquier_byte_con_otro_valor_da_frame_error() -> None:
    raw = encode_frame(_frame())
    for i in range(len(raw)):
        danada = bytearray(raw)
        danada[i] = (danada[i] + 0x5A) & 0xFF
        with pytest.raises(FrameError):
            decode_frame(bytes(danada))


def test_trama_truncada_da_frame_error() -> None:
    raw = encode_frame(_frame())
    with pytest.raises(FrameError):
        decode_frame(raw[:-1])
    with pytest.raises(FrameError):
        decode_frame(b"")


def test_base45_invalido_da_frame_error() -> None:
    with pytest.raises(FrameError):
        text_to_frame("a")
    with pytest.raises(FrameError):
        text_to_frame("hola mundo")


def test_version_2_en_la_cabecera() -> None:
    from qrcomm.framing import VERSION

    assert VERSION == 2
    raw = encode_frame(_frame())
    assert raw[2] == 2


def test_version_1_se_rechaza() -> None:
    raw = bytearray(encode_frame(_frame()))
    raw[2] = 1
    # Recalcula el CRC para aislar el chequeo de versión.
    from qrcomm.crc16 import crc16_ccitt

    raw[-2:] = crc16_ccitt(bytes(raw[:-2])).to_bytes(2, "big")
    with pytest.raises(FrameError):
        decode_frame(bytes(raw))


def test_encode_con_payload_de_otro_largo_falla() -> None:
    f = Frame(file_id=1, k=1, block_size=8, data_len=4, symbol_id=0, payload=b"abc")
    with pytest.raises(ValueError):
        encode_frame(f)
