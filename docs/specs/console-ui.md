# Spec: Fruition console (web UI)

- Status: UI-1 built 2026-11-25 (login, shell, tenant switcher, Leads, Pack, Settings); UI-2 built
  2026-11-25 (Test call: browser call, transcript, qualifier, live decisions); UI-3 pending backend
- Audience: Fruition team first (run + debug); later a demo for Client A (True Voice Hub)
- Decisions so far (user, 2026-11-25): multi-tenant console from day one, Client A the only
  tenant; separate Next.js app in `web/`; simple login; dark, professional, Fruition brand.

## Stack

- `web/`: Next.js (App Router, TypeScript), Tailwind + shadcn/ui, ElevenLabs React SDK for the
  browser call. Talks only to our FastAPI API; never holds ElevenLabs or Groq keys.
- Next.js server routes proxy `/api/*` to FastAPI, so the session cookie stays same-origin.

## Login and access

- FastAPI owns users: `users` (email, password hash, name, role) and `user_tenants`.
- Roles: `admin` (Fruition team: all tenants, debug panels on), `viewer` (client demo: own
  tenant, debug panels hidden).
- `POST /auth/login` → HttpOnly signed session cookie (12 h). `POST /auth/logout`, `GET /auth/me`.
- Users are created from the terminal: `make user-create EMAIL=… ROLE=admin`. No sign-up page.

## Look

Dark theme from the Fruition design system: accent #5B2D8F (fills) lifted to #B48AE6 for text on
dark, delivery green, integration blue, external amber, Arial, eyebrow labels, 01/02 numerals,
no divider lines. Logo: docs/design/logo (white copy in web/public). Dense tables,
monospace for IDs, phone numbers and latencies. Logo and exact colors: **needed from the user**.

## Layout

```
┌──────────────┬───────────────────────────────────────────────────────────────┐
│ FRUITION     │  Client A · True Voice Hub ▾        pack: qualifier 0.1.0   ⦿ │
│              ├───────────────────────────────────────────────────────────────┤
│ ▣ Overview   │                                                               │
│ ☰ Leads      │                       (page content)                          │
│ ☎ Test call  │                                                               │
│ ≡ Calls      │                                                               │
│ ◇ Pack       │                                                               │
│ ⚙ Settings   │                                                               │
│              │                                                               │
│ debug ●      │                                                               │
│ priyanshu ▾  │                                                               │
└──────────────┴───────────────────────────────────────────────────────────────┘
```

The tenant switcher (top) scopes every page. "debug" is the admin-only toggle that shows the
decision timeline, raw payloads and latencies; off = what the client would see.

## Pages

### Overview (funnel)

```
 Imported   Ready    Called   Qualified  Transferred      Decision p95   Cost / call
   1,240     1,102     640       212         198              420 ms        $0.31
 ───────────────────────────────────────────────────
 Why not qualified           Why rejected at import
 debt_below_7k      ███ 41%  invalid_phone   ███ 38%
 refused_affordab.  ██  27%  no_consent      ██  22%
 refused_card_cl.   █   19%  duplicate_phone █   15%
```

### Leads

```
 [ Drop .csv / .xlsx here or browse ]                 pack ▾  qualifier
 ┌ Last import: client-a-leads.csv · 7 rows · 2 ready · 5 rejected ─────────┐
 │ invalid_phone 1 · no_consent 1 · listed_debt_below_7k 1 · duplicate 1 …  │
 └──────────────────────────────────────────────────────────────────────────┘
 Status: (All) Ready Rejected Called Done        search…
 ID   Name          Phone          State  TZ           Debt    Status    Why
 A1   John Smith    +14155552671   CA     LA           24,000  ready      ·
 A2   Bad Phone     12345          NJ     —            15,000  rejected  invalid_phone
 …                                                    [ Call in browser → ]
 Tabs: Leads · Imports (history) · Do-not-call list
```

### Test call (browser, no telephony, ADR-020)

```
 Lead: A1 John Smith ▾   [ ● Start call ]  [ ■ End ]    00:42
 ┌ Transcript ───────────────────────────┐ ┌ Qualifier ──────────────────────┐
 │ AGENT  Hi, is this John? …            │ │ ✓ Decision maker     yes       │
 │ JOHN   Yes, go ahead.                 │ │ ✓ Total debt         $24,000   │
 │ AGENT  Roughly how much do you owe…   │ │ ✓ Cards              4         │
 │ JOHN   Around twenty-four thousand.   │ │ … Card closure                  │
 │                                       │ │ · Current payment               │
 └───────────────────────────────────────┘ │ · Program payment    $480       │
 ┌ Decisions (debug) ──────────────────────│ · Employment                    │
 │ 12:01:07  answer total_unsecured_debt   └─────────────────────────────────┘
 │           "around 24 thousand" → 24000  rule min_debt ✓   → card_count   212 ms
 │ 12:01:19  objection → credit_score (Groq)  approved_line ✓               388 ms
 └─────────────────────────────────────────────────────────────────────────────
```

Live decisions stream from our API (server-sent events) as `decide_next_step` handles them:
`GET /tenants/{t}/calls/{conversation_id}/events`, replayed from the start of the call. The
session comes from `POST /tenants/{t}/test-call/session` (signed URL + dynamic variables).
The timeline shows for everyone; raw payloads only in debug view.

### Calls (ledger) and call detail

```
 When        Lead         Outcome       Reason              Payment  Dur   Flags
 12:03       John Smith   transferred   —                   $480     2:41  ✓
 11:52       Lou Debt     not_qualified debt_below_7k       —        0:58  ✓
 11:40       Sam S.       dnc           —                   —        0:21  ⚠ scanner
```

Detail: transcript with turn timings · collected answers · closer summary card · evaluation
results (no SSN asked, no savings promise, DNC respected, AI disclosed) · scanner findings ·
decision timeline (debug) · raw ElevenLabs payload (debug).

### Pack (read only)

Flow as a step diagram; lines (verbatim); rules and thresholds; objection answers; data
collection fields. Edits stay in git for now (protected files, human review).

### Settings

Tenant: display name, CSV column mapping, dynamic variables. Users with access (admin only).

## Build order (each page goes live when its API exists)

| Slice | UI | Backend needed |
|---|---|---|
| UI-1 | Login, shell, tenant switcher, Leads (upload, report, table, DNC), Pack | auth + users, `GET /tenants`, pack read endpoint; leads API exists |
| UI-2 | Test call with live decisions | `decide_next_step`, signed ElevenLabs session URL, decision SSE stream |
| UI-3 | Calls, call detail, Overview funnel | post-call webhook, ledger |

Pages without a backend yet show a clear "not built yet" state, not fake data.

## Open

- Debug toggle: admin-only switch (proposed) vs a separate demo URL.
