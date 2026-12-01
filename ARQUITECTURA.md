# APP-QR-COMUNICACION — Plan y arquitectura

Transmisión **unidireccional, sin red y anónima** de archivos mediante códigos QR animados.
Escenario: un cartel en un sendero o parque, sin señal, con una pantalla que muestra un
loop de QRs. Cualquier persona lo filma con el celular y reconstruye el archivo (mapa,
avisos, datos ambientales). El receptor **no emite nada**: no hay emparejamiento, ni
radio, ni identificadores.

## 1. Decisiones de diseño

| Decisión | Elección | Por qué (teoría de la materia) |
|---|---|---|
| Patrón | **Pipeline** (pipes & filters), una etapa por módulo | Cada etapa se prueba y se mide por separado |
| Compresión | zlib (DEFLATE = LZ77 + Huffman) | Menos bits que transmitir |
| Corrección de errores interna | Reed-Solomon del propio QR (nivel L/M/Q/H) | Corrige módulos dañados dentro de un cuadro |
| Detección de errores | **CRC-16/CCITT-FALSE** por trama | Descartar tramas corruptas o mal decodificadas |
| FEC entre cuadros | **Códigos fuente (LT / Luby Transform)** | Por arriba del QR, el canal es un *canal de borrado*: el cuadro llega entero o no llega. Un receptor que llega a mitad del loop junta K·(1+ε) tramas cualesquiera, sin pedir nada al emisor |
| Hamming(7,4) | Módulo didáctico + experimento en un canal binario simétrico | Comparar con el canal de borrado y justificar por qué no alcanza solo |
| Texto dentro del QR | **Base45 (RFC 9285)** en modo alfanumérico del QR | El modo alfanumérico guarda 5,5 bits por carácter y cualquier lector (OpenCV, la cámara del celular) devuelve el texto sin romper los bytes |
| Muestreo | fps del emisor ≤ fps de la cámara / 2 | Nyquist: que no se capture un cuadro a mitad de una transición |
| Desenfoque | Modelado como filtro gaussiano pasa-bajos, H(f) = exp(-2π²σ²f²) | Fourier: el desenfoque corta las frecuencias altas, y los módulos chicos se pierden primero |
| Capacidad | Throughput = bytes útiles por QR × fps × tasa de cuadros válidos; se compara con el límite de Shannon C = B·log2(1+SNR) | Shannon |

## 2. Pipeline

```
EMISOR
archivo → container.pack (nombre + sha256) → zlib → partir en K bloques
        → LTEncoder (sistemático + reparación) → Frame (cabecera + CRC-16)
        → Base45 → QR (segno, nivel RS) → video / pantalla en loop a N fps

CANAL ÓPTICO (channel.py lo simula): desenfoque, ruido, brillo, distancia, cuadros perdidos

RECEPTOR
cuadro de cámara/video → OpenCV QRCodeDetector → Base45 → validar CRC-16 → descartar repetidos
        → LTDecoder (peeling) → zlib → container.unpack (verifica sha256) → archivo
```

## 3. Estructura y dueños (cada agente toca SOLO sus archivos)

```
APP-QR-COMUNICACION/
├── Dockerfile, docker-compose.yml, requirements.txt, pytest.ini   (líder)
├── ARQUITECTURA.md, README.md                                      (líder)
├── qrcomm/
│   ├── crc16.py  hamming.py  base45.py  fountain.py                (Agente A — núcleo)
│   ├── framing.py  container.py  pipeline.py                       (Agente A — núcleo)
│   ├── qr_codec.py  channel.py  video_io.py                        (Agente B — capa óptica)
│   ├── experiments.py  cli.py                                      (Agente C — aplicaciones)
│   └── web/app.py  web/templates/*.html  web/static/*.js           (Agente C)
├── tests/test_<modulo>.py      (cada agente, los de sus módulos)
├── samples/sendero_info.txt    (Agente C)
└── data/  results/             (salidas, ignoradas)
```

Reglas para todos: Python 3.12, **solo stdlib + numpy, opencv-python-headless, segno,
pillow, matplotlib, flask, pytest**. Prohibido agregar dependencias, bajar cosas o usar
CDNs (el JS va escrito a mano, sin librerías externas). Docstrings y comentarios en
español. Type hints.

## 4. Contratos (las firmas son obligatorias, todos se programan contra esto)

