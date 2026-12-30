"use strict";
const fs = require("fs");
const net = require("net");
const path = require("path");

// Caixa rápida: uma segunda janela, pequena e sempre carregada, com o painel em
// modo compacto (/?caixa=1). O atalho do sistema a mostra e esconde escrevendo
// "alternar" num soquete local, ou chamando o app com --caixa.
const LARGURA = 680;
const ALTURA_MINIMA = 300;
const TITULO = "Zane: caixa rápida"; // a regra de janela do Hyprland procura este título
const MAX_MENSAGEM = 64;

// A janela tem altura fixa e fundo transparente; dentro dela, o painel desenha um cartão
// que cresce com a resposta. Redimensionar a janela não serve: o Hyprland ignora o pedido
// ou a expande a partir do centro, e o campo de texto sairia do lugar.
function alturaDaJanela(alturaDaTela) {
  return Math.max(ALTURA_MINIMA, Math.floor(alturaDaTela * 0.7));
}

// ZANE_SOQUETE_CAIXA: para testar em perfil isolado sem tomar o lugar do Zane instalado.
function caminhoDoSoquete(env = process.env, plataforma = process.platform) {
  if (plataforma !== "linux") return null;
  if (env.ZANE_SOQUETE_CAIXA) return env.ZANE_SOQUETE_CAIXA;
  return env.XDG_RUNTIME_DIR ? path.join(env.XDG_RUNTIME_DIR, "zane-caixa.sock") : null;
}

function pediuCaixa(argv) {
  return Array.isArray(argv) && argv.includes("--caixa");
}

function alguemEscuta(caminho) {
  return new Promise((resolve) => {
    const s = net.connect(caminho);
    s.on("connect", () => { s.destroy(); resolve(true); });
    s.on("error", () => resolve(false));
  });
}

// Devolve o servidor, ou null se não der: a caixa ainda abre com --caixa.
async function abrirSoquete({ caminho, aoAlternar }) {
  if (!caminho) return null;
  try {
    const sobra = fs.lstatSync(caminho, { throwIfNoEntry: false });
    if (sobra) {
      if (!sobra.isSocket() || (await alguemEscuta(caminho))) return null;
      fs.unlinkSync(caminho); // ficou de um Zane que caiu
    }
  } catch (err) {
    console.error("[zane-desktop] atalho da caixa indisponível:", err.message);
    return null;
  }
  const servidor = net.createServer((conexao) => {
    let texto = "";
    conexao.setEncoding("utf8");
    conexao.setTimeout(2000, () => conexao.destroy());
    conexao.on("error", () => {});
    conexao.on("data", (d) => {
      texto += d;
      if (texto.length > MAX_MENSAGEM) conexao.destroy();
    });
    conexao.on("end", () => {
      if (texto.trim() === "alternar") aoAlternar();
    });
  });
  return new Promise((resolve) => {
    servidor.once("error", (err) => {
      console.error("[zane-desktop] atalho da caixa indisponível:", err.message);
      resolve(null);
    });
    servidor.listen(caminho, () => {
      fs.chmodSync(caminho, 0o600);
      resolve(servidor);
    });
  });
}

class Caixa {
  constructor({ BrowserWindow, alturaDaTela, abrirLink, preload, saindo }) {
    Object.assign(this, { BrowserWindow, alturaDaTela, abrirLink, preload, saindo });
    this.janela = null;
    this.carregada = false;
    this.mostrarAoCarregar = false;
  }

  async criar(port) {
    this.janela = new this.BrowserWindow({
      width: LARGURA,
      height: alturaDaJanela(this.alturaDaTela()),
      title: TITULO,
      show: false,
      frame: false,
      transparent: true,
      hasShadow: false,
      resizable: false,
      maximizable: false,
      fullscreenable: false,
      skipTaskbar: true,
      alwaysOnTop: true,
      webPreferences: {
        preload: this.preload,
        contextIsolation: true,
        nodeIntegration: false,
        backgroundThrottling: false, // a resposta continua chegando com a caixa escondida
      },
    });
    this.janela.on("page-title-updated", (e) => e.preventDefault());
    this.janela.on("close", (e) => {
      if (this.saindo()) return;
      e.preventDefault();
      this.esconder();
    });
    this.janela.webContents.setWindowOpenHandler(({ url }) => {
      if (/^https?:\/\//i.test(url)) this.abrirLink(url);
      return { action: "deny" };
    });
    await this.janela.loadURL(`http://127.0.0.1:${port}/?caixa=1`);
    this.carregada = true;
    if (this.mostrarAoCarregar) this.mostrar();
  }

  viva() {
    return Boolean(this.janela) && !this.janela.isDestroyed();
  }

  eDaCaixa(webContents) {
    return this.viva() && webContents === this.janela.webContents;
  }

  mostrar() {
    if (!this.carregada) {
      this.mostrarAoCarregar = true;
      return;
    }
    if (!this.viva()) return;
    if (!this.janela.isVisible()) this.janela.setSize(LARGURA, alturaDaJanela(this.alturaDaTela())); // o monitor pode ter mudado
    this.janela.show();
    this.janela.focus();
    this.janela.webContents.send("zane:caixa-mostrada");
  }

  esconder() {
    if (this.viva()) this.janela.hide();
  }

  alternar() {
    if (this.viva() && this.janela.isVisible()) this.esconder();
    else this.mostrar();
  }

  recarregar() {
    if (this.viva()) this.janela.webContents.reload();
  }

  destruir() {
    if (this.viva()) this.janela.destroy();
  }
}

module.exports = { alturaDaJanela, caminhoDoSoquete, pediuCaixa, abrirSoquete, Caixa, ALTURA_MINIMA, LARGURA, TITULO };
