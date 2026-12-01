# Teoría de la materia aplicada y resultados

Los números de este documento salen de `docker compose run --rm app python -m qrcomm.cli experiment all`
(simulación con semilla fija). Los gráficos están en [`../results/`](../results/).

## 1. Capas del sistema

| Capa | Técnica | Para qué |
|---|---|---|
| Fuente | **zlib** (DEFLATE = LZ77 + Huffman) | Mandar menos bits |
| Código externo | **Códigos fuente LT** (Luby Transform, distribución *robust soliton*) | Recuperar cuadros perdidos sin retransmisión (FEC) |
| Detección | **CRC-16/CCITT-FALSE** por trama | Descartar tramas corruptas o mal leídas |
| Representación | **Base45** (RFC 9285) en modo alfanumérico del QR | 5,5 bits por carácter, legible por cualquier lector |
| Código interno | **Reed-Solomon** del QR (niveles L/M/Q/H ≈ 7/15/25/30 %) | Corregir módulos dañados dentro de un cuadro |
| Integridad final | **SHA-256** | Confirmar que el archivo reconstruido es idéntico |

## 2. El canal visto desde arriba del QR es un *canal de borrado*
Como el QR ya corrige con Reed-Solomon, cada cuadro **se lee entero o no se lee**: no hay
bits invertidos sino tramas que faltan. Para ese canal, el FEC adecuado son los códigos
fuente: el receptor junta *cualquier* conjunto de ≈ K·(1+ε) tramas, llegue cuando llegue,
sin pedirle nada al emisor. Por eso el cartel manda en cada vuelta los K bloques originales
y **R reparaciones nuevas** (si repitiera siempre las mismas, un cuadro que la cámara pierde
en cada vuelta no se recuperaría nunca).

**Cuadros necesarios para completar un archivo de K = 10 bloques** (`results/drop.csv`):

| Pérdida de cuadros | Repetición del loop | LT (fountain) | Mínimo teórico K/(1−p) |
|---|---|---|---|
| 0 % | 10,0 | 10,0 | 10,0 |
| 10 % | 20,7 | 13,7 | 11,1 |
| 20 % | 20,7 | 15,3 | 12,5 |
| 30 % | 28,0 | 18,7 | 14,3 |
| 50 % | 49,7 | 26,7 | 20,0 |

## 3. Hamming(7,4) en un canal binario simétrico
Sirve para comparar con el canal de borrado: Hamming corrige 1 bit por palabra de 7.
(La tasa teórica del código es 4/7 ≈ 0,57; en la implementación cada palabra se guarda en
un byte, por eso el CSV muestra 0,5.)

| p (prob. de bit errado) | BER sin código | BER con Hamming |
|---|---|---|
| 0,001 | 0,00116 | 0 |
| 0,01 | 0,0108 | 0,00078 |
| 0,05 | 0,0505 | 0,0204 |
| 0,1 | 0,1009 | 0,0663 |

Con p chico mejora mucho. Con p grande aparecen 2 errores por palabra y Hamming ya no alcanza.

## 4. Fourier: el desenfoque es un filtro pasa-bajos
El desenfoque se modela como un filtro gaussiano, con función de transferencia
H(f) = exp(−2π²σ²f²). Un QR con módulos de *m* píxeles tiene su frecuencia fundamental en
f = 1/(2m) ciclos/píxel. Cuando H(f) cae demasiado, los módulos se confunden. Simulado con
4 píxeles por módulo (`results/blur.csv`): σ ≤ 1,0 px → 100 % de cuadros leídos; σ = 1,5 px →
86 %; σ ≥ 2,0 px → 0 %. La curva está en `results/mtf.png`.

## 5. Nyquist: cuadros por segundo
La pantalla no debería ir a más de la mitad de los fps de la cámara (por ejemplo 15 fps para
una cámara de 30 fps); si no, se capturan cuadros a mitad de una transición. Para celulares,
**5–10 fps** es lo más confiable.

## 6. Shannon y throughput
Throughput útil ≈ bytes por cuadro × fps × tasa de cuadros válidos. Con bloques de 400 bytes
a 10 fps sin pérdidas: ≈ 4 KB/s (`results/size.csv`). El límite teórico del canal es
C = B · log2(1 + SNR); subir el tamaño de bloque aumenta los bytes por cuadro, pero hace los
módulos más chicos y más sensibles al desenfoque (compromiso tamaño ⇄ robustez,
`results/size.png` y `results/ec.png`).
