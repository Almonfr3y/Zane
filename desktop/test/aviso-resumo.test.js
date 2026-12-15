"use strict";
const test = require("node:test");
const assert = require("node:assert");
const fs = require("fs");
const os = require("os");
const path = require("path");
const { deveNotificar, lerApiKey, ehPaginaDoPainel } = require("../aviso-resumo");

const inicio = new Date("2026-12-10T10:00:00Z");

test("deveNotificar: nulo ou vazio", () => {
  assert.strictEqual(deveNotificar(null, null, inicio), false);
  assert.strictEqual(deveNotificar({}, null, inicio), false);
});

test("deveNotificar: mesmo id ja notificado", () => {
  assert.strictEqual(deveNotificar({ id: 3, criado_em: "2026-12-10T11:00:00" }, 3, inicio), false);
});

test("deveNotificar: resumo anterior ao inicio do app", () => {
  assert.strictEqual(deveNotificar({ id: 3, criado_em: "2026-12-10T09:00:00" }, null, inicio), false);
});

test("deveNotificar: resumo novo (criado_em naive e UTC)", () => {
  assert.strictEqual(deveNotificar({ id: 4, criado_em: "2026-12-10T10:30:00" }, 3, inicio), true);
  assert.strictEqual(deveNotificar({ id: 4, criado_em: "2026-12-10T10:30:00+00:00" }, null, inicio), true);
});

test("lerApiKey com e sem a linha", () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "zane-env-"));
  const env = path.join(dir, ".env");
  fs.writeFileSync(env, "FOO=1\nAPI_KEY=abc123\nBAR=2\n");
  assert.strictEqual(lerApiKey(env), "abc123");
  fs.writeFileSync(env, 'API_KEY="com aspas"\n');
  assert.strictEqual(lerApiKey(env), "com aspas");
  fs.writeFileSync(env, "FOO=1\n");
  assert.strictEqual(lerApiKey(env), null);
  assert.strictEqual(lerApiKey(path.join(dir, "nao-existe")), null);
  fs.rmSync(dir, { recursive: true });
});

test("ehPaginaDoPainel: só a origem exata do backend", () => {
  assert.ok(ehPaginaDoPainel("http://127.0.0.1:8756/", 8756));
  assert.ok(ehPaginaDoPainel("http://127.0.0.1:8756/#resumo", 8756));
  for (const url of ["http://127.0.0.1:9999/", "https://exemplo.com/", "http://127.0.0.1:8756.exemplo.com/", "about:blank", ""]) {
    assert.ok(!ehPaginaDoPainel(url, 8756), url);
  }
  assert.ok(!ehPaginaDoPainel("http://127.0.0.1/", undefined));
});
