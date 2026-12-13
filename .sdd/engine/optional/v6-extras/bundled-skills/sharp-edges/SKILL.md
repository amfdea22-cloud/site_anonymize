---
name: sharp-edges
description: Detector de armadilhas sutis de linguagem, banco de dados e seguranca (N+1 queries, timezones naive, path traversal, mutabilidade).
---

# Detector de Armadilhas Técnicas (`sharp-edges`)

Inspecione o código implementado em busca de bugs silenciosos de alta gravidade:

1. **Performance de Banco (N+1 Queries):** Loops executando consultas ORM lazy sem `select_related` / `prefetch_related` (Django) ou `joinedload`/`selectinload` (SQLAlchemy).
2. **Datas & Fusos Horários:** Uso de `datetime.now()` ou `datetime.utcnow()` sem timezone explícito (`datetime.now(timezone.utc)`).
3. **Manipulação de Arquivos & Paths:** Uso de nomes de arquivo enviados pelo usuário sem sanitização (`Path.resolve()` + verificação de diretório base + renomeação para `UUIDv4`).
4. **Estado Mutável Compartilhado:** Argumentos padrão mutáveis (`def fn(items=[])`) ou variáveis globais mutáveis entre requisições.
