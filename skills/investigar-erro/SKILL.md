---
name: investigar-erro
description: Investiga um erro sem implementar a correção — extrai identificadores do log colado, verifica fatos baratos antes de levantar hipóteses e, se a origem for incerta, dispara um subagente rastreador por fonte de log em paralelo. Use quando o usuário colar um log ou erro, ou disser "investigue o erro", "vê o log", "por que deu 401/500/internal_error", "preciso me preocupar com esse erro?", "o que deu errado".
---

# Investigar erro (mono ou multiagente)

> Subagentes: os agentes deste plugin, chamados pelo nome com `invoke_subagent`, sem passar
> `Model` (seção "Subagentes, modelos e hooks" das regras comuns).

Ler `~/.gemini/config/plugins/gabriel-agy-suite/shared/regras.md` antes. As regras que mandam aqui:
- **R1:** não implementar sem pedido. O padrão desta skill é investigar e propor.
- **R10:** fato antes de hipótese.
- **R11:** depuração remota em uma rodada.
- **R12:** o que é obtível, buscar sozinho.
- **Alerta A7:** se a hipótese do usuário contradiz a evidência, dizer isso.

Esta skill impõe a ordem: **fato → evidência → hipótese → uma única reprodução** — evitando
ciclos de especulação quando uma leitura barata de estado resolve o diagnóstico.

## 1. Primeira linha da resposta

Se a pergunta for "preciso me preocupar?", o veredito vem primeiro: **sim / não / talvez**, em
uma linha, com o porquê. Depois o resto.

## 2. Extrair e verificar fatos baratos (sessão principal)

- Do log colado: `requestId`, IDs técnicos, horário, código HTTP/erro, URL, serviço/rota.
- Antes de qualquer hipótese, rodar as leituras que respondem perguntas de estado (R10):
  - env cadastrada? → `levantar-config` (nomes apenas, R7);
  - domínio/deploy existe e contém o commit esperado? → `git log`, CLI da plataforma (`vercel ls`, etc.);
  - configuração pública no bundle/endpoint está correta? → buscar direto o que for público (R12).

## 3. Escolher a(s) fonte(s) de log

Identificar as fontes de log relevantes no `AGENTS.md` do projeto (ou em regras de plugins
complementares instalados na máquina): logs locais/arquivos, Vercel, Cloud Run, containers
Docker, banco de dados (somente `SELECT`, com `--dry_run` quando aplicável), ou CLIs de log do
projeto.

- **Fonte óbvia:** investigar na própria sessão (mono).
- **Fonte incerta**, ou erro que atravessa múltiplos serviços: disparar **um subagente `rastreador-log` por fonte provável**, com várias chamadas de `invoke_subagent` em paralelo. Cada prompt leva a fonte, o caminho do projeto, o comando somente leitura adequado, os identificadores e a janela de tempo (horário do erro, ±5 min).

**Se o agente não aparecer** no `invoke_subagent`: criá-lo com `define_subagent` a partir de `~/.gemini/config/plugins/gabriel-agy-suite/agents/<nome>.md`, com o corpo do arquivo como prompt, o mesmo `model` do frontmatter e `EnableWriteTools: true` se ele grava arquivos (`implementador`, `sincronizador-docs`), e chamar de novo.

## 4. Hipóteses

Ranqueadas, cada uma com a evidência (`arquivo:linha`, linha de log com horário) e a correção
proposta. Hipótese sem evidência fica marcada como **especulação**. Se uma hipótese do usuário
contradiz a evidência, dizer isso com respeito e mostrar a evidência (A7).

## 5. Se precisar reproduzir (R11)

1. Instrumentar **todas** as hipóteses de uma vez.
2. Pedir **uma** reprodução, dizendo exatamente o que o usuário deve fazer e o que observar.
3. Pedir a ação **antes** de esperar o log. Nada de loop de espera silenciosa.
4. Depois de 2 pedidos de "recarregue", trocar de estratégia em vez de pedir o terceiro.
5. Log de diagnóstico é **pendência registrada**: reverter ou commitar antes de qualquer deploy.

## 6. Fechamento

- Resposta: veredito, causa provável com evidência, correção proposta, e "quer que eu corrija?"
  (sem corrigir).
- Registrar no vault (R21) quando a causa for nova ou não óbvia: na nota canônica, seção de
  achados/bugs, com data. A próxima sessão não precisa reinvestigar.
- Próximos passos (R22).
