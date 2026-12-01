/*
 * Lector de QR por cámara. Expone window.QRScanner.
 * Usa BarcodeDetector nativo si el navegador lo soporta con "qr_code" (Chrome Android);
 * si no, jsQR (global, en /static/vendor/jsQR.js) sobre un canvas reducido (Safari iPhone).
 */
(function () {
  "use strict";

  const LADO_MAX = 800; // lado mayor del cuadro que se analiza con jsQR

  let stream = null;
  let video = null;
  let motor = "";
  let detector = null;
  let canvas = null;
  let contexto = null;
  let corriendo = false;
  let ocupado = false;
  let rafId = 0;

  // Pide la cámara trasera. Debe llamarse DIRECTO desde un toque del usuario:
  // iOS solo arranca la cámara si getUserMedia se invoca dentro del gesto.
  function abrir(elementoVideo) {
    const pedido = navigator.mediaDevices.getUserMedia({
      video: { facingMode: { ideal: "environment" }, width: { ideal: 1280 } },
      audio: false,
    });
    return pedido.then(async function (flujo) {
      stream = flujo;
      video = elementoVideo;
      video.setAttribute("playsinline", "");
      video.setAttribute("autoplay", "");
      video.muted = true;
      video.playsInline = true;
      video.srcObject = flujo;
      await video.play();
      motor = await elegirMotor();
      return motor;
    });
  }

  async function elegirMotor() {
    if (typeof window.BarcodeDetector === "function") {
      try {
        const formatos = await window.BarcodeDetector.getSupportedFormats();
        if (formatos.indexOf("qr_code") !== -1) {
          detector = new window.BarcodeDetector({ formats: ["qr_code"] });
          return "nativo";
        }
      } catch (e) {
        // Si falla la consulta, se usa jsQR.
      }
    }
    if (typeof window.jsQR !== "function") {
      throw new Error("No se encontró el lector jsQR");
    }
    canvas = document.createElement("canvas");
    contexto = canvas.getContext("2d", { willReadFrequently: true });
    return "jsQR";
  }

  async function leerCuadro() {
    if (motor === "nativo") {
      const codigos = await detector.detect(video);
      return codigos.map(function (c) { return c.rawValue; });
    }
    const ancho = video.videoWidth;
    const alto = video.videoHeight;
    const escala = Math.min(1, LADO_MAX / Math.max(ancho, alto));
    canvas.width = Math.round(ancho * escala);
    canvas.height = Math.round(alto * escala);
    contexto.drawImage(video, 0, 0, canvas.width, canvas.height);
    const imagen = contexto.getImageData(0, 0, canvas.width, canvas.height);
    const codigo = window.jsQR(imagen.data, canvas.width, canvas.height, {
      inversionAttempts: "dontInvert",
    });
    return codigo ? [codigo.data] : [];
  }

  // Llama onTexto(texto) por cada QR leído. Nunca procesa dos cuadros a la vez.
  function iniciar(onTexto) {
    corriendo = true;
    function paso() {
      if (!corriendo) {
        return;
      }
      if (!ocupado && video && video.readyState >= 2) {
        ocupado = true;
        leerCuadro()
          .then(function (textos) {
            textos.forEach(function (t) {
              if (corriendo && t) {
                onTexto(t);
              }
            });
          })
          .catch(function () {
            // Un cuadro fallido no detiene el lector.
          })
          .then(function () {
            ocupado = false;
          });
      }
      rafId = requestAnimationFrame(paso);
    }
    rafId = requestAnimationFrame(paso);
  }

  function detener() {
    corriendo = false;
    if (rafId) {
      cancelAnimationFrame(rafId);
      rafId = 0;
    }
    if (stream) {
      stream.getTracks().forEach(function (pista) { pista.stop(); });
      stream = null;
    }
    if (video) {
      video.srcObject = null;
    }
  }

  window.QRScanner = {
    abrir: abrir,
    iniciar: iniciar,
    detener: detener,
    motor: function () { return motor; },
  };
})();
