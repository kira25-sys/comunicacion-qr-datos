"""Código Hamming(7,4) didáctico.

Cada nibble de 4 bits se codifica en una palabra de 7 bits con las posiciones
1..7 en el orden p1 p2 d1 p3 d2 d3 d4. La posición p (1..7) corresponde al bit
``p-1`` de la palabra. El síndrome de un error de 1 bit es la posición errónea,
así que cualquier error simple se corrige.

Cada palabra de 7 bits se guarda en un byte de salida (el bit 7 queda en 0).
"""


def _bit(c: int, pos: int) -> int:
    """Devuelve el bit en la posición ``pos`` (1..7) de la palabra ``c``."""
    return (c >> (pos - 1)) & 1


def encode_nibble(n: int) -> int:
    """Codifica un nibble (0..15) en una palabra Hamming(7,4).

    Args:
        n: valor de 4 bits.

    Returns:
        Palabra de 7 bits (entero 0..127).

    Raises:
        ValueError: si ``n`` está fuera de 0..15.
    """
    if not 0 <= n <= 15:
        raise ValueError(f"nibble fuera de rango: {n}")
    d1 = n & 1
    d2 = (n >> 1) & 1
    d3 = (n >> 2) & 1
    d4 = (n >> 3) & 1
    p1 = d1 ^ d2 ^ d4  # cubre posiciones 1,3,5,7
    p2 = d1 ^ d3 ^ d4  # cubre posiciones 2,3,6,7
    p3 = d2 ^ d3 ^ d4  # cubre posiciones 4,5,6,7
    bits = {1: p1, 2: p2, 3: d1, 4: p3, 5: d2, 6: d3, 7: d4}
    return sum(valor << (pos - 1) for pos, valor in bits.items())


def decode_codeword(c: int) -> tuple[int, int]:
    """Decodifica una palabra Hamming(7,4), corrigiendo un error de 1 bit.

    Args:
        c: palabra de 7 bits (0..127).

    Returns:
        Tupla ``(nibble, posición)``. ``posición`` es la posición corregida
        (1..7), o 0 si la palabra llegó sin error.

    Raises:
        ValueError: si ``c`` no es una palabra de 7 bits.
    """
    if not 0 <= c <= 0x7F:
        raise ValueError(f"palabra fuera de rango de 7 bits: {c}")
    s1 = _bit(c, 1) ^ _bit(c, 3) ^ _bit(c, 5) ^ _bit(c, 7)
    s2 = _bit(c, 2) ^ _bit(c, 3) ^ _bit(c, 6) ^ _bit(c, 7)
    s4 = _bit(c, 4) ^ _bit(c, 5) ^ _bit(c, 6) ^ _bit(c, 7)
    pos = s1 + 2 * s2 + 4 * s4
    if pos:
        c ^= 1 << (pos - 1)
    nibble = _bit(c, 3) | (_bit(c, 5) << 1) | (_bit(c, 6) << 2) | (_bit(c, 7) << 3)
    return nibble, pos


def encode_bytes(data: bytes) -> bytes:
    """Codifica cada byte de entrada en dos palabras Hamming(7,4).

    Cada palabra ocupa un byte de salida, así que la salida mide ``len(data) * 2``.
    Primero va el nibble alto y después el bajo.
    """
    out = bytearray()
    for b in data:
        out.append(encode_nibble(b >> 4))
        out.append(encode_nibble(b & 0x0F))
    return bytes(out)


def decode_bytes(data: bytes) -> tuple[bytes, int]:
    """Decodifica la salida de :func:`encode_bytes`.

    Args:
        data: bytes codificados; el largo debe ser par.

    Returns:
        Tupla ``(datos, cantidad de bits corregidos)``.

    Raises:
        ValueError: si el largo es impar o algún byte no es una palabra de 7 bits.
    """
    if len(data) % 2:
        raise ValueError("el largo codificado debe ser par")
    out = bytearray()
    corregidos = 0
    for i in range(0, len(data), 2):
        alto, pos_a = decode_codeword(data[i])
        bajo, pos_b = decode_codeword(data[i + 1])
        corregidos += (pos_a != 0) + (pos_b != 0)
        out.append((alto << 4) | bajo)
    return bytes(out), corregidos
