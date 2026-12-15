"use strict";
const test = require("node:test");
const assert = require("node:assert");
const fs = require("fs");
const os = require("os");
const path = require("path");
const { ensureSeeded, maisNova } = require("../first-run-copy");

function escrever(arquivo, texto) {
  fs.mkdirSync(path.dirname(arquivo), { recursive: true });
  fs.writeFileSync(arquivo, texto);
}

// versaoInstalada: undefined = instalação nova; null = main.py sem VERSAO.
function cenario({ nova = "1.3.0", versaoInstalada } = {}) {
  const raiz = fs.mkdtempSync(path.join(os.tmpdir(), "zane-seed-"));
  const c = {
    seedAppDir: path.join(raiz, "seed", "app"),
    seedEnvExample: path.join(raiz, "seed", ".env.example"),
    backendDir: path.join(raiz, "ZaneBackend"),
  };
  escrever(path.join(c.seedAppDir, "main.py"), `VERSAO = "${nova}"\n`);
  escrever(path.join(c.seedAppDir, "novo.py"), "x = 1\n");
  escrever(path.join(c.seedAppDir, "__pycache__", "main.pyc"), "lixo");
  escrever(c.seedEnvExample, "API_KEY=\n");
  if (versaoInstalada !== undefined) {
    escrever(path.join(c.backendDir, "app", "main.py"), versaoInstalada ? `VERSAO = "${versaoInstalada}"\n` : "app = 1\n");
    escrever(path.join(c.backendDir, "app", "antigo.py"), "minha mudança\n");
    escrever(path.join(c.backendDir, "data", "zane.db"), "banco");
    escrever(path.join(c.backendDir, ".env"), "API_KEY=abc\n");
  }
  return c;
}

const ler = (c, ...p) => fs.readFileSync(path.join(c.backendDir, ...p), "utf8");
const existe = (c, ...p) => fs.existsSync(path.join(c.backendDir, ...p));

test("instalação nova copia o backend e o .env, sem falar em atualização", () => {
  const c = cenario();
  assert.strictEqual(ensureSeeded(c).atualizacao, null);
  assert.match(ler(c, "app", "main.py"), /1\.3\.0/);
  assert.strictEqual(ler(c, ".env"), "API_KEY=\n");
  assert.ok(!existe(c, "app", "__pycache__"));
  assert.ok(!existe(c, "backups"));
});

test("mesma versão não toca no backend (preserva as mudanças aprovadas)", () => {
  const c = cenario({ versaoInstalada: "1.3.0" });
  assert.strictEqual(ensureSeeded(c).atualizacao, null);
  assert.ok(existe(c, "app", "antigo.py"));
  assert.ok(!existe(c, "app", "novo.py"));
});

test("app mais antigo que o backend instalado não faz downgrade", () => {
  const c = cenario({ nova: "1.2.0", versaoInstalada: "1.10.0" });
  assert.strictEqual(ensureSeeded(c).atualizacao, null);
  assert.match(ler(c, "app", "main.py"), /1\.10\.0/);
});

for (const instalada of ["1.2.0", null]) {
  test(`versão nova troca o backend e guarda o antigo (instalada: ${instalada})`, () => {
    const c = cenario({ versaoInstalada: instalada });
    const { atualizacao } = ensureSeeded(c);
    assert.strictEqual(atualizacao.de, instalada);
    assert.strictEqual(atualizacao.para, "1.3.0");
    assert.strictEqual(atualizacao.tinhaMudancas, false);
    assert.match(ler(c, "app", "main.py"), /1\.3\.0/);
    assert.ok(existe(c, "app", "novo.py"));
    assert.ok(!existe(c, "app", "antigo.py"));
    assert.strictEqual(fs.readFileSync(path.join(atualizacao.backup, "app", "antigo.py"), "utf8"), "minha mudança\n");
    assert.strictEqual(ler(c, "data", "zane.db"), "banco");
    assert.strictEqual(ler(c, ".env"), "API_KEY=abc\n");
    assert.strictEqual(ensureSeeded(c).atualizacao, null);
  });
}

test("mudanças aprovadas: code_backups sai de data/ para não dar para reverter sobre a versão nova", () => {
  const c = cenario({ versaoInstalada: "1.2.0" });
  escrever(path.join(c.backendDir, "data", "code_backups", "1_main.py.bak"), "original");
  const { atualizacao } = ensureSeeded(c);
  assert.strictEqual(atualizacao.tinhaMudancas, true);
  assert.ok(!existe(c, "data", "code_backups"));
  assert.ok(fs.existsSync(path.join(atualizacao.backup, "code_backups", "1_main.py.bak")));
});

test("falha no meio da troca volta tudo como estava", (t) => {
  const c = cenario({ versaoInstalada: "1.2.0" });
  escrever(path.join(c.backendDir, "data", "code_backups", "1_main.py.bak"), "original");
  const renomear = fs.renameSync;
  t.mock.method(fs, "renameSync", (de, para) => {
    if (de.endsWith("app.novo")) throw new Error("disco cheio");
    return renomear(de, para);
  });
  t.mock.method(console, "error", () => {});
  const { atualizacao } = ensureSeeded(c);
  assert.deepStrictEqual(atualizacao, { erro: "disco cheio" });
  assert.match(ler(c, "app", "main.py"), /1\.2\.0/);
  assert.ok(existe(c, "app", "antigo.py"));
  assert.ok(existe(c, "data", "code_backups", "1_main.py.bak"));
  assert.ok(!existe(c, "app.novo"));
});

test("queda de energia entre as trocas: sem app/, o próximo boot instala a versão nova", () => {
  const c = cenario({ versaoInstalada: "1.2.0" });
  fs.rmSync(path.join(c.backendDir, "app"), { recursive: true });
  escrever(path.join(c.backendDir, "app.novo", "pela-metade.py"), "x");
  ensureSeeded(c);
  assert.ok(existe(c, "app", "novo.py"));
  assert.ok(!existe(c, "app.novo"));
});

test("maisNova compara número a número", () => {
  assert.ok(maisNova("1.10.0", "1.9.9"));
  assert.ok(maisNova("1.3.0", null));
  assert.ok(!maisNova("1.3.0", "1.3.0"));
  assert.ok(!maisNova("1.2.9", "1.3.0"));
  assert.ok(!maisNova(null, "1.3.0"));
});
