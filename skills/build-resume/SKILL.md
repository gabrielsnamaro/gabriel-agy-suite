---
name: build-resume
description: Gera ou adapta currículos verdadeiros, quantificados e seguros para privacidade a partir da base de conhecimento profissional no vault Obsidian (10 - Career & Skills/). Use quando o usuário pedir "make a resume for me", "gera um currículo para a vaga X", "adapta meu CV para backend/AI/dados/fullstack", ou "atualiza meu LinkedIn/portfólio com base no vault".
---

# Construção de Currículo (`build-resume`)

Ler `~/.gemini/config/plugins/gabriel-agy-suite/shared/regras.md` (`R7`, `R9`, `R21`, `R22`) e `10 - Career & Skills/Career Hub.md` antes de iniciar — `Career Hub.md` é a fonte de verdade viva (SSOT) do protocolo de geração de currículo, da matriz de arquétipos e do catálogo de casos de impacto no vault privado do usuário.

> **Princípio central:** Todo dado, métrica, responsabilidade e stack do currículo deve ter lastro verificável dentro de `10 - Career & Skills/`. Nunca inventar fatos, vazar dados `[INTERNAL-ONLY]` ou inflar nível de evidência.

---

## 1. Checklist de Entradas (Inputs)

Antes de montar o rascunho, identificar ou inferir (com suposição visível caso falte algum item secundário, conforme `regras.md`):

1. **Cargo-alvo ou Job Description (JD):** nome do arquétipo/vaga ou texto da JD colado.
2. **Idioma (`Language`):** `EN` ou `PT` (pt-BR), acompanhando o idioma do pedido ou da JD.
3. **Extensão (`Length`):** `1 page` (padrão) ou `2 pages` (se pedido ou justificado por vaga sênior/acadêmica detalhada).
4. **Público (`Audience`):** `public` (padrão — aplica sanitização completa) ou `internal-review` (somente quando o usuário pedir explicitamente revisão interna/promoção).
5. **Formato de saída (`Output Format`):**
   - `ATS-Clean Markdown` (padrão para revisão rápida no chat e portais de vaga);
   - `Print-Ready HTML/CSS -> A4 PDF` (somente quando pedido para exportar);
   - `LinkedIn/Portfolio Sync Payload` (para atualizar resumo, experiências ou projetos do LinkedIn/portfólio a partir dos mesmos cards).

---

## 2. Fluxo Rápido de Recuperação em 3 Saltos (Fast 3-Hop Retrieval Flow)

Acessar o vault via `mcp-tools-istefox` (`get_vault_file` / `get_vault_files`) ou via script `python3 ~/.gemini/config/plugins/gabriel-agy-suite/skills/obsidian/scripts/vault.py read "<nota>"`.

- **Hop 1 — Identidade e Enquadramento (~5 KB):**
  - `10 - Career & Skills/Career Hub.md` (fonte da matriz de arquétipos e regras vivas)
  - `10 - Career & Skills/Profile/Professional Summary.md`
  - `10 - Career & Skills/Profile/Work Experience.md`
  - `10 - Career & Skills/Profile/Education.md`
- **Hop 2 — Varredura de Índices (~15–20 KB):**
  - `10 - Career & Skills/Skills/Skills Matrix & Methodology.md`
  - `10 - Career & Skills/Skills/Stack & Languages Index.md`
  - `10 - Career & Skills/Impact & Case Studies/Impact Index.md`
  - Filtrar candidatos por `role_fit`, nível de `evidence`, recência e palavras-chave da JD.
- **Hop 3 — Leitura Dirigida em Lote (`get_vault_files`, 5–9 notas no máximo):**
  - Ler **2–4 notas de domínio em `10 - Career & Skills/Skills/`** (`01 - Behavioural/`, `02 - AI Engineering/`, `03 - Engineering & Tools/`) aderentes ao cargo-alvo.
  - Ler **3–5 cards de impacto** listados em `10 - Career & Skills/Impact & Case Studies/Impact Index.md` (experiências profissionais e projetos em destaque) com maior aderência à JD.
  - *(Opcional)* Ler nota correspondente em `10 - Career & Skills/Applications/` apenas quando houver continuidade com candidatura anterior.

> **Guarda de escopo:** Nunca varrer pastas fora de `10 - Career & Skills/` (como `30 - Academic (PUC Minas)/` ou `40 - Projects/`) por padrão; ler fora dela somente se o usuário pedir explicitamente detalhes técnicos brutos ou ementa de disciplina.

---

## 3. Direcionamento por Arquétipo

