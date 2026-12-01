/*
 * Receptor móvil: UI, flujo de recepción y guardado. No hace ninguna petición de red.
 */
(function () {
  "use strict";

  const $ = function (id) { return document.getElementById(id); };

  const pantallas = {
    inicio: $("pantalla-inicio"),
    recepcion: $("pantalla-recepcion"),
    resultado: $("pantalla-resultado"),
  };
  const video = $("video");
  const visor = video.parentElement;
  const anillo = $("anillo");
  const anilloValor = $("anillo-valor");

  let rx = null;
  let leidos = 0;
  let finalizando = false;
  let ultimoArchivo = null;
  let destello = 0;

  function mostrar(nombre) {
    Object.keys(pantallas).forEach(function (k) {
      pantallas[k].hidden = k !== nombre;
    });
    window.scrollTo(0, 0);
  }

  // Anillo de progreso: porcentaje de bloques fuente recuperados.
  function pintarAnillo(recuperados, k) {
    const pct = k > 0 ? Math.floor((recuperados / k) * 100) : 0;
    anilloValor.style.strokeDashoffset = String(100 - pct);
    anillo.setAttribute("aria-valuenow", String(pct));
    $("anillo-pct").firstChild.nodeValue = String(pct);
  }

  // Las esquinas del visor parpadean en verde cada vez que se lee un QR.
  function marcarLectura() {
    visor.classList.add("leyendo");
    clearTimeout(destello);
    destello = setTimeout(function () { visor.classList.remove("leyendo"); }, 180);
  }

  function mostrarError(texto) {
    const nodo = $("error");
    nodo.textContent = texto;
    nodo.hidden = !texto;
  }

  function mostrarEstado(texto) {
    $("estado").textContent = texto;
  }

  function nuevaRecepcion() {
    rx = new window.QRProto.Receiver();
    leidos = 0;
    finalizando = false;
    ultimoArchivo = null;
    pintarAnillo(0, 0);
    $("progreso-texto").textContent = "Esperando el primer código";
    $("st-leidos").textContent = "0";
    $("st-crc").textContent = "0";
    $("motor").textContent = "--";
    mostrarEstado("");
  }

  function actualizarProgreso() {
    const stats = rx.stats;
    const k = stats.k;
    if (k > 0) {
      pintarAnillo(stats.recovered, k);
      $("progreso-texto").textContent = stats.recovered + " de " + k + " bloques";
    }
    $("st-leidos").textContent = String(leidos);
    $("st-crc").textContent = String(stats.crc_errors);
  }

  function formatearTamano(bytes) {
    if (bytes < 1024) {
      return bytes + " bytes";
    }
    if (bytes < 1024 * 1024) {
      return (bytes / 1024).toFixed(1).replace(".", ",") + " KB";
    }
    return (bytes / (1024 * 1024)).toFixed(2).replace(".", ",") + " MB";
  }

  async function empezar() {
    mostrarError("");
    nuevaRecepcion();
    mostrar("recepcion");
    mostrarEstado("Abriendo la cámara...");
    try {
      // Sin await antes de abrir(): iOS exige que getUserMedia nazca del toque.
      const motor = await window.QRScanner.abrir(video);
      $("motor").textContent = motor;
      mostrarEstado("Buscando el código QR...");
      window.QRScanner.iniciar(alLeerTexto);
    } catch (e) {
      window.QRScanner.detener();
      mostrar("inicio");
      mostrarError("No se pudo usar la cámara (" + (e && e.name ? e.name : "error") + "). Revisá el permiso del navegador y que la página esté en HTTPS.");
    }
  }

  async function alLeerTexto(texto) {
    if (finalizando || !rx) {
      return;
    }
    leidos += 1;
    const listo = rx.feedText(texto);
    actualizarProgreso();
    marcarLectura();
    if (rx.stats.k > 0 && !listo) {
      mostrarEstado("Recibiendo. Mantené el celular quieto.");
    }
    if (!listo) {
      return;
    }
    finalizando = true;
    window.QRScanner.detener();
    mostrarEstado("Verificando el archivo...");
    try {
      const archivo = await rx.finish();
      mostrarResultado(archivo);
    } catch (e) {
      nuevaRecepcion();
      mostrar("inicio");
      mostrarError("El archivo no pasó la verificación (" + e.message + "). Empezá de nuevo.");
    }
  }

  function mostrarResultado(archivo) {
    if (navigator.vibrate) {
      navigator.vibrate([200, 100, 200]);
    }
    ultimoArchivo = archivo;
    $("res-nombre").textContent = archivo.name;
    $("res-tamano").textContent = formatearTamano(archivo.data.length);

    const pre = $("contenido");
    let texto = null;
    try {
      texto = new TextDecoder("utf-8", { fatal: true }).decode(archivo.data);
    } catch (e) {
      texto = null;
    }
    if (texto !== null && texto.indexOf("\u0000") === -1) {
      pre.textContent = texto;
      pre.hidden = false;
    } else {
      pre.textContent = "";
      pre.hidden = true;
    }

    const compartir = $("btn-compartir");
    const file = new File([archivo.data], archivo.name, { type: "application/octet-stream" });
    compartir.hidden = !(navigator.canShare && navigator.canShare({ files: [file] }));
    mostrar("resultado");
  }

  function guardar() {
    if (!ultimoArchivo) {
      return;
    }
    const blob = new Blob([ultimoArchivo.data], { type: "application/octet-stream" });
    const url = URL.createObjectURL(blob);
    const enlace = document.createElement("a");
    enlace.href = url;
    enlace.download = ultimoArchivo.name;
    document.body.appendChild(enlace);
    enlace.click();
    enlace.remove();
    setTimeout(function () { URL.revokeObjectURL(url); }, 10000);
  }

  async function compartir() {
    if (!ultimoArchivo) {
      return;
    }
    const file = new File([ultimoArchivo.data], ultimoArchivo.name, { type: "application/octet-stream" });
    try {
      await navigator.share({ files: [file], title: ultimoArchivo.name });
    } catch (e) {
      // El usuario canceló o el navegador no permitió compartir.
    }
  }

  function detener() {
    window.QRScanner.detener();
    finalizando = false;
    mostrar("inicio");
  }

  function recibirOtro() {
    nuevaRecepcion();
    mostrar("inicio");
  }

  function actualizarRed() {
    const chip = $("sin-red");
    if (navigator.onLine) {
      chip.textContent = "Con red, no se usa";
      chip.classList.remove("ok");
    } else {
      chip.textContent = "Sin red, funciona igual";
      chip.classList.add("ok");
    }
  }

  function registrarServiceWorker() {
    if (window.isSecureContext && "serviceWorker" in navigator) {
      navigator.serviceWorker.register("/m/sw.js", { scope: "/m" }).catch(function () {
        // Sin service worker la página igual funciona, solo no abre sin conexión.
      });
    }
  }

  $("btn-empezar").addEventListener("click", empezar);
  $("btn-detener").addEventListener("click", detener);
  $("btn-guardar").addEventListener("click", guardar);
  $("btn-compartir").addEventListener("click", compartir);
  $("btn-otro").addEventListener("click", recibirOtro);
  window.addEventListener("online", actualizarRed);
  window.addEventListener("offline", actualizarRed);

  actualizarRed();
  nuevaRecepcion();
  mostrar("inicio");
  registrarServiceWorker();
})();
