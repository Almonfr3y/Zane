# Caixa rápida (Super+Shift+Z): design

Data: 30/12/2026. Estado: aprovado pelo Miguel. Branch: `feat/caixa-rapida`.

## Por quê

O Super+Z abre a janela completa e tira a pessoa do que está fazendo. A caixa
rápida aparece por cima do workspace atual, para perguntar ou marcar algo e voltar.

## O que faz

- Super+Shift+Z mostra ou esconde, com o cursor no texto. Esc esconde, e clicar na
  parte vazia logo abaixo do cartão também.
- Começa só com o campo e cresce com a resposta, até um limite, e aí rola.
- Faz o mesmo que o chat, com os mesmos cartões de confirmação e de e-mail.
- Fechada enquanto o Zane pensa, a resposta estará lá ao reabrir.
- Depois de 10 minutos parada, começa outra conversa.
- "Abrir no Zane" leva a conversa para a janela completa, sem apagar a de lá.
- Com o Zane fechado, o atalho o inicia e mostra só a caixa.

## Caminhos

| Caminho | Por que sim ou não |
|---|---|
| **Segunda janela do app, com o painel em modo compacto (escolhido)** | já carregada, aparece na hora e reaproveita os cartões |
| Página nova só para a caixa | duplicaria cartões, textos e regras de confirmação |
| Programa separado (GTK/Quickshell) | outra linguagem e outra chave de acesso para guardar |

## Como

- `/?caixa=1` é o mesmo `index.html`, com a classe `caixa` no `<html>`.
- `desktop/caixa.js` cuida da janela e de um soquete local
  (`$XDG_RUNTIME_DIR/zane-caixa.sock`, só do usuário), que aceita apenas `alternar`.
- O atalho escreve no soquete; sem ele, chama o app com `--caixa`.
- A janela tem tamanho fixo e fundo transparente; só o cartão cresce. No teste, o
  Hyprland ignorou ou recentralizou a janela redimensionada, e o campo saía do lugar.
- Posição e "por cima de tudo" vêm de uma regra do Hyprland; fora dele, a janela
  usa o que o sistema permitir.
- Sem a chave de acesso, a caixa abre a janela completa. Com o Ollama parado ela
  continua: lembretes funcionam, e a pergunta recebe a mensagem de erro do chat.

## Fora do escopo

Voz na caixa, atalho configurável dentro do Zane, registro do atalho em outros
sistemas e fechar ao clicar em outra janela.

## Testes

Soquete, argumentos, altura e modo compacto automáticos; o app de verdade em
perfil isolado; e o atalho com o Miguel, depois de instalar a versão nova.
