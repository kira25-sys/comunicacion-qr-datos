# Componentes de terceros

## jsQR 1.4.0
- Archivo: `qrcomm/web/static/vendor/jsQR.js` (sin modificar)
- Autor: Cosmo Wolfe y colaboradores — https://github.com/cozmo/jsQR
- Licencia: Apache-2.0 (texto completo en `qrcomm/web/static/vendor/jsQR-LICENSE.txt`)
- Origen: paquete npm `jsqr@1.4.0`, verificado contra el hash sha512 publicado en el registro de npm.
- SHA-256 del archivo: `bc40c8a15196236b2314db0856f72ca0b49980cd5413b8c852a7349f5fee0859`
- Uso: lector de QR en el navegador del iPhone (Safari no trae `BarcodeDetector`).

## Dependencias de Python (se instalan solo dentro de la imagen Docker)
numpy, opencv-python-headless, segno, pillow, matplotlib, flask y pytest. Las versiones
exactas están en `requirements.txt`; cada una conserva su propia licencia.

## Imágenes de Docker
- `python:3.12-slim` (Docker Official Image)
- `ngrok/ngrok:3` (ngrok Inc.), opcional, solo para el túnel HTTPS de prueba
