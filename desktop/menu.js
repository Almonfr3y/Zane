"use strict";
const { Menu, dialog, shell } = require("electron");
const { backupNow, restoreFromZip } = require("./backup-manager");

function buildMenu({ backend, backendDir, mainWindow }) {
  const template = [
    {
      label: "Zane",
      submenu: [
        {
          label: "Fazer backup agora",
          click: async () => {
            try {
              const result = await backupNow(backendDir);
              dialog.showMessageBox(mainWindow(), {
                message: `Backup salvo em:\n${result.path}`,
              });
            } catch (err) {
              dialog.showErrorBox("Falha no backup", err.message);
            }
          },
        },
        {
          label: "Restaurar backup…",
          click: async () => {
            const win = mainWindow();
            const { canceled, filePaths } = await dialog.showOpenDialog(win, {
              filters: [{ name: "Backup do Zane", extensions: ["zip"] }],
              properties: ["openFile"],
            });
            if (canceled || !filePaths[0]) return;

            const confirm = await dialog.showMessageBox(win, {
              type: "warning",
              buttons: ["Cancelar", "Restaurar"],
              defaultId: 0,
              cancelId: 0,
              message:
                "Isso vai SOBRESCREVER o banco de dados e a memória atuais do Zane " +
                `com o conteúdo de:\n${filePaths[0]}`,
            });
            if (confirm.response !== 1) return;

            try {
              await backend.shutdown();
              await restoreFromZip(backendDir, filePaths[0]);
              await backend.restart();
              if (win) win.reload();
              dialog.showMessageBox(win, { message: "Restauração concluída." });
            } catch (err) {
              dialog.showErrorBox("Falha ao restaurar", err.message);
            }
          },
        },
        { type: "separator" },
        {
          label: "Reiniciar backend",
          click: async () => {
            const win = mainWindow();
            try {
              await backend.restart();
              if (win) win.reload();
            } catch (err) {
              dialog.showErrorBox("Falha ao reiniciar o backend", err.message);
            }
          },
        },
        {
          label: "Abrir pasta de dados",
          click: () => shell.openPath(backendDir),
        },
        { type: "separator" },
        { role: "quit", label: "Sair" },
      ],
    },
    { role: "editMenu", label: "Editar" },
    { role: "viewMenu", label: "Ver" },
    { role: "windowMenu", label: "Janela" },
  ];

  Menu.setApplicationMenu(Menu.buildFromTemplate(template));
}

module.exports = { buildMenu };
