# Visão do Produto — ANONYMIZE

## 1. Problema e Objetivo
- **Problema:** Órgãos públicos e escritórios precisam publicar e compartilhar documentos sem expor dados pessoais, mas o tarjamento manual é lento, sujeito a erro e não deixa prova de conformidade com LGPD e LAI.
- **Objetivo:** Site institucional de conversão que apresenta a plataforma ANONYMIZE, demonstra o tarjamento com IA e capta leads qualificados (orçamento, demo e conta grátis).
- **Critério de Sucesso:** Todo lead chega em `empresa.hubup@gmail.com` (Web3Forms ou fallback `mailto:`/WhatsApp) com taxa de falha de envio abaixo de 1%, e o visitante compreende a proposta em menos de 1 minuto.

## 2. Perfis de Usuário
| Perfil | Responsabilidade Principal | Restrições de Acesso |
| :--- | :--- | :--- |
| `gestor_publico` | Avaliar conformidade LGPD/LAI e solicitar orçamento | Sem cadastro; formulário público |
| `dpo_compliance` | Verificar técnicas, trilha de auditoria e segurança | Leitura pública; contato por formulário |
| `escritorio_privado` | Comparar planos e abrir conta grátis | Sem cadastro; formulário público |
| `operador_site` | Manter conteúdo, idiomas e captação | Acesso apenas ao repositório; sem painel |

## 3. Fora de Escopo (Não Construir Agora)
- Painel autenticado, SSO/SAML real e área logada (o modal `login` é demonstração).
- Processamento real de arquivos (upload e tarjamento) dentro do site.
- Backend próprio de captação ou CRM integrado.
- Pagamento, assinatura e gestão de planos.
- Analytics de terceiros, remarketing ou cookies não essenciais.
- Aplicativo mobile nativo.

## 4. Glossário de Domínio (Fonte Única de Nomes)
> Proibido usar sinônimos fora desta tabela em rotas, código ou telas.

| Termo Canônico | Definição Curta | Status / Valores Permitidos |
| :--- | :--- | :--- |
| `Anonimizacao` | Remoção irreversível do vínculo entre dado e titular, sem possibilidade de reidentificação | `IRREVERSIVEL` |
| `Tarjamento` | Ocultação definitiva de trecho sensível em documento, removendo a camada subjacente | `PDF`, `TEXTO`, `PLANILHA`, `AUDIO` |
| `TrilhaAuditoria` | Registro de quem tarjou o quê, quando e com qual regra | `ATIVA`, `AUSENTE` |
| `SimuladorTarjamento` | Demonstração interativa no hero que alterna entre documento original, dado falso e anonimizado | `ORIGINAL`, `FALSO`, `ANONIMIZADO` |
| `ProjecaoROI` | Estimativa de horas e orçamento preservados a partir de volume mensal e custo-hora | `CALCULADA`, `COPIADA` |
| `Lead` | Solicitação enviada pelos modais de conversão | `ORCAMENTO`, `DEMO`, `CONTA_GRATIS` |

## 5. Princípios de Experiência
- Trilíngue real: PT, EN e ES devem cobrir texto visível **e** metadados/atributos.
- Conversão sem atrito: no máximo 4 campos por modal, com fallback sempre disponível.
- Prova antes de promessa: simulador e comparação técnica antes do pedido comercial.
- Honestidade: nenhuma métrica, selo ou integração pode ser exibida sem lastro no produto.