### 4.1 `qrcomm/crc16.py`
```python
def crc16_ccitt(data: bytes, init: int = 0xFFFF) -> int
# poly 0x1021, sin reflejar, xorout 0. Verificación: crc16_ccitt(b"123456789") == 0x29B1
```

### 4.2 `qrcomm/hamming.py` — Hamming(7,4)
```python
def encode_nibble(n: int) -> int               # 4 bits -> palabra de 7 bits (p1 p2 d1 p3 d2 d3 d4, posiciones 1..7)
def decode_codeword(c: int) -> tuple[int, int] # -> (nibble, posición corregida 1..7 o 0 si no hubo error)
def encode_bytes(data: bytes) -> bytes         # cada byte -> 2 palabras, una por byte de salida (len*2)
def decode_bytes(data: bytes) -> tuple[bytes, int]  # -> (datos, cantidad de bits corregidos)
```

### 4.3 `qrcomm/base45.py` — RFC 9285
```python
ALPHABET = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ $%*+-./:"
def b45encode(data: bytes) -> str
def b45decode(text: str) -> bytes   # ValueError si el texto es inválido
```

### 4.4 `qrcomm/fountain.py` — códigos LT
```python
def robust_soliton(k: int, c: float = 0.1, delta: float = 0.05) -> list[float]
    # lista de largo k+1, índice = grado, [0] == 0.0, suma 1.0
def select_blocks(k: int, symbol_id: int) -> list[int]
    # DETERMINÍSTICA y compartida por emisor y receptor.
    # symbol_id < k  -> [symbol_id]   (parte sistemática)
    # symbol_id >= k -> rng = random.Random(f"lt:{k}:{symbol_id}"); grado ~ robust_soliton(k);
    #                   índices distintos con rng.sample(range(k), grado); se devuelven ordenados
class LTEncoder:
    def __init__(self, blocks: list[bytes]) -> None   # todos del mismo largo
    k: int; block_size: int
    def symbol(self, symbol_id: int) -> bytes          # XOR de los bloques elegidos
class LTDecoder:
    def __init__(self, k: int, block_size: int) -> None
    def add(self, symbol_id: int, data: bytes) -> bool # True cuando ya están todos los bloques
    def is_complete(self) -> bool
    def recovered(self) -> int                          # bloques recuperados
    def blocks(self) -> list[bytes]                     # RuntimeError si no está completo
    # decodificación por "peeling" (propagación): mantener símbolos pendientes y
    # reducirlos con los bloques ya conocidos hasta que queden de grado 1.
```

### 4.5 `qrcomm/framing.py` — trama (big-endian, `struct`)
```
offset  bytes  campo
0       2      magic = b"QC"
2       1      version = 1
3       1      flags (bit0 = comprimido con zlib)
4       2      file_id
6       2      k (cantidad de bloques fuente)
8       2      block_size
10      4      data_len (largo real de los datos antes de rellenar el último bloque)
14      4      symbol_id
18      N      payload (N == block_size)
18+N    2      CRC-16 de los bytes 0..18+N-1
```
```python
HEADER_SIZE = 18
class FrameError(ValueError): ...
@dataclass(frozen=True)
class Frame:
    file_id: int; k: int; block_size: int; data_len: int; symbol_id: int
    payload: bytes; flags: int = 0
def encode_frame(f: Frame) -> bytes
def decode_frame(raw: bytes) -> Frame            # FrameError: magic, versión, largo o CRC inválidos
def frame_to_text(f: Frame) -> str               # b45encode(encode_frame(f))
def text_to_frame(text: str) -> Frame            # FrameError también si Base45 es inválido
```

### 4.6 `qrcomm/container.py`
```python
def pack(name: str, data: bytes) -> bytes
    # 1 byte largo del nombre (utf-8, máx 255) + nombre + 32 bytes sha256(data) + data
def unpack(blob: bytes) -> tuple[str, bytes]     # ValueError si el sha256 no coincide
```

