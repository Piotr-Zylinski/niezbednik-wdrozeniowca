// Silnik programu (Python) uruchomiony w przeglądarce, w osobnym wątku.
// Wszystkie pliki z silnikiem pochodzą z tej samej strony. Po starcie wątek blokuje sobie
// dostęp do sieci, więc wgrane dane nie mogą zostać nigdzie wysłane.
import { loadPyodide } from "./pyodide/pyodide.mjs";

const BASE = new URL("./", import.meta.url);
let bridge = null;

function lockNetwork() {
  const blocked = () => { throw new Error("Połączenia sieciowe są zablokowane na tej stronie."); };
  for (const name of ["fetch", "XMLHttpRequest", "WebSocket", "EventSource", "importScripts", "WebTransport"]) {
    try { Object.defineProperty(self, name, { value: blocked, writable: false, configurable: false }); } catch (e) { /* brak w tej przeglądarce */ }
  }
  try { Object.defineProperty(self.navigator, "sendBeacon", { value: () => false }); } catch (e) { /* brak */ }
}

async function start() {
  const pyodide = await loadPyodide({
    indexURL: new URL("pyodide/", BASE).href,
    stdout: () => {}, stderr: (t) => console.warn(t),
  });
  const manifest = await (await fetch(new URL("py/manifest.json", BASE))).json();
  pyodide.FS.mkdirTree("/app");
  for (const rel of manifest.files) {
    const text = await (await fetch(new URL("py/" + rel, BASE))).text();
    const dir = "/app/" + rel.split("/").slice(0, -1).join("/");
    pyodide.FS.mkdirTree(dir);
    pyodide.FS.writeFile("/app/" + rel, text);
  }
  lockNetwork();
  pyodide.runPython("import sys; sys.path.insert(0, '/app'); import bridge");
  bridge = pyodide.pyimport("bridge");
  self.pyodide = pyodide;
  return { version: manifest.version };
}

const ready = start();

self.onmessage = async (event) => {
  const { id, fn, args = [], file } = event.data;
  try {
    const info = await ready;
    if (fn === "__ready__") { self.postMessage({ id, result: JSON.stringify(info) }); return; }
    const pyodide = self.pyodide;
    const callArgs = [...args];
    if (file) {
      // plik trafia do pamięci tego wątku (wirtualny dysk w RAM przeglądarki) i jest usuwany po odczycie
      const safe = file.name.replace(/[\\/:*?"<>|]/g, "_");
      const path = "/tmp/pliki/" + safe;
      pyodide.FS.mkdirTree("/tmp/pliki");
      pyodide.FS.writeFile(path, new Uint8Array(file.buffer));
      callArgs.unshift(path, file.name);
    }
    const result = bridge[fn](...callArgs);
    self.postMessage({ id, result });
  } catch (err) {
    self.postMessage({ id, error: String(err && err.message || err) });
  }
};
