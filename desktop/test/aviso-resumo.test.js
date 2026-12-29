"use strict";
const test = require("node:test");
const assert = require("node:assert");
const fs = require("fs");
const os = require("os");
const path = require("path");
const { avisosDeCompromissos, textoDoResumo, avisosDeConvites, avisosDeLembretes, deveNotificar, lerApiKey, ehPaginaDoPainel } = require("../aviso-resumo");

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

test("avisosDeConvites: só o que é novo, uma vez por mudança", () => {
  const avisados = new Set();
  const c = { id: 1, situacao: "adicionado", atualizado_em: "2026-12-10T11:00:00", descricao: "Projeto — quinta" };
  const antigo = { ...c, id: 2, atualizado_em: "2026-12-10T09:00:00" };
  const fora = { ...c, id: 3, situacao: "nao_adicionado" };
  const desfeito = { ...c, id: 4, situacao: "desfeito" };
  assert.deepStrictEqual(avisosDeConvites([c, antigo, fora, desfeito], avisados, inicio), [
    { title: "Adicionei à agenda", body: "Projeto — quinta" },
  ]);
  assert.deepStrictEqual(avisosDeConvites([c], avisados, inicio), []);
  const remarcado = { ...c, situacao: "remarcado", atualizado_em: "2026-12-10T12:00:00" };
  assert.strictEqual(avisosDeConvites([remarcado], avisados, inicio).length, 1);
});

test("avisosDeConvites: backend fora do ar ou versão antiga", () => {
  assert.deepStrictEqual(avisosDeConvites(null, new Set(), inicio), []);
  assert.deepStrictEqual(avisosDeConvites({ detail: "Not Found" }, new Set(), inicio), []);
});

test("avisosDeLembretes: avisa uma vez, e de novo se foi adiado", () => {
  const vistos = new Set();
  const l = { id: 1, texto: "pagar a luz", quando: "2026-12-16T10:00:00-03:00" };
  assert.deepStrictEqual(avisosDeLembretes([l], vistos), [{ title: "Lembrete", body: "pagar a luz" }]);
  assert.deepStrictEqual(avisosDeLembretes([l], vistos), []);
  assert.strictEqual(avisosDeLembretes([{ ...l, quando: "2026-12-16T11:00:00-03:00" }], vistos).length, 1);
  assert.deepStrictEqual(avisosDeLembretes(null, vistos), []);
});

test("avisosDeLembretes: muitos de uma vez viram um aviso so", () => {
  const muitos = [1, 2, 3, 4].map((id) => ({ id, texto: `t${id}`, quando: "x" }));
  const avisos = avisosDeLembretes(muitos, new Set());
  assert.strictEqual(avisos.length, 1);
  assert.match(avisos[0].title, /4 lembretes/);
});

test("avisosDeCompromissos: uma vez por horario", () => {
  const vistos = new Set();
  const c = { id: "a", inicio: "2026-12-16T15:00:00-03:00", minutos: 10, texto: "Dentista, às 15:00" };
  assert.deepStrictEqual(avisosDeCompromissos([c], vistos), [{ title: "Compromisso em 10 min", body: "Dentista, às 15:00" }]);
  assert.deepStrictEqual(avisosDeCompromissos([c], vistos), []);
  assert.strictEqual(avisosDeCompromissos([{ ...c, inicio: "2026-12-16T16:00:00-03:00" }], vistos).length, 1);
  assert.deepStrictEqual(avisosDeCompromissos(null, vistos), []);
});

test("textoDoResumo: junta e-mails, compromissos e tarefas de hoje", () => {
  const agora = new Date(2026, 11, 16, 6, 0);
  const tarefas = [{ quando: new Date(2026, 11, 16, 18).toISOString() }, { quando: new Date(2026, 11, 17, 9).toISOString() }, { quando: null }];
  const agenda = { conectada: true, erro: null, eventos: [{}, {}] };
  assert.strictEqual(textoDoResumo({ status: "ok", itens: [{}] }, agenda, tarefas, agora).body, "Hoje: 1 e-mail, 2 compromissos, 1 tarefa");
  assert.strictEqual(textoDoResumo({ status: "ok", itens: [] }, null, null, agora).body, "Hoje: 0 e-mails");
  assert.match(textoDoResumo({ status: "erro", erro: "sem rede" }, agenda, [], agora).body, /falhou: sem rede\nHoje: 2 compromissos/);
});
