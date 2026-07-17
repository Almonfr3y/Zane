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
});
