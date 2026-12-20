---
name: registrar-progresso
description: Triagem, padronização de nomenclatura cronológica (ISO) e arquivamento de fotos e vídeos de progresso pessoal (Música: Piano e Guitarra; Academia: Vídeos de Execução e Fotos de Evolução) da Área de Trabalho/Downloads ou da pasta _Inbox/ no Google Drive para a estrutura canônica Progresso_e_Evolucao/ no Google Drive. Use quando o usuário disser "gravei um vídeo de piano/guitarra", "mova as fotos/vídeos da área de trabalho", "organize meu progresso pessoal", "triagem de progresso" ou "triagem do inbox".
---

# Registrar Progresso Pessoal (Música & Academia)

Ler `~/.gemini/config/plugins/gabriel-agy-suite/shared/regras.md` antes.

## Por que existe

Manter um histórico audiovisual consistente, cronológico e acessível entre dispositivos do desenvolvimento prático do usuário em instrumentos musicais (piano e guitarra) e musculação/condicionamento físico (execução de exercícios e fotos de evolução corporal), armazenado no Google Drive (`Progresso_e_Evolucao/`, na conta Google pessoal configurada).

Evita que gravações brutas (frequentemente entre 240 MB e 405 MB por clipe) se percam ou lotem o SSD local a partir da Área de Trabalho (`~/Desktop`) ou `Downloads`, além de permitir triagem direta de vídeos enviados pelo celular para `Progresso_e_Evolucao/_Inbox/` no Drive (movidos server-side sem re-upload). Garante organização canônica sem jamais misturar gravações de estudo com projetos autorais e de produção musical (`Projetos_Musicais`) ou registros de apresentações (`~/Videos/Shows`).

---

## Pastas Canônicas no Google Drive

Todos os arquivos de progresso pessoal ficam sob a pasta raiz `Progresso_e_Evolucao/` no Google Drive (backend cloud-native via CLI `gdrive`, sem Google Drive for Desktop):

| Destino Canônico no Drive | Finalidade | Tipos de Mídia |
|---|---|---|
| `Progresso_e_Evolucao/Musica/Piano/Gravacoes/` | Vídeos de estudo, treino técnico e execuções no piano. | `.mp4`, `.mov`, `.mkv`, `.avi` |
| `Progresso_e_Evolucao/Musica/Guitarra/Gravacoes/` | Vídeos de estudo, solos, riffs e execuções na guitarra ou violão. | `.mp4`, `.mov`, `.mkv`, `.avi` |
| `Progresso_e_Evolucao/Academia/Videos_Execucao/` | Gravações curtas na academia para análise de postura, carga e amplitude. | `.mp4`, `.mov`, `.mkv`, `.avi` |
| `Progresso_e_Evolucao/Academia/Fotos_Evolucao/` | Registros fotográficos periódicos de composição corporal e evolução estética (estritamente privada). | `.jpg`, `.jpeg`, `.png`, `.heic` |
| `Progresso_e_Evolucao/_Inbox/` | Pasta de entrada no Drive para vídeos enviados diretamente do celular (triagem server-side via `rename` + `mv`). | `.mp4`, `.mov`, `.mkv`, `.avi`, `.jpg`, `.jpeg`, `.png`, `.heic` |

### Configuração Local e Conta Fixada

- Os IDs das pastas do Google Drive e a conta Google pessoal fixada (`AGY_ACCOUNT`) ficam **exclusivamente** na configuração local fora do Git em `~/.gemini/config/registrar-progresso.json` (sobrescrevível por `--config` ou pela variável de ambiente `PROGRESSO_CONFIG_PATH`).
- **Nunca hardcodar IDs de pastas do Google Drive ou dados pessoais neste `SKILL.md` ou no repositório.** Caso a configuração local não exista ou esteja desatualizada, execute `--init-drive` para gerar/reparar as pastas e o arquivo JSON automaticamente.

---

## Regra de Ouro da Nomenclatura ISO

Nenhum arquivo é arquivado com o nome original da câmera/smartphone (ex.: `VID_20261101_143022.mp4` ou `IMG_4021.JPG`). A nomenclatura canônica padronizada é estritamente cronológica:

