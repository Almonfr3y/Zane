# Licenciamento, autenticação e limite de uso

O Zane foi pensado para rodar como instância própria de cada usuário: seus dados e sua chave da Anthropic ficam só na máquina dele. Por isso a API é protegida por chave de acesso e limite de uso.

**Licença (desligada)** — o Zane é livre para todos e não exige licença. O mecanismo continua no código para o futuro: com `ZANE_EXIGIR_LICENCA=1` no `.env`, a API passa a exigir uma `LICENSE_KEY` válida. A chave é um pequeno JSON (titular, data de emissão e validade opcional) assinado com **Ed25519**. O Zane guarda só a chave pública (`app/licensing.py`) e verifica a assinatura **offline, a cada requisição**, então uma licença com validade expira na hora certa, mesmo com o servidor ligado há dias. Sem licença válida, a API responde `402` em tudo, exceto `/health` e `/license-status`.

O projeto é open source ([MIT](LICENSE)): o `.env.example` traz, comentada, uma licença padrão sem validade. O mecanismo fica como implementação de referência de licenciamento offline, coberto pelos testes em `tests/test_licensing.py`.

**Aviso de expiração** — quando faltam `LICENSE_WARNING_DAYS` dias (padrão 7) para uma licença com validade vencer, o Zane avisa no log de inicialização, em `/license-status` (campos `dias_restantes` e `aviso_expiracao`), em `/diagnostics` e com destaque no painel (barra superior e aba "Uso").

**Autenticação local** — toda requisição (exceto `/health`) exige o header `X-API-Key` com o valor de `API_KEY` do `.env`. Sem isso, qualquer dispositivo na mesma rede poderia acessar as configurações e a memória de outra pessoa.

**Limite de uso (rate limiting)** — `RATE_LIMIT_PER_MINUTE` (padrão 60) limita as requisições por IP de origem, por minuto, contra força bruta na API key e sobrecarga. Passou do limite, a resposta é `429`.

```bash
curl http://localhost:8000/license-status   # não exige API key
```

## Ações no computador

O modelo só escolhe a ação e copia os nomes. O código confere antes de agir:

- **O nome precisa estar na sua mensagem**, ou ser o número de um item da última
  lista. Assim, um texto da Wikipédia ou o nome de um arquivo não dispara nada sozinho.
- **Pergunta não vira ação**: "como instalar o GIMP?" recebe uma explicação.
- **Só a pasta pessoal**, com os links já resolvidos e sem pastas ocultas.
- **Nenhum comando de terminal**: os programas são chamados com argumentos separados.
- **Instalar sempre pede confirmação**, e por voz ela é feita no painel. A senha é
  pedida pela janela do sistema (`pkexec`): o Zane não a vê nem a guarda.
- **Programas abertos pelo Zane não recebem** as senhas e chaves do `.env`.
- **Nomes de arquivos ficam no PC**: vão para o banco local, mas não para o
  histórico enviado ao motor de IA, nem para a memória ou o cache. O que você
  escreve no pedido vai ao motor escolhido, como em qualquer mensagem.
