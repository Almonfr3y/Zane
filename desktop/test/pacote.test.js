"use strict";
const test = require("node:test");
const assert = require("node:assert");
const fs = require("fs");
const path = require("path");

// O electron-builder só empacota o que está em build.files: um módulo local
// esquecido ali faz o app empacotado quebrar ao abrir, sem nenhum teste notar.
test("todo módulo local usado pelo app está em build.files", () => {
  const raiz = path.join(__dirname, "..");
  const arquivos = JSON.parse(fs.readFileSync(path.join(raiz, "package.json"), "utf8")).build.files;
  const pendentes = ["main.js"];
  const vistos = new Set();
  while (pendentes.length) {
    const atual = pendentes.pop();
    if (vistos.has(atual)) continue;
    vistos.add(atual);
    const codigo = fs.readFileSync(path.join(raiz, atual), "utf8");
    for (const [, nome] of codigo.matchAll(/require\("\.\/([^"]+)"\)/g)) {
      pendentes.push(nome.endsWith(".js") ? nome : `${nome}.js`);
    }
  }
  vistos.add("preload.js");
  for (const arquivo of vistos) {
    assert.ok(arquivos.includes(arquivo), `${arquivo} falta em build.files do package.json`);
  }
});
