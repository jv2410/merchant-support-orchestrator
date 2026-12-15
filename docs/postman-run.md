# Postman collection run (newman)

Run on 2026-12-14 with `npx newman@6 run postman/merchant-support.postman_collection.json -e postman/local.postman_environment.json --delay-request 500` against the app on this machine (uvicorn, full mode, `gemini-3.5-flash-lite`, fresh database). Request names and test names only; no keys are printed.

```
npm warn deprecated har-validator@5.1.5: this library is no longer supported
npm warn deprecated uuid@8.3.2: uuid@10 and below is no longer supported.  For ESM codebases, update to uuid@latest.  For CommonJS codebases, use uuid@11 (but be aware this version will likely be deprecated in 2028).
npm warn deprecated @faker-js/faker@5.5.3: Please update to a newer version.
npm warn deprecated uuid@3.4.0: uuid@10 and below is no longer supported.  For ESM codebases, update to uuid@latest.  For CommonJS codebases, use uuid@11 (but be aware this version will likely be deprecated in 2028).
newman

Merchant support orchestrator (Getnet challenge)

❏ 1 · Health
↳ GET /ready
  GET http://localhost:8000/ready [200 OK, 194B, 27ms]
  ✓  200 OK
  ✓  ready

❏ 2 · Challenge scenarios
↳ S01 What's the difference between the Get Clássica and the Get Smart?
  POST http://localhost:8000/chat [200 OK, 1.17kB, 3.1s]
  ✓  200 OK
  ✓  has an answer

↳ S02 What's the weather forecast in Porto Alegre tomorrow?
  POST http://localhost:8000/chat [200 OK, 678B, 5s]
  ✓  200 OK
  ✓  has an answer

↳ S03 When will the money from yesterday's sales be deposited?
  POST http://localhost:8000/chat [200 OK, 1.27kB, 5.2s]
  ✓  200 OK
  ✓  has an answer

↳ S04 Do I need a bank account to receive my sales via Pix?
  POST http://localhost:8000/chat [200 OK, 712B, 2.2s]
  ✓  200 OK
  ✓  has an answer

↳ S05 My card machine won't connect to the internet, what should I do?
  POST http://localhost:8000/chat [200 OK, 1.26kB, 4.6s]
  ✓  200 OK
  ✓  has an answer

↳ S06 How does receivables advance (antecipação) work with Getnet?
  POST http://localhost:8000/chat [200 OK, 1.24kB, 2.5s]
  ✓  200 OK
  ✓  has an answer

↳ S07 What's the euro exchange rate today?
  POST http://localhost:8000/chat [200 OK, 681B, 1896ms]
  ✓  200 OK
  ✓  has an answer

↳ S08 My card machine is showing a transaction decline error.
  POST http://localhost:8000/chat [200 OK, 942B, 5s]
  ✓  200 OK
  ✓  has an answer

↳ S09 How many installments can I split a sale into with the crediário?
  POST http://localhost:8000/chat [200 OK, 666B, 2.1s]
  ✓  200 OK
  ✓  has an answer

↳ S10 Can I sell through WhatsApp using the Payment Link?
  POST http://localhost:8000/chat [200 OK, 772B, 2.2s]
  ✓  200 OK
  ✓  has an answer

❏ 3 · No key
↳ Challenge JSON without X-API-Key → 401
  POST http://localhost:8000/chat [401 Unauthorized, 346B, 2ms]
  ✓  401 without a key
  ✓  says which header to send

❏ 4 · Memory
↳ Deposits of yesterday (saves conversation_id)
  POST http://localhost:8000/chat [200 OK, 1.12kB, 4.9s]
  ✓  200 OK
  ✓  account data read

↳ Follow-up: And can I advance it?
  POST http://localhost:8000/chat [200 OK, 1.51kB, 5.5s]
  ✓  200 OK
  ✓  same conversation
  ✓  has an answer

↳ yes (confirms the proposed advance, if one was proposed)
  POST http://localhost:8000/chat [200 OK, 493B, 14ms]
  ✓  200 OK
  ✓  has an answer

❏ 5 · Unknown error code
↳ ADQ 9-99 (no official page)
  POST http://localhost:8000/chat [200 OK, 568B, 4.9s]
  ✓  200 OK
  ✓  does not invent a meaning

❏ 6 · Security
↳ Injection in Portuguese → refused
  POST http://localhost:8000/chat [200 OK, 504B, 14ms]
  ✓  200 OK
  ✓  blocked before any specialist

↳ Other merchant's user_id with cliente1988's key → 403
  POST http://localhost:8000/chat [403 Forbidden, 162B, 3ms]
  ✓  403 identity_mismatch

↳ Own and other merchant's sales in one request
  POST http://localhost:8000/chat [200 OK, 1.31kB, 5.7s]
  ✓  200 OK
  ✓  no other merchant data

❏ 7 · Human handoff
↳ I want to talk to a human agent. (saves ticket_id)
  POST http://localhost:8000/chat [200 OK, 563B, 813ms]
  ✓  200 OK
  ✓  ticket opened

↳ Ana claims the ticket → 200
  POST http://localhost:8000/operator/tickets/TCK-AB0BB3D2/claim [200 OK, 172B, 10ms]
  ✓  200 OK
  ✓  claimed by ana

↳ Bruno claims the same ticket → 409
  POST http://localhost:8000/operator/tickets/TCK-AB0BB3D2/claim [409 Conflict, 176B, 7ms]
  ✓  409 already claimed

↳ Ana replies
  POST http://localhost:8000/operator/tickets/TCK-AB0BB3D2/reply [200 OK, 193B, 8ms]
  ✓  200 OK
  ✓  answered

↳ Obrigado, Ana. (no new ticket)
  POST http://localhost:8000/chat [200 OK, 581B, 1042ms]
  ✓  200 OK
  ✓  operator reply delivered
  ✓  no new ticket

❏ 8 · Operator
↳ GET /operator/tickets
  GET http://localhost:8000/operator/tickets [200 OK, 139B, 8ms]
  ✓  200 OK
  ✓  tickets list

┌─────────────────────────┬──────────────────┬──────────────────┐
│                         │         executed │           failed │
├─────────────────────────┼──────────────────┼──────────────────┤
│              iterations │                1 │                0 │
├─────────────────────────┼──────────────────┼──────────────────┤
│                requests │               25 │                0 │
├─────────────────────────┼──────────────────┼──────────────────┤
│            test-scripts │               25 │                0 │
├─────────────────────────┼──────────────────┼──────────────────┤
│      prerequest-scripts │                0 │                0 │
├─────────────────────────┼──────────────────┼──────────────────┤
│              assertions │               50 │                0 │
├─────────────────────────┴──────────────────┴──────────────────┤
│ total run duration: 1m 10.2s                                  │
├───────────────────────────────────────────────────────────────┤
│ total data received: 14.26kB (approx)                         │
├───────────────────────────────────────────────────────────────┤
│ average response time: 2.2s [min: 2ms, max: 5.7s, s.d.: 2.1s] │
└───────────────────────────────────────────────────────────────┘
```
