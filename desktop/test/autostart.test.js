"use strict";
const test = require("node:test");
const assert = require("node:assert");
const fs = require("fs");
const os = require("os");
const path = require("path");
const { conteudoDesktop, caminhoDesktop, ativar, estaAtivo } = require("../autostart");

test("conteudoDesktop traz --hidden e o caminho entre aspas", () => {
  const c = conteudoDesktop("/opt/Meu Zane/zane");
  assert.match(c, /^\[Desktop Entry\]/);
  assert.match(c, /^Exec="\/opt\/Meu Zane\/zane" --hidden$/m);
  assert.match(c, /^Name=Zane$/m);
  assert.match(c, /^X-GNOME-Autostart-enabled=true$/m);
});

test("caminhoDesktop aponta para ~/.config/autostart/zane.desktop", () => {
  assert.strictEqual(caminhoDesktop("/home/x"), path.join("/home/x", ".config", "autostart", "zane.desktop"));
});

test("ativar/estaAtivo no Linux escrevem e apagam o arquivo", () => {
  const home = fs.mkdtempSync(path.join(os.tmpdir(), "zane-auto-"));
  const opcoes = { platform: "linux", home, execPath: "/opt/zane" };
  assert.strictEqual(estaAtivo(opcoes), false);
  ativar(true, opcoes);
  assert.strictEqual(estaAtivo(opcoes), true);
  assert.match(fs.readFileSync(caminhoDesktop(home), "utf8"), /--hidden/);
  ativar(false, opcoes);
  assert.strictEqual(estaAtivo(opcoes), false);
  ativar(false, opcoes); // idempotente
  fs.rmSync(home, { recursive: true });
});

test("no Windows/macOS usa setLoginItemSettings", () => {
  const chamadas = [];
  const app = {
    setLoginItemSettings: (o) => chamadas.push(o),
    getLoginItemSettings: () => ({ openAtLogin: true }),
  };
  ativar(true, { platform: "win32", app });
  assert.deepStrictEqual(chamadas[0], { openAtLogin: true, args: ["--hidden"] });
  assert.strictEqual(estaAtivo({ platform: "darwin", app }), true);
});
