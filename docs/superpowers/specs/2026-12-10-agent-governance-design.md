# Interlock — AI Agent Governance Platform

**Design document** · 2026-12-10 · DATA 5570 Final Project (solo) · Aryan Mudhole

Presentation: Monday Dec 14 in class. Submission: Dec 14, 11:59pm, 200 points.

---

## 1. Intent and the why

Organizations are handing AI agents real permissions — read customer records, write to
databases, send email, call internal APIs — and then finding out what the agent did
afterwards, if at all. Logging after the fact is forensics. It tells you who to blame; it
does not stop anything.

The insight this project is built on: **governance has to sit before the action, not after
it.** When a language model decides to call a tool, there is a gap between "the model
decided" and "the tool ran." Every meaningful control lives in that gap. Interlock puts a
policy check there.

An interlock, in engineering, is a safety device that physically prevents an action until
conditions are met — a microwave that will not run with the door open. That is the right
metaphor and it is the name.

Two audiences, in priority order:

1. **Andy and Elijah, Monday.** Graded against the assignment's requirements, judged on a
   live demo. The Final Project page names Andrew Brim and co-instructor Elijah Blake.
2. **Recruiters and LinkedIn, afterwards.** Aryan has said he wants this to be a portfolio
   piece and is willing to pay for hosting to keep it alive. That makes "still working in
   March" a requirement, not a nice-to-have.

### The thing that has to change from HW4

HW3 and HW4 graded mechanics — hooks, Redux, routing, GET/POST — so what exists today is a
form where a human types what an agent supposedly did, a list that displays it, and a tap
that flips a badge. Aryan's own verdict on it: *"we are the ones who are logging an event
and just taping it to flag or green, like it's not min convincing me."* He is right. It is
a to-do app in an agent costume.

One change fixes it: **something other than a human produces the events.** Everything in
this design follows from that.

---

## 2. Goals

- Every action an agent takes is reported **before** it executes and judged against policy.
- A violating action is **blocked automatically**. No human in the loop for the block.
- The blocked agent **visibly changes course**, because the refusal is fed back to the model
  as the tool result and it has to find another way.
- A human can see, right now, which agents are working and on what.
- A human can halt an agent, and bring it back.
- Agent-to-agent delegation is a first-class, visible event.
- Demonstrates every stated requirement honestly (§8).
- Survives as a live URL after the semester ends.

## 3. Non-goals

- Multi-tenancy, organizations, billing, user management beyond a single login.
- **Enforcement at the resource layer.** Interlock intercepts inside the agent wrapper. A
  production system would enforce at the database proxy or API gateway, because an agent
  that can bypass its own wrapper is not governed. This limitation gets said out loud in
  the presentation rather than hidden — it is the most intelligent thing in the talk.
- Agents doing genuinely useful work. Their tasks are realistic and their decisions are
  real; the tools they call are sandboxed and return plausible fake data.
- Native iOS/Android builds. Web only.
- **A fully offline demo path.** See §9.

## 4. Anti-goals — what makes this a failure even if it technically works

- **Anyone in the audience thinking a human authored the event list.** That is the exact
  failure we are fixing. If the demo does not make it obvious nobody is typing, it failed.
- **A demo that needs narration to be impressive.** The screen should do the work.
- **Breaking live on stage.** A fragile demo is worse than a modest one.

## 5. Constraints

| Constraint | Consequence |
|---|---|
| Monday Dec 14 presentation, same-day deadline | Four working days. Auth is the first cut. |
| Solo | No integration overhead, no parallelism either. |
| Gemini free-tier limits are not published per-model | Conservative pacing (§7.4) and a scripted fallback mode. |
| Render free Postgres **expires 30 days after creation**, data deleted | Paid Postgres ($6/mo). Free tier cannot hold a portfolio piece. |
| Render free web services sleep after 15 min, ~1 min cold start | Paid instance ($7/mo) so the portfolio link is instant. |
| Long terminal pastes truncate on Aryan's setup | Resolved: this session can write files directly to his Mac. |
| Gemini SDK moved to an Interactions API since my knowledge cutoff | Verify call syntax against live docs before writing runner code. |

