/* Cartel emisor: pide la emisión al servidor y cicla los símbolos QR en pantalla completa.
 *
 * Regla de vueltas (igual que cli.ids_de_vuelta en Python): cada vuelta trae los k
 * sistemáticos (ids 0..k-1) y después R reparaciones NUEVAS: ids k + p*R .. k + (p+1)*R - 1.
 */
(function () {
  "use strict";

  const ANTICIPO_FACTOR = 2; // se precargan ~2*fps cuadros por delante
  const PORCENTAJE_EC = { L: 7, M: 15, Q: 25, H: 30 };
  const LIMITE_BYTES = 2 * 1024 * 1024;

  const $ = function (id) { return document.getElementById(id); };

  const formulario = $("form-tx");
  const ejemplo = formulario.dataset.ejemplo || "ejemplo";
  const casilla = $("usar-ejemplo");
  const archivo = $("archivo");
  const zona = $("zona-archivo");
  const rangoFps = $("fps");
  const rangoReparacion = $("repair");
  const campoBloque = $("block_size");
  const btnIniciar = $("btn-iniciar");
  const panel = $("panel-emision");
  const imagen = $("cuadro");
  const pista = $("vuelta-pista");
  const btnPantalla = $("btn-pantalla");
  const btnCerrar = $("btn-cerrar");
  const errorNodo = $("error-tx");
  const estado = $("estado-tx");

  let temporizador = null;
  let emision = null; // {id, k, r, largoVuelta, fps}
  let posicion = 0; // posición absoluta en el flujo (no se reinicia entre vueltas)
  let cache = new Map(); // posición -> Image precargada
  let sesion = 0; // cambia en cada inicio para cancelar trabajo viejo

  // ---------- Utilidades ----------

  function numero(x, decimales) {
    return x.toLocaleString("es-AR", { maximumFractionDigits: decimales || 0 });
  }

  function formatearTamano(bytes) {
    if (bytes < 1024) {
      return numero(bytes) + " B";
    }
    if (bytes < 1024 * 1024) {
      return numero(bytes / 1024, 1) + " KB";
    }
    return numero(bytes / (1024 * 1024), 2) + " MB";
  }

  function mostrarError(mensaje) {
    errorNodo.textContent = mensaje;
    errorNodo.hidden = false;
    estado.hidden = true;
  }

  function limpiarError() {
    errorNodo.textContent = "";
    errorNodo.hidden = true;
    estado.hidden = false;
  }

  function nivelElegido() {
    const marcado = formulario.querySelector('input[name="ec"]:checked');
    return marcado ? marcado.value : "M";
  }

  function archivoElegido() {
    return archivo.files && archivo.files.length > 0 ? archivo.files[0] : null;
  }

  // ---------- Formulario ----------

  function pintarRango(rango) {
    const min = Number(rango.min);
    const max = Number(rango.max);
    const pct = max > min ? ((Number(rango.value) - min) / (max - min)) * 100 : 0;
    rango.style.setProperty("--pct", pct + "%");
  }

  function pintarArchivo() {
    const elegido = archivoElegido();
    const nombre = $("archivo-nombre");
    const detalle = $("archivo-detalle");
    zona.classList.toggle("cargado", elegido !== null && !casilla.checked);
    zona.classList.toggle("en-espera", casilla.checked);
    detalle.classList.remove("alerta");
    if (elegido === null) {
      nombre.textContent = "Elegí un archivo o arrastralo acá";
      detalle.textContent = "Hasta 2 MB, de cualquier tipo";
      return;
    }
    nombre.textContent = elegido.name;
    if (elegido.size > LIMITE_BYTES) {
      detalle.textContent = formatearTamano(elegido.size) + ". Supera el límite de 2 MB.";
      detalle.classList.add("alerta");
    } else if (casilla.checked) {
      detalle.textContent = formatearTamano(elegido.size) + ". Se emite el ejemplo mientras esté activado.";
    } else {
      detalle.textContent = formatearTamano(elegido.size) + ". Tocá para cambiarlo.";
    }
  }

  // La cadena muestra lo configurado hasta que se inicia el cartel.
  function cadenaConfigurada() {
    const elegido = archivoElegido();
    const reparacion = Math.round(Number(rangoReparacion.value) * 100);
    const nivel = nivelElegido();
    $("cadena").classList.remove("real");
    $("cadena-nota").textContent = "Valores configurados. Se completan al iniciar el cartel.";
    $("c-archivo").textContent = casilla.checked ? ejemplo : (elegido ? elegido.name : "Sin elegir");
    $("c-bloques").textContent = "De " + numero(Number(campoBloque.value) || 0) + " B";
    $("c-lt").textContent = "+" + reparacion + " % de k por vuelta";
    $("c-qr").textContent = "Corrección " + nivel + ", " + PORCENTAJE_EC[nivel] + " %";
    $("c-pantalla").textContent = rangoFps.value + " fps";
  }

  // Con la respuesta del servidor, la cadena pasa a mostrar los valores reales.
  function cadenaReal(datos) {
    const segundos = datos.frames / datos.fps;
    $("cadena").classList.add("real");
    $("cadena-nota").textContent = "Valores de la última emisión.";
    $("c-archivo").textContent = datos.name + ", " + formatearTamano(datos.bytes);
    $("c-bloques").textContent = "k = " + datos.k + " de " + numero(datos.block_size) + " B";
    $("c-lt").textContent = "+" + datos.repair_per_pass + " nuevos por vuelta";
    $("c-qr").textContent = "Versión " + datos.qr_version + ", corrección " + datos.ec;
    $("c-pantalla").textContent = datos.frames + " cuadros en " + numero(segundos, 1) + " s";
  }

  function alCambiarParametros() {
    pintarRango(rangoFps);
    pintarRango(rangoReparacion);
    $("fps-valor").textContent = rangoFps.value;
    $("repair-valor").textContent = "+" + Math.round(Number(rangoReparacion.value) * 100) + " %";
    cadenaConfigurada();
  }

  // ---------- Emisión ----------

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
    $("e-vuelta").textContent = String(d.vuelta + 1);
    $("e-cuadro").textContent = (d.indice + 1) + " de " + emision.largoVuelta;
    $("e-id").textContent = String(d.id);
    pista.style.setProperty("--pos", String((d.indice + 0.5) / emision.largoVuelta));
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
    cadenaReal(datos);
    pista.style.setProperty("--k", String(datos.k));
    pista.style.setProperty("--r", String(datos.repair_per_pass));
    $("ley-k").textContent = datos.k + " bloques originales";
    $("ley-r").textContent = datos.repair_per_pass + " de reparación, nuevos en cada vuelta";
    panel.hidden = false;
    document.body.classList.add("emitiendo");
    mostrarCuadro(0);
    temporizador = setInterval(function () {
      mostrarCuadro(posicion + 1);
    }, Math.round(1000 / datos.fps));
    estado.textContent = "Emitiendo " + datos.name + " a " + datos.fps + " fps.";
    btnPantalla.focus();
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
    document.body.classList.remove("emitiendo");
    estado.textContent = "Cartel detenido. Podés cambiar los parámetros y volver a iniciarlo.";
    btnIniciar.focus();
  }

  // ---------- Eventos ----------

  formulario.addEventListener("submit", async function (evento) {
    evento.preventDefault();
    limpiarError();
    detener();
    if (!casilla.checked && archivoElegido() === null) {
      mostrarError("Elegí un archivo o activá el archivo de ejemplo.");
      return;
    }
    estado.textContent = "Preparando el archivo...";
    btnIniciar.disabled = true;
    try {
      const respuesta = await fetch("/api/tx", { method: "POST", body: new FormData(formulario) });
      const datos = await respuesta.json();
      if (!respuesta.ok) {
        mostrarError(datos.error || "No se pudo preparar el archivo.");
        return;
      }
      iniciar(datos);
    } catch (e) {
      mostrarError("No se pudo conectar con el servidor. Revisá que siga corriendo.");
    } finally {
      btnIniciar.disabled = false;
    }
  });

  formulario.addEventListener("input", function (evento) {
    if (evento.target !== archivo) {
      alCambiarParametros();
    }
  });

  archivo.addEventListener("change", function () {
    if (archivoElegido() !== null) {
      casilla.checked = false;
    }
    limpiarError();
    pintarArchivo();
    cadenaConfigurada();
  });

  casilla.addEventListener("change", function () {
    pintarArchivo();
    cadenaConfigurada();
  });

  ["dragenter", "dragover"].forEach(function (tipo) {
    zona.addEventListener(tipo, function () { zona.classList.add("arrastrando"); });
  });
  ["dragleave", "drop"].forEach(function (tipo) {
    zona.addEventListener(tipo, function () { zona.classList.remove("arrastrando"); });
  });

  btnPantalla.addEventListener("click", pantallaCompleta);
  btnCerrar.addEventListener("click", cerrar);

  document.addEventListener("fullscreenchange", function () {
    btnPantalla.textContent = document.fullscreenElement ? "Salir de pantalla completa" : "Pantalla completa";
  });

  document.addEventListener("keydown", function (evento) {
    if (evento.key === "Escape" && !panel.hidden && !document.fullscreenElement) {
      cerrar();
    }
  });

  alCambiarParametros();
  pintarArchivo();
})();
