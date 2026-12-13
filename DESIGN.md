# DESIGN.md — Contrato Canônico de UI e Navegação

> Documento único de verdade visual, referenciado por `docs/arquitetura.md`.
> Fonte: `styles/design-system.css` (tokens em `:root`) e `scripts/icons.js`.

## 1. Tema e Paleta
- **Modo:** Light padrão com blocos escuros alternados (`.section-light`, `.section-white`, `.section-dark`).
- **Superfícies:** Fundo `#f8fafc` | Cards `#ffffff` | Subtil `#f1f5f9` | Escuro `#060d1a` | Escuro elevado `#0c172c` | Card escuro `#101e38` | Borda escura `rgba(148,163,184,.16)`.
- **Cores Semânticas:** Primária `#1d4ed8` | Ciano `#06b6d4` | Elétrico `#00d4ff` | Sucesso `#059669` | Alerta `#d97706` | Erro `#dc2626`.
- **Texto:** Principal `#0b1324` | Secundário `#334155` | Suave `#64748b` | Sobre escuro `#f8fafc` | Sobre escuro suave `#94a3b8`.
- **Bordas:** Clara `#e2e8f0` | Forte `#cbd5e1`.

## 2. Tipografia e Espaçamento
- **Fonte Principal:** `Plus Jakarta Sans` (400–800) | **Mono:** `JetBrains Mono` (classe `.mono`, `tabular-nums`).
- **Hierarquia:** H1 hero `clamp(2.2rem, 4.6vw, 3.4rem)/800` | H2 `.section-title` `clamp(1.85rem,3.2vw,2.65rem)/800/-0.03em` | Corpo `.section-subtitle` `1.075rem/1.7`.
- **Raios:** `8px` (`--radius-sm`), `12px` (`--radius-md`), `18px` (`--radius-lg`), `24px` (`--radius-xl`).
- **Layout:** container `1200px` (`--container-max`), header `76px` (`--header-height`).
- **Sombras:** `xs` a `lg` + `--shadow-glow` (halo ciano) para destaques.
- **Breakpoints:** `1120px`, `900px`, `680px`, `640px`, `400px` + `prefers-reduced-motion`.

## 3. Componentes e Ícones
- **Framework CSS:** CSS próprio (`styles/design-system.css`); sem Tailwind/Bootstrap.
- **Ícones:** SVG inline por `icon(name, size, color)` e `brandMarkSvg(size, uid)` em `scripts/icons.js`.
- **Botão:** `.btn` (12px 20px, raio 10px, peso 600) + variantes `.btn-primary` (gradiente `135deg #00c2ff → #2563eb`), `.btn-dark-solid`, `.btn-outline-dark`, `.btn-outline-light`, `.btn-ghost`; tamanhos `.btn-sm`, `.btn-lg`.
- **Input:** `.form-input` com `label` acima, foco visível (`:focus-visible`) e erro inline.
- **Cards:** `.pillar-card`, `.plan-card` (borda clara, raio `18px`, sombra `sm`).
- **Badges:** `.status-pill` (positivo/negativo), `.plan-badge`, `.faq-cat-pill`.
- **Modal:** `.modal-card` (máx. `500px`, raio `20px`, padding `28px`, `max-height: 90vh`), backdrop escuro com `role="dialog"` + `aria-modal`.
- **Seções:** `.section-light` / `.section-white` / `.section-dark` com `.section-header`, `.section-title`, `.section-subtitle`.

## 4. Navegação e Menu Principal
- **Layout Base:** header fixo no topo (76px) com marca à esquerda, mega-menu central e ações à direita; drawer lateral no mobile.
- **Itens do Menu:**
  - `Produtos` -> mega-menu em colunas (Suíte do Ciclo Documental, Escala/Portais/API, Por Setor & Compliance, Ferramentas & Diagnóstico) *(visibilidade: `todos`)*
  - `Soluções` -> mega-menu em colunas *(visibilidade: `todos`)*
  - `Recursos` -> mega-menu em colunas *(visibilidade: `todos`)*
  - `Planos` -> `#planos` *(visibilidade: `todos`)*
  - `Login do Cliente` -> modal `login` *(visibilidade: `todos`)*
  - `Criar conta grátis` -> modal `signup` *(visibilidade: `todos`)*
  - `PT / EN / ES` -> troca de dicionário em `i18n.js` *(visibilidade: `todos`)*
  - `WhatsApp` -> `wa.me` flutuante *(visibilidade: `todos`)*

## 5. Feedback, Alertas e Estados
- **Alertas:** `.status-pill` no topo do modal; verde para sucesso, âmbar para fallback (`mailto:`/WhatsApp).
- **Validação de Formulário:** campos `required` nativos; erro inline abaixo do campo, sem alert bloqueante.
- **Estados de Envio:** `submitting` (botão desabilitado), `sent` (confirmação) e `fallback` (link manual).
- **Estados Interativos:** acordeão de FAQ (`aria-expanded`), chips de filtro ativos, sliders com foco preservado após re-render.
- **Movimento:** animação de varredura do simulador desativada com `prefers-reduced-motion`.

## 6. Protótipos de Referência (Somente Estilo)
- **Pasta local (ignorada no Git):** `design-prototypes/` — inexistente neste projeto.
- **Arquivos-base:** `nenhum` (sistema visual extraído do CSS e componentes em produção).
- **Regra Estilo × Conteúdo:** replicar apenas paleta, superfícies, tipografia, espaçamento, bordas e anatomias; proibido inventar textos, menus ou seções fora da Seção 4 e das stories.
