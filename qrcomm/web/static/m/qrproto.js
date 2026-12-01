/*
 * Protocolo qrcomm v2 en JavaScript (sin dependencias).
 * Expone window.QRProto. Replica en el navegador lo que hacen en Python
 * qrcomm/base45.py, crc16.py, framing.py, fountain.py, container.py y pipeline.py.
 * Cualquier cambio acá tiene que coincidir EXACTAMENTE con ARQUITECTURA.md 4.12.
 */
(function () {
  "use strict";

  const M32 = 0xffffffff;
  const TAM_CABECERA = 18;
  const TAM_CRC = 2;
  const MAGIC_0 = 0x51; // "Q"
  const MAGIC_1 = 0x43; // "C"
  const VERSION = 2;
  const FLAG_COMPRIMIDO = 0x01;
  const ALFABETO = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ $%*+-./:";
  const INDICE = new Map();
  for (let i = 0; i < ALFABETO.length; i += 1) {
    INDICE.set(ALFABETO[i], i);
  }

  class FrameError extends Error {}

  /* ---------- CRC-16/CCITT-FALSE ---------- */
  function crc16Ccitt(bytes, init) {
    let crc = (init === undefined ? 0xffff : init) & 0xffff;
    for (let i = 0; i < bytes.length; i += 1) {
      crc ^= bytes[i] << 8;
      for (let b = 0; b < 8; b += 1) {
        if (crc & 0x8000) {
          crc = ((crc << 1) ^ 0x1021) & 0xffff;
        } else {
          crc = (crc << 1) & 0xffff;
        }
      }
    }
    return crc;
  }

  /* ---------- Base45 (RFC 9285) ---------- */
  function base45Decode(texto) {
    if (texto.length % 3 === 1) {
      throw new FrameError("largo Base45 inválido (resto 1 módulo 3)");
    }
    const valores = new Array(texto.length);
    for (let i = 0; i < texto.length; i += 1) {
      const v = INDICE.get(texto[i]);
      if (v === undefined) {
        throw new FrameError("carácter fuera del alfabeto Base45: " + texto[i]);
      }
      valores[i] = v;
    }
    const salida = [];
    let i = 0;
    while (i < valores.length) {
      if (i + 2 < valores.length) {
        const n = valores[i] + valores[i + 1] * 45 + valores[i + 2] * 45 * 45;
        if (n > 0xffff) {
          throw new FrameError("grupo Base45 fuera de rango: " + n);
        }
        salida.push(n >> 8, n & 0xff);
        i += 3;
      } else {
        const n = valores[i] + valores[i + 1] * 45;
        if (n > 0xff) {
          throw new FrameError("grupo Base45 fuera de rango: " + n);
        }
        salida.push(n);
        i += 2;
      }
    }
    return Uint8Array.from(salida);
  }

  /* ---------- Trama v2 ---------- */
  // Layout big-endian: magic(2) version(1) flags(1) file_id(2) k(2) block_size(2)
  // data_len(4) symbol_id(4) payload(block_size) crc16(2).
  function parseFrame(raw) {
    if (raw.length < TAM_CABECERA + TAM_CRC) {
      throw new FrameError("trama demasiado corta");
    }
    const vista = new DataView(raw.buffer, raw.byteOffset, raw.byteLength);
    if (raw[0] !== MAGIC_0 || raw[1] !== MAGIC_1) {
      throw new FrameError("magic inválido");
    }
    const version = vista.getUint8(2);
    if (version !== VERSION) {
      throw new FrameError("versión no soportada: " + version);
    }
    const flags = vista.getUint8(3);
    const fileId = vista.getUint16(4);
    const k = vista.getUint16(6);
    const blockSize = vista.getUint16(8);
    const dataLen = vista.getUint32(10);
    const symbolId = vista.getUint32(14);
    if (raw.length !== TAM_CABECERA + blockSize + TAM_CRC) {
      throw new FrameError("largo de trama inconsistente con block_size");
    }
    const crcGuardado = vista.getUint16(raw.length - TAM_CRC);
    if (crc16Ccitt(raw.subarray(0, raw.length - TAM_CRC)) !== crcGuardado) {
      throw new FrameError("CRC-16 inválido");
    }
    return {
      fileId: fileId,
      k: k,
      blockSize: blockSize,
      dataLen: dataLen,
      symbolId: symbolId,
      flags: flags,
      payload: raw.slice(TAM_CABECERA, TAM_CABECERA + blockSize),
    };
  }

  function textToFrame(texto) {
    let raw;
    try {
      raw = base45Decode(texto);
    } catch (e) {
      throw new FrameError("Base45 inválido: " + e.message);
    }
    return parseFrame(raw);
  }

  /* ---------- PRNG portable: Mulberry32 (ARQUITECTURA 4.12) ---------- */
  // semilla(k, id) = ((k * 0x9E3779B1) & M) ^ ((id * 0x85EBCA77) & M)
  // Math.imul da los 32 bits bajos del producto exacto, así que no hay pérdida
  // de precisión aunque id llegue a 2^32.
  function ltSeed(k, id) {
    return (((Math.imul(k, 0x9e3779b1) >>> 0) ^ (Math.imul(id, 0x85ebca77) >>> 0)) >>> 0);
  }

  class Mulberry32 {
    constructor(semilla) {
      this.a = semilla >>> 0;
    }

    // Devuelve el siguiente uint32.
    next() {
      this.a = (this.a + 0x6d2b79f5) >>> 0;
      let t = this.a;
      t = Math.imul(t ^ (t >>> 15), t | 1);
      t = t ^ (t + Math.imul(t ^ (t >>> 7), t | 61));
      return (t ^ (t >>> 14)) >>> 0;
    }
  }

  /* ---------- Robust soliton (mismo orden de operaciones que Python) ---------- */
  const CACHE_SOLITON = new Map();

  function robustSoliton(k, c, delta) {
    const cc = c === undefined ? 0.1 : c;
    const dd = delta === undefined ? 0.05 : delta;
    const clave = k + ":" + cc + ":" + dd;
    if (CACHE_SOLITON.has(clave)) {
      return CACHE_SOLITON.get(clave).slice();
    }
    let resultado;
    if (k === 1) {
      resultado = [0.0, 1.0];
    } else {
      const s = cc * Math.log(k / dd) * Math.sqrt(k);
      const rho = new Array(k + 1).fill(0.0);
      rho[1] = 1.0 / k;
      for (let d = 2; d <= k; d += 1) {
        rho[d] = 1.0 / (d * (d - 1));
      }
      const tau = new Array(k + 1).fill(0.0);
      if (s > 0) {
        const pivote = Math.min(k, Math.max(1, Math.floor(k / s)));
        for (let d = 1; d < pivote; d += 1) {
          tau[d] = s / (k * d);
        }
        tau[pivote] = Math.max(0.0, (s * Math.log(s / dd)) / k);
      }
      const mu = new Array(k + 1);
      for (let d = 0; d <= k; d += 1) {
        mu[d] = rho[d] + tau[d];
      }
      mu[0] = 0.0;
      let z = 0.0;
      for (let d = 0; d <= k; d += 1) {
        z += mu[d];
      }
      resultado = mu.map(function (m) { return m / z; });
    }
    CACHE_SOLITON.set(clave, resultado.slice());
    return resultado;
  }

  /* ---------- select_blocks (ARQUITECTURA 4.12) ---------- */
  function selectBlocks(k, symbolId) {
    if (k === 1) {
      return [0];
    }
    if (symbolId < k) {
      return [symbolId];
    }
    const w = robustSoliton(k, 0.1, 0.05);
    const rng = new Mulberry32(ltSeed(k, symbolId));
    const u = rng.next() / 4294967296;
    let total = 0.0;
    for (let d = 1; d <= k; d += 1) {
      total += w[d];
    }
    const r = u * total;
    let acumulado = 0.0;
    let grado = k;
    for (let d = 1; d <= k; d += 1) {
      acumulado += w[d];
      if (r < acumulado) {
        grado = d;
        break;
      }
    }
    const idx = new Array(k);
    for (let i = 0; i < k; i += 1) {
      idx[i] = i;
    }
    for (let i = 0; i < grado; i += 1) {
      const j = i + (rng.next() % (k - i));
      const tmp = idx[i];
      idx[i] = idx[j];
      idx[j] = tmp;
    }
    return idx.slice(0, grado).sort(function (a, b) { return a - b; });
  }

  /* ---------- Decodificador LT por peeling ---------- */
  function xorInto(destino, origen) {
    for (let i = 0; i < origen.length; i += 1) {
      destino[i] ^= origen[i];
    }
  }

  class LTDecoder {
    constructor(k, blockSize) {
      if (k < 1 || blockSize < 1) {
        throw new Error("k y block_size deben ser >= 1");
      }
      this.k = k;
      this.blockSize = blockSize;
      this._known = new Array(k).fill(null);
      this._recovered = 0;
      this._pending = [];
      this._seen = new Set();
    }

    add(symbolId, data) {
      if (this.isComplete()) {
        return true;
      }
      if (data.length !== this.blockSize) {
        throw new Error("largo de payload distinto de block_size");
      }
      if (this._seen.has(symbolId)) {
        return false;
      }
      this._seen.add(symbolId);

      const indices = new Set(selectBlocks(this.k, symbolId));
      const payload = Uint8Array.from(data);
      for (const i of Array.from(indices)) {
        const conocido = this._known[i];
        if (conocido !== null) {
          xorInto(payload, conocido);
          indices.delete(i);
        }
      }
      if (indices.size === 0) {
        return this.isComplete(); // símbolo redundante
      }
      if (indices.size === 1) {
        this._learn(Array.from(indices)[0], payload);
      } else {
        this._pending.push({ indices: indices, payload: payload });
      }
      return this.isComplete();
    }

    _learn(indice, valor) {
      const cola = [[indice, valor]];
      while (cola.length > 0) {
        const par = cola.pop();
        const idx = par[0];
        const val = par[1];
        if (this._known[idx] !== null) {
          continue;
        }
        this._known[idx] = val;
        this._recovered += 1;
        const restantes = [];
        for (const p of this._pending) {
          if (p.indices.has(idx)) {
            p.indices.delete(idx);
            xorInto(p.payload, val);
          }
          if (p.indices.size === 0) {
            continue;
          }
          if (p.indices.size === 1) {
            const otro = Array.from(p.indices)[0];
            cola.push([otro, Uint8Array.from(p.payload)]);
            continue;
          }
          restantes.push(p);
        }
        this._pending = restantes;
      }
    }

    isComplete() {
      return this._recovered === this.k;
    }

    recovered() {
      return this._recovered;
    }

    blocks() {
      if (!this.isComplete()) {
        throw new Error("el decodificador todavía no está completo");
      }
      return this._known.slice();
    }
  }

  /* ---------- Container + inflate + sha256 ---------- */
  function concatenar(partes, total) {
    const salida = new Uint8Array(total);
    let pos = 0;
    for (const p of partes) {
      salida.set(p, pos);
      pos += p.length;
    }
    return salida;
  }

  async function inflate(bytes) {
    const stream = new Blob([bytes]).stream().pipeThrough(new DecompressionStream("deflate"));
    const reader = stream.getReader();
    const partes = [];
    let total = 0;
    for (;;) {
      const lectura = await reader.read();
      if (lectura.done) {
        break;
      }
      partes.push(lectura.value);
      total += lectura.value.length;
    }
    return concatenar(partes, total);
  }

  async function unpackContainer(blob) {
    if (blob.length < 1) {
      throw new Error("container vacío");
    }
    const largoNombre = blob[0];
    const fin = 1 + largoNombre + 32;
    if (blob.length < fin) {
      throw new Error("container truncado");
    }
    const name = new TextDecoder("utf-8", { fatal: true }).decode(blob.subarray(1, 1 + largoNombre));
    const digest = blob.subarray(1 + largoNombre, fin);
    const data = blob.slice(fin);
    const calculado = new Uint8Array(await crypto.subtle.digest("SHA-256", data));
    for (let i = 0; i < 32; i += 1) {
      if (calculado[i] !== digest[i]) {
        throw new Error("El SHA-256 no coincide");
      }
    }
    return { name: name, data: data };
  }

  /* ---------- Receiver (mismo comportamiento que pipeline.Receiver) ---------- */
  function esPlausible(f) {
    if (f.k < 1 || f.blockSize < 1) {
      return false;
    }
    if (!(f.dataLen >= 1 && f.dataLen <= f.k * f.blockSize)) {
      return false;
    }
    return f.k === Math.ceil(f.dataLen / f.blockSize);
  }

  class Receiver {
    constructor() {
      this.stats = {
        frames_seen: 0,
        frames_ok: 0,
        crc_errors: 0,
        duplicates: 0,
        foreign: 0,
        k: 0,
        recovered: 0,
      };
      this._fileId = null;
      this._meta = null;
      this._decoder = null;
      this._seen = new Set();
      this._result = null;
      this._failed = false;
    }

    _bloquear(f) {
      this._fileId = f.fileId;
      this._meta = [f.k, f.blockSize, f.dataLen, f.flags & FLAG_COMPRIMIDO];
      this._decoder = new LTDecoder(f.k, f.blockSize);
      this.stats.k = f.k;
    }

    // Procesa el texto de un QR. Devuelve true cuando los bloques ya están completos
    // (hay que llamar a finish() para armar y verificar el archivo).
    feedText(texto) {
      this.stats.frames_seen += 1;
      let f;
      try {
        f = textToFrame(texto);
      } catch (e) {
        this.stats.crc_errors += 1;
        return this.decoderComplete();
      }
      if (!esPlausible(f)) {
        this.stats.crc_errors += 1;
        return this.decoderComplete();
      }
      if (this._fileId === null) {
        this._bloquear(f);
      }
      if (f.fileId !== this._fileId) {
        this.stats.foreign += 1;
        return this.decoderComplete();
      }
      const meta = [f.k, f.blockSize, f.dataLen, f.flags & FLAG_COMPRIMIDO];
      if (meta.some(function (v, i) { return v !== this._meta[i]; }, this)) {
        this.stats.foreign += 1;
        return this.decoderComplete();
      }
      this.stats.frames_ok += 1;
      if (this._seen.has(f.symbolId)) {
        this.stats.duplicates += 1;
        return this.decoderComplete();
      }
      this._seen.add(f.symbolId);
      if (this._result !== null || this._failed) {
        return this.decoderComplete();
      }
      this._decoder.add(f.symbolId, f.payload);
      this.stats.recovered = this._decoder.recovered();
      return this.decoderComplete();
    }

    decoderComplete() {
      return this._decoder !== null && this._decoder.isComplete();
    }

    isComplete() {
      return this._result !== null;
    }

    result() {
      return this._result;
    }

    // Arma el archivo: une bloques, recorta data_len, descomprime si corresponde
    // y verifica el SHA-256. Devuelve {name, data: Uint8Array}.
    async finish() {
      if (this._result !== null) {
        return this._result;
      }
      if (this._failed) {
        throw new Error("la transferencia ya falló");
      }
      if (!this.decoderComplete()) {
        throw new Error("la transferencia todavía no está completa");
      }
      try {
        const bloques = this._decoder.blocks();
        const dataLen = this._meta[2];
        const comprimido = this._meta[3] !== 0;
        let blob = concatenar(bloques, bloques.length * this._meta[1]).subarray(0, dataLen);
        if (comprimido) {
          blob = await inflate(blob);
        }
        this._result = await unpackContainer(blob);
        return this._result;
      } catch (e) {
        this._failed = true;
        this.stats.crc_errors += 1;
        throw e;
      }
    }
  }

  window.QRProto = {
    FrameError: FrameError,
    crc16Ccitt: crc16Ccitt,
    base45Decode: base45Decode,
    parseFrame: parseFrame,
    textToFrame: textToFrame,
    ltSeed: ltSeed,
    Mulberry32: Mulberry32,
    robustSoliton: robustSoliton,
    selectBlocks: selectBlocks,
    LTDecoder: LTDecoder,
    inflate: inflate,
    unpackContainer: unpackContainer,
    Receiver: Receiver,
  };
})();
