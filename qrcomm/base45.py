"""Codificación Base45 según RFC 9285.

Cada par de bytes se convierte en 3 caracteres y un byte suelto en 2. Se usa
porque el modo alfanumérico del QR guarda 5,5 bits por carácter y cualquier
lector devuelve el texto sin alterar los bytes.
"""

ALPHABET = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ $%*+-./:"
_INDEX = {ch: i for i, ch in enumerate(ALPHABET)}


def b45encode(data: bytes) -> str:
    """Codifica ``data`` en Base45.

    Args:
        data: bytes a codificar.

    Returns:
        Texto Base45 (solo caracteres de ``ALPHABET``).
    """
    out: list[str] = []
    largo_par = len(data) - (len(data) % 2)
    for i in range(0, largo_par, 2):
        n = data[i] * 256 + data[i + 1]
        c, rest = n % 45, n // 45
        d, e = rest % 45, rest // 45
        out.append(ALPHABET[c] + ALPHABET[d] + ALPHABET[e])
    if len(data) % 2:
        n = data[-1]
        out.append(ALPHABET[n % 45] + ALPHABET[n // 45])
    return "".join(out)


def b45decode(text: str) -> bytes:
    """Decodifica un texto Base45.

    Args:
        text: texto Base45.

    Returns:
        Bytes decodificados.

    Raises:
        ValueError: si el largo tiene resto 1 módulo 3, si hay caracteres fuera
            del alfabeto, o si un grupo supera 0xFFFF (3 caracteres) o 0xFF
            (2 caracteres).
    """
    if len(text) % 3 == 1:
        raise ValueError("largo Base45 inválido (resto 1 módulo 3)")
    try:
        valores = [_INDEX[ch] for ch in text]
    except KeyError as exc:
        raise ValueError(f"carácter fuera del alfabeto Base45: {exc.args[0]!r}") from None
    out = bytearray()
    i = 0
    while i < len(valores):
        if i + 2 < len(valores):
            n = valores[i] + valores[i + 1] * 45 + valores[i + 2] * 45 * 45
            if n > 0xFFFF:
                raise ValueError(f"grupo Base45 fuera de rango: {n}")
            out.append(n >> 8)
            out.append(n & 0xFF)
            i += 3
        else:
            n = valores[i] + valores[i + 1] * 45
            if n > 0xFF:
                raise ValueError(f"grupo Base45 fuera de rango: {n}")
            out.append(n)
            i += 2
    return bytes(out)
