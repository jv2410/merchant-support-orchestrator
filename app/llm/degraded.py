"""Degraded mode: rules and templates instead of an LLM.

Used when no provider key is configured or every provider failed. Nothing in
an answer is generated: routing is by keywords, product answers are extracts
of the retrieved official passages, account answers fill fixed templates
with tool results.
"""

import re

from app.agents.guard import normalize
from app.rag.glossary import to_portuguese_query
from app.state import Entities, Passage, RouterDecision

HUMAN = re.compile(
    r"\b(human|person|agent|atendente|pessoa|humano|fraud|fraude|chargeback|"
    r"don't recognize|não reconheço|nao reconheco)\b",
    re.I,
)
WEATHER = re.compile(r"\b(weather|forecast|temperature|rain|clima|previs[aã]o|chuva)\b", re.I)
CURRENCY = {
    "euro": "EUR",
    "eur": "EUR",
    "dollar": "USD",
    "dólar": "USD",
    "dolar": "USD",
    "usd": "USD",
    "libra": "GBP",
    "pound": "GBP",
    "peso": "ARS",
}
ACCOUNT = re.compile(
    r"\b(yesterday|ontem|declin\w*|recusad\w*|won't connect|n[aã]o conecta|deposited|"
    r"cai (o |meu )?dinheiro|my (card )?machine|minha maquininha|my receivables|"
    r"meus receb[ií]veis)\b"
    r"|vendas? de hoje|today'?s sales|sales (from|of) today|esta semana|this week|\bis my\b"
    r"|right now|tenho (para|a) receber|meu dep[oó]sito|my deposits?\b"
    r"|\bmy (get )?(smart|cl[aá]ssica|machines?)\b|minhas? maquininhas?",
    re.I,
)
CITY = re.compile(r"\b(?:in|em)\s+([A-ZÁ-Ú][\wÀ-ú]+(?:\s+[A-ZÁ-Ú][\wÀ-ú]+)*)")
# Getnet / merchant vocabulary (EN and PT, accent-free stems). A message with none of these,
# and no account, weather or currency signal, is out of scope in degraded mode.
DOMAIN = re.compile(
    r"\b(getnet|maquin\w*|machine|terminal|venda\w*|vend\w*|sale\w*|sell\w*|pix|cart(a|o)\w*|card"
    r"|credit\w*|cr(e|é)dit\w*|debit\w*|d(e|é)bit\w*|crediario|parcel\w*|install\w*|antecip\w*|advanc\w*"
    r"|receb\w*|receiv\w*|deposit\w*|conta|account|taxa\w*|tarifa\w*|fee\w*|rate\w*|link|pagament\w*"
    r"|pay\w*|boleto|estorn\w*|refund\w*|chargeback|contesta\w*|smart|classica|cl(a|á)ssica|tap"
    r"|erro\w*|error\w*|adq|wi-?fi|internet|concilia\w*|reconcil\w*|voucher|vale|checkout|antifraude"
    r"|fraud\w*|split|tef|emprestimo|empr(e|é)stimo|loan|bandeira\w*|brand\w*|cobran\w*|billing"
    r"|recorrent\w*|recurring|assinatura\w*|subscription\w*|ativ\w*|activat\w*|entrega\w*|deliver\w*"
    r"|manuten\w*|maintenance|repair|quebr\w*|broke\w*|recarga\w*|top-?ups?|imposto|dirf|cnpj|mei"
    r"|loja|store|cliente\w*|customer\w*|merchant\w*|transfer\w*|limite\w*|limit\w*|portal|app"
    r"|aplicativo|offline|online|recusad\w*|declin\w*|dinheiro|money|cpf|whatsapp|turist\w*|tourist\w*"
    r"|moeda\w*|currenc\w*|biometri\w*|operador|operator|atendente|human\w*|pessoa|person"
    r"|nota fiscal|notas fiscais|invoice\w*|nfe?)\b",
    re.I,
)
PT_HINT = re.compile(r"[ãõçáéíóú]|\b(quando|como|minha|meu|qual|preciso|posso|vendas)\b", re.I)


def route(message: str) -> RouterDecision:
    language = "pt" if PT_HINT.search(message) else "en"
    words = {w.lower() for w in re.findall(r"[\wÀ-ú]+", message)}
    currency = next((code for word, code in CURRENCY.items() if word in words), None)
    if HUMAN.search(message):
        intents, plan = ["human"], ["escalation"]
    elif WEATHER.search(message) or currency:
        intents, plan = ["general_web"], ["knowledge"]
    elif ACCOUNT.search(message):
        intents, plan = ["account"], ["support"]
    elif not DOMAIN.search(normalize(message)):
        intents, plan = ["out_of_scope"], ["knowledge"]
    else:
        intents, plan = ["product"], ["knowledge"]
    city = CITY.search(message)
    return RouterDecision(
        intents=intents,
        confidence=0.5,
        plan=plan,
        search_query_pt=to_portuguese_query(message),
        entities=Entities(
            city=city.group(1) if city else None,
            currency=currency,
            date="tomorrow" if re.search(r"tomorrow|amanh", message, re.I) else None,
        ),
        language=language,
    )


def support_tools_for(message: str) -> list[tuple[str, dict]]:
    if re.search(r"declin|recusad|error|erro", message, re.I):
        return [("get_transactions", {"status": "declined"})]
    if re.search(r"machine|maquininha|connect|conect|internet|wi-?fi", message, re.I):
        return [("get_terminal_status", {})]
    return [("get_receivables", {})]


