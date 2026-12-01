"""Pipeline puro del emisor y del receptor. Sin E/S: solo texto y bytes.

Emisor: pack -> zlib (opcional) -> relleno a múltiplo de block_size -> K bloques
-> LTEncoder -> Frame -> Base45 (texto).

Receptor: texto -> Frame (valida CRC) -> LTDecoder (peeling) -> zlib -> unpack
(verifica sha256).
"""

from __future__ import annotations

import math
import zlib
from collections.abc import Iterator
from dataclasses import asdict, dataclass

from qrcomm import container
from qrcomm.crc16 import crc16_ccitt
from qrcomm.fountain import LTDecoder, LTEncoder
from qrcomm.framing import Frame, FrameError, frame_to_text, text_to_frame

_FLAG_COMPRESSED = 0x01


class Sender:
    """Prepara un archivo y genera sus tramas en texto Base45."""

    def __init__(
        self,
        name: str,
        data: bytes,
        block_size: int = 400,
        compress: bool = True,
        repair_ratio: float = 0.5,
        file_id: int | None = None,
    ) -> None:
        """Parte el archivo en bloques listos para el codificador LT.

        Args:
            name: nombre del archivo (UTF-8, máximo 255 bytes).
            data: contenido del archivo.
            block_size: tamaño de bloque en bytes (1..65535).
            compress: si True, comprime el blob con zlib.
            repair_ratio: fracción de símbolos de reparación sobre K.
            file_id: identificador del archivo (0..65535). Por defecto, el CRC-16
                del blob empaquetado.

        Raises:
            ValueError: si algún parámetro está fuera de rango.
        """
        if not 1 <= block_size <= 0xFFFF:
            raise ValueError("block_size debe estar entre 1 y 65535")
        if repair_ratio < 0:
            raise ValueError("repair_ratio no puede ser negativo")

        empaquetado = container.pack(name, data)
        if file_id is None:
            file_id = crc16_ccitt(empaquetado)
        if not 0 <= file_id <= 0xFFFF:
            raise ValueError("file_id debe estar entre 0 y 65535")

        blob = zlib.compress(empaquetado) if compress else empaquetado
        k = max(1, math.ceil(len(blob) / block_size))
        if k > 0xFFFF:
            raise ValueError("el archivo necesita más de 65535 bloques")
        relleno = blob + bytes(k * block_size - len(blob))
        bloques = [relleno[i * block_size:(i + 1) * block_size] for i in range(k)]

        self.name: str = name
        self.compress: bool = compress
        self.repair_ratio: float = repair_ratio
        self.k: int = k
        self.block_size: int = block_size
        self.file_id: int = file_id
        self.data_len: int = len(blob)
        self._encoder = LTEncoder(bloques)

    def frame(self, symbol_id: int) -> Frame:
        """Trama con el símbolo ``symbol_id`` (0..K-1 sistemáticos, K+ reparaciones)."""
        return Frame(
            file_id=self.file_id,
            k=self.k,
            block_size=self.block_size,
            data_len=self.data_len,
            symbol_id=symbol_id,
            payload=self._encoder.symbol(symbol_id),
            flags=_FLAG_COMPRESSED if self.compress else 0,
        )

    def loop_texts(self) -> list[str]:
        """Textos de las tramas 0..ceil(K*(1+repair_ratio))-1, para mostrar en loop."""
        cantidad = math.ceil(self.k * (1 + self.repair_ratio))
        return [frame_to_text(self.frame(i)) for i in range(cantidad)]

    def stream_texts(self, start: int = 0) -> Iterator[str]:
        """Flujo infinito de textos de tramas, desde ``start``."""
        symbol_id = start
        while True:
            yield frame_to_text(self.frame(symbol_id))
            symbol_id += 1


@dataclass
class ReceiverStats:
    """Contadores del receptor.

    ``crc_errors`` cuenta toda trama inválida (Base45, largo, magic, CRC o
    valores incoherentes). ``foreign`` cuenta tramas válidas de otro archivo.
    """

    frames_seen: int = 0
    frames_ok: int = 0
    crc_errors: int = 0
    duplicates: int = 0
    foreign: int = 0
    k: int = 0
    recovered: int = 0

    def to_dict(self) -> dict:
        """Estadísticas como diccionario."""
        return asdict(self)


def _plausible(f: Frame) -> bool:
    """Verifica que los campos de la trama sean coherentes entre sí."""
    if f.k < 1 or f.block_size < 1:
        return False
    if not 1 <= f.data_len <= f.k * f.block_size:
        return False
    return f.k == math.ceil(f.data_len / f.block_size)


class Receiver:
    """Recibe textos de tramas y reconstruye el archivo.

    ``feed_text`` nunca lanza excepción por datos de entrada inválidos.
    """

    def __init__(self) -> None:
        """Crea un receptor sin archivo fijado todavía."""
        self.stats: ReceiverStats = ReceiverStats()
        self._file_id: int | None = None
        self._meta: tuple[int, int, int, int] | None = None
        self._decoder: LTDecoder | None = None
        self._seen: set[int] = set()
        self._result: tuple[str, bytes] | None = None
        self._failed: bool = False

    def feed_text(self, text: str) -> bool:
        """Procesa el texto de una trama.

        Returns:
            True si el archivo quedó completo y verificado.
        """
        self.stats.frames_seen += 1
        try:
            frame = text_to_frame(text)
        except (FrameError, ValueError, TypeError):
            self.stats.crc_errors += 1
            return self.is_complete()
        if not _plausible(frame):
            self.stats.crc_errors += 1
            return self.is_complete()

        if self._file_id is None:
            self._lock(frame)
        if frame.file_id != self._file_id:
            self.stats.foreign += 1
            return self.is_complete()
        meta = (frame.k, frame.block_size, frame.data_len, frame.flags & _FLAG_COMPRESSED)
        if meta != self._meta:
            self.stats.foreign += 1
            return self.is_complete()

        self.stats.frames_ok += 1
        if frame.symbol_id in self._seen:
            self.stats.duplicates += 1
            return self.is_complete()
        self._seen.add(frame.symbol_id)

        if self._result is not None or self._failed:
            return self.is_complete()
        assert self._decoder is not None
        self._decoder.add(frame.symbol_id, frame.payload)
        self.stats.recovered = self._decoder.recovered()
        if self._decoder.is_complete():
            self._finish()
        return self.is_complete()

    def _lock(self, frame: Frame) -> None:
        """Fija el archivo al primer file_id válido recibido."""
        self._file_id = frame.file_id
        self._meta = (frame.k, frame.block_size, frame.data_len, frame.flags & _FLAG_COMPRESSED)
        self._decoder = LTDecoder(frame.k, frame.block_size)
        self.stats.k = frame.k

    def _finish(self) -> None:
        """Arma el blob, descomprime si corresponde y verifica el sha256."""
        assert self._decoder is not None and self._meta is not None
        _, _, data_len, comprimido = self._meta
        try:
            blob = b"".join(self._decoder.blocks())[:data_len]
            if comprimido:
                blob = zlib.decompress(blob)
            self._result = container.unpack(blob)
        except (zlib.error, ValueError):
            self._failed = True
            self._result = None
            self.stats.crc_errors += 1

    def is_complete(self) -> bool:
        """True si el archivo está completo y verificado."""
        return self._result is not None

    def result(self) -> tuple[str, bytes] | None:
        """``(nombre, datos)`` verificados con sha256, o None si no está completo."""
        return self._result
