"use strict";
const test = require("node:test");
const assert = require("node:assert");
const fs = require("fs");
const net = require("net");
const os = require("os");
const path = require("path");
const { alturaDaJanela, caminhoDoSoquete, pediuCaixa, abrirSoquete, Caixa, ALTURA_MINIMA } = require("../caixa");

function pasta(t) {
  const p = fs.mkdtempSync(path.join(os.tmpdir(), "zcx-"));
  t.after(() => fs.rmSync(p, { recursive: true, force: true }));
  return p;
}

function enviar(caminho, texto) {
  return new Promise((resolve, reject) => {
    const s = net.connect(caminho, () => s.end(texto));
    s.on("close", resolve);
    s.on("error", reject);
    s.resume();
  });
}

test("a janela ocupa 70% da altura da tela, com um mínimo", () => {
  assert.equal(alturaDaJanela(900), 630);
  assert.equal(alturaDaJanela(100), ALTURA_MINIMA);
});

test("soquete só existe no Linux e fica na pasta do usuário", () => {
  assert.equal(caminhoDoSoquete({ XDG_RUNTIME_DIR: "/run/user/1" }, "linux"), "/run/user/1/zane-caixa.sock");
  assert.equal(caminhoDoSoquete({ XDG_RUNTIME_DIR: "/r", ZANE_SOQUETE_CAIXA: "/t/a.sock" }, "linux"), "/t/a.sock");
  assert.equal(caminhoDoSoquete({}, "linux"), null);
  assert.equal(caminhoDoSoquete({ XDG_RUNTIME_DIR: "/r" }, "win32"), null);
});

test("--caixa é reconhecido", () => {
  assert.equal(pediuCaixa(["zane", "--caixa"]), true);
  assert.equal(pediuCaixa(["zane", "--hidden"]), false);
  assert.equal(pediuCaixa(undefined), false);
});

test("soquete: só 'alternar' funciona, e só o usuário acessa", async (t) => {
  const caminho = path.join(pasta(t), "a.sock");
  let vezes = 0;
  const servidor = await abrirSoquete({ caminho, aoAlternar: () => vezes++ });
  t.after(() => servidor.close());
  assert.equal(fs.statSync(caminho).mode & 0o777, 0o600);
  await enviar(caminho, "alternar\n");
  await enviar(caminho, "apagar tudo\n");
  await enviar(caminho, "x".repeat(5000)).catch(() => {});
  await enviar(caminho, "");
  assert.equal(vezes, 1);
});

test("soquete que sobrou de uma queda é trocado; o de um Zane vivo, não", async (t) => {
  const caminho = path.join(pasta(t), "a.sock");
  const { spawnSync } = require("child_process");
  spawnSync(process.execPath, ["-e", `require("net").createServer().listen(${JSON.stringify(caminho)},()=>process.kill(process.pid,"SIGKILL"))`]);
  assert.ok(fs.existsSync(caminho));
  let primeiro = 0;
  const vivo = await abrirSoquete({ caminho, aoAlternar: () => primeiro++ });
  assert.ok(vivo);
  t.after(() => vivo.close());
  assert.equal(await abrirSoquete({ caminho, aoAlternar: () => {} }), null);
  await enviar(caminho, "alternar");
  assert.equal(primeiro, 1);
});

test("arquivo comum no lugar do soquete não é apagado", async (t) => {
  const caminho = path.join(pasta(t), "a.sock");
  fs.writeFileSync(caminho, "meu");
  assert.equal(await abrirSoquete({ caminho, aoAlternar: () => {} }), null);
  assert.equal(fs.readFileSync(caminho, "utf8"), "meu");
});

class JanelaFalsa {
  constructor(opcoes) {
    this.opcoes = opcoes; this.visivel = false; this.eventos = {}; this.enviados = []; this.tamanho = null; this.destruida = false;
    this.webContents = { send: (c) => this.enviados.push(c), setWindowOpenHandler() {}, reload: () => this.enviados.push("reload") };
  }
  on(n, f) { this.eventos[n] = f; }
  async loadURL(u) { this.url = u; }
  isDestroyed() { return this.destruida; }
  isVisible() { return this.visivel; }
  isFocused() { return this.visivel; }
  show() { this.visivel = true; }
  hide() { this.visivel = false; }
  focus() {}
  setAlwaysOnTop() {}
  setSize(l, a) { this.tamanho = [l, a]; }
  destroy() { this.destruida = true; }
}

function novaCaixa(saindo = () => false) {
  return new Caixa({ BrowserWindow: JanelaFalsa, alturaDaTela: () => 1000, abrirLink() {}, preload: "p.js", saindo });
}

test("alternar mostra e esconde; pedido antes de carregar é lembrado", async () => {
  const caixa = novaCaixa();
  caixa.alternar();
  await caixa.criar(8756);
  assert.equal(caixa.janela.url, "http://127.0.0.1:8756/?caixa=1");
  assert.equal(caixa.janela.visivel, true);
  assert.deepEqual(caixa.janela.enviados, ["zane:caixa-mostrada"]);
  assert.deepEqual(caixa.janela.tamanho, [680, 700]);
  caixa.alternar();
  assert.equal(caixa.janela.visivel, false);
});

test("fechar a janela só esconde, a não ser ao sair", async () => {
  let saindo = false, impedidos = 0;
  const caixa = novaCaixa(() => saindo);
  await caixa.criar(1);
  caixa.mostrar();
  caixa.janela.eventos.close({ preventDefault: () => impedidos++ });
  assert.equal(caixa.janela.visivel, false);
  saindo = true;
  caixa.janela.eventos.close({ preventDefault: () => impedidos++ });
  assert.equal(impedidos, 1);
});

test("só a página da caixa conta como caixa; destruída não quebra", async () => {
  const caixa = novaCaixa();
  assert.equal(caixa.eDaCaixa({}), false);
  await caixa.criar(1);
  assert.equal(caixa.eDaCaixa(caixa.janela.webContents), true);
  assert.equal(caixa.eDaCaixa({}), false);
  caixa.destruir();
  caixa.alternar(); caixa.esconder(); caixa.recarregar();
});
