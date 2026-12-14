# Research notes 001

Findings made while building, with the evidence. They feed decisions in `plan.md`.

## 2026-12-13 · Crawl and extraction (T05)

- The Brazilian content lives at `www.getnet.net/br/`; legacy `site.getnet.com.br` URLs redirect there (e.g. `/todas-as-maquininhas/` → `/br/nossas-solucoes/pagamentos-presenciais/maquininhas-pessoa-juridica`). `getnet.net/en` is the global corporate site and has no Brazilian product pages.
- trafilatura dropped the `<h1>` of help pages, and on error pages the H1 is the only place the code appears ("Erro ADQ 1-84: Problema de conexão"). It also reordered blocks. Replaced by a small parser of `<main>` blocks in document order (title from `<h1>`), with trafilatura as fallback for pages without `<main>`.
- De-duplicating repeated text removed legitimate repeated steps in instructions; de-duplication now applies to headings and paragraphs only, not list items.
- Result: 231 pages (181 pt-BR, 50 en), 839k characters, 748 chunks; all 22 error-code pages, crediário "Em até 48x*", Get Clássica R$ 79,90/mês and Get Smart R$ 129,90/mês, antecipação minimum R$ 50.

## 2026-12-13 · First retrieval probe (before T06)

Top-3 for four challenge questions:

| Question (EN) | BM25 on Portuguese rewrite | MiniLM embeddings on the English question |
|---|---|---|
| installments with crediário | crediário ×3 ✓ | split, crediário, chargeback (partial) |
| how receivables advance works | blog on antecipação, help antecipação ✓ | checkout blog, Getnet Connects ✗ |
| machine won't connect to the internet | Wi-Fi help, configurações ✓ | Get Conta, cards accepted, Get Tap ✗ |
| sell through WhatsApp with Payment Link | Payment Link blog, WhatsApp help ✓ | same ✓ |

Takeaways: the router's `search_query_pt` is necessary, not optional. MiniLM is weak across EN→PT for domain terms, so T06 compares `multilingual-e5-small` and embeds both the original and the Portuguese query, choosing by recall@5 on the eval set.
