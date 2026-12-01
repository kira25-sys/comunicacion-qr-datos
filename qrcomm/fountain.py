"""Códigos fuente LT (Luby Transform) para recuperar bloques sin retransmisión.

El emisor parte el archivo en K bloques. Los símbolos 0..K-1 son los bloques
originales (parte sistemática). Los símbolos K en adelante son reparaciones:
el XOR de un subconjunto de bloques elegido de forma determinística a partir
del ``symbol_id``. Emisor y receptor llaman a la misma ``select_blocks``, así
que el receptor sabe qué bloques combinó cada símbolo sin que viaje ningún
dato extra.

La decodificación es por "peeling": un símbolo de grado 1 revela un bloque, y
ese bloque se resta de los símbolos pendientes hasta resolver todo.
"""

from __future__ import annotations

import functools
import math

_M32 = 0xFFFFFFFF
_TWO32 = 4294967296.0


@functools.lru_cache(maxsize=256)
def _soliton_cached(k: int, c: float, delta: float) -> tuple[float, ...]:
    """Distribución robust soliton como tupla (cacheada)."""
    if k == 1:
        return (0.0, 1.0)
    s = c * math.log(k / delta) * math.sqrt(k)
    rho = [0.0] * (k + 1)
    rho[1] = 1.0 / k
    for d in range(2, k + 1):
        rho[d] = 1.0 / (d * (d - 1))
    tau = [0.0] * (k + 1)
    if s > 0:
        pivote = min(k, max(1, math.floor(k / s)))
        for d in range(1, pivote):
            tau[d] = s / (k * d)
        tau[pivote] = max(0.0, s * math.log(s / delta) / k)
    mu = [rho[d] + tau[d] for d in range(k + 1)]
    mu[0] = 0.0
    # Suma simple de izquierda a derecha (NO sum(): en Python 3.12 es compensada y el
    # receptor JavaScript no la reproduciría bit a bit).
    z = 0.0
    for m in mu:
        z += m
    return tuple(m / z for m in mu)


def robust_soliton(k: int, c: float = 0.1, delta: float = 0.05) -> list[float]:
    """Distribución de grados robust soliton para K bloques.

    Args:
        k: cantidad de bloques fuente (>= 1).
        c: constante de la distribución.
        delta: probabilidad de fallo del decodificador.

    Returns:
        Lista de largo ``k+1``; el índice es el grado. ``[0]`` vale 0.0 y la
        suma es 1.0.

    Raises:
        ValueError: si ``k`` < 1.
    """
    if k < 1:
        raise ValueError("k debe ser >= 1")
    return list(_soliton_cached(k, c, delta))


class Mulberry32:
    """Generador mulberry32 de 32 bits (ARQUITECTURA 4.12).

    Es idéntico en Python y en JavaScript: el celular lo reimplementa con
    ``Math.imul`` y ``>>> 0``.
    """

    def __init__(self, seed: int) -> None:
        """Inicializa el estado con ``seed`` (se trunca a 32 bits)."""
        self._a: int = seed & _M32

    def next_u32(self) -> int:
        """Devuelve el siguiente entero sin signo de 32 bits."""
        self._a = (self._a + 0x6D2B79F5) & _M32
        t = self._a
        t = ((t ^ (t >> 15)) * (t | 1)) & _M32
        t = t ^ ((t + (((t ^ (t >> 7)) * (t | 61)) & _M32)) & _M32)
        return (t ^ (t >> 14)) & _M32


def lt_seed(k: int, symbol_id: int) -> int:
    """Semilla de 32 bits para el símbolo ``symbol_id`` con ``k`` bloques."""
    return ((k * 0x9E3779B1) & _M32) ^ ((symbol_id * 0x85EBCA77) & _M32)


def select_blocks(k: int, symbol_id: int) -> list[int]:
    """Índices de los bloques que combina el símbolo ``symbol_id``.

    Usa el protocolo v2 (ARQUITECTURA 4.12): el grado sale de la CDF inversa de
    la robust soliton con ``Mulberry32``, y los índices con Fisher-Yates parcial.
    Es determinística y reproducible en JavaScript.

    Args:
        k: cantidad de bloques fuente.
        symbol_id: identificador del símbolo (>= 0).

    Returns:
        Lista ordenada de índices distintos en ``range(k)``.
    """
    if k < 1:
        raise ValueError("k debe ser >= 1")
    if symbol_id < 0:
        raise ValueError("symbol_id no puede ser negativo")
    if k == 1:
        return [0]
    if symbol_id < k:
        return [symbol_id]

    prng = Mulberry32(lt_seed(k, symbol_id))
    pesos = _soliton_cached(k, 0.1, 0.05)
    total = 0.0
    for d in range(1, k + 1):
        total += pesos[d]
    r = (prng.next_u32() / _TWO32) * total
    acumulado = 0.0
    grado = k
    for d in range(1, k + 1):
        acumulado += pesos[d]
        if r < acumulado:
            grado = d
            break

    idx = list(range(k))
    for i in range(grado):
        j = i + prng.next_u32() % (k - i)
        idx[i], idx[j] = idx[j], idx[i]
    return sorted(idx[:grado])


