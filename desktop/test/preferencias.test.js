"use strict";
const test = require("node:test");
const assert = require("node:assert");
const fs = require("fs");
const os = require("os");
const path = require("path");
const { ler, gravar, fecharEsconde, comecarEscondido, menuBandeja } = require("../preferencias");

function pastaTemp() {
  return fs.mkdtempSync(path.join(os.tmpdir(), "zane-pref-"));
}

test("sem arquivo, segundo plano vem ligado (comportamento de antes)", () => {
  assert.deepStrictEqual(ler(pastaTemp()), { segundoPlano: true });
});

test("gravar e ler guardam a escolha", () => {
  const dir = pastaTemp();
  gravar(dir, { segundoPlano: false });
  assert.deepStrictEqual(ler(dir), { segundoPlano: false });
  gravar(dir, { segundoPlano: true });
  assert.deepStrictEqual(ler(dir), { segundoPlano: true });
});

test("gravar cria a pasta se ela não existe", () => {
  const dir = path.join(pastaTemp(), "nova", "pasta");
  gravar(dir, { segundoPlano: false });
  assert.deepStrictEqual(ler(dir), { segundoPlano: false });
});

test("arquivo corrompido ou com tipo errado volta ao padrão", () => {
  const dir = pastaTemp();
  fs.writeFileSync(path.join(dir, "preferencias.json"), "{isto não é json");
  assert.deepStrictEqual(ler(dir), { segundoPlano: true });
  fs.writeFileSync(path.join(dir, "preferencias.json"), JSON.stringify({ segundoPlano: "não" }));
  assert.deepStrictEqual(ler(dir), { segundoPlano: true });
});

test("fechar a janela só esconde com bandeja, segundo plano ligado e sem estar saindo", () => {
  assert.strictEqual(fecharEsconde({ trayOk: true, saindo: false, segundoPlano: true }), true);
  assert.strictEqual(fecharEsconde({ trayOk: true, saindo: false, segundoPlano: false }), false);
  assert.strictEqual(fecharEsconde({ trayOk: false, saindo: false, segundoPlano: true }), false);
  assert.strictEqual(fecharEsconde({ trayOk: true, saindo: true, segundoPlano: true }), false);
});

test("com segundo plano desligado o --hidden do início automático abre a janela", () => {
  assert.strictEqual(comecarEscondido({ hidden: true, trayOk: true, segundoPlano: true }), true);
  assert.strictEqual(comecarEscondido({ hidden: true, trayOk: true, segundoPlano: false }), false);
  assert.strictEqual(comecarEscondido({ hidden: true, trayOk: false, segundoPlano: true }), false);
  assert.strictEqual(comecarEscondido({ hidden: false, trayOk: true, segundoPlano: true }), false);
});

test("menu da bandeja traz a opção de segundo plano marcada conforme a escolha", () => {
  const acoes = { abrir() {}, alternar() {}, sair() {} };
  const ligado = menuBandeja(true, acoes);
  assert.deepStrictEqual(ligado.map((i) => i.label || i.type), ["Abrir", "Rodar em segundo plano", "separator", "Sair"]);
  const opcao = ligado[1];
  assert.strictEqual(opcao.type, "checkbox");
  assert.strictEqual(opcao.checked, true);
  assert.strictEqual(opcao.click, acoes.alternar);
  assert.strictEqual(menuBandeja(false, acoes)[1].checked, false);
});
