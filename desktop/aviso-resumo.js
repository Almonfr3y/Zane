"use strict";
const fs = require("fs");

// O backend grava criado_em como UTC "ingênuo" (sem sufixo de fuso).
function emUtc(texto) {
  if (typeof texto !== "string" || !texto) return null;
  const temFuso = /(Z|[+-]\d{2}:?\d{2})$/.test(texto);
  const d = new Date(temFuso ? texto : `${texto}Z`);
  return Number.isNaN(d.getTime()) ? null : d;
}

function deveNotificar(resumo, ultimoNotificadoId, iniciadoEm) {
  if (!resumo || resumo.id === undefined || resumo.id === null) return false;
  if (resumo.id === ultimoNotificadoId) return false;
  const criado = emUtc(resumo.criado_em);
  return criado !== null && criado > iniciadoEm;
}

function lerApiKey(envPath) {
  let texto;
  try {
    texto = fs.readFileSync(envPath, "utf8");
  } catch {
    return null;
  }
  for (const linha of texto.split(/\r?\n/)) {
    const m = linha.match(/^\s*API_KEY\s*=\s*(.*?)\s*$/);
    if (m) {
      const v = m[1].replace(/^(["'])(.*)\1$/, "$2");
      return v || null;
    }
  }
  return null;
}

// A chave só vai para a janela que mostra o painel deste backend.
function ehPaginaDoPainel(url, port) {
  if (!port) return false;
  try {
    return new URL(url).origin === `http://127.0.0.1:${port}`;
  } catch {
    return false;
  }
}

module.exports = { deveNotificar, lerApiKey, ehPaginaDoPainel };