def _xor_into(destino: bytearray, origen: bytes) -> None:
    """Hace XOR de ``origen`` dentro de ``destino`` (mismo largo)."""
    for i, b in enumerate(origen):
        destino[i] ^= b


class LTEncoder:
    """Genera símbolos LT a partir de bloques de igual largo."""

    def __init__(self, blocks: list[bytes]) -> None:
        """Crea el codificador.

        Args:
            blocks: bloques fuente, todos del mismo largo.

        Raises:
            ValueError: si no hay bloques o tienen largos distintos.
        """
        if not blocks:
            raise ValueError("se necesita al menos un bloque")
        size = len(blocks[0])
        if any(len(b) != size for b in blocks):
            raise ValueError("todos los bloques deben tener el mismo largo")
        self._blocks = [bytes(b) for b in blocks]
        self.k: int = len(blocks)
        self.block_size: int = size

    def symbol(self, symbol_id: int) -> bytes:
        """XOR de los bloques elegidos para ``symbol_id``."""
        salida = bytearray(self.block_size)
        for i in select_blocks(self.k, symbol_id):
            _xor_into(salida, self._blocks[i])
        return bytes(salida)


class LTDecoder:
    """Decodificador LT por peeling."""

    def __init__(self, k: int, block_size: int) -> None:
        """Crea el decodificador para ``k`` bloques de ``block_size`` bytes."""
        if k < 1 or block_size < 1:
            raise ValueError("k y block_size deben ser >= 1")
        self.k: int = k
        self.block_size: int = block_size
        self._known: list[bytes | None] = [None] * k
        self._recovered: int = 0
        # Símbolos pendientes: (índices aún desconocidos, payload reducido).
        self._pending: list[tuple[set[int], bytearray]] = []
        self._seen: set[int] = set()

    def add(self, symbol_id: int, data: bytes) -> bool:
        """Incorpora un símbolo recibido.

        Los símbolos repetidos o inútiles se ignoran.

        Args:
            symbol_id: identificador del símbolo.
            data: payload de ``block_size`` bytes.

        Returns:
            True si ya están recuperados todos los bloques.

        Raises:
            ValueError: si el payload no mide ``block_size``.
        """
        if self.is_complete():
            return True
        if len(data) != self.block_size:
            raise ValueError("largo de payload distinto de block_size")
        if symbol_id in self._seen:
            return False
        self._seen.add(symbol_id)

        indices = set(select_blocks(self.k, symbol_id))
        payload = bytearray(data)
        for i in list(indices):
            conocido = self._known[i]
            if conocido is not None:
                _xor_into(payload, conocido)
                indices.discard(i)

        if not indices:
            return self.is_complete()  # símbolo redundante
        if len(indices) == 1:
            (unico,) = indices
            self._learn(unico, bytes(payload))
        else:
            self._pending.append((indices, payload))
        return self.is_complete()

    def _learn(self, indice: int, valor: bytes) -> None:
        """Guarda un bloque nuevo y propaga por los pendientes (peeling)."""
        cola: list[tuple[int, bytes]] = [(indice, valor)]
        while cola:
            idx, val = cola.pop()
            if self._known[idx] is not None:
                continue
            self._known[idx] = val
            self._recovered += 1
            pendientes_restantes: list[tuple[set[int], bytearray]] = []
            for indices, payload in self._pending:
                if idx in indices:
                    indices.discard(idx)
                    _xor_into(payload, val)
                if not indices:
                    continue  # símbolo agotado, se descarta
                if len(indices) == 1:
                    (otro,) = indices
                    cola.append((otro, bytes(payload)))
                    continue
                pendientes_restantes.append((indices, payload))
            self._pending = pendientes_restantes

    def is_complete(self) -> bool:
        """True cuando todos los bloques están recuperados."""
        return self._recovered == self.k

    def recovered(self) -> int:
        """Cantidad de bloques recuperados hasta ahora."""
        return self._recovered

    def blocks(self) -> list[bytes]:
        """Bloques recuperados, en orden.

        Raises:
            RuntimeError: si todavía no está completo.
        """
        if not self.is_complete():
            raise RuntimeError("el decodificador todavía no está completo")
        return [b for b in self._known if b is not None]