### 4.7 `qrcomm/pipeline.py` — lógica pura, sin E/S
```python
class Sender:
    def __init__(self, name: str, data: bytes, block_size: int = 400,
                 compress: bool = True, repair_ratio: float = 0.5,
                 file_id: int | None = None) -> None
        # pack -> zlib (si compress) -> rellenar con ceros al múltiplo de block_size -> K bloques
        # file_id por defecto: crc16_ccitt del blob empaquetado
    k: int; block_size: int; file_id: int
    def frame(self, symbol_id: int) -> Frame
    def loop_texts(self) -> list[str]
        # textos de las tramas 0 .. ceil(k*(1+repair_ratio))-1 (lo que se muestra en loop)
    def stream_texts(self, start: int = 0) -> Iterator[str]   # infinito

@dataclass
class ReceiverStats:
    frames_seen: int = 0; frames_ok: int = 0; crc_errors: int = 0
    duplicates: int = 0; foreign: int = 0      # foreign = tramas de otro file_id
    k: int = 0; recovered: int = 0
    def to_dict(self) -> dict

class Receiver:
    def __init__(self) -> None                 # se fija en el primer file_id válido que recibe
    stats: ReceiverStats
    def feed_text(self, text: str) -> bool     # True si el archivo quedó completo; nunca lanza excepción por datos malos
    def is_complete(self) -> bool
    def result(self) -> tuple[str, bytes] | None   # (nombre, datos) verificados con sha256
```

### 4.8 `qrcomm/qr_codec.py` (Agente B)
```python
def text_to_qr_image(text: str, error: str = "M", scale: int = 8, border: int = 4) -> np.ndarray
    # segno.make_qr(text, error=error, mode="alphanumeric" si el texto entra en ese alfabeto)
    # devuelve imagen uint8 en escala de grises (0 negro, 255 blanco), 2D
def qr_version(text: str, error: str = "M") -> int
def decode_qr_image(img: np.ndarray) -> list[str]
    # acepta gris o BGR; usa cv2.QRCodeDetector (detectAndDecodeMulti y si falla detectAndDecode)
    # devuelve los textos no vacíos (lista vacía si no hay QR); nunca lanza excepción
```

### 4.9 `qrcomm/channel.py` (Agente B) — simulador del canal óptico
```python
def gaussian_blur(img: np.ndarray, sigma: float) -> np.ndarray     # sigma en píxeles; 0 = sin cambio
def add_noise(img: np.ndarray, std: float, rng: np.random.Generator) -> np.ndarray
def adjust_brightness(img: np.ndarray, factor: float) -> np.ndarray  # contraste/luz; recorta a 0..255
def downscale(img: np.ndarray, factor: float) -> np.ndarray        # simula distancia: reduce y vuelve al tamaño original
def gaussian_mtf(sigma: float, freqs: np.ndarray) -> np.ndarray    # H(f) = exp(-2*pi^2*sigma^2*f^2), f en ciclos/píxel
def module_frequency(module_px: float) -> float                    # frecuencia fundamental = 1/(2*module_px)
@dataclass
class ChannelConfig:
    blur_sigma: float = 0.0; noise_std: float = 0.0; brightness: float = 1.0
    scale: float = 1.0; drop_prob: float = 0.0; seed: int = 0
class OpticalChannel:
    def __init__(self, cfg: ChannelConfig) -> None
    def transmit(self, img: np.ndarray) -> np.ndarray | None   # None = cuadro perdido
```

### 4.10 `qrcomm/video_io.py` (Agente B)
```python
def write_video(frames: Iterable[np.ndarray], path: str, fps: float, repeat_each: int = 1) -> int  # mp4v, devuelve cuadros escritos
def write_gif(frames: list[np.ndarray], path: str, fps: float) -> None                           # con Pillow
def read_video_frames(path: str, step: int = 1) -> Iterator[np.ndarray]                          # BGR
def video_info(path: str) -> dict   # {"fps", "frames", "width", "height"}
```

### 4.11 `qrcomm/experiments.py` y `qrcomm/cli.py` (Agente C)
CLI: `python -m qrcomm.cli <comando>`
- `send ARCHIVO --out data/out/tx.mp4 [--fps 10 --block-size 400 --ec M --repair 0.5 --scale 8 --gif]`
- `frames ARCHIVO --outdir data/out/frames` (PNG numerados)
- `receive VIDEO --outdir data/out/rx [--step 1]` → reconstruye, guarda el archivo, imprime estadísticas JSON
- `simulate ARCHIVO [--blur 1.0 --noise 5 --brightness 1 --scale 1 --drop 0.2 --seed 0 ...]` → de punta a punta en memoria, imprime cuadros necesarios, eficiencia y throughput estimado
- `experiment {blur,drop,size,ec,hamming,mtf} --out results/` → CSV + gráfico PNG (matplotlib)
- `serve [--host 127.0.0.1 --port 8000]` → web Flask

