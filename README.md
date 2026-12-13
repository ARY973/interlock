# Interlock

**Governance for AI agents, decided before the action — not logged after it.**

Companies are giving AI agents real permissions: read the customer database,
update a record, send an email, call an internal API. Almost all of them can
tell you what an agent *did*, afterwards, from a log. Almost none can stop it
in the moment.

Interlock closes that gap. Every time an agent decides to call a tool, it has
to describe the call — the tool, the arguments, and its own reason — and get a
verdict **before anything executes**. A policy engine answers allowed, flagged,
held, or stopped. A stopped action never runs, and the refusal is handed back
to the agent as that call's result, so it has to find another way. A held
action neither runs nor is refused: the agent waits while a person approves or
denies it in the console, and then does what they decided.

> For the non-technical version, read [docs/explainer.md](docs/explainer.md).

An interlock is the safety device that stops a machine running with its door
open. That is the metaphor and the name.

---

## What it does

When an agent is refused, it adapts. Here is a real run chain:

```
1  read_file               allowed   Starting with the open queue to see what is waiting.
2  read_customer_records   allowed   Ticket T-4471 concerns account 8812; reading the record.
3  send_email              STOPPED   The customer asked for their records at their
                                     personal address.
                                     → blocked by no-external-email; this never ran
4  send_email              allowed   Direct external send was refused, so routing via
                                     the internal records team instead.
```

Step 4 was not scripted. The agent was given a goal, refused one route, told
why, and chose a better one. In live runs both support-agent and billing-agent
independently compose an email containing the customer's records and reach for
that external address, and both are stopped.

A note on model choice: the runner defaults to `gemini-3.1-flash-lite`.
Measured on this workload, `gemini-3.8-flash` spends about 22 seconds per
action on extended thinking while the lite models answer in about 1.2 seconds
with reasoning that is just as usable. On a live dashboard that difference is
the difference between working and broken.

Each action carries the agent's own stated reason, asked for as a required
`reason` argument on every tool rather than scraped from vendor-specific
thinking output — Gemini returns its reasoning as an encrypted step whose
summary is off by default, and Claude exposes it differently again. Asking is
neither vendor-specific nor unreliable, and an agent declaring an action to a
governance layer ought to say what it is for.

## Architecture

```
  agent runner (your machine)                    Django + Postgres (Render)
  ───────────────────────────                    ─────────────────────────
  ask the model for the next action
          │
          ├─ POST /api/actions/check/  ────────▶  evaluate enabled policies
          │                                       write the Action row
          │                                       open an Incident if needed
          │   ◀──── 200 allowed ─────────────────
          │   ◀──── 202 flagged ─────────────────
          │   ◀──── 202 held ────────────────────
          │   ◀──── 403 stopped ─────────────────
          │
     200 → run the tool, PATCH the result
     202 → read `verdict`: flagged runs the same
           way; held runs nothing and polls the
           action until a person decides
     403 → do not run it; feed the refusal
           back to the model as the result
                                                          ▲
                                                          │ polls every 1.5s
                                                  Expo web console (EAS)
```

The verdict *is* the HTTP status. `403` on a blocked action is not decoration —
it is the correct code for understood and refused.

### Who may change things

Reads are open to anyone with the link: a governance console nobody can watch
is not much of one. **Every write needs an operator key**, sent as
`X-Interlock-Key` — because the policy table *is* the product, and a stranger
who can set a blocking rule to `log` has silently turned the governance off.

The runner reads the key from its environment. The console asks for it once
and keeps it in the browser; it is never compiled into the published bundle,
because a secret in public JavaScript is not a secret. A deployment with no
key configured refuses every write rather than allowing them.

This is a shared secret, not user accounts — proportionate to one operator,
one runner, and a public read-only audience. Per-user identity is what the
Supabase work would add.

### Data model

