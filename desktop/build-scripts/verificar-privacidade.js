"use strict";
// Impede que dados pessoais de quem gera o pacote acabem nos instaladores.
// Usado pelo afterPack.js: qualquer problema interrompe o build.
const fs = require("fs");
const path = require("path");

const SUFIXO_NOREPLY = "@users.noreply.github.com";
const EXTENSOES_PROIBIDAS = [".db", ".sqlite", ".sqlite3", ".log", ".jsonl"];
const CHAVES_SECRETAS = /^[ \t]*([A-Z_]*(?:API_KEY|SECRET|SENHA|TOKEN)[A-Z_]*)[ \t]*=[ \t]*(\S+)/gm;

// .env, bancos (e os -wal/-shm do SQLite), logs e registros de conversa.
function nomeProibido(caminho) {
  const nome = caminho.split(/[\\/]/).pop().toLowerCase();
  if (nome === ".env.example") return false;
  if (nome === ".env" || nome.startsWith(".env.")) return true;
  const base = nome.replace(/-(wal|shm|journal)$/, "");
  return EXTENSOES_PROIBIDAS.some((ext) => base.endsWith(ext));
}

function listarArquivos(raiz) {
  return fs.readdirSync(raiz, { withFileTypes: true }).flatMap((item) => {
    const caminho = path.join(raiz, item.name);
    return item.isDirectory() ? listarArquivos(caminho) : [caminho];
  });
}

// Nomes das chaves secretas preenchidas (nunca o valor, para não ir ao log).
function segredosPreenchidos(textoEnv) {
  return [...textoEnv.matchAll(CHAVES_SECRETAS)].map((m) => m[1]);
}

// O e-mail do autor e o do mantenedor vão nos metadados do .deb e no app.asar.
function emailsPessoais(pacote) {
  const textos = [pacote.author, pacote.build?.linux?.maintainer].map((v) => JSON.stringify(v ?? ""));
  const emails = textos.flatMap((t) => t.match(/[^\s<>"]+@[^\s<>"]+/g) ?? []);
  return emails.filter((e) => !e.endsWith(SUFIXO_NOREPLY));
}

function verificarPrivacidade({ pastaSeed, arquivosAsar, pacote }) {
  const problemas = [];
  for (const arquivo of [...listarArquivos(pastaSeed), ...arquivosAsar]) {
    if (nomeProibido(arquivo)) problemas.push(`arquivo que não pode ser distribuído: ${arquivo}`);
  }
  const exemplo = path.join(pastaSeed, ".env.example");
  if (fs.existsSync(exemplo)) {
    for (const chave of segredosPreenchidos(fs.readFileSync(exemplo, "utf8"))) {
      problemas.push(`${chave} está preenchida no .env.example`);
    }
  }
  if (emailsPessoais(pacote).length) {
    problemas.push(`package.json tem e-mail pessoal: use o endereço ${SUFIXO_NOREPLY}`);
  }
  if (problemas.length) {
    throw new Error(`[privacidade] Pacote recusado:\n  ${problemas.join("\n  ")}`);
  }
}

module.exports = { nomeProibido, segredosPreenchidos, emailsPessoais, verificarPrivacidade };