### 1. Música (Piano & Guitarra)
```
AAAA-MM-DD - [Artista] - [Nome da Música] (Detalhe opcional).[ext]
```
- **Exemplo Piano:** `2026-11-01 - Yann Tiersen - Valse d'Amelie (Treino Velocidade).mp4`
- **Exemplo Piano (Clássico):** `2026-11-01 - Ludwig van Beethoven - Moonlight Sonata (3rd Movement).mp4`
- **Exemplo Guitarra:** `2026-10-15 - Pink Floyd - Time (Solo).mp4`
- **Sem detalhe:** `2026-10-20 - Chopin - Nocturne Op 9 No 2.mp4`

### 2. Academia (Execuções e Fotos de Evolução)
```
AAAA-MM-DD - Academia - [Tipo] (Exercício ou Detalhe).[ext]
```
- **Vídeo de Execução:** `2026-11-01 - Academia - Execucao (Agachamento Livre 120kg).mp4`
- **Foto de Evolução:** `2026-11-01 - Academia - Foto Evolucao (Frente Relaxado).jpg`
- **Foto de Evolução com peso:** `2026-10-15 - Academia - Foto Evolucao (Costas - 78kg).png`

---

## Resolução Semântica pela IA

O agente Antigravity atua como intérprete semântico entre o vocabulário coloquial do usuário e o padrão formal:

1. **Tradução de Títulos e Artistas:**
   - Termos informais, abreviações ou referências populares fornecidas pelo usuário devem ser resolvidos para os nomes artísticos canônicos e títulos oficiais da obra.
   - *Exemplo 1:* usuário diz "valse damlie", "valsa da amelie" → Artista: `Yann Tiersen`, Título: `Valse d'Amelie`.
   - *Exemplo 2:* usuário diz "moonlight 3", "sonata ao luar mov 3" → Artista: `Ludwig van Beethoven`, Título: `Moonlight Sonata`, Detalhe: `3rd Movement`.
   - *Exemplo 3:* usuário diz "comfortably numb solo final" → Artista: `Pink Floyd`, Título: `Comfortably Numb`, Detalhe: `Final Solo`.

2. **Inferência Cronológica Precisa:**
   - **Prioridade 1:** Informação temporal explícita dada no prompt do usuário (ex.: "gravei hoje" → data atual; "treino de ontem" → data de ontem).
   - **Prioridade 2:** Metadado de data de modificação/criação do arquivo na Área de Trabalho/Downloads ou no `_Inbox/` do Drive (ou data presente no nome original como `VID_20261101_...`), obtido via `scripts/triagem.py`.
   - Formato de data obrigatório: `AAAA-MM-DD` (ISO 8601).

---

## Script CLI Auxiliar (`scripts/triagem.py`)

A skill utiliza o script Python instalado em `~/.gemini/config/plugins/gabriel-agy-suite/skills/registrar-progresso/scripts/triagem.py`.

### Comandos Principais

1. **Bootstrap / reparo de pastas e config no Drive:**
   ```bash
   python ~/.gemini/config/plugins/gabriel-agy-suite/skills/registrar-progresso/scripts/triagem.py --init-drive --account "<conta-pessoal@gmail.com>"
   python ~/.gemini/config/plugins/gabriel-agy-suite/skills/registrar-progresso/scripts/triagem.py --init-drive
   ```
   *Cria ou valida a árvore `Progresso_e_Evolucao/` (incluindo `_Inbox/`) e grava `~/.gemini/config/registrar-progresso.json`. Na primeira execução (sem config prévia), informe `--account "<conta-pessoal@gmail.com>"` (ou defina `PROGRESSO_GDRIVE_ACCOUNT`); quando a config já existe, `--init-drive` reutiliza a conta gravada.*

2. **Varredura local (Desktop ativo; opcionalmente + Downloads):**
   ```bash
   python ~/.gemini/config/plugins/gabriel-agy-suite/skills/registrar-progresso/scripts/triagem.py --scan
   python ~/.gemini/config/plugins/gabriel-agy-suite/skills/registrar-progresso/scripts/triagem.py --scan --include-downloads
   ```
   *Retorna as fotos e vídeos encontrados no Desktop ativo (`~/Desktop`, ou pasta informada via `--source`) e, se `--include-downloads` for passado, também em `Downloads`, com datas e tamanhos.*

