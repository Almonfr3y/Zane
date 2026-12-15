"use strict";
const fs = require("fs");
const path = require("path");

// Copia o código-fonte "seed" do backend (app/) e o .env.example para a
// pasta de dados do usuário na primeira vez e, depois, só quando o app traz
// uma versão mais nova do backend. Entre reinícios da mesma versão nada é
// tocado, para preservar as mudanças de código aprovadas. Na atualização, o
// backend anterior vai inteiro para backups/backend-<versão>-<data>/.

function lerVersao(appDir) {
  try {
    const achado = /^VERSAO = "([^"]+)"/m.exec(fs.readFileSync(path.join(appDir, "main.py"), "utf8"));
    return achado ? achado[1] : null;
  } catch {
    return null;
  }
}

// Sem versão legível no backend instalado, ele é tratado como antigo.
function maisNova(candidata, atual) {
  if (!candidata) return false;
  if (!atual) return true;
  const a = candidata.split(".").map(Number);
  const b = atual.split(".").map(Number);
  for (let i = 0; i < Math.max(a.length, b.length); i++) {
    if ((a[i] || 0) !== (b[i] || 0)) return (a[i] || 0) > (b[i] || 0);
  }
  return false;
}

function copiarBackend(seedAppDir, destino) {
  fs.cpSync(seedAppDir, destino, { recursive: true, filter: (origem) => path.basename(origem) !== "__pycache__" });
}

function pastaDeBackup(backendDir, versao) {
  const data = new Date().toISOString().replace(/[-:]/g, "").slice(0, 15);
  const base = path.join(backendDir, "backups", `backend-${versao || "antigo"}-${data}`);
  let pasta = base;
  for (let i = 2; fs.existsSync(pasta); i++) pasta = `${base}-${i}`;
  return pasta;
}

function atualizarBackend({ seedAppDir, backendDir, appNovo, de, para }) {
  const appDir = path.join(backendDir, "app");
  const codeBackups = path.join(backendDir, "data", "code_backups");
  const feitas = []; // trocas já feitas, para desfazer se algo falhar
  const mover = (origem, destino) => {
    fs.renameSync(origem, destino);
    feitas.push([origem, destino]);
  };
  try {
    // A cópia, que é a parte demorada, termina antes de mexer no que está em uso.
    copiarBackend(seedAppDir, appNovo);
    const backup = pastaDeBackup(backendDir, de);
    fs.mkdirSync(backup, { recursive: true });
    const tinhaMudancas = fs.existsSync(codeBackups);
    // Reverter depois uma mudança aprovada na versão antiga poria um arquivo
    // velho no backend novo: sem os originais em data/, o Zane recusa.
    if (tinhaMudancas) mover(codeBackups, path.join(backup, "code_backups"));
    mover(appDir, path.join(backup, "app"));
    mover(appNovo, appDir);
    return { de, para, backup, tinhaMudancas };
  } catch (err) {
    console.error("[zane-desktop] atualização do backend falhou; seguindo com a versão anterior:", err.message);
    for (const [origem, destino] of feitas.reverse()) fs.renameSync(destino, origem);
    fs.rmSync(appNovo, { recursive: true, force: true });
    return { erro: err.message };
  }
}

function ensureSeeded({ seedAppDir, seedEnvExample, backendDir }) {
  const appDestDir = path.join(backendDir, "app");
  const appNovo = path.join(backendDir, "app.novo");
  const dataDir = path.join(backendDir, "data");
  const envPath = path.join(backendDir, ".env");
  let atualizacao = null;

  fs.mkdirSync(dataDir, { recursive: true });
  fs.rmSync(appNovo, { recursive: true, force: true }); // sobra de uma cópia interrompida

  if (!fs.existsSync(appDestDir)) {
    copiarBackend(seedAppDir, appNovo);
    fs.renameSync(appNovo, appDestDir);
  } else {
    const de = lerVersao(appDestDir);
    const para = lerVersao(seedAppDir);
    if (maisNova(para, de)) atualizacao = atualizarBackend({ seedAppDir, backendDir, appNovo, de, para });
  }

  if (!fs.existsSync(envPath) && fs.existsSync(seedEnvExample)) {
    fs.copyFileSync(seedEnvExample, envPath);
  }

  return { appDestDir, dataDir, envPath, atualizacao };
}

module.exports = { ensureSeeded, maisNova };
