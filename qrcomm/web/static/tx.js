/* Cartel emisor: pide la emisión al servidor y cicla los símbolos QR en pantalla completa.
 *
 * Regla de vueltas (igual que cli.ids_de_vuelta en Python): cada vuelta trae los k
 * sistemáticos (ids 0..k-1) y después R reparaciones NUEVAS: ids k + p*R .. k + (p+1)*R - 1.
 */
(function () {
  "use strict";

  const ANTICIPO_FACTOR = 2; // se precargan ~2*fps cuadros por delante

  const formulario = document.getElementById("form-tx");
  const panel = document.getElementById("panel-emision");
  const imagen = document.getElementById("cuadro");
  const contador = document.getElementById("contador");
  const btnPantalla = document.getElementById("btn-pantalla");
  const btnCerrar = document.getElementById("btn-cerrar");
  const errorNodo = document.getElementById("error-tx");
  const estado = document.getElementById("estado-tx");

  let temporizador = null;
  let emision = null; // {id, k, r, largoVuelta, fps}
  let posicion = 0; // posición absoluta en el flujo (no se reinicia entre vueltas)
  let cache = new Map(); // posición -> Image precargada
  let sesion = 0; // cambia en cada inicio para cancelar trabajo viejo

  function mostrarError(mensaje) {
    errorNodo.textContent = mensaje;
    errorNodo.hidden = false;
  }

  function limpiarError() {
    errorNodo.textContent = "";
    errorNodo.hidden = true;
  }

  // Vuelta p, posición i dentro de la vuelta -> id del símbolo.
  function infoDePosicion(t) {
    const p = Math.floor(t / emision.largoVuelta);
    const i = t % emision.largoVuelta;
    const id = i < emision.k ? i : emision.k + p * emision.r + (i - emision.k);
    return { vuelta: p, indice: i, id: id };
  }

  function urlDeId(id) {
    return "/api/tx/" + emision.id + "/frame/" + id + ".png";
  }

  // Precarga los próximos cuadros y libera los ya mostrados.
  function precargar(t) {
    const hasta = t + Math.ceil(ANTICIPO_FACTOR * emision.fps);
    for (let s = t; s <= hasta; s += 1) {
      if (!cache.has(s)) {
        const im = new Image();
        im.src = urlDeId(infoDePosicion(s).id);
        cache.set(s, im);
      }
    }
    for (const s of Array.from(cache.keys())) {
      if (s < t) {
        cache.delete(s);
      }
    }
  }

  function mostrarCuadro(t) {
    posicion = t;
    const d = infoDePosicion(t);
    imagen.src = urlDeId(d.id);
    contador.textContent =
      "vuelta " + d.vuelta + " · cuadro " + (d.indice + 1) + " / " + emision.largoVuelta + " · id " + d.id;
    precargar(t);
  }

  function detener() {
    sesion += 1;
    if (temporizador !== null) {
      clearInterval(temporizador);
      temporizador = null;
    }
    cache = new Map();
  }

  function iniciar(datos) {
    detener();
    emision = {
      id: datos.id,
      k: datos.k,
      r: datos.repair_per_pass,
      largoVuelta: datos.frames,
      fps: datos.fps,
    };
    panel.hidden = false;
    mostrarCuadro(0);
    temporizador = setInterval(function () {
      mostrarCuadro(posicion + 1);
    }, Math.round(1000 / datos.fps));
    estado.textContent =
      "Emitiendo: " + datos.k + " bloques + " + datos.repair_per_pass +
      " reparaciones nuevas por vuelta, QR versión " + datos.qr_version + ", " + datos.fps + " fps.";
  }

  async function pantallaCompleta() {
    try {
      if (document.fullscreenElement) {
        await document.exitFullscreen();
      } else if (panel.requestFullscreen) {
        await panel.requestFullscreen();
      }
    } catch (e) {
      mostrarError("El navegador no permitió la pantalla completa.");
    }
  }

  function cerrar() {
    detener();
    if (document.fullscreenElement) {
      document.exitFullscreen();
    }
    panel.hidden = true;
    estado.textContent = "Cartel detenido.";
  }

  formulario.addEventListener("submit", async function (evento) {
    evento.preventDefault();
    limpiarError();
    detener();
    estado.textContent = "Preparando el archivo...";
    const casilla = document.getElementById("usar-ejemplo");
    const archivo = document.getElementById("archivo");
    if (!casilla.checked && (!archivo.files || archivo.files.length === 0)) {
      mostrarError("Elegí un archivo o marcá usar el ejemplo.");
      estado.textContent = "";
      return;
    }
    try {
      const respuesta = await fetch("/api/tx", { method: "POST", body: new FormData(formulario) });
      const datos = await respuesta.json();
      if (!respuesta.ok) {
        mostrarError(datos.error || "No se pudo preparar el archivo.");
        estado.textContent = "";
        return;
      }
      iniciar(datos);
    } catch (e) {
      mostrarError("No se pudo conectar con el servidor.");
      estado.textContent = "";
    }
  });

  btnPantalla.addEventListener("click", pantallaCompleta);
  btnCerrar.addEventListener("click", cerrar);
})();
