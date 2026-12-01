# Comunicación QR de Datos 📡▦

**Transmisión de archivos mediante códigos QR animados — sin red, sin cable, sin Bluetooth.**

Trabajo Final Integrador · Comunicación de Datos · UTN – FRT · Ingeniería en Sistemas de Información.

Una pantalla (el *cartel*) muestra una secuencia de códigos QR. Un celular la filma y
reconstruye el archivo **dentro del propio teléfono**, aunque esté en modo avión. El
receptor no emite nada: no se empareja, no usa radio y no deja rastro. Pensado para un
sendero o un parque sin señal, emergencias con la red caída o datos de una estación
ambiental.

```
archivo → zlib → bloques → códigos fuente LT (FEC) → trama + CRC-16 → Base45 → QR (Reed-Solomon)
        → pantalla ~~~ canal óptico (luz, desenfoque, distancia) ~~~ cámara
        → lector QR → CRC-16 → decodificador LT → zlib → SHA-256 ✓ → archivo
```

## Qué tiene

| | |
|---|---|
| **Cartel emisor** (`/`) | Sube un archivo y lo muestra como QR animados en pantalla completa. Cada vuelta manda reparación *nueva* (fountain codes). |
| **Receptor móvil** (`/m`) | iPhone y Android. Todo se decodifica en el teléfono; funciona en modo avión; se puede instalar como app. |
| **Receptor PC** (`/receiver`) | Con la webcam de la PC. |
| **Línea de comandos** | `send` (video MP4), `receive` (desde un video filmado), `simulate`, `experiment`. |
| **Experimentos** | Barridos de desenfoque, pérdida de cuadros, tamaño, nivel de corrección, Hamming y MTF; salen como CSV y gráfico en [`results/`](results/). |

## Arranque rápido

Solo hace falta **[Docker Desktop](https://www.docker.com/products/docker-desktop/)**. No se instala nada más en la PC.

```bash
git clone https://github.com/kira25-sys/comunicacion-qr-datos.git
cd comunicacion-qr-datos
docker compose build
docker compose run --rm test        # corre todos los tests (sin red)
docker compose up web               # abrir http://localhost:8000
```

Para probar con el celular (por ngrok, con HTTPS real) seguí la **[guía paso a paso](docs/GUIA_USO.md)**.

## Documentación

- [docs/GUIA_USO.md](docs/GUIA_USO.md): cómo usarlo (PC, iPhone/Android, ngrok, línea de comandos, experimentos).
- [ARQUITECTURA.md](ARQUITECTURA.md): decisiones de diseño, formato de trama, protocolo v2 y contratos de cada módulo.
- [docs/TEORIA.md](docs/TEORIA.md): cómo se conecta cada parte con la teoría de la materia, y los resultados medidos.

## Estructura

```
qrcomm/            núcleo del protocolo y capa óptica (Python)
  crc16, hamming, base45, fountain (LT), framing, container, pipeline
  qr_codec, channel (simulador del canal óptico), video_io
  experiments, cli, vectors
  web/             Flask: cartel, receptor PC y receptor móvil (JS propio + jsQR)
tests/             pytest (incluye vectores cruzados Python ⇄ JavaScript)
samples/           archivo de ejemplo (sendero ficticio)
results/           resultados de los experimentos (CSV + PNG)
```

## Licencia

[MIT](LICENSE). Componentes de terceros (jsQR, Apache-2.0) en [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