Ler a matriz de direcionamento por arquétipo e o catálogo canônico de cards diretamente de `10 - Career & Skills/Career Hub.md` e `10 - Career & Skills/Impact & Case Studies/Impact Index.md` no Hop 1–2. Selecionar o arquétipo mais próximo (ou combinar para JDs híbridas) usando exatamente os nomes de notas presentes no vault privado.

---

## 4. Os 7 Portões Inegociáveis de Veracidade e Confidencialidade

Antes de entregar **qualquer** currículo, validar obrigatoriamente os 7 portões:

1. **Gate 1 — Zero Fabrication:** Toda tecnologia, projeto, responsabilidade e métrica deve rastrear diretamente a uma nota em `10 - Career & Skills/`. Nunca inventar métricas, tamanhos de equipe, datas ou itens de stack.
2. **Gate 2 — Evidence Tier & `Not Proven Yet` Honesty:**
   - Nunca apresentar skills `studied` ou `dormant` como experiência de produção nem preencher a caixa de stack com tecnologias dormentes.
   - Respeitar explicitamente qualquer aviso `Not proven yet` presente nos cards de impacto do vault (nunca afirmar ganhos, acurácia ou código não verificados).
3. **Gate 3 — Ownership Accuracy:**
   - Distinguir com rigor `sole-author` (*"Built / Engineered / Architected"*), `co-authored` (*"Co-built / Collaborated on"*) e `contributor` (*"Contributed / Diagnosed and fixed"*).
   - **Nunca** somar métricas co-autoradas com métricas individuais quando os cards sinalizarem separação de autoria.
4. **Gate 4 — Metric Provenance:**
   - Manter números marcados como `estimated` explicitamente qualificados (*"estimated ..."* / *"estimativa de ..."*).
   - Números marcados como `measured` ou `calculated` no vault podem ser declarados de forma direta.
5. **Gate 5 — Confidentiality & `[INTERNAL-ONLY]` Sanitization:**
   - Em qualquer currículo `public` (padrão), omitir por completo blocos e números marcados como `[INTERNAL-ONLY]` no vault, salvo override explícito do usuário para revisão interna privada:
     - Valores financeiros/comerciais internos confidenciais, taxas contratuais, volumes internos de CRM e contagens operacionais marcadas como internas;
     - Slugs privados de repositórios corporativos e nomes reais de fornecedores em relatos de incidentes (usar redação genérica, ex.: *"a messaging provider outage"* / *"indisponibilidade de provedor de mensageria"*);
     - Zero segredos, tokens, URLs internas, hostnames, IPs privados, nomes reais de colegas ou PII de clientes (`R7`).
6. **Gate 6 — Bilingual Parity:**
   - Entregar 100% do documento em **English** ou **Portuguese (pt-BR)** conforme a JD/pedido, mantendo terminologia técnica idiomática e sem mistura acidental de idiomas no meio do currículo.
7. **Gate 7 — Chat-Only Source & Sanitization Traceability Appendix:**
   - Fora do corpo do currículo (somente no chat), entregar um resumo curto (**Source & Sanitization Summary**) contendo:
     1. Notas do vault lidas nos Hops 1–3;
     2. Itens `[INTERNAL-ONLY]` retidos/omitidos;
     3. Palavras-chave da JD **sem** evidência de apoio no vault (lista honesta de lacunas);
     4. Lembrete para o usuário substituir os placeholders de contato localmente antes de exportar para PDF.

---

## 5. Regra de Placeholders no Cabeçalho de Contato

E-mail pessoal e telefone são omitidos intencionalmente de `10 - Career & Skills/Profile/Professional Summary.md` por força da regra `R7`.

- **Sempre** emitir placeholders explícitos no cabeçalho de contato:
  - Em currículos `EN`: `[YOUR_EMAIL]` e `[YOUR_PHONE]`
  - Em currículos `PT`: `[SEU_EMAIL]` e `[SEU_TELEFONE]`
- Incluir apenas as URLs públicas verificadas presentes no próprio `Professional Summary.md` do vault (ex.: GitHub, LinkedIn, portfólio).
- **Nunca** tentar adivinhar, completar ou fabricar e-mail ou telefone, e lembrar o usuário no Traceability Appendix de preencher esses placeholders localmente antes de gerar o PDF.

---

## 6. Guarda de Entrega e Efeitos Externos (`R4`)

- **Padrão no chat:** entregar o rascunho completo do currículo (ou payload de LinkedIn/portfólio) diretamente no chat, acompanhado do **Source & Sanitization Summary** e dos próximos passos (`R22`).
- **Gravação de arquivos de release:** criar ou gravar arquivos locais (conforme `10 - Career & Skills/Profile/Assets & Local Releases.md`) **somente** quando o usuário pedir explicitamente no turno atual (`R4`).
