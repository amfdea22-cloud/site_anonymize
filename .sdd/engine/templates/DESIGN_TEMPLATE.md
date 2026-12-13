# DESIGN.md — Contrato Canônico de UI e Navegação

> Documento único de verdade visual na raiz do projeto, referenciado por `docs/arquitetura.md`.
> Teto: Seções 1–3, 5 e 6 juntas <= 90 linhas. Seção 4 (Itens do Menu) cresce a 1 linha por item.

## 1. Tema e Paleta
- **Modo:** [Ex: Dark mode padrão / Light]
- **Superfícies:** Fundo `[#hex]` | Cards `[#hex]` | Bordas `[#hex]`
- **Cores Semânticas:** Primária `[#hex]` | Sucesso `[#hex]` | Alerta `[#hex]` | Erro `[#hex]`
- **Texto:** Principal `[#hex]` | Secundário `[#hex]`

## 2. Tipografia e Espaçamento
- **Fonte Principal:** [Ex: Inter / system-ui] | **Mono:** [Ex: JetBrains Mono]
- **Hierarquia:** H1 `[classe/tamanho]` | H2 `[classe/tamanho]` | Corpo `[classe/tamanho]`

## 3. Componentes e Ícones
- **Framework CSS:** [Ex: Tailwind CSS]
- **Ícones:** [Ex: Lucide Icons]
- **Padrões Obrigatórios:** Botão primário `[classes]`, Input `[classes]`, Tabela `[classes]`, Modal/Drawer `[padrão]`

## 4. Navegação e Menu Principal
- **Layout Base:** [Ex: Sidebar fixa à esquerda + Topbar]
- **Itens do Menu:**
  - `[ícone]` `[Rótulo]` -> `âncora_rota` *(visibilidade: `todos`)*

## 5. Feedback, Alertas e Estados
- **Alertas (Toast/Banner):** [Posição, duração e cores para sucesso/erro]
- **Validação de Formulário:** [Erro inline abaixo do campo]
- **Estados Obrigatórios em Listas:** Empty State com ação primária + estado de carregamento.

## 6. Protótipos de Referência (Somente Estilo)
- **Pasta local (ignorada no Git):** `design-prototypes/` *(opcional; aceita `.html`, `.png`, `.jpg`, `.jpeg`, `.webp`)*
- **Arquivos-base:** [Ex: `design-prototypes/dashboard.html`, `design-prototypes/tela-figma.png` ou `nenhum`]
- **Regra Estilo × Conteúdo:** Replicar fielmente paleta, superfícies, tipografia, espaçamentos, bordas, sombras e anatomia dos componentes. **Proibido** copiar textos fictícios, menus, abas, seções ou telas que não constem na Seção 4 ou em `docs/stories/US-XXX.md`.
