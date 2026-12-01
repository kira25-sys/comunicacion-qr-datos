"""Tests de códigos LT (robust soliton, selección, codificador y decodificador)."""

import random

import pytest

import statistics

from qrcomm.fountain import LTDecoder, LTEncoder, Mulberry32, lt_seed, robust_soliton, select_blocks

MULBERRY0 = [
    1144304738, 1416247, 958946056, 627933444, 2007157716,
    2340967985, 2642484575, 2787370982, 1958536065, 2496316458,
]


def _bloques(k: int, tam: int, semilla: int) -> list[bytes]:
    rng = random.Random(semilla)
    return [rng.randbytes(tam) for _ in range(k)]


def test_robust_soliton_forma() -> None:
    for k in (2, 10, 50, 200):
        dist = robust_soliton(k)
        assert len(dist) == k + 1
        assert dist[0] == 0.0
        assert all(p >= 0 for p in dist)
        assert sum(dist) == pytest.approx(1.0)


def test_robust_soliton_k1() -> None:
    assert robust_soliton(1) == [0.0, 1.0]


def test_select_blocks_sistematico() -> None:
    for sid in range(10):
        assert select_blocks(10, sid) == [sid]


def test_select_blocks_determinista_y_valido() -> None:
    k = 50
    for sid in range(k, k + 300):
        a = select_blocks(k, sid)
        assert a == select_blocks(k, sid)
        assert a == sorted(a)
        assert len(set(a)) == len(a)
        assert 1 <= len(a) <= k
        assert all(0 <= i < k for i in a)


def test_select_blocks_k1_siempre_cero() -> None:
    assert select_blocks(1, 0) == [0]
    assert select_blocks(1, 7) == [0]


def test_encoder_sistematico_y_reparacion() -> None:
    bloques = _bloques(5, 8, 1)
    enc = LTEncoder(bloques)
    assert enc.k == 5 and enc.block_size == 8
    assert enc.symbol(2) == bloques[2]
    esperado = bytearray(8)
    for i in select_blocks(5, 9):
        esperado = bytearray(a ^ b for a, b in zip(esperado, bloques[i]))
    assert enc.symbol(9) == bytes(esperado)


def test_encoder_largos_distintos_falla() -> None:
    with pytest.raises(ValueError):
        LTEncoder([b"ab", b"abc"])


def test_decoder_solo_reparaciones_orden_mezclado() -> None:
    k, tam = 50, 16
    bloques = _bloques(k, tam, 2)
    enc = LTEncoder(bloques)
    ids = list(range(k, 4 * k))
    random.Random(3).shuffle(ids)
    dec = LTDecoder(k, tam)
    for sid in ids:
        if dec.add(sid, enc.symbol(sid)):
            break
    assert dec.is_complete()
    assert dec.blocks() == bloques


def test_decoder_con_30_por_ciento_de_perdida() -> None:
    k, tam = 50, 16
    bloques = _bloques(k, tam, 4)
    enc = LTEncoder(bloques)
    rng = random.Random(5)
    dec = LTDecoder(k, tam)
    sid = 0
    while not dec.is_complete():
        if rng.random() >= 0.3:
            dec.add(sid, enc.symbol(sid))
        sid += 1
        assert sid < 100 * k, "el decodificador no terminó"
    assert dec.blocks() == bloques


def test_decoder_k1() -> None:
    bloque = b"unico-bloque"
    enc = LTEncoder([bloque])
    dec = LTDecoder(1, len(bloque))
    assert dec.add(0, enc.symbol(0)) is True
    assert dec.blocks() == [bloque]


def test_decoder_k1_solo_reparacion() -> None:
    bloque = b"unico"
    enc = LTEncoder([bloque])
    dec = LTDecoder(1, len(bloque))
    assert dec.add(1, enc.symbol(1)) is True
    assert dec.blocks() == [bloque]


def test_decoder_ignora_repetidos() -> None:
    bloques = _bloques(4, 4, 6)
    enc = LTEncoder(bloques)
    dec = LTDecoder(4, 4)
    dec.add(0, enc.symbol(0))
    antes = dec.recovered()
    dec.add(0, enc.symbol(0))
    assert dec.recovered() == antes
    assert not dec.is_complete()


def test_blocks_antes_de_completar_falla() -> None:
    dec = LTDecoder(3, 4)
    with pytest.raises(RuntimeError):
        dec.blocks()


def test_payload_de_largo_incorrecto_falla() -> None:
    dec = LTDecoder(2, 4)
    with pytest.raises(ValueError):
        dec.add(0, b"abc")


def test_mulberry32_valores_fijos() -> None:
    gen = Mulberry32(0)
    assert [gen.next_u32() for _ in range(10)] == MULBERRY0


def test_mulberry32_determinista_y_en_32_bits() -> None:
    for semilla in (0, 1, 0xFFFFFFFF, 123456789):
        a, b = Mulberry32(semilla), Mulberry32(semilla)
        salida = [a.next_u32() for _ in range(200)]
        assert salida == [b.next_u32() for _ in range(200)]
        assert all(0 <= v <= 0xFFFFFFFF for v in salida)


def test_lt_seed_valor_fijo_y_32_bits() -> None:
    assert lt_seed(50, 77) == 2705203545
    assert all(0 <= lt_seed(k, s) <= 0xFFFFFFFF for k in (1, 37, 500) for s in (0, 9999, 10**6))


def test_select_blocks_valores_fijos() -> None:
    assert select_blocks(10, 17) == [1, 2, 3, 8, 9]
    assert select_blocks(100, 150) == [39, 43, 76, 84]


def test_select_blocks_distintos_ordenados_en_rango() -> None:
    for k in (2, 5, 37, 100):
        for sid in range(k, k + 2000, 7):
            bloques = select_blocks(k, sid)
            assert bloques == sorted(bloques)
            assert len(set(bloques)) == len(bloques)
            assert 1 <= len(bloques) <= k
            assert all(0 <= i < k for i in bloques)


def test_grado_medio_razonable_k100() -> None:
    grados = [len(select_blocks(100, sid)) for sid in range(100, 20100)]
    media = statistics.mean(grados)
    assert 2 <= media <= 15
    assert min(grados) >= 1 and max(grados) <= 100


def test_recuperacion_lt_con_protocolo_v2_k100() -> None:
    k, tam = 100, 8
    bloques = _bloques(k, tam, 8)
    enc = LTEncoder(bloques)
    dec = LTDecoder(k, tam)
    rng = random.Random(9)
    sid = 0
    while not dec.is_complete():
        if rng.random() >= 0.3:
            dec.add(sid, enc.symbol(sid))
        sid += 1
        assert sid < 100 * k, "el decodificador no terminó"
    assert dec.blocks() == bloques