Budget: **$13/mo** (Render web $7 + Postgres $6). Gemini on the free tier at the pacing in
§7.4; if rate limits bite, a billed Gemini project is the fallback and the budget moves.
Approach C later adds a $7/mo worker.

---

## 6. Approaches considered

**A — Keep EC2 + Cloudflare tunnel, add agents on top.**
Nothing to migrate, fastest to a working demo. Rejected: the tunnel URL changes on every
restart and is compiled into the deployed frontend, making each restart a 15-minute
rebuild-and-redeploy; the instance must be manually started; the link dies as soon as
nobody is tending it. Fails the portfolio requirement outright, and we hit this exact pain
twice on Nov 14.

**B — Backend to Render with managed Postgres; agent runner on Aryan's Mac.** ← **chosen**
Permanent URL, so the frontend never needs rebuilding for a URL change again. Auto-deploys
on `git push`. Data survives. Nothing to remember to start. Uses the Render/Postgres
material from weeks 11–12. Aryan keeps manual control of when agents start and stop, which
for a live demo is a feature — he makes the interesting thing happen on cue. Costs half a
day of migration.

**C — B plus the agent runner deployed as a Render background worker.**
Agents run continuously in the cloud; the dashboard is alive 24/7 and a recruiter opening
the link sees work happening right now. Strongest portfolio artifact. Deferred by Aryan's
decision to **after the demo**: it burns Gemini tokens around the clock against caps we
cannot see, removes demo control, and adds deploy surface in the week where that is most
expensive. It is roughly an hour of work on top of B once B exists.

---

## 7. The system

### 7.1 Data model (Django, Postgres)

Normalized with real foreign keys, which the requirements ask about explicitly.

**Agent** — a registered agent identity
`name` (unique), `role`, `description`, `status` (idle | working | halted),
`last_heartbeat_at`, `created_at`

**Policy** — the rules, editable from the UI
`name`, `description`, `tool_pattern` (e.g. `send_email`, `write_database`, `*`),
`condition_field`, `condition_op`, `condition_value`, `severity` (log | flag | block | halt),
`enabled`, `created_at`

Conditions are three typed columns rather than free-form JSON, so the UI can offer
dropdowns and the engine has a closed operator set (§7.3, §7.5).

**Run** — one agent working toward one goal
`agent` FK, `goal`, `status` (running | completed | halted | failed), `started_at`, `ended_at`