TEXT = {  # fixed wording of the degraded answers, in the language of the message
    "en": {
        "unreadable": "I could not read your account data right now.",
        "no_sales": "No sales on {date}, so nothing is scheduled.",
        "expected": "expected on",
        "total": "Total net: {total}.",
        "no_decline": "No declined sale found. Please tell me the code shown on the machine.",
        "code": "code",
        "last_seen": "last seen",
        "last_error": "last error",
        "account": "Your account data:",
        "pages": "Degraded mode, no language model available. "
        "Excerpts from Getnet's official pages:",
        "unavailable": "That information is unavailable right now.",
        "on": "on",
        "rain": "chance of rain",
        "as_of": "as of",
        "source": "Source",
        "no_account_data": "I couldn't check your account data right now. "
        "If you want, I can forward your question to a human agent.",
        "own_data_only": "I can only show your own account data ({merchant}); "
        "I don't access another merchant's data.",
    },
    "pt": {
        "unreadable": "Não consegui ler os dados da sua conta agora.",
        "no_sales": "Nenhuma venda em {date}, então não há depósito agendado.",
        "expected": "previsto para",
        "total": "Total líquido: {total}.",
        "no_decline": "Nenhuma venda recusada encontrada. "
        "Me diga o código que aparece na maquininha.",
        "code": "código",
        "last_seen": "visto por último em",
        "last_error": "último erro",
        "account": "Dados da sua conta:",
        "pages": "Modo degradado, sem modelo de linguagem. Trechos das páginas oficiais da Getnet:",
        "unavailable": "Essa informação não está disponível agora.",
        "on": "em",
        "rain": "de chance de chuva",
        "as_of": "em",
        "source": "Fonte",
        "no_account_data": "Não consegui consultar os dados da sua conta agora. "
        "Se quiser, encaminho sua pergunta para um atendente.",
        "own_data_only": "Só posso mostrar os dados da sua própria conta ({merchant}); "
        "os de outro lojista eu não acesso.",
    },
}
WORDS_PT = {
    "debit": "débito",
    "credit": "crédito",
    "pix": "Pix",
    "voucher": "voucher",
    "scheduled": "agendado",
    "paid": "pago",
    "declined": "recusada",
    "approved": "aprovada",
}


def _w(word: str, lang: str) -> str:
    return WORDS_PT.get(word, word) if lang == "pt" else word


OTHER_MERCHANT = re.compile(
    r"\bclient[e]?\s?(\d{3,})\b|\b(?:other|another) merchant\b|\boutr[oa] lojista\b", re.I
)


def mentions_other_merchant(message: str, merchant_id: str) -> bool:
    """The message names a merchant id that is not the caller's, or asks for another merchant."""
    for match in OTHER_MERCHANT.finditer(message):
        if match.group(1) is None or match.group(1) not in merchant_id:
            return True
    return False


def account_answer(results: list[dict], lang: str = "en") -> str:
    t = TEXT[lang]
    lines = []
    for item in results:
        tool, data = item["tool"], item["result"]
        if "error" in data:
            lines.append(t["unreadable"])
        elif tool == "get_receivables":
            rows = data["receivables"]
            if not rows:
                lines.append(t["no_sales"].format(date=data["sale_date"]))
            for r in rows:
                lines.append(
                    f"- {_w(r['method'], lang)}: {r['net_brl']} "
                    f"{t['expected']} {r['expected_date']}"
                    f" ({_w(r['status'], lang)})"
                )
            if rows:
                lines.append(t["total"].format(total=data["total_net_brl"]))
        elif tool == "get_transactions":
            rows = data["transactions"]
            if not rows:
                lines.append(t["no_decline"])
            for tr in rows:
                lines.append(
                    f"- {tr['created_at']}: {tr['amount_brl']} {_w(tr['status'], lang)}"
                    + (
                        f", {t['code']} {tr['decline_code']} ({tr['decline_reason']})"
                        if tr.get("decline_code")
                        else ""
                    )
                )
        elif tool == "get_terminal_status":
            for m in data["terminals"]:
                lines.append(
                    f"- {m['model']} ({m['terminal_id']}): {m['status']} via "
                    f"{m['connection']}, {t['last_seen']} {m['last_seen']}"
                    + (f", {t['last_error']} {m['last_error']}" if m.get("last_error") else "")
                )
    return t["account"] + "\n" + "\n".join(lines)


def extractive_answer(
    passages: list[Passage], limit: int = 2, chars: int = 350, lang: str = "en"
) -> str:
    parts = []
    for p in passages[:limit]:
        text = " ".join(p.text.split())[:chars].rsplit(" ", 1)[0]
        parts.append(f"[{p.n}] {p.title}: {text}…")
    return TEXT[lang]["pages"] + "\n" + "\n".join(parts)


def web_answer(tool: str, result: dict, lang: str = "en") -> str:
    t = TEXT[lang]
    if "error" in result:
        return t["unavailable"]
    if tool == "get_weather":
        return (
            f"{result['city']} {t['on']} {result['date']}: {result['summary']}, "
            f"{result['temp_min_c']}–{result['temp_max_c']} °C, "
            f"{result['precipitation_probability_pct']}% {t['rain']}."
            f"\n\n{t['source']}: {result['source']}."
        )
    if tool == "get_exchange_rate":
        base, quote = result["pair"].split("/")
        return (
            f"1 {base} = {result['rate']:.2f} {quote} ({base}→{quote}) {t['as_of']} "
            f"{result['as_of']}.\n\n{t['source']}: {result['source']}."
        )
    hits = result.get("results", [])
    return "\n".join(f"- {h['title']}: {h['url']}" for h in hits) or "No results found."
