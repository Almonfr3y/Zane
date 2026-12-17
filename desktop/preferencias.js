"use strict";
const fs = require("fs");
const path = require("path");

// Preferências do app desktop (não do backend), em <userData>/preferencias.json.
// segundoPlano: ao fechar a janela, o Zane continua rodando na bandeja
// (e avisa do resumo da manhã). Desligado, fechar a janela encerra o Zane.

const PADRAO = Object.freeze({ segundoPlano: true });

function arquivo(dir) {
  return path.join(dir, "preferencias.json");
}

function ler(dir) {
  try {
    const dados = JSON.parse(fs.readFileSync(arquivo(dir), "utf8"));
    return {
      segundoPlano: typeof dados.segundoPlano === "boolean" ? dados.segundoPlano : PADRAO.segundoPlano,
    };
  } catch {
    return { ...PADRAO };
  }
}

function gravar(dir, prefs) {
  fs.mkdirSync(dir, { recursive: true });
  fs.writeFileSync(arquivo(dir), JSON.stringify({ segundoPlano: Boolean(prefs.segundoPlano) }, null, 2));
}

function fecharEsconde({ trayOk, saindo, segundoPlano }) {
  return Boolean(trayOk && !saindo && segundoPlano);
}

function comecarEscondido({ hidden, trayOk, segundoPlano }) {
  return Boolean(hidden && trayOk && segundoPlano);
}

// Itens do menu do ícone da bandeja (Menu.buildFromTemplate).
function menuBandeja(segundoPlano, { abrir, alternar, sair }) {
  return [
    { label: "Abrir", click: abrir },
    { label: "Rodar em segundo plano", type: "checkbox", checked: Boolean(segundoPlano), click: alternar },
    { type: "separator" },
    { label: "Sair", click: sair },
  ];
}

module.exports = { ler, gravar, fecharEsconde, comecarEscondido, menuBandeja };
