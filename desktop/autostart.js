"use strict";
const fs = require("fs");
const os = require("os");
const path = require("path");

// Início automático do Zane com a sessão. No Linux é um .desktop em
// ~/.config/autostart; no Windows/macOS usa o login item do Electron.
// `opcoes` ({ platform, home, execPath, app }) existe para os testes
// nunca tocarem no ~/.config real.

function conteudoDesktop(execPath) {
  return [
    "[Desktop Entry]",
    "Type=Application",
    "Name=Zane",
    "Comment=Assistente pessoal Zane",
    `Exec="${execPath}" --hidden`,
    "Terminal=false",
    "X-GNOME-Autostart-enabled=true",
    "",
  ].join("\n");
}

function caminhoDesktop(home) {
  return path.join(home, ".config", "autostart", "zane.desktop");
}

function resolver(opcoes = {}) {
  return {
    platform: opcoes.platform || process.platform,
    home: opcoes.home || os.homedir(),
    execPath: opcoes.execPath || process.env.APPIMAGE || process.execPath,
    app: opcoes.app,
    // Em desenvolvimento (app.isPackaged === false) o Exec apontaria para o
    // electron puro, sem o app: nesse modo o início automático não é suportado.
    empacotado: opcoes.empacotado !== undefined ? Boolean(opcoes.empacotado) : opcoes.app ? opcoes.app.isPackaged !== false : true,
  };
}

// Devolve true se aplicou; false se não é suportado (modo dev), sem tocar em nada.
function ativar(ativo, opcoes) {
  const o = resolver(opcoes);
  if (!o.empacotado) {
    console.warn("[autostart] não suportado fora do app empacotado; ignorando");
    return false;
  }
  if (o.platform === "linux") {
    const arquivo = caminhoDesktop(o.home);
    if (ativo) {
      fs.mkdirSync(path.dirname(arquivo), { recursive: true });
      fs.writeFileSync(arquivo, conteudoDesktop(o.execPath));
    } else {
      fs.rmSync(arquivo, { force: true });
    }
    return true;
  }
  o.app.setLoginItemSettings({ openAtLogin: Boolean(ativo), args: ["--hidden"] });
  return true;
}

function estaAtivo(opcoes) {
  const o = resolver(opcoes);
  if (!o.empacotado) return false;
  if (o.platform === "linux") return fs.existsSync(caminhoDesktop(o.home));
  return Boolean(o.app.getLoginItemSettings().openAtLogin);
}

module.exports = { conteudoDesktop, caminhoDesktop, ativar, estaAtivo };
