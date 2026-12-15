"use strict";
const test = require("node:test");
const assert = require("node:assert");
const fs = require("fs");
const os = require("os");
const path = require("path");
const {
  nomeProibido,
  segredosPreenchidos,
  emailsPessoais,
  verificarPrivacidade,
} = require("../build-scripts/verificar-privacidade");
const pacoteReal = require("../package.json");

function criarSeed(t, arquivos) {
  const pasta = fs.mkdtempSync(path.join(os.tmpdir(), "zane-privacidade-"));
  t.after(() => fs.rmSync(pasta, { recursive: true, force: true }));
  for (const [nome, texto] of Object.entries(arquivos)) {
    fs.mkdirSync(path.dirname(path.join(pasta, nome)), { recursive: true });
    fs.writeFileSync(path.join(pasta, nome), texto);
  }
  return pasta;
}

test("o package.json do projeto só tem e-mail noreply", () => {
  assert.deepStrictEqual(emailsPessoais(pacoteReal), []);
});

test("o .env.example do projeto não tem segredo preenchido", () => {
  const texto = fs.readFileSync(path.join(__dirname, "..", "..", ".env.example"), "utf8");
  assert.deepStrictEqual(segredosPreenchidos(texto), []);
});

test("e-mail pessoal no autor ou no mantenedor é apontado", () => {
  const pacote = { author: { email: "a@exemplo.com" }, build: { linux: { maintainer: "B <b@exemplo.com>" } } };
  assert.deepStrictEqual(emailsPessoais(pacote), ["a@exemplo.com", "b@exemplo.com"]);
});

test("reconhece .env, bancos, logs e registros, mas não código", () => {
  for (const nome of [".env", "app/.env.local", "data/zane.db", "zane.db-wal", "chroma.sqlite3", "a\\zane.log", "treino.jsonl"]) {
    assert.ok(nomeProibido(nome), nome);
  }
  for (const nome of [".env.example", "app/database.py", "app/env_arquivo.py", "00001-x.sqlite.sql"]) {
    assert.ok(!nomeProibido(nome), nome);
  }
});

test("pacote limpo passa", (t) => {
  const pastaSeed = criarSeed(t, { "app/main.py": "", ".env.example": "API_KEY=\n" });
  verificarPrivacidade({ pastaSeed, arquivosAsar: ["/main.js"], pacote: pacoteReal });
});

test("recusa o pacote e não mostra o valor do segredo", (t) => {
  const pastaSeed = criarSeed(t, { "app/data/zane.db": "", ".env.example": "GMAIL_SENHA_APP=valor-secreto\n" });
  assert.throws(
    () => verificarPrivacidade({ pastaSeed, arquivosAsar: ["/.env"], pacote: pacoteReal }),
    (erro) =>
      /zane\.db/.test(erro.message) &&
      /\/\.env/.test(erro.message) &&
      /GMAIL_SENHA_APP/.test(erro.message) &&
      !erro.message.includes("valor-secreto")
  );
});
