"""Pruebas de qrcomm.cli: comandos de punta a punta sobre el archivo de ejemplo."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np

from qrcomm import cli, video_io

SAMPLE = Path(__file__).resolve().parents[1] / "samples" / "sendero_info.txt"


def test_send_y_receive_punta_a_punta(tmp_path, capsys) -> None:
    video = tmp_path / "tx.mp4"
    assert cli.main(["send", str(SAMPLE), "--out", str(video), "--fps", "10", "--block-size", "400", "--scale", "8"]) == 0
    assert video.exists()
    salida_send = capsys.readouterr().out
    assert "k (bloques fuente)" in salida_send
    assert "duración del loop" in salida_send

    rx = tmp_path / "rx"
    assert cli.main(["receive", str(video), "--outdir", str(rx)]) == 0
    recibido = rx / SAMPLE.name
    assert recibido.read_bytes() == SAMPLE.read_bytes()


def test_send_passes_trae_reparaciones_nuevas_por_vuelta(tmp_path, capsys) -> None:
    video = tmp_path / "tx.mp4"
    assert cli.main(["send", str(SAMPLE), "--out", str(video), "--passes", "2", "--block-size", "400"]) == 0
    salida = capsys.readouterr().out
    k = int(next(l for l in salida.splitlines() if l.startswith("k (bloques")).split(": ")[1])
    r = cli.reparaciones_por_vuelta(k, 0.5)
    assert f"cuadros del loop: {2 * (k + r)} " in salida
    # Las dos vueltas usan reparaciones distintas.
    assert cli.ids_de_vuelta(k, 0.5, 0)[k:] != cli.ids_de_vuelta(k, 0.5, 1)[k:]


def test_simulate_con_drop_02(capsys) -> None:
    assert cli.main(["simulate", str(SAMPLE), "--drop", "0.2", "--seed", "0"]) == 0
    res = json.loads(capsys.readouterr().out)
    assert res["ok"] is True
    assert res["result_matches"] is True
    assert res["k"] >= 1
    assert res["throughput_bytes_s"] > 0


def test_receive_de_video_sin_qr_devuelve_1(tmp_path, capsys) -> None:
    video = tmp_path / "vacio.mp4"
    cuadro = np.full((120, 120), 255, dtype=np.uint8)
    video_io.write_video([cuadro] * 5, str(video), fps=10)
    assert cli.main(["receive", str(video), "--outdir", str(tmp_path / "rx")]) == 1
    res = json.loads(capsys.readouterr().out)
    assert res["completo"] is False


def test_receive_de_archivo_inexistente_devuelve_2(tmp_path) -> None:
    assert cli.main(["receive", str(tmp_path / "no.mp4"), "--outdir", str(tmp_path)]) == 2


def test_sanear_nombre_quita_rutas() -> None:
    assert cli.sanear_nombre("../../etc/passwd") == "passwd"
    assert cli.sanear_nombre("..\\..\\windows\\evil.exe") == "evil.exe"
    assert cli.sanear_nombre("..") == "archivo"
    assert cli.sanear_nombre("a:b*c?.txt") == "a_b_c_.txt"


def test_experiment_mtf_escribe_csv_y_png(tmp_path) -> None:
    assert cli.main(["experiment", "mtf", "--out", str(tmp_path)]) == 0
    assert (tmp_path / "mtf.csv").exists()
    assert (tmp_path / "mtf.png").exists()
