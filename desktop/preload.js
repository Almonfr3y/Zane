"use strict";
const { contextBridge, ipcRenderer } = require("electron");

// Exposto ao painel (app/static/index.html) apenas quando ele roda dentro
// do app desktop Electron. O painel detecta window.zaneDesktop e troca o
// aviso textual de "reinicie o servidor manualmente" por um botão real.
contextBridge.exposeInMainWorld("zaneDesktop", {
  restartBackend: () => ipcRenderer.invoke("zane:restart-backend"),
  openDataFolder: () => ipcRenderer.invoke("zane:open-data-folder"),
  backupNow: () => ipcRenderer.invoke("zane:backup-now"),
  installVoice: () => ipcRenderer.invoke("zane:install-voice"),
  setAutostart: (ativo) => ipcRenderer.invoke("zane:set-autostart", ativo),
  getAutostart: () => ipcRenderer.invoke("zane:get-autostart"),
  getSegundoPlano: () => ipcRenderer.invoke("zane:get-segundo-plano"),
  setSegundoPlano: (ativo) => ipcRenderer.invoke("zane:set-segundo-plano", ativo),
  aoMudarSegundoPlano: (funcao) => ipcRenderer.on("zane:segundo-plano-mudou", () => funcao()),
  // Caixa rápida (/?caixa=1)
  caixaEsconder: () => ipcRenderer.send("zane:caixa-esconder"),
  caixaMudou: () => ipcRenderer.send("zane:caixa-mudou"),
  caixaAbrirNoZane: (conversa) => ipcRenderer.send("zane:caixa-abrir-no-zane", conversa),
  aoMostrarCaixa: (funcao) => ipcRenderer.on("zane:caixa-mostrada", () => funcao()),
  // Janela completa: o que chega da caixa
  aoContinuarConversa: (funcao) => ipcRenderer.on("zane:continuar-conversa", (_e, conversa) => funcao(conversa)),
  aoMudarAlgo: (funcao) => ipcRenderer.on("zane:algo-mudou", () => funcao()),
});

// O app lê a chave de acesso do .env e a entrega ao painel antes de ele
// carregar: quem usa o desktop nunca precisa digitá-la. O processo principal
// só responde à página do próprio backend.
const chave = ipcRenderer.sendSync("zane:chave-de-acesso");
if (chave) localStorage.setItem("zane_api_key", chave);