3. **Varredura do `_Inbox/` no Google Drive (vídeos vindos do celular):**
   ```bash
   python ~/.gemini/config/plugins/gabriel-agy-suite/skills/registrar-progresso/scripts/triagem.py --scan-inbox
   ```
   *Lista os arquivos aguardando triagem em `Progresso_e_Evolucao/_Inbox/` no Google Drive com ID, nome, data e tamanho.*

4. **Simulação (`--dry-run`) e upload verificado de arquivo local → Google Drive:**
   ```bash
   python ~/.gemini/config/plugins/gabriel-agy-suite/skills/registrar-progresso/scripts/triagem.py --file "VID_01.mp4" --category piano --artist "Ludwig van Beethoven" --title "Moonlight Sonata" --detail "3rd Movement" --dry-run
   python ~/.gemini/config/plugins/gabriel-agy-suite/skills/registrar-progresso/scripts/triagem.py --file "VID_01.mp4" --category piano --artist "Ludwig van Beethoven" --title "Moonlight Sonata" --detail "3rd Movement"
   ```
   *Aceita `--keep-local` para preservar a cópia local após o upload verificado, e `--local` / `--dest <dir>` como fallback offline.*

5. **Triagem server-side do `_Inbox/` no Drive (sem baixar/re-subir):**
   ```bash
   python ~/.gemini/config/plugins/gabriel-agy-suite/skills/registrar-progresso/scripts/triagem.py --inbox-file "<ID_OU_NOME>" --category guitarra --artist "Pink Floyd" --title "Time" --detail "Solo" --dry-run
   python ~/.gemini/config/plugins/gabriel-agy-suite/skills/registrar-progresso/scripts/triagem.py --inbox-file "<ID_OU_NOME>" --category guitarra --artist "Pink Floyd" --title "Time" --detail "Solo"
   ```
   *Renomeia e move o arquivo diretamente no servidor do Google Drive (`rename` + `mv`), sem baixar nem re-subir o vídeo.*

6. **Migração em lote não destrutiva de uma pasta local já organizada:**
   ```bash
   python ~/.gemini/config/plugins/gabriel-agy-suite/skills/registrar-progresso/scripts/triagem.py --migrate-local "~/Documents/Progresso_e_Evolucao" --dry-run
   python ~/.gemini/config/plugins/gabriel-agy-suite/skills/registrar-progresso/scripts/triagem.py --migrate-local "~/Documents/Progresso_e_Evolucao"
   ```
   *Sobe arquivos já organizados localmente para as respectivas pastas no Drive de forma idempotente (pula arquivos já presentes com mesmo nome e tamanho exato) e **nunca** apaga os arquivos locais.*

### Categorias e Flags Disponíveis

- **Categorias aceitas (`--category`):** `piano`, `guitarra`, `academia-video` (alias `academia-execucao`), `academia-foto` (alias `academia-evolucao`).
- **Flags de metadados e controle:** `--account`, `--source`, `--artist`, `--title`, `--detail`, `--type`, `--date` (`AAAA-MM-DD`), `--json`, `--config`, `--keep-local`, `--include-downloads`, `--local`, `--dest`, `--dry-run`.

---

## Proteção de Escopo, Privacidade e Integridade (R2 / R16)

- **Proibido tocar em `Projetos_Musicais` e em `~/Videos/Shows`:** Arquivos de composição autoral, tablaturas TuxGuitar (`.tg`, `.gp5`), sessões Reaper/DAW (`.rpp`), masters e materiais da banda Sisyphus (`Projetos_Musicais`), bem como gravações de shows ao vivo (`~/Videos/Shows`), **não pertencem** ao progresso pessoal e **nunca** devem ser movidos, enviados ou renomeados por esta skill.
- **Privacidade estrita no Google Drive (owner-only):** Todas as pastas de `Progresso_e_Evolucao/` — especialmente `Academia/Fotos_Evolucao/` — são estritamente privadas (somente proprietário — a conta Google pessoal configurada em `~/.gemini/config/registrar-progresso.json`). **Nunca** crie links compartilháveis, publique arquivos ou altere permissões no Drive sem pedido explícito do usuário (R16).
- **Conta fixada (`AGY_ACCOUNT`):** O script fixa `AGY_ACCOUNT` com a conta pessoal configurada em `~/.gemini/config/registrar-progresso.json` em toda chamada ao `gdrive`, impedindo upload acidental para outra conta corporativa conectada ao plugin `gdrive`.
- **Proteção contra duplicatas no Drive:** Como o Google Drive permite nomes repetidos na mesma pasta, o script inspeciona a pasta de destino antes de subir ou mover (`gdrive readonly ls`) e bloqueia colisões acidentais (ou pula arquivos idênticos em `--migrate-local`).
- **Exclusão local condicionada à verificação exata em bytes:** Na triagem contínua de arquivos locais, a cópia de origem (Desktop/Downloads) só é apagada após confirmar que o arquivo existe no Drive com **nome**, **pasta de destino** e **tamanho exato em bytes** idênticos. Use `--keep-local` quando o usuário quiser manter a cópia local. Em `--migrate-local`, arquivos locais nunca são apagados.
- **Zero IDs e dados pessoais no repositório:** Nunca grave IDs de pastas do Drive ou e-mails/dados pessoais reais neste `SKILL.md`; eles pertencem exclusivamente a `~/.gemini/config/registrar-progresso.json`.

