"""CRC-16/CCITT-FALSE para detectar tramas corruptas.

Parámetros: polinomio 0x1021, sin reflejar la entrada ni la salida, xorout 0.
Verificación de referencia: crc16_ccitt(b"123456789") == 0x29B1.
"""

_POLY = 0x1021


def crc16_ccitt(data: bytes, init: int = 0xFFFF) -> int:
    """Calcula el CRC-16/CCITT-FALSE de ``data``.

    Args:
        data: bytes sobre los que se calcula el CRC.
        init: valor inicial del registro (0xFFFF por defecto).

    Returns:
        Entero de 16 bits sin signo.
    """
    crc = init & 0xFFFF
    for byte in data:
        crc ^= byte << 8
        for _ in range(8):
            if crc & 0x8000:
                crc = ((crc << 1) ^ _POLY) & 0xFFFF
            else:
                crc = (crc << 1) & 0xFFFF
    return crc
