"""Pruebas de qrcomm.experiments: simulación, fórmulas y barridos."""

from __future__ import annotations

import pytest

from qrcomm import experiments
from qrcomm.channel import ChannelConfig


def _datos() -> bytes:
    return experiments._datos_prueba(0)


def test_simulate_sin_perdidas_completa() -> None:
    datos = _datos()
    res = experiments.simulate_transfer(datos, "prueba.txt", ChannelConfig(), block_size=400)
    assert res["ok"] is True
    assert res["result_matches"] is True
    assert res["bytes_per_frame"] == 400
    assert res["frames_sent"] >= res["k"]
    assert res["overhead"] == pytest.approx(res["frames_sent"] / res["k"])


def test_simulate_con_perdida_del_20_por_ciento_completa() -> None:
    res = experiments.simulate_transfer(_datos(), "prueba.txt", ChannelConfig(drop_prob=0.2, seed=0), block_size=400)
    assert res["ok"] is True
    assert res["result_matches"] is True
    assert res["frames_decoded"] <= res["frames_sent"]


def test_throughput_estimate() -> None:
    assert experiments.throughput_estimate(400, 10, 0.5) == pytest.approx(2000.0)


def test_shannon_capacity() -> None:
    # log2(1 + 1000) * 3000 = 29897,4 bits/s; el valor de referencia del TFI es ~29902.
    assert experiments.shannon_capacity(3000, 30) == pytest.approx(29902, rel=1e-3)


def _assert_csv_y_png(tmp_path, nombre: str) -> None:
    csv_path = tmp_path / f"{nombre}.csv"
    png_path = tmp_path / f"{nombre}.png"
    assert csv_path.exists() and csv_path.stat().st_size > 0
    assert png_path.exists() and png_path.stat().st_size > 0


def test_sweep_blur(tmp_path) -> None:
    filas = experiments.sweep_blur(tmp_path, seed=0)
    assert filas
    _assert_csv_y_png(tmp_path, "blur")


def test_sweep_drop(tmp_path) -> None:
    filas = experiments.sweep_drop(tmp_path, seed=0)
    modos = {f["modo"] for f in filas}
    assert modos == {"repeticion", "lt"}
    # Sin pérdida, ambos modos necesitan exactamente K cuadros (sistemático).
    sin_perdida = [f for f in filas if f["drop"] == 0.0]
    assert all(f["cuadros_necesarios"] == f["k"] for f in sin_perdida)
    _assert_csv_y_png(tmp_path, "drop")


def test_sweep_size(tmp_path) -> None:
    filas = experiments.sweep_size(tmp_path, seed=0)
    assert [f["block_size"] for f in filas] == [100, 200, 400, 800]
    _assert_csv_y_png(tmp_path, "size")


def test_sweep_ec(tmp_path) -> None:
    filas = experiments.sweep_ec(tmp_path, seed=0)
    assert [f["ec"] for f in filas] == ["L", "M", "Q", "H"]
    _assert_csv_y_png(tmp_path, "ec")


def test_hamming_bsc_reduce_errores_con_p_001(tmp_path) -> None:
    filas = experiments.hamming_bsc(tmp_path, seed=0)
    fila = next(f for f in filas if f["p"] == pytest.approx(0.01))
    assert fila["ber_hamming"] < fila["ber_sin_codigo"]
    _assert_csv_y_png(tmp_path, "hamming")


def test_mtf_curve(tmp_path) -> None:
    filas = experiments.mtf_curve(tmp_path, seed=0)
    assert filas
    # H(0) = 1 para todo sigma
    ceros = [f for f in filas if f["frecuencia_ciclos_px"] == 0.0]
    assert all(f["mtf"] == pytest.approx(1.0) for f in ceros)
    _assert_csv_y_png(tmp_path, "mtf")
