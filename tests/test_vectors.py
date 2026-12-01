"""Tests de los vectores del protocolo v2 (qrcomm/vectors.py)."""

import hashlib
import json

from qrcomm.base45 import b45decode, b45encode
from qrcomm.crc16 import crc16_ccitt
from qrcomm.fountain import Mulberry32, lt_seed, robust_soliton, select_blocks
from qrcomm.pipeline import Receiver
from qrcomm.vectors import SAMPLE_PATH, build_vectors

_V = build_vectors()


def test_es_serializable_con_json() -> None:
    texto = json.dumps(_V)
    assert json.loads(texto) == json.loads(json.dumps(_V))


def test_crc16_vectores() -> None:
    assert _V["crc16"][0] == {"hex": "313233343536373839", "crc": 0x29B1}
    for caso in _V["crc16"]:
        assert crc16_ccitt(bytes.fromhex(caso["hex"])) == caso["crc"]


def test_base45_vectores() -> None:
    textos = {c["hex"]: c["text"] for c in _V["base45"]}
    assert textos[b"AB".hex()] == "BB8"
    assert textos[b"Hello!!".hex()] == "%69 VD92EX0"
    assert textos[b"base-45".hex()] == "UJCLQE7W581"
    for caso in _V["base45"]:
        dato = bytes.fromhex(caso["hex"])
        assert b45encode(dato) == caso["text"]
        assert b45decode(caso["text"]) == dato


def test_mulberry32_vectores() -> None:
    assert len(_V["mulberry32"]) == 5
    for caso in _V["mulberry32"]:
        gen = Mulberry32(caso["seed"])
        assert [gen.next_u32() for _ in range(10)] == caso["outputs"]


def test_lt_seed_vectores() -> None:
    for caso in _V["lt_seed"]:
        assert lt_seed(caso["k"], caso["id"]) == caso["seed"]


def test_select_blocks_vectores() -> None:
    assert len(_V["select_blocks"]) > 0
    for caso in _V["select_blocks"]:
        assert select_blocks(caso["k"], caso["id"]) == caso["blocks"]


def test_robust_soliton_vector() -> None:
    assert _V["robust_soliton"]["k"] == 37
    assert _V["robust_soliton"]["weights"] == robust_soliton(37)


def test_transmission_decodifica_punta_a_punta() -> None:
    t = _V["transmission"]
    assert SAMPLE_PATH.exists()
    data = SAMPLE_PATH.read_bytes()
    assert t["sha256"] == hashlib.sha256(data).hexdigest()
    assert t["size"] == len(data)
    assert t["name"] == SAMPLE_PATH.name
    assert t["k"] >= 1 and t["block_size"] == 200
    assert len(t["texts"]) == 2 * t["k"]  # repair_ratio=1.0

    rx = Receiver()
    for texto in t["texts"]:
        rx.feed_text(texto)
    assert rx.is_complete()
    assert rx.result() == (t["name"], data)
    assert rx.stats.crc_errors == 0
