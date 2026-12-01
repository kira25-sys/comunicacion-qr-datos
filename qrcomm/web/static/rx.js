/* Receptor: abre la webcam, manda cuadros JPEG al servidor y muestra el progreso. */
(function () {
  "use strict";

  const PAUSA_MS = 100; // espera entre cuadros, después de recibir la respuesta
  const ANCHO_MAX = 1024; // ancho máximo del JPEG enviado

  const video = document.getElementById("video");
  const lienzo = document.getElementById("lienzo");
  const contexto = lienzo.getContext("2d");
  const btnIniciar = document.getElementById("btn-iniciar");
  const btnDetener = document.getElementById("btn-detener");
  const barra = document.getElementById("barra");
  const resumen = document.getElementById("resumen");
  const detalle = document.getElementById("detalle");
  const mensaje = document.getElementById("mensaje");
  const enlace = document.getElementById("enlace-descarga");

  let flujo = null;
  let sesionId = null;
  let activo = false;
  let temporizador = null;

  function mostrarMensaje(texto) {
    mensaje.textContent = texto;
    mensaje.hidden = !texto;
  }

  function apagarCamara() {
    activo = false;
    if (temporizador !== null) {
      clearTimeout(temporizador);
      temporizador = null;
    }
    if (flujo) {
      flujo.getTracks().forEach(function (pista) { pista.stop(); });
      flujo = null;
    }
    video.srcObject = null;
    btnIniciar.disabled = false;
    btnDetener.disabled = true;
  }

  function actualizar(datos) {
    const stats = datos.stats;
    const k = stats.k || 1;
    barra.max = k;
    barra.value = stats.recovered;
    resumen.textContent = "Bloques recuperados: " + stats.recovered + " de " + stats.k + ".";
    detalle.textContent =
      "Cuadros válidos: " + stats.frames_ok +
      " · con error de CRC: " + stats.crc_errors +
      " · repetidos: " + stats.duplicates +
      " · de otro archivo: " + stats.foreign +
      " · QR leídos en el último cuadro: " + datos.qr_en_cuadro + ".";
  }

  function terminar() {
    apagarCamara();
    resumen.textContent = "¡Archivo completo y verificado con SHA-256!";
    enlace.href = "/api/rx/" + sesionId + "/file";
    enlace.hidden = false;
  }

  async function enviarCuadro(blob) {
    const respuesta = await fetch("/api/rx/" + sesionId + "/frame", {
      method: "POST",
      headers: { "Content-Type": "image/jpeg" },
      body: blob,
    });
    if (respuesta.status === 404) {
      mostrarMensaje("La sesión de recepción ya no existe. Reiniciá la página.");
      apagarCamara();
      return;
    }
    if (respuesta.status === 400) {
      // Cuadro ilegible: se descarta y se sigue con el próximo.
      return;
    }
    const datos = await respuesta.json();
    actualizar(datos);
    if (datos.complete) {
      terminar();
    }
  }

  function ciclo() {
    if (!activo) return;
    if (!video.videoWidth) {
      temporizador = setTimeout(ciclo, PAUSA_MS);
      return;
    }
    const escala = Math.min(1, ANCHO_MAX / video.videoWidth);
    lienzo.width = Math.round(video.videoWidth * escala);
    lienzo.height = Math.round(video.videoHeight * escala);
    contexto.drawImage(video, 0, 0, lienzo.width, lienzo.height);
    lienzo.toBlob(async function (blob) {
      if (blob && activo) {
        try {
          await enviarCuadro(blob);
        } catch (e) {
          mostrarMensaje("Se perdió la conexión con el servidor. Reintentando...");
        }
      }
      if (activo) {
        temporizador = setTimeout(ciclo, PAUSA_MS);
      }
    }, "image/jpeg", 0.9);
  }

  async function iniciar() {
    mostrarMensaje("");
    enlace.hidden = true;
    if (!window.isSecureContext || !navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
      mostrarMensaje("Este navegador no permite usar la cámara en esta dirección. Abrí la página desde localhost.");
      return;
    }
    try {
      flujo = await navigator.mediaDevices.getUserMedia({ video: { facingMode: "environment" }, audio: false });
    } catch (e) {
      mostrarMensaje("No se pudo acceder a la cámara (" + e.name + "). Revisá el permiso del navegador.");
      return;
    }
    video.srcObject = flujo;
    await video.play();
    btnIniciar.disabled = true;
    btnDetener.disabled = false;

    const respuesta = await fetch("/api/rx", { method: "POST" });
    const datos = await respuesta.json();
    sesionId = datos.id;
    resumen.textContent = "Buscando códigos QR...";
    activo = true;
    ciclo();
  }

  btnIniciar.addEventListener("click", iniciar);
  btnDetener.addEventListener("click", function () {
    apagarCamara();
    resumen.textContent = "Recepción detenida.";
  });
})();
