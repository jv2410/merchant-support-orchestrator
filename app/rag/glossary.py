"""English → Portuguese Getnet vocabulary.

Used to build the BM25 query when the router's `search_query_pt` is not
available (degraded mode, or as a complement). Longest phrases first.
"""

import re

GLOSSARY = {
    "receivables advance": "antecipação de vendas recebíveis",
    "payment link": "link de pagamento",
    "card machine": "maquininha",
    "bank account": "conta bancária",
    "installments": "parcelas parcelamento",
    "installment": "parcela parcelamento",
    "advance": "antecipação antecipar",
    "anticipation": "antecipação",
    "receivables": "recebíveis recebimento",
    "deposited": "recebimento cai na conta prazo",
    "deposit": "recebimento cai na conta",
    "money": "dinheiro valor",
    "sales": "vendas",
    "sale": "venda",
    "declined": "recusada",
    "decline": "recusada erro",
    "error": "erro",
    "internet": "internet wi-fi conexão",
    "connect": "conectar conexão",
    "wifi": "wi-fi",
    "machine": "maquininha",
    "fees": "taxas",
    "fee": "taxa",
    "rates": "taxas",
    "chargeback": "chargeback estorno",
    "refund": "estorno",
    "account": "conta",
    "difference": "diferença",
    "receive": "receber",
    "sell": "vender",
}

_PATTERN = re.compile(
    r"\b(" + "|".join(re.escape(k) for k in sorted(GLOSSARY, key=len, reverse=True)) + r")\b",
    re.I,
)


def to_portuguese_query(text: str) -> str:
    """Appends Portuguese equivalents of known English terms to the text."""
    terms = [GLOSSARY[m.group(1).lower()] for m in _PATTERN.finditer(text)]
    return f"{text} {' '.join(terms)}".strip()
