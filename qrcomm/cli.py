"""Interfaz de línea de comandos de qrcomm.

Uso: ``python -m qrcomm.cli <comando> [opciones]``. Comandos: send, frames,
receive, simulate, experiment y serve. Ver ARQUITECTURA.md, sección 4.11.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import re
import sys
from collections.abc import Callable, Iterator
from pathlib import Path

import cv2

from qrcomm import experiments, qr_codec, video_io
from qrcomm.channel import ChannelConfig
from qrcomm.framing import frame_to_text
from qrcomm.pipeline import Receiver, Sender

NIVELES_EC = ("L", "M", "Q", "H")
EXPERIMENTOS: dict[str, Callable[..., list[dict]]] = {
    "blur": experiments.sweep_blur,
    "drop": experiments.sweep_drop,
    "size": experiments.sweep_size,
    "ec": experiments.sweep_ec,
    "hamming": experiments.hamming_bsc,
    "mtf": experiments.mtf_curve,
}


def sanear_nombre(nombre: str) -> str:
    """Devuelve un nombre de archivo seguro: sin rutas, sin caracteres prohibidos y de hasta 200 bytes.

    Se usa tanto al guardar un archivo recibido como en las descargas de la web.
    """
    base = os.path.basename(re.split(r"[\\/]", nombre)[-1])
    limpio = re.sub(r'[<>:"|?*\x00-\x1f]', "_", base).strip(" .")
    if not limpio:
        return "archivo"
    return limpio.encode("utf-8")[:200].decode("utf-8", "ignore") or "archivo"


def reparaciones_por_vuelta(k: int, repair: float) -> int:
    """Cantidad R de símbolos de reparación nuevos que se emiten en cada vuelta."""
    return math.ceil(k * repair)


def ids_de_vuelta(k: int, repair: float, vuelta: int) -> list[int]:
    """Ids de los símbolos de la vuelta `vuelta` (0, 1, ...).

    Primero van los k sistemáticos (0..k-1) y después R reparaciones NUEVAS:
    k + vuelta*R .. k + (vuelta+1)*R - 1. Con repair 0, R = 0 y cada vuelta repite
    el bloque sistemático (repetición pura). La web (tx.js) aplica la misma regla.
    """
    r = reparaciones_por_vuelta(k, repair)
    base = k + vuelta * r
    return list(range(k)) + list(range(base, base + r))


def _leer_frames_qr(video: str, step: int) -> Iterator[list[str]]:
    """Por cada cuadro del video, los textos QR que contiene."""
    for cuadro in video_io.read_video_frames(video, step=step):
        yield qr_codec.decode_qr_image(cuadro)


def _cmd_send(args: argparse.Namespace) -> int:
    """Genera el video (y opcionalmente el GIF) del loop de tramas de un archivo."""
    ruta = Path(args.archivo)
    sender = Sender(ruta.name, ruta.read_bytes(), block_size=args.block_size, repair_ratio=args.repair)
    ids = [
        i
        for vuelta in range(args.passes)
        for i in ids_de_vuelta(sender.k, args.repair, vuelta)
    ]
    textos = [frame_to_text(sender.frame(i)) for i in ids]
    cuadros = [qr_codec.text_to_qr_image(t, error=args.ec, scale=args.scale) for t in textos]

    salida = Path(args.out)
    salida.parent.mkdir(parents=True, exist_ok=True)
    escritos = video_io.write_video(cuadros, str(salida), fps=args.fps)
    if args.gif:
        video_io.write_gif(cuadros, str(salida.with_suffix(".gif")), fps=args.fps)

    print(f"archivo: {ruta.name}")
    print(f"k (bloques fuente): {sender.k}")
    print(f"vueltas: {args.passes} (k + R = {sender.k + reparaciones_por_vuelta(sender.k, args.repair)} cuadros por vuelta)")
    print(f"cuadros del loop: {len(textos)} (escritos en el video: {escritos})")
    print(f"versión del QR: {qr_codec.qr_version(textos[0], args.ec)} (nivel {args.ec.upper()})")
    print(f"duración del loop: {escritos / args.fps:.2f} s a {args.fps:g} fps")
    print(f"video: {salida}")
    if args.gif:
        print(f"gif: {salida.with_suffix('.gif')}")
    return 0


def _cmd_frames(args: argparse.Namespace) -> int:
    """Guarda cada cuadro del loop como PNG numerado."""
    ruta = Path(args.archivo)
    sender = Sender(ruta.name, ruta.read_bytes(), block_size=args.block_size, repair_ratio=args.repair)
    carpeta = Path(args.outdir)
    carpeta.mkdir(parents=True, exist_ok=True)
    textos = sender.loop_texts()
    for i, texto in enumerate(textos):
        imagen = qr_codec.text_to_qr_image(texto, error=args.ec, scale=args.scale)
        cv2.imwrite(str(carpeta / f"cuadro_{i:04d}.png"), imagen)
    print(f"cuadros PNG escritos: {len(textos)} en {carpeta}")
    return 0


def _cmd_receive(args: argparse.Namespace) -> int:
    """Reconstruye el archivo a partir de un video. Devuelve 0 si quedó completo, 1 si no."""
    receptor = Receiver()
    for textos in _leer_frames_qr(args.video, args.step):
        for texto in textos:
            receptor.feed_text(texto)
        if receptor.is_complete():
            break

    stats = receptor.stats.to_dict()
    resultado = receptor.result()
    if resultado is None:
        print(json.dumps({"completo": False, **stats}, ensure_ascii=False, indent=2))
        return 1

    nombre, datos = resultado
    destino = Path(args.outdir) / sanear_nombre(nombre)
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_bytes(datos)
    print(json.dumps({"completo": True, "archivo": str(destino), "bytes": len(datos), **stats}, ensure_ascii=False, indent=2))
    return 0


def _cmd_simulate(args: argparse.Namespace) -> int:
    """Simula la transferencia de punta a punta en memoria e imprime el resultado en JSON."""
    ruta = Path(args.archivo)
    cfg = ChannelConfig(
        blur_sigma=args.blur,
        noise_std=args.noise,
        brightness=args.brightness,
        scale=args.scale,
        drop_prob=args.drop,
        seed=args.seed,
    )
    res = experiments.simulate_transfer(
        ruta.read_bytes(),
        ruta.name,
        cfg,
        block_size=args.block_size,
        ec=args.ec,
        scale=args.qr_scale,
        repair_ratio=args.repair,
        max_frames=args.max_frames,
    )
    tasa = res["frames_decoded"] / res["frames_sent"] if res["frames_sent"] else 0.0
    res["eficiencia"] = round(res["k"] / res["frames_sent"], 4) if res["frames_sent"] else 0.0
    res["tasa_cuadros_validos"] = round(tasa, 4)
    res["throughput_bytes_s"] = round(experiments.throughput_estimate(res["bytes_per_frame"], args.fps, tasa), 2)
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0 if res["ok"] else 1


def _cmd_experiment(args: argparse.Namespace) -> int:
    """Corre uno o todos los barridos y escribe sus CSV y PNG en `--out`."""
    nombres = list(EXPERIMENTOS) if args.nombre == "all" else [args.nombre]
    for nombre in nombres:
        filas = EXPERIMENTOS[nombre](args.out, seed=args.seed)
        print(f"{nombre}: {len(filas)} filas -> {Path(args.out) / (nombre + '.csv')} y {nombre}.png")
    return 0


def _cmd_serve(args: argparse.Namespace) -> int:
    """Levanta la aplicación web (emisor y receptor)."""
    from qrcomm.web.app import create_app

    app = create_app()
    app.run(host=args.host, port=args.port, debug=False)
    return 0


def _agregar_codigo_ec(parser: argparse.ArgumentParser, defecto: str = "M") -> None:
    """Agrega la opción --ec (nivel de corrección del QR)."""
    parser.add_argument("--ec", choices=NIVELES_EC, default=defecto, type=str.upper, help="nivel de corrección del QR")


def _agregar_emisor(parser: argparse.ArgumentParser) -> None:
    """Opciones de la codificación compartidas por send y frames."""
    parser.add_argument("--block-size", type=int, default=400, help="bytes por trama (50..1500)")
    parser.add_argument("--repair", type=float, default=0.5, help="fracción de símbolos de reparación")
    _agregar_codigo_ec(parser)


def build_parser() -> argparse.ArgumentParser:
    """Arma el parser de argumentos con todos los subcomandos."""
    parser = argparse.ArgumentParser(prog="python -m qrcomm.cli", description="Transmisión de archivos por QR animados.")
    sub = parser.add_subparsers(dest="comando", required=True)

    p_send = sub.add_parser("send", help="genera el video del loop de tramas")
    p_send.add_argument("archivo")
    p_send.add_argument("--out", default="data/out/tx.mp4", help="ruta del video MP4")
    p_send.add_argument("--fps", type=float, default=10.0)
    p_send.add_argument("--scale", type=int, default=8, help="píxeles por módulo")
    p_send.add_argument("--gif", action="store_true", help="además escribe un GIF")
    p_send.add_argument("--passes", type=int, default=3, help="vueltas del loop; cada una trae reparaciones nuevas")
    _agregar_emisor(p_send)
    p_send.set_defaults(func=_cmd_send)

    p_frames = sub.add_parser("frames", help="guarda los cuadros del loop como PNG")
    p_frames.add_argument("archivo")
    p_frames.add_argument("--outdir", default="data/out/frames")
    p_frames.add_argument("--scale", type=int, default=8, help="píxeles por módulo")
    _agregar_emisor(p_frames)
    p_frames.set_defaults(func=_cmd_frames)

    p_rx = sub.add_parser("receive", help="reconstruye el archivo desde un video")
    p_rx.add_argument("video")
    p_rx.add_argument("--outdir", default="data/out/rx")
    p_rx.add_argument("--step", type=int, default=1, help="procesar 1 de cada N cuadros")
    p_rx.set_defaults(func=_cmd_receive)

    p_sim = sub.add_parser("simulate", help="simula la transferencia en memoria")
    p_sim.add_argument("archivo")
    p_sim.add_argument("--blur", type=float, default=0.0, help="sigma del desenfoque (px)")
    p_sim.add_argument("--noise", type=float, default=0.0, help="desvío del ruido gaussiano")
    p_sim.add_argument("--brightness", type=float, default=1.0, help="factor de brillo")
    p_sim.add_argument("--scale", type=float, default=1.0, help="factor de reducción (distancia)")
    p_sim.add_argument("--drop", type=float, default=0.0, help="probabilidad de cuadro perdido")
    p_sim.add_argument("--seed", type=int, default=0)
    p_sim.add_argument("--block-size", type=int, default=400)
    p_sim.add_argument("--repair", type=float, default=0.5)
    _agregar_codigo_ec(p_sim)
    p_sim.add_argument("--qr-scale", type=int, default=4, help="píxeles por módulo del QR")
    p_sim.add_argument("--fps", type=float, default=10.0, help="fps para estimar el throughput")
    p_sim.add_argument("--max-frames", type=int, default=None)
    p_sim.set_defaults(func=_cmd_simulate)

    p_exp = sub.add_parser("experiment", help="corre un barrido y escribe CSV + PNG")
    p_exp.add_argument("nombre", choices=[*EXPERIMENTOS, "all"])
    p_exp.add_argument("--out", default="results")
    p_exp.add_argument("--seed", type=int, default=0)
    p_exp.set_defaults(func=_cmd_experiment)

    p_serve = sub.add_parser("serve", help="levanta la web (Flask)")
    p_serve.add_argument("--host", default="127.0.0.1")
    p_serve.add_argument("--port", type=int, default=8000)
    p_serve.set_defaults(func=_cmd_serve)

    return parser


def main(argv: list[str] | None = None) -> int:
    """Punto de entrada. Devuelve el código de salida.

    Errores de E/S o de valores (archivo inexistente, parámetro inválido) devuelven 2.
    """
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except (OSError, ValueError, RuntimeError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
