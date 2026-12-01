"""Tests del pipeline: emisor, receptor y punta a punta con pérdida."""

import random

import pytest

from qrcomm.framing import frame_to_text
from qrcomm.pipeline import Receiver, Sender


def _recibir_con_perdida(
    sender: Sender, perdida: float, semilla: int, limite: int = 5000
) -> Receiver:
    """Manda loop_texts mezclado con pérdida y después stream_texts hasta completar."""
    rx = Receiver()
    rng = random.Random(semilla)
    loop = sender.loop_texts()
    mezclado = loop[:]
    rng.shuffle(mezclado)
    for texto in mezclado:
        if rng.random() >= perdida:
            rx.feed_text(texto)
    if not rx.is_complete():
        for i, texto in enumerate(sender.stream_texts(start=len(loop))):
            rx.feed_text(texto)
            if rx.is_complete() or i > limite:
                break
    return rx


def test_punta_a_punta_20kb_con_perdida() -> None:
    datos = random.Random(20).randbytes(20_000)
    sender = Sender("sendero.bin", datos)
    rx = _recibir_con_perdida(sender, perdida=0.25, semilla=7)
    assert rx.is_complete()
    assert rx.result() == ("sendero.bin", datos)
    assert rx.stats.k == sender.k
    assert rx.stats.recovered == sender.k


def test_sin_compresion() -> None:
    datos = random.Random(1).randbytes(3_000)
    sender = Sender("crudo.dat", datos, compress=False, block_size=256)
    rx = _recibir_con_perdida(sender, perdida=0.1, semilla=2)
    assert rx.result() == ("crudo.dat", datos)


def test_archivo_vacio() -> None:
    sender = Sender("vacio.txt", b"")
    rx = _recibir_con_perdida(sender, perdida=0.0, semilla=3)
    assert rx.result() == ("vacio.txt", b"")


def test_archivo_de_un_byte() -> None:
    sender = Sender("uno.bin", b"\x7f")
    rx = _recibir_con_perdida(sender, perdida=0.25, semilla=4)
    assert rx.result() == ("uno.bin", b"\x7f")


def test_archivo_de_un_byte_sin_compresion() -> None:
    sender = Sender("uno.bin", b"Z", compress=False)
    rx = _recibir_con_perdida(sender, perdida=0.0, semilla=5)
    assert rx.result() == ("uno.bin", b"Z")


def test_feed_text_nunca_lanza_con_basura() -> None:
    rx = Receiver()
    entradas = ["", "basura!!", "a", "%%%%", "ZZZ", "ÑÑÑ", None, "BB8"]
    for entrada in entradas:
        assert rx.feed_text(entrada) is False  # type: ignore[arg-type]
    assert rx.stats.crc_errors == len(entradas)
    assert rx.result() is None


def test_crc_malo_cuenta_crc_error() -> None:
    sender = Sender("a.txt", b"hola" * 50)
    texto = sender.loop_texts()[0]
    cambio = "0" if texto[5] != "0" else "1"
    alterado = texto[:5] + cambio + texto[6:]
    rx = Receiver()
    assert rx.feed_text(alterado) is False
    assert rx.stats.crc_errors == 1
    assert rx.stats.frames_ok == 0


def test_duplicados_por_symbol_id() -> None:
    sender = Sender("a.txt", b"hola" * 50)
    texto = sender.loop_texts()[0]
    rx = Receiver()
    rx.feed_text(texto)
    rx.feed_text(texto)
    assert rx.stats.duplicates == 1


def test_otro_file_id_cuenta_foreign() -> None:
    # Archivos grandes (K > 1) para que una sola trama no complete el archivo.
    emisor_a = Sender("a.bin", random.Random(11).randbytes(2000), block_size=100, file_id=1)
    emisor_b = Sender("b.bin", random.Random(12).randbytes(2000), block_size=100, file_id=2)
    rx = Receiver()
    rx.feed_text(emisor_a.loop_texts()[0])
    rx.feed_text(emisor_b.loop_texts()[0])
    rx.feed_text(emisor_b.loop_texts()[1])
    assert rx.stats.foreign == 2
    assert rx.stats.k == emisor_a.k
    assert rx.result() is None


def test_stats_to_dict() -> None:
    rx = Receiver()
    rx.feed_text("")
    d = rx.stats.to_dict()
    assert d["frames_seen"] == 1
    assert d["crc_errors"] == 1
    assert set(d) == {"frames_seen", "frames_ok", "crc_errors", "duplicates", "foreign", "k", "recovered"}


def test_parametros_invalidos_fallan() -> None:
    with pytest.raises(ValueError):
        Sender("a.txt", b"x", block_size=0)
    with pytest.raises(ValueError):
        Sender("a.txt", b"x", file_id=70000)


def test_frames_de_loop_tienen_ids_consecutivos() -> None:
    sender = Sender("a.txt", random.Random(9).randbytes(2000), block_size=100)
    textos = sender.loop_texts()
    assert len(textos) == -(-sender.k * 3 // 2)  # ceil(k * 1.5)
    assert textos[0] == frame_to_text(sender.frame(0))