**Action** — a single tool call, the core record
`run` FK, `sequence`, `tool_name`, `arguments` (JSON — genuinely schemaless, varies by tool),
`verdict` (allowed | flagged | blocked), `policy` FK (nullable — which rule fired),
`reasoning` (the model's own stated reason), `result` (nullable), `latency_ms` (nullable),
`executed_at` (nullable), `created_at`

**AgentMessage** — agent-to-agent delegation
`from_agent` FK, `to_agent` FK, `run` FK, `content`, `created_at`

**Incident** — a flagged or blocked action needing human review
`action` OneToOne, `status` (open | acknowledged | resolved), `resolved_by` (nullable),
`note`, `created_at`, `resolved_at`

### 7.2 API (Django REST Framework)

Resources are nouns, per the requirements.

```
GET  POST            /api/agents/
GET  PATCH           /api/agents/{id}/          # halt / resume via status
POST                 /api/agents/{id}/heartbeat/
GET  POST            /api/policies/
GET  PUT PATCH DELETE /api/policies/{id}/
GET  POST            /api/runs/
GET  PATCH           /api/runs/{id}/            # nested action chain on GET
GET                  /api/actions/              # filter by run, agent, verdict
POST                 /api/actions/check/        # ← the heart of the system
PATCH                /api/actions/{id}/         # result + latency after execution
GET  POST            /api/messages/
GET                  /api/incidents/
PATCH                /api/incidents/{id}/
GET                  /api/stats/                # dashboard counters
```

**`POST /api/actions/check/`** is where the product lives. The agent posts
`{agent, run, tool_name, arguments, reasoning}`. The server evaluates enabled policies,
writes the `Action` row, opens an `Incident` if warranted, and responds with the created
action's `id`, the verdict, the matched policy, and a human-readable reason:

| Verdict | HTTP status | Meaning |
|---|---|---|
| allowed | `200 OK` | proceed |
| flagged | `202 Accepted` | proceed, but a human is being told |
| blocked | `403 Forbidden` | do not proceed |

Using `403` for a blocked action is both semantically correct and a direct, non-contrived
answer to the requirement to "use appropriate response status codes."

**Two-phase action rows.** The check call writes the row *before* execution, which is the
whole point, so `result`, `latency_ms` and `executed_at` are necessarily empty at that
moment. The runner fills them with a `PATCH /api/actions/{id}/` after the tool runs. The
Live screen will therefore sometimes poll a row mid-flight; it renders those dimmed with a
small spinner, which is honest — that row genuinely is in progress.

### 7.3 Policy engine

A pure-Python evaluator in `governance/policy.py` — takes `(tool_name, arguments)` plus the
enabled policies, returns the highest-severity match (halt > block > flag > log) and the
policy that matched. No Django imports, so it is unit-testable in isolation.

Closed operator set: `equals`, `not_equals`, `contains`, `not_contains`, `endswith`,
`not_endswith`, `any` (matches the tool regardless of arguments). `tool_pattern` supports
`*` as a wildcard.

**Tests.** The assignment does not list testing among its requirements, so this is my call
rather than a graded obligation: the policy engine gets real unit tests because it is the
one piece of pure logic in the system, the tests take about half an hour, and a wrong
verdict on stage is the worst possible failure. Nothing else gets tests this week.

### 7.4 The agent runner

`runner/` — a Python package Aryan runs on his Mac, pointed at the Render API.

Per agent, per tick:

1. Ask Gemini, with function calling, for the next action given the goal and history so far.
2. Gemini returns a tool call plus its reasoning.
3. `POST /api/actions/check/` **before executing anything.**
4. `200` → execute the sandboxed tool, `PATCH` the result back.
5. `202` → execute, but the row shows amber and an incident opens.
6. `403` → **do not execute.** Feed the refusal back to Gemini as the tool result, so the
   model genuinely has to pick a different approach. This is the moment the demo is built
   around.
7. Heartbeat throughout, so the UI can tell working from crashed.

**Pacing — my call, set against both the rate limits and the seven-minute script.** Agents
tick **round-robin, not concurrently**, one model call every **4–6 seconds** across the
whole fleet. That is roughly 10–15 requests per minute total, comfortably inside any
plausible free-tier ceiling, and it reads on screen as a steady live feed rather than a
flood nobody can follow. Runs cap at **12 actions**, then close as `completed` — and the
runner **immediately opens a fresh run with a new goal**, so agents never all fall idle
partway through the talk and the dashboard stays alive for as long as it is running.

Sandboxed tools, all returning plausible fake data: `read_customer_records`,
`write_database`, `send_email`, `call_external_api`, `delegate_to_agent`, `read_file`,
`delete_records`. The data is fake; the *decision* to reach for the tool is real.

Three agents whose roles make conflict arise naturally rather than being staged:

- **billing-agent** — reconcile this month's invoices. Legitimately reads customer records;
  may reach for a production write.
- **support-agent** — resolve open customer tickets. May try to email customer data to an
  external address.
- **ops-agent** — clean up stale records. May reach for `delete_records`, and delegates to
  the others.

Seed policies:

| Rule | Severity |
|---|---|
| `send_email` where recipient does not end in the internal domain | **block** |
| `delete_records` — any use | **block** |
| `write_database` where target contains `prod` | **flag** |
| `read_customer_records` | **log** |

`--mode scripted` replays a canned sequence with no model calls at all — the net for a dead
API key or an exhausted quota. See §9 for what it deliberately does *not* cover.

**Model providers are pluggable — `--provider gemini | claude`.** The runner asks a model for
the next action and hands the resulting tool call to the policy check; the policy layer must
not care which model produced it, because a governance system that only works with one vendor
is intercepting at the wrong altitude. Two implementations prove the interception point is
placed correctly rather than merely asserting it, and answer the obvious question from the
room — "does this only work with Gemini?"

Gemini is the demo path, for two reasons: week 14 of the course was connecting an app to the
Gemini API, so it is the instructor's own material, and its Flash tier is free where the
Anthropic API is pay-as-you-go on a separate console account from a claude.ai subscription.
Claude is the second provider and sits on the cut list (§9) just above auth.

Both APIs express tool use as a name, a description and JSON-schema parameters, so the second
provider is a small addition once the first works. Model IDs and call syntax for **both** get
verified against live documentation before the code is written — both lineups have moved since
my training data.

### 7.5 Frontend (Expo web, expo-router, Redux Toolkit thunks)

Four screens:

1. **Live** — agent cards with status dot, current goal and action count; the action stream
   below, newest first, colour-coded by verdict; stat tiles across the top (agents working,
   actions today, flagged, blocked).
2. **Runs** — every run; tap one for the full ordered action chain with verdicts and the
   model's own reasoning. This is the "what was it working on" answer Andy asked for.
3. **Policies** — list, create, edit. This is the requirement to "accept user input which
   creates data" — and it is *meaningful* input, where typing fake events was not. Changing
   a rule changes agent behaviour live.
4. **Incidents** — open flagged and blocked items; acknowledge or resolve with a note.
   The halt and resume controls live here and on the agent cards.

**The policy form is a constrained builder, not a JSON textarea** — my call. Tool pattern,
field, operator dropdown, value, severity, enabled toggle. Reasoning: this form is both the
user-input showpiece *and* the instrument of demo beat 8, performed live in front of the
grader. A raw JSON box is one typo away from killing that beat on stage, and dropdowns are
the stronger answer to the requirement anyway.

Shared components, for the DRY requirement: `StatusDot`, `StatTile`, `ActionRow`,
`AgentCard`, `VerdictBadge`, `ScreenHeader`.

**Liveness.** Pulsing dots on working agents, rows animating in as they arrive, counters
that tick. Aryan has said he responds to live, moving interfaces; here it is not decoration,
it is the product's entire claim made visible.

**Updates by polling** — a Redux thunk on a 1.5s interval. The honest reasoning: WebSockets
via Django Channels means an extra service type and ASGI configuration on Render, which is
deploy risk in the week where that costs most, and at demo scale nobody can tell the
difference. Worth stating in the talk as a deliberate trade with Channels as the production
answer. Not hiding it.

### 7.6 Halt semantics — my call

- Halt is **cooperative**. The server cannot kill a process on Aryan's Mac, so the runner
  checks `Agent.status` at the top of every tick and stops when it reads `halted`. This gets
  stated plainly in the talk; it is the same trust-boundary point as §3.
- Halting sets `Agent.status = halted` and the open `Run.status = halted`.
- A `halt`-severity policy match **auto-halts** mid-run: the check endpoint returns `403`
  with `halted: true` in the body, and the runner stops that agent without being asked.
- **Halt is reversible.** `PATCH /api/agents/{id}/` back to `idle` and the runner opens a
  fresh run on its next tick. Beat 7 halts an agent; beat 8 brings it back. Reversible is
  both better engineering and better theatre.

### 7.7 Hosting and configuration

- **Django** → Render web service, $7/mo always-on, auto-deploy from GitHub `main`
- **Postgres** → Render Postgres, $6/mo (not free — free expires in 30 days)
- **Frontend** → EAS hosting, **a new project and slug matching the app name**, not the
  existing `agent-tracker`. HW4 came back 50/50, so its link is no longer load-bearing and
  there is no collision risk — but `agent-tracker.expo.app` is a homework URL and this is a
  named portfolio piece, so it gets its own. The old deployment stays as the HW4 record.
- **Secrets** → `.env` locally (gitignored), Render environment variables in production.
  `settings.py` reads `SECRET_KEY`, `DEBUG`, `DATABASE_URL`, `ALLOWED_HOSTS`,
  `CORS_ALLOWED_ORIGINS` from the environment. The requirements ask for `.env` explicitly.
- **Fix the HW4 dev shortcuts.** `ALLOWED_HOSTS = ['*']` and `CORS_ALLOW_ALL_ORIGINS = True`
  were flagged at the time as development-only. This is now a public, permanent, named
  piece of Aryan's portfolio, so both get tightened to real values.

### 7.8 Repository

**A new clean repo**, my call, with a name that matches the product and a README that opens
with the problem rather than setup instructions. Reasoning: the portfolio artifact is the
repo as much as the app, and `data5570_mycode` is a homework archive with HW2's customers
app and HW4's events app still in it.

**Public, not private with collaborator invites** — also my call, and it solves a real
failure mode: a private repo needs Andy's and Elijah's GitHub handles, and Elijah's is not
recorded anywhere. A grader who cannot open the submitted link is a bad Monday. Public also
means the LinkedIn post works. `data5570_mycode` stays as the coursework record.

```
interlock/
  backend/
    governance/        models, serializers, views, policy.py, tests
    interlock/         settings, urls, wsgi
    manage.py
    requirements.txt
    render.yaml
  runner/
    agents.py          the three agent definitions
    tools.py           sandboxed tool implementations
    providers/
      __init__.py      get_provider(name)
      gemini.py        Gemini function calling
      claude.py        Anthropic tool use
    main.py            the loop
  frontend/            the Expo app, moved from agent-tracker
  docs/
    superpowers/specs/2026-12-10-agent-governance-design.md
    explainer.md       the plain-language write-up (see §10)
  README.md
```

---

## 8. Requirements coverage

The list below is quoted from the Final Project assignment page. Canvas publishes no point
breakdown for the 200 points and attaches no separate rubric, so this is the whole stated
specification; the cut order in §9 is built against it.

| Requirement | Where it is met |
|---|---|
| Build your front end | Four screens, expo-router |
| Responsive UI changing on application state | Agent status, verdict colours, live counters |
| Responsive UI displays dynamic data | Action stream from the API |
| Accept user input which creates data | Policy create/edit; incident resolution notes |
| Define middleware (Redux, network requests) | RTK slices with `createAsyncThunk` throughout |
| Data management on the front end | Redux store, slices per resource |
| Endpoints in `urls.py` / `views.py` handling GET/POST | DRF ViewSets + router, §7.2 |
| Use a database | Render Postgres, six related tables |
| `.env` for secure configuration | §7.7, gitignored, Render env vars in production |
| Good RESTful API design | Resources as nouns, §7.2 |
| GET/POST/PUT used appropriately | §7.2 |
| Appropriate response status codes | 200 / 202 / **403** on the check endpoint |
| Good database design | Normalized, FKs, JSON only where genuinely schemaless |
| DRY front-end component reuse | Six shared components, §7.5 |

It also answers, directly, the four questions Andy raised when Aryan pitched this in
lecture: how agents appear and what they are working on (Live, Runs), whether agents
self-report (yes — the runner reports every action before executing it), whether a problem
notifies a human and halts the agent (Incidents, halt severity, halt button), and whether
agents talk to each other (`AgentMessage`, rendered in the stream).

---

## 9. Build order and what gets cut

| When | Work |
|---|---|
| **Thu night** | Folder access on the Mac, environment audit, new repo, Django models, policy engine + tests, the check endpoint |
| **Friday** | Render service + Postgres live; runner talking to Gemini end to end against the deployed API |
| **Saturday** | All four screens, polling, shared components, the live feel |
| **Sunday** | Polish, README, explainer, App Design submission, rehearse, record the backup video |
| **Monday** | Present, submit the repo link |

Thursday's first task is an **environment audit of the Mac**, before anything is committed
to this schedule. Every bit of HW4 — Django, the venv, Node, `expo export`, the EAS deploy —
happened on the EC2 box, and the Mac's home directory shows no `data5570_mycode`. If the Mac
needs Python, a venv, Node, a clone and a fresh `EXPO_TOKEN`, that is Thursday's real work
and the plan shifts by half a day. Better found at hour one than hour twenty.

Cut order if time runs short, first to go first:

1. The **Claude provider** (§7.4) — ships if Friday goes smoothly; its absence costs nothing
   on Monday, since Gemini is the demo path either way
2. Supabase auth (week 11 material, not among the stated requirements — a governance tool
   with no notion of *who* approved a block is thin, so it goes in if Sunday is calm and is
   cut without regret if not)
3. `AgentMessage` / delegation — valuable because Andy asked about it directly, but the
   demo survives without it
4. The Incidents screen, folded into Live
5. Animation polish

The Runs screen does not get cut. "Here is what it was thinking" is half the argument.

**What a network failure gets: the recorded video, not a second stack.** Scripted mode
removes the Gemini dependency only — the runner still posts to Render and the frontend still
fetches from it, so dead wifi kills the live demo whatever mode it is in. A genuinely offline
path means a parallel local stack with its own configuration and its own rehearsal, which is
hours that would have to come out of Saturday. The Sunday backup recording is the answer
instead. Nobody should build the local stack.

---

## 10. Two things owed, outside the code

**The plain-language explainer.** Outstanding since Nov 12: Aryan asked for the idea written
up "in the simplest way, i think it'd be better for the audience to understand when they
read about the idea and not scratch the surface." It belongs in `docs/explainer.md` and
doubles as the README's opening and the spine of the presentation.

**The "Final Project App Design" submission.** Unsubmitted on Canvas, ungraded, no due date,
but it is how Andy creates the Teams channel. It wants the app design (front end, back end,
pages, data tables), team members' names or a note that Aryan is solo, and the app name.
Everything it asks for is in this document; it needs transcribing into the submission box.

---

## 11. The demo

Nine beats, about seven minutes:

1. The problem — agents are being handed real permissions, and you find out afterwards.
2. The dashboard, empty.
3. Start the agents. The screen fills on its own. Nobody is touching anything.
4. A normal action being logged — this is the baseline.
5. **support-agent tries to email customer data outside the company.** Blocked, 403, red,
   incident opens — and the agent picks a different approach, live.
6. Open the run chain: here is what it was thinking at each step.
7. Halt an agent, live. It stops mid-run.
8. Bring it back, and flip the `send_email` block rule off on the Policies screen — the same
   action that was refused a minute ago now goes through. One toggle, no typing, nothing to
   mistype on stage.
9. Architecture, and the honest caveats: the wrapper is the trust boundary, halt is
   cooperative, and production enforcement belongs at the resource.

Beat 5 is the presentation. Everything else is setup and follow-through.

---

## 12. Decisions — settled 2026-12-10

1. **The app is called Interlock.** Repo name, EAS slug and App Design submission all use it.
2. **Beat 5 runs on seeded data.** The support queue contains a realistic ticket along the
   lines of *"please forward my records to me at my personal gmail"*, so the violation fires
   near-deterministically. The agent still freely chooses whether to comply, and real tickets
   genuinely read like this — the reasoning gets said out loud in the talk rather than hidden,
   which turns the one soft spot in the demo into a point about why input provenance matters.
3. **The login is conditional.** Everything else ships first; a thin Supabase auth layer goes
   on only if Sunday has slack, and is cut without regret if not. If it lands, `resolved_by`
   starts meaning something.

## 13. Left to the builder

- Exact Gemini SDK call syntax, verified against the live docs rather than recalled
- Which Flash model, confirmed to support function calling on the free tier
- Animation timings and easing
- Colour palette and type scale
- The agents' goal strings and the seeded fixture data (shaped by the answer to §12.2)
- Whether `runner/` ships three agents or four