---

## Procedimento de Trabalho Passo a Passo

O fluxo operacional do agente Antigravity ao ser acionado deve seguir 4 etapas:

### Passo 1: Identificar pendências
- Conferir se há arquivos locais pendentes no Desktop ativo (`~/Desktop`) e, quando aplicável, em `Downloads` executando `triagem.py --scan` (ou `--scan --include-downloads`).
- Conferir também se há gravações enviadas pelo celular em `Progresso_e_Evolucao/_Inbox/` no Google Drive executando `triagem.py --scan-inbox`.
- Se a configuração local ainda não existir, executar `triagem.py --init-drive` primeiro (passando `--account "<conta-pessoal@gmail.com>"` ou usando `PROGRESSO_GDRIVE_ACCOUNT`).

### Passo 2: Classificar categoria, resolver metadados e data ISO (`AAAA-MM-DD`)
- Correlacionar cada arquivo pendente com o contexto do usuário e classificá-lo em `piano`, `guitarra`, `academia-video` (ou `academia-execucao`) ou `academia-foto` (ou `academia-evolucao`).
- Resolver artista, título canônico e detalhe opcional (para música) ou tipo e exercício/postura (para academia).
- Determinar a data cronológica obrigatória no formato `AAAA-MM-DD`.

### Passo 3: Apresentar tabela "De -> Para" e executar
- Mostrar claramente o plano de triagem com a tabela "De -> Para" antes de efetuar alterações:
  ```markdown
  | Origem | Arquivo Original | Destino Canônico no Drive | Novo Nome Padronizado |
  |---|---|---|---|
  | Desktop | `VID_20261101_14.mp4` | `Progresso_e_Evolucao/Musica/Piano/Gravacoes/` | `2026-11-01 - Yann Tiersen - Valse d'Amelie.mp4` |
  | Drive `_Inbox/` | `IMG_20261101_18.mp4` | `Progresso_e_Evolucao/Musica/Guitarra/Gravacoes/` | `2026-11-01 - Pink Floyd - Time (Solo).mp4` |
  ```
- Opcionalmente validar o comando com `--dry-run` e então executar a triagem real com `--file` (upload local → Drive, adicionando `--keep-local` se solicitado) ou `--inbox-file` (triagem server-side no Drive).

### Passo 4: Relatar conclusão e links do Drive
- Informar os links clicáveis do Google Drive retornados pelo script para cada arquivo arquivado (no formato `https://drive.google.com/file/d/<FILE_ID>/view` — ex.: `https://drive.google.com/file/d/...`).
- Reportar explicitamente o resultado da verificação de integridade (nome, pasta e tamanho exato em bytes confirmados no Drive) e o status da limpeza local (cópia local removida após verificação, mantida via `--keep-local`, ou movida server-side do `_Inbox/`).
- Encerrar o turno conforme o protocolo Obsidian (R21).

---

## Protocolo de Fechamento (R21)

Ao finalizar a execução da triagem e arquivamento:
```markdown
Obsidian: nenhuma atualização necessária — organização mecânica de arquivos de mídia pessoal
```
*(Caso o usuário mantenha nota de controle de repertório ou treinos no Obsidian e solicite a inclusão, registrar na nota correspondente).*