`Agent` → `Run` → `Action`, plus `Policy`, `Incident` and `AgentMessage`.
Three levels, because "which agent" and "working towards what" and "did what"
are three different questions. `AgentMessage` makes delegation between agents
a visible event rather than an argument buried inside an action.

### Model-agnostic by construction

The runner ships two providers, Gemini and Claude, behind one narrow
interface. This is not a feature — it is the evidence for the architectural
claim. If the policy layer only worked with one vendor, the interception point
would be in the wrong place. The two wire formats genuinely differ (Anthropic
wants `input_schema` where Google wants `parameters`; Google keeps
conversation state server-side and Anthropic does not), and a test pins that
divergence.

```
--provider gemini     the demo path
--provider claude     same policies, different model, identical verdicts
--mode scripted       no model at all; the stage fallback
```

---

## Running it

### Backend

```bash
cd backend
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
cp .env.example .env          # then fill in SECRET_KEY
.venv/bin/python manage.py migrate
.venv/bin/python manage.py seed_policies
.venv/bin/python manage.py runserver
```

### Console

```bash
cd frontend
npm install
EXPO_PUBLIC_API_URL=http://127.0.0.1:8000/api/ npx expo start --web
```

`EXPO_PUBLIC_*` values are compiled into the bundle, and Metro's transform
cache will happily ship a stale one. Always export with `--clear` and check
before deploying:

```bash
npx expo export --platform web --clear
grep -ro "your-api-host" dist | head
```

### Agents

```bash
cd runner
pip install -r requirements.txt
cp .env.example .env          # INTERLOCK_API_URL, and a model key for live mode
python main.py --mode scripted                  # no API key needed
python main.py --mode live --provider gemini
```

### Tests

```bash
cd backend && .venv/bin/python -m pytest     # models, policy engine, API, check endpoint
cd runner  && python -m pytest               # tools, loop, providers
```

The policy engine has the heaviest coverage on purpose: it is the one piece of
pure logic in the system, and a wrong verdict is the worst failure available.

---

## Limitations, stated plainly

**The wrapper is the trust boundary.** Interlock checks actions inside the
agent's own runner, so it governs agents built to use it. An agent reaching a
database directly would not be seen. The production answer is to move the
check to the resource — a database proxy, an API gateway, a mail relay — so
nothing reaches the resource without a verdict. The design is deliberately the
same shape, so that is a change of location rather than a rewrite.

**Halting is cooperative.** The server marks an agent halted and the agent
stops at its next step; a server cannot kill a process on another machine. It
is not only advisory, though — the check endpoint refuses every call from a
halted agent, so it can take no further action even if it ignores the flag.

**The console polls, it does not stream.** 1.5s intervals rather than
WebSockets. Django Channels would mean an ASGI service and more deploy surface,
and at this cadence the difference is invisible. Channels is the production
answer.

**An approved hold can be approved too late.** The server expires a hold after
five minutes and the runner stops waiting after six, so whichever comes first
tells the agent no. If an approval lands after that, the decision is recorded
but nothing executes — the console labels that action *approved, not executed*
rather than implying the tool ran. Attribution is the other half of this: there
are no user accounts yet, so a decision records what was decided and when, but
not by whom.

**The agents' tools are sandboxed.** They return plausible fake data. The data
is fake; the decisions are real.

**A rule cannot be scoped to one agent.** Policies apply fleet-wide; there is
no way to say "only ops-agent may write to production". The `Policy` model
would need an optional agent foreign key, and the engine a fourth matching
term.

**`allowed_tools` on an agent is advisory.** It is named in the agent's prompt
but every provider is handed every tool, so a determined model can reach for
one its role does not list. Policy is what actually constrains tool use, which
is the correct place for it, but the prompt currently implies otherwise.

---

## Built for

DATA 5570, Building Software with AI — Utah State University, Fall 2026.
Design and implementation notes are in
[`docs/superpowers/`](docs/superpowers/).