Web (sin CDNs, JS propio):
- `/` cartel emisor: subir un archivo (o usar `samples/sendero_info.txt`), parámetros (fps, nivel EC, tamaño de bloque), QR en pantalla completa ciclando `/api/tx/<id>/frame/<n>.png`
- `/receiver`: webcam con getUserMedia (localhost es contexto seguro), manda cuadros JPEG a `POST /api/rx/<sesion>/frame`, muestra el progreso (bloques recuperados/K) y un link para descargar al completar

## 4.12 Protocolo v2: PRNG portable (Python ⇄ JavaScript)

El receptor del celular decodifica TODO en el navegador (sin red). Por eso `select_blocks`
no puede usar `random.Random` de Python (imposible de replicar en JS). En la v2 se usa un
generador definido por el propio protocolo. `framing.VERSION = 2`.

```
M = 0xFFFFFFFF ; imul(x, y) = (x * y) & M
semilla(k, id) = ((k * 0x9E3779B1) & M) ^ ((id * 0x85EBCA77) & M)
mulberry32 (estado a, uint32):
    a = (a + 0x6D2B79F5) & M
    t = a
    t = imul(t ^ (t >> 15), t | 1)
    t = t ^ ((t + imul(t ^ (t >> 7), t | 61)) & M)
    return (t ^ (t >> 14)) & M            # uint32
u = next() / 2**32                        # en [0, 1)

select_blocks(k, id):
    k == 1         -> [0]
    id < k         -> [id]                       (sistemático)
    si no:
        w = robust_soliton(k)                    # c=0.1, delta=0.05, mismo orden de operaciones en ambos lenguajes
        r = u * sum(w[1..k]) ; acumular w[d] para d = 1..k en orden; grado = primer d con r < acumulado (si ninguno, k)
        idx = [0..k-1]; para i en 0..grado-1: j = i + (next() % (k - i)); swap(idx[i], idx[j])
        return sorted(idx[0:grado])
```
En JS: `Math.imul`, `>>>` y `>>> 0` para mantener uint32.

`qrcomm/vectors.py` expone `build_vectors() -> dict` con casos de prueba (CRC-16, Base45,
mulberry32, select_blocks y una transmisión completa del archivo de ejemplo) que la página
de autotest del celular compara contra la implementación JS.

## 4.13 Receptor móvil universal (`/m`) — iPhone y Android
- Lectura de QR: `BarcodeDetector` nativo si existe y soporta `qr_code` (Chrome Android);
  si no (Safari iPhone), `jsQR` 1.4.0 (Apache-2.0) guardado localmente en
  `qrcomm/web/static/vendor/jsQR.js` (verificado con el sha512 de npm). Nada de CDNs.
- Toda la cadena corre en el celular: Base45 → CRC-16 → trama → LT (peeling) → zlib
  (`DecompressionStream('deflate')`) → container + sha256 (`crypto.subtle`). Después de
  cargar la página, **no hace ninguna petición de red**: se puede poner en modo avión.
- PWA: `manifest.webmanifest` + service worker que cachea la página y sus JS, para que
  vuelva a abrir sin conexión (modo sendero) y se pueda "Agregar a pantalla de inicio".
- HTTPS (obligatorio para cámara y service worker): túnel ngrok (servicio `tunnel`), sin
  exponer la red local.

## 5. Medición (próximos pasos de la presentación)
1. Prototipo mínimo con CRC y repetición → `simulate --repair 0` (sistemático puro, depende del loop)
2. Canal óptico: tamaño de QR (`size`), distancia (`scale`), luz (`brightness`), desenfoque (`blur` + curva MTF)
3. Recuperación de cuadros perdidos → `experiment drop`: cuadros necesarios vs tasa de pérdida, LT contra repetición
4. Comparación con la teoría: Nyquist (fps), Shannon (capacidad), Fourier (MTF del desenfoque)

## 6. Cómo se usa
```bash
docker compose build
docker compose run --rm test
docker compose run --rm app python -m qrcomm.cli send samples/sendero_info.txt --out data/out/tx.mp4
docker compose run --rm app python -m qrcomm.cli receive data/out/tx.mp4 --outdir data/out/rx
docker compose up web        # abrir http://localhost:8000
```
Aislamiento: `app` y `test` corren con `network_mode: none` (sin red). `web` solo publica
el puerto en 127.0.0.1. El contenedor corre con un usuario sin privilegios. Lo único que
se comparte con la PC es esta carpeta.
