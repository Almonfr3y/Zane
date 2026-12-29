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

// Um aviso por mudança (adicionado, remarcado, cancelado), só do que aconteceu com
// o app aberto. `jaAvisados` é um Set que guarda o que já foi mostrado.
const TITULOS_CONVITE = {
  adicionado: "Adicionei à agenda",
  remarcado: "Reunião remarcada na agenda",
  cancelado: "Reunião cancelada, tirei da agenda",
};

function avisosDeConvites(convites, jaAvisados, iniciadoEm) {
  if (!Array.isArray(convites)) return [];
  const avisos = [];
  for (const c of convites) {
    const chave = `${c.id}|${c.atualizado_em}`;
    const quando = emUtc(c.atualizado_em);
    if (!TITULOS_CONVITE[c.situacao] || jaAvisados.has(chave) || quando === null || quando <= iniciadoEm) continue;
    jaAvisados.add(chave);
    avisos.push({ title: TITULOS_CONVITE[c.situacao], body: c.descricao });
  }
  return avisos;
}

// Lembretes vencidos. Diferente dos convites, os que venceram com o app fechado também
// avisam. `jaAvisados` evita repetir se a confirmação ao backend falhar; adiar muda a chave.
const MAX_AVISOS_SEPARADOS = 3;

function avisosDeLembretes(lembretes, jaAvisados) {
  if (!Array.isArray(lembretes)) return [];
  const novos = lembretes.filter((l) => !jaAvisados.has(`${l.id}|${l.quando}`));
  novos.forEach((l) => jaAvisados.add(`${l.id}|${l.quando}`));
  if (novos.length > MAX_AVISOS_SEPARADOS) {
    return [{ title: `${novos.length} lembretes`, body: novos.map((l) => `• ${l.texto}`).join("\n") }];
  }
  return novos.map((l) => ({ title: "Lembrete", body: l.texto }));
}

function avisosDeCompromissos(compromissos, jaAvisados) {
  if (!Array.isArray(compromissos)) return [];
  const novos = compromissos.filter((c) => !jaAvisados.has(`${c.id}|${c.inicio}`));
  novos.forEach((c) => jaAvisados.add(`${c.id}|${c.inicio}`));
  return novos.map((c) => ({ title: `Compromisso em ${c.minutos} min`, body: c.texto }));
}

// Uma notificação só de manhã: e-mails, compromissos e tarefas de hoje.
function textoDoResumo(resumo, agenda, lembretes, agora = new Date()) {
  const conta = (n, um, varios) => `${n} ${n === 1 ? um : varios}`;
  const partes = [];
  if (resumo.status !== "erro") partes.push(conta(Array.isArray(resumo.itens) ? resumo.itens.length : 0, "e-mail", "e-mails"));
  if (agenda && agenda.conectada && !agenda.erro && Array.isArray(agenda.eventos)) {
    partes.push(conta(agenda.eventos.length, "compromisso", "compromissos"));
  }
  const fimDoDia = new Date(agora);
  fimDoDia.setHours(24, 0, 0, 0);
  const deHoje = Array.isArray(lembretes) ? lembretes.filter((l) => l.quando && new Date(l.quando) < fimDoDia).length : 0;
  if (deHoje) partes.push(conta(deHoje, "tarefa", "tarefas"));
  const erro = resumo.status === "erro" ? `O resumo de e-mails falhou: ${resumo.erro || "erro desconhecido"}` : "";
  return { title: "Resumo da manhã", body: [erro, partes.length ? `Hoje: ${partes.join(", ")}` : ""].filter(Boolean).join("\n") };
}

module.exports = { avisosDeCompromissos, textoDoResumo, avisosDeConvites, avisosDeLembretes, deveNotificar, lerApiKey, ehPaginaDoPainel };
