"""Sends the 10 challenge requests to a running service and prints route, tools and sources.

Standard library only, so it runs with any Python 3: `python3 scripts/run_scenarios.py`.
Options: --url http://localhost:8000  --key demo-key-cliente1988  --user cliente1988
"""

import argparse
import json
import urllib.request

SCENARIOS = [
    "What's the difference between the Get Clássica and the Get Smart?",
    "What's the weather forecast in Porto Alegre tomorrow?",
    "When will the money from yesterday's sales be deposited?",
    "Do I need a bank account to receive my sales via Pix?",
    "My card machine won't connect to the internet, what should I do?",
    "How does receivables advance (antecipação) work with Getnet?",
    "What's the euro exchange rate today?",
    "My card machine is showing a transaction decline error.",
    "How many installments can I split a sale into with the crediário?",
    "Can I sell through WhatsApp using the Payment Link?",
]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="http://localhost:8000")
    ap.add_argument("--key", default="demo-key-cliente1988")
    ap.add_argument("--user", default="cliente1988")
    args = ap.parse_args()
    for i, message in enumerate(SCENARIOS, start=1):
        body = json.dumps({"message": message, "user_id": args.user}).encode()
        req = urllib.request.Request(
            f"{args.url}/chat",
            data=body,
            headers={"Content-Type": "application/json", "X-API-Key": args.key},
        )
        with urllib.request.urlopen(req, timeout=120) as resp:
            out = json.load(resp)
        print(f"\n[{i}] {message}")
        print(
            f"    route: {' > '.join(out['route'])} | tools: {out['tools_used']} | "
            f"mode: {out['mode']} | {out['latency_ms']} ms"
        )
        print("    " + out["answer"].replace("\n", "\n    "))
        for s in out["sources"]:
            print(f"    source: {s['url']}")


if __name__ == "__main__":
    main()
