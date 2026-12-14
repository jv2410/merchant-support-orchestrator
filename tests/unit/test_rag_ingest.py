from app.rag.chunk import CHUNK_CHARS, chunk_page
from app.rag.crawl import extract, section_of
from app.rag.text import tokenize

ERROR_PAGE = """
<html><head><title>Erro ADQ 1-84 | Getnet</title></head><body>
<nav><a>Menu</a></nav>
<main>
  <a>Voltar para Erros na maquininha</a>
  <h1>Erro ADQ 1-84: Problema de conexão</h1>
  <p>Quando ocorre: Oscilação de sinal na maquininha.</p>
  <h2>Como resolver</h2>
  <ul>
    <li>Clique na tecla de Função</li>
    <li>A tela ficará verde confirmando a ação</li>
    <li>Selecione a Função 46</li>
    <li>A tela ficará verde confirmando a ação</li>
  </ul>
  <h2>Como resolver</h2>
</main>
<script>var x = 1;</script>
</body></html>
"""


def test_extract_keeps_h1_order_and_repeated_steps():
    title, text = extract(ERROR_PAGE, "https://www.getnet.net/br/get-ajuda/erros/erro-adq-1-84")
    assert title == "Erro ADQ 1-84: Problema de conexão"
    lines = text.splitlines()
    assert lines[0] == "Erro ADQ 1-84: Problema de conexão"
    assert lines.count("- A tela ficará verde confirmando a ação") == 2  # repeated step kept
    assert lines.count("Como resolver") == 1  # repeated heading dropped
    assert "Menu" not in text and "var x" not in text


def test_section_from_url():
    assert section_of("https://www.getnet.net/br/get-ajuda/pix/como-habilitar") == "get-ajuda > pix"
    assert section_of("https://www.getnet.net/br/") == "home"


def test_chunks_carry_page_context_and_respect_size():
    page = {
        "url": "https://www.getnet.net/br/crediario",
        "title": "Crediário",
        "section": "nossas-solucoes > solucoes-financeiras",
        "locale": "pt-BR",
        "fetched_at": "2026-12-13T00:00:00+00:00",
        "text": "\n".join(f"Parágrafo {i} " + "texto " * 60 for i in range(20)),
    }
    chunks = chunk_page(page)
    assert len(chunks) > 1
    assert all(c["indexed_text"].startswith("Crediário > nossas-solucoes") for c in chunks)
    assert all(len(c["text"]) <= CHUNK_CHARS + 400 for c in chunks)
    assert chunks[0]["id"] == "https://www.getnet.net/br/crediario#0"


def test_tokenize_strips_accents_and_stopwords():
    assert tokenize("Quantas parcelas no Crediário?") == ["quantas", "parcelas", "crediario"]
    assert "adq" in tokenize("Erro ADQ 1-84") and "1-84" in tokenize("Erro ADQ 1-84")
