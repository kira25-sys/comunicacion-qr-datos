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
  const anillo = document.getElementById("anillo");
  const anilloValor = document.getElementById("anillo-valor");
  const anilloPct = document.getElementById("anillo-pct");
  const resumen = document.getElementById("resumen");
  const resumenSub = document.getElementById("resumen-sub");
  const visorVacio = document.getElementById("visor-vacio");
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
    visorVacio.hidden = false;
    btnIniciar.disabled = false;
    btnDetener.disabled = true;
  }

  function pintarAnillo(recuperados, k) {
    const pct = k > 0 ? Math.floor((recuperados / k) * 100) : 0;
    anilloValor.style.strokeDashoffset = String(100 - pct);
    anillo.setAttribute("aria-valuenow", String(pct));
    anilloPct.firstChild.nodeValue = String(pct);
  }

  function actualizar(datos) {
    const stats = datos.stats;
    if (stats.k > 0) {
      pintarAnillo(stats.recovered, stats.k);
      resumen.textContent = stats.recovered + " de " + stats.k + " bloques";
      resumenSub.textContent = "Recuperados hasta ahora. Mantené la cámara quieta.";
    }
    document.getElementById("m-ok").textContent = String(stats.frames_ok);
    document.getElementById("m-crc").textContent = String(stats.crc_errors);
    document.getElementById("m-dup").textContent = String(stats.duplicates);
    document.getElementById("m-ajeno").textContent = String(stats.foreign);
    document.getElementById("m-qr").textContent = String(datos.qr_en_cuadro);
    document.getElementById("m-crc-celda").classList.toggle("alerta", stats.crc_errors > 0);
  }

  function terminar() {
    apagarCamara();
    pintarAnillo(1, 1);
    anillo.classList.add("completo");
    resumen.textContent = "Archivo completo";
    resumen.classList.add("ok");
    resumenSub.textContent = "Integridad verificada con SHA-256.";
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
    anillo.classList.remove("completo");
    resumen.classList.remove("ok");
    pintarAnillo(0, 0);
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
    visorVacio.hidden = true;
    await video.play();
    btnIniciar.disabled = true;
    btnDetener.disabled = false;

    const respuesta = await fetch("/api/rx", { method: "POST" });
    const datos = await respuesta.json();
    sesionId = datos.id;
    resumen.textContent = "Buscando el código QR";
    resumenSub.textContent = "Apuntá la cámara a la pantalla del cartel.";
    activo = true;
    ciclo();
  }

  btnIniciar.addEventListener("click", iniciar);
  btnDetener.addEventListener("click", function () {
    apagarCamara();
    resumen.textContent = "Recepción detenida";
    resumenSub.textContent = "Lo recibido se pierde. Iniciá la cámara para empezar de nuevo.";
  });
})();
