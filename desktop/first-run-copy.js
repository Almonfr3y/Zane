"use strict";
const fs = require("fs");
const path = require("path");

// Copia o código-fonte "seed" do backend (app/) e o .env.example para a
// pasta de dados do usuário, SÓ NA PRIMEIRA VEZ. Isso preserva qualquer
// auto-modificação de código aprovada pelo cliente entre reinícios e
// atualizações do instalador - nunca sobrescrevemos app/ automaticamente.
function ensureSeeded({ seedAppDir, seedEnvExample, backendDir }) {
  const appDestDir = path.join(backendDir, "app");
  const dataDir = path.join(backendDir, "data");
  const envPath = path.join(backendDir, ".env");

  fs.mkdirSync(backendDir, { recursive: true });
  fs.mkdirSync(dataDir, { recursive: true });

  if (!fs.existsSync(appDestDir)) {
    fs.cpSync(seedAppDir, appDestDir, { recursive: true });
  }

  if (!fs.existsSync(envPath) && fs.existsSync(seedEnvExample)) {
    fs.copyFileSync(seedEnvExample, envPath);
  }

  return { appDestDir, dataDir, envPath };
}

module.exports = { ensureSeeded };
