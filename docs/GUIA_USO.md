# Guía de uso paso a paso

## 0. Requisitos
- **Docker Desktop** instalado y abierto (Windows, macOS o Linux).
- Para probar con el celular: una cuenta gratis de **ngrok** (https://dashboard.ngrok.com).
- Celular: **iPhone con iOS 16.4+ (Safari)** o **Android con Chrome** reciente.

## 1. Bajar y construir (una sola vez)
```bash
git clone https://github.com/kira25-sys/comunicacion-qr-datos.git
cd comunicacion-qr-datos
docker compose build
```
Para comprobar que todo anda (tarda ~2 minutos):
```bash
docker compose run --rm test
```

## 2. Probar en la PC
```bash
docker compose up web
```
- Abrí **http://localhost:8000**: es el **cartel emisor**. Tildá "Usar el archivo de ejemplo" y tocá **Iniciar cartel**.
- **http://localhost:8000/receiver**: receptor con la webcam de la PC.
- **http://localhost:8000/m/selftest**: autotest del decodificador JavaScript; tiene que decir **TODO OK**.

Para apagarlo: `Ctrl+C`, o `docker compose down`.

## 3. Probar con el celular (iPhone o Android)
El navegador del celular solo deja usar la cámara con **HTTPS**. Por eso se usa un túnel
de ngrok, que **no expone tu red local**.

1. Copiá tu *authtoken* desde https://dashboard.ngrok.com → "Your Authtoken".
2. En la carpeta del proyecto, creá un archivo llamado **`.env`** (sin `.txt`) con:
   ```
   NGROK_AUTHTOKEN=tu_token
   ```
   El `.env` está en `.gitignore`: **nunca lo subas al repo**.
3. Levantá la web y el túnel:
   ```bash
   docker compose --profile tunnel up -d web tunnel
   docker compose --profile tunnel logs tunnel | grep url=
   ```
   Aparece una URL del tipo `https://xxxx.ngrok-free.app`.
4. **En la PC:** abrí http://localhost:8000 → archivo de ejemplo → **fps 5** → **Iniciar cartel** → **Pantalla completa**.
5. **En el celular:** abrí `https://xxxx.ngrok-free.app/m` → en la pantalla de aviso de ngrok tocá **Visit Site**.
6. *(Opcional, modo sendero)* activá el **modo avión**: la página ya está cargada y no necesita red.
7. Tocá **Empezar a recibir** → permití la cámara → apuntá al QR desde 30–50 cm.
8. Al completar aparece el contenido con **"Integridad verificada (SHA-256)"** y un botón para guardarlo.

**Si no lee:** acercá o alejá el celular despacio, evitá los reflejos bajando el brillo, o
reiniciá el cartel con corrección **Q** o tamaño de bloque **200**.

**Al terminar, apagá el túnel**, porque cualquiera con la URL puede abrir la página mientras esté prendido:
```bash
docker compose --profile tunnel down
```

## 4. Línea de comandos
Todas corren dentro de Docker, sin red:
```bash
# Generar el video del cartel (3 vueltas con reparación nueva)
docker compose run --rm app python -m qrcomm.cli send samples/sendero_info.txt --out data/out/tx.mp4 --fps 10 --passes 3

# Reconstruir un archivo desde un video (por ejemplo, uno filmado con el celular y copiado a data/in/)
docker compose run --rm app python -m qrcomm.cli receive data/in/video.mp4 --outdir data/out/rx

# Simular el canal óptico en memoria
docker compose run --rm app python -m qrcomm.cli simulate samples/sendero_info.txt --blur 1.0 --noise 5 --drop 0.2

# Correr todos los experimentos (CSV + PNG en results/)
docker compose run --rm app python -m qrcomm.cli experiment all --out results
```

## 5. Aislamiento y privacidad
- Los servicios `app` y `test` corren **sin red** (`network_mode: none`).
- `web` solo escucha en `127.0.0.1` de tu PC.
- El contenedor corre con un usuario **sin privilegios**; lo único que comparte con la PC es la carpeta del proyecto.
- El receptor del celular **no envía nada**: decodifica localmente y no hace peticiones después de cargar.
