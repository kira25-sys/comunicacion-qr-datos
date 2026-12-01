# Archivos de ejemplo para la demo

Todos se transmiten en pocos segundos. En el cartel (`/`) se destilda "Usar el archivo de
ejemplo" y se sube el que se quiera. Bloques de 400 bytes, 5 fps.

| Archivo | Qué es | Tamaño | Bloques (K) | Cuadros a 5 fps, sin pérdida | Con 20 % de cuadros perdidos |
|---|---|---|---|---|---|
| `alerta_sendero.txt` | Aviso corto de emergencia (ficticio) | 302 B | 1 | 1 cuadro (0,2 s) | 1 cuadro |
| `estacion_ambiental.csv` | 48 lecturas horarias de una estación ficticia (la tormenta del aviso) | 1,9 KB | 2 | 2 cuadros (0,4 s) | 2 cuadros |
| `lapacho_tucumano.txt` | Texto del cartel del lapacho, con el mismo formato que el del sendero | 3,0 KB | 5 | 5 cuadros (1 s) | 6 cuadros (~1,2 s) |
| `sendero_info.txt` | El ejemplo original | 3,5 KB | 5 | 5 cuadros (1 s) | — |
| `lapacho_tucumano.pdf` | El PDF del lapacho con foto, en versión liviana | 13,6 KB | 33 | 33 cuadros (~7 s) | ~52 cuadros (~10 s) |

Como comparación, el PDF original del lapacho (341 KB) necesita K = 820 bloques: unos
820 cuadros (~2 min 45 s a 5 fps) sin pérdidas y ~1230 (~4 min) con 20 % de pérdida.
Casi todo su peso era la foto sin comprimir como JPEG y las fuentes embebidas: la versión
liviana usa una foto JPEG de 260 × 197 px (10,7 KB) y las fuentes estándar del PDF.

Los textos comprimen mucho con zlib (el CSV pasa de 1,9 KB a menos de 800 B); el PDF casi
no comprime porque la foto ya viene en JPEG.

Medido con el simulador del proyecto (el archivo recibido coincide byte a byte):

```bash
docker compose run --rm app python -m qrcomm.cli simulate samples/lapacho_tucumano.pdf --fps 5 --drop 0.2
```

El texto del lapacho es de ejemplo, inspirado en el cartel interpretativo del Parque 9 de
Julio; no es la transcripción oficial. La alerta, la estación y sus datos son ficticios.
