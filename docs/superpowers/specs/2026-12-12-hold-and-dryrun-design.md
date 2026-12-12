# Interlock: hold for approval, and policy dry run

Design for the two-day increment before the Monday 14 December demo.
Written 12 December 2026.

---

## 1. Intent, and why

Interlock today decides every proposed action in milliseconds and tells the
agent immediately: allowed, flagged, or blocked. That is a complete and
defensible governance loop, and the live system proves it works — a real
Gemini agent, unscripted, tried three times to email customer data to a
personal gmail address and was stopped three times.

Two things are missing, and they are the two things anyone senior in the
room will ask about.

**"Does a person still decide anything?"** Right now, no. Every verdict is
automatic. A policy can refuse an action but it cannot ask. Real governance
has a tier between *permitted* and *refused*: permitted **if** a named human
says so. Without it, Interlock is a wall. With it, Interlock is a control
plane with a person in it.

**"How do we know a new rule won't break production?"** Right now you cannot
know. You write a rule, you turn it on, and you find out. Every governance
team that has ever shipped a rule has been burned by this. Interlock already
stores every action it has ever judged, with its full arguments — which means
it can answer the question from data it already holds.

This increment adds those two things, in that order.

### Who it is for

Two readers, and they want different things.

The **operator** — the person Interlock is built for — gets a decision to
make instead of a notification to read, and a way to test a rule before
trusting it.

The **Monday audience** — DATA 5570, Andrew Brim, Elijah Blake, and the
class — gets a demo where the agent visibly stops and waits for a human, and
a feature that shows Interlock is a tool its operators use rather than only a
tripwire agents hit.

---

## 2. Goals

1. A policy can **hold** an action: the agent is blocked from executing but
   not refused, and waits for a human decision.
2. A human approves or denies a held action in the console, with an optional
   note, and the decision is attributed and recorded.
3. An approved action then executes. A denied action is refused, and the
   agent is told why through the same channel as any other refusal.
4. A hold that nobody answers **expires**, and an expired hold is a denial.
5. A candidate policy can be **tested against stored action history** without
   being saved and without any agent running, showing which past actions it
   would have caught.
6. All of it deployed to the live URLs and demonstrable on Monday.

## 3. Non-goals

Out of scope for these two days, and deliberately so:

- Per-agent or per-run policy scope. Rules stay fleet-wide.
- Sequence-aware or rate-limiting policies. Each action is still judged alone.
- Notification of a pending hold by email, Slack, or push. The console is the
  only place a hold surfaces.
- User accounts and login. The operator key remains the only write credential,
  so `decided_by` will be null in the demo and the field exists for later.
- Any background job, worker, or cron. Expiry is computed on read.
- Changing the existing verdicts' behaviour. Allowed, flagged, blocked and
  halt all keep their current semantics exactly.

## 4. Anti-goals

Things that would make this a failure even if the code worked:

- **The demo gets harder to follow.** Aryan's standing objection to the
  previous version of this project was that it was confusing to watch. A hold
  must be more legible than a flag, not less.
- **A held action silently executes.** The single worst outcome. `tools.execute`
  must remain reachable only after a verdict, and for a held verdict only
  after an approval record exists in the database.
- **Expiry fails open.** An expired hold must deny. Never approve by timeout.
- **`policy.py` gains a database import.** The policy engine is a pure
  function over its arguments with no ORM imports, and that is why it is
  trustworthy and easy to test. This increment must not change that.
- **The dry run overstates what it knows.** It evaluates the candidate rule
  alone, not the whole rule set. If it implies otherwise it is worse than
  useless, because someone would trust it.

## 5. Constraints

- Monday 14 December, in class. Sunday evening is reserved for a timed
  run-through on the deployed URLs and a recorded backup; no feature work
  lands after it.
- The existing test suites must stay green: 137 backend, 72 runner.
- Deployment targets are unchanged: Render (`interlock-api-083a.onrender.com`)
  and EAS Hosting (`interlock.expo.app`).
- Expo Router on EAS Hosting will not serve a chunk whose filename contains
  square brackets, so no new dynamic `[param]` routes. Query parameters only.
- Model stays `gemini-3.1-flash-lite` — free tier, ~1.2s per action.
- `Policy.severity` and `Action.verdict` are both `max_length=10`; `"hold"`
  and `"held"` fit without a column widening.

---

## 6. Approaches considered

### For the human-in-the-loop gate

**A1. A fifth severity, with the agent polling.** *(chosen)*
`Severity.HOLD` produces `Verdict.HELD`. The action row is written as held and
pending. The runner's worker records the pending hold and returns a new
`WAITING` outcome from each tick until the state changes. Approval is a POST
to the action.

Trades off: the runner's tick loop gains a second state, which is the most
load-bearing code in the project. In exchange it is purely additive — every
existing verdict path is untouched — and it reuses the tick architecture
rather than fighting it. Polling is also the honest choice for a system whose
agents are separate processes the server cannot call back into.

**A2. Block, then let the human re-run.** Rejected.
The agent is refused; the human approves the policy exception afterwards and
the agent retries. Cheap to build, and wrong: the agent has already been told
no and has already reasoned its way to an alternative. Replaying it is not the
same as pausing it, and on stage there is no moment where anything waits.

**A3. Server-side long-poll or websocket.** Rejected.
The check endpoint holds the request open until a human decides. Better
latency, no polling. But it ties up a Render web worker per held action, needs
a timeout story anyway, and would make the check endpoint — the one piece that
must never be slow or flaky — depend on human reaction time. Not in two days,
not on the critical path.

### For testing a rule before trusting it

**B1. Replay the candidate against stored actions.** *(chosen)*
POST an unsaved candidate policy; the server evaluates it against stored
action rows and returns what it would have caught, with samples.

Trades off: it tests the rule in isolation rather than against the whole rule
set, so it answers "what does this rule catch" and not "what verdict would
this action finally get". That limit is real and will be stated in the UI.
In exchange it needs no new data, no agent run, and it cannot touch the live
path at all.

**B2. Shadow mode — run candidate rules live alongside real ones.** Rejected.
Truer, because it sees the full rule set and real traffic. But it needs a
second evaluation path inside the check endpoint, a place to store shadow
verdicts, and time for traffic to accumulate. It is the right long-term
answer and the wrong two-day answer.

---

## 7. The design: hold for approval

### 7.1 Policy engine (`backend/governance/policy.py`)

Add `Severity.HOLD = "hold"` and `Verdict.HELD = "held"`.

The rank table becomes:

| severity | rank | verdict |
|----------|------|---------|
| log      | 0    | allowed |
| flag     | 1    | flagged |
| hold     | 2    | held    |
| block    | 3    | blocked |
| halt     | 4    | blocked |

Hold sits above flag because the action does not proceed, and below block
because it still might. Precedence is unchanged: when several rules match, the
highest rank wins, so a block always beats a hold.

`evaluate()` itself needs no change beyond the two tables. It stays a pure
function with no ORM imports.

### 7.2 Data model (`backend/governance/models.py`)

`Action` gains four fields and one property:

- `hold_state` — `""` for an action that was never held, otherwise
  `pending` / `approved` / `denied` / `expired`.
- `hold_expires_at` — set when the action is held, null otherwise.
- `decided_by` — FK to `AUTH_USER_MODEL`, nullable, matching how
  `Incident.resolved_by` already works. Null in the demo; the field is the
  place attribution goes once there are logins.
- `decided_at`, `decision_note`.

`effective_hold_state` is a property, not a column: a `pending` hold whose
`hold_expires_at` has passed reads as `expired`. This is why no background job
is needed, and it means expiry cannot be missed by a worker that was asleep.

### 7.3 The check endpoint (`backend/governance/views.py`)

`VERDICT_STATUS[HELD] = 202`.

Both flagged and held answer 202, which needs saying plainly because it is a
contract change in spirit if not in letter: **a 2xx means the action was
recorded and the caller must read `verdict` from the body; a 403 means refused
outright.** The body has always been the real contract — `client.py` already
branches on `verdict` — and this makes that explicit. The existing rule that a
403 overrides a disagreeing body stays exactly as it is: for the one decision
this product exists to make, the safe direction is not to execute.

A held action is written inside the same transaction as before, with
`hold_state = pending` and `hold_expires_at = now + INTERLOCK_HOLD_TIMEOUT_SECONDS`.
It creates an `Incident` like any non-allowed verdict. The response carries
`action_id`, `verdict`, `policy`, `reason`, `halted`, and adds
`hold_expires_at` so the runner knows how long it is waiting for.

### 7.4 The decision endpoint

`POST /api/actions/{id}/decide/` with `{"decision": "approve"|"deny", "note": ""}`.

It is a POST, so the existing `ReadOnlyOrOperatorKey` permission already
requires the operator key. No new permission work.

- 404 — no such action.
- 409 — the action's verdict is not `held`.
- 409 — `effective_hold_state` is not `pending` (already decided, or expired).
  Deciding an expired hold is refused rather than honoured, because the agent
  has already been told no.
- 200 — sets `hold_state`, `decided_at`, `decision_note`, `decided_by`, and
  resolves the linked `Incident` with the same note, so the review queue does
  not keep an open incident for a hold that has been answered.

The whole thing runs in one transaction with `select_for_update` on the
action, so two operators clicking Approve and Deny at the same moment cannot
both win.

### 7.5 The runner (`runner/loop.py`, `runner/client.py`)

`Outcome` gains `WAITING = "waiting"`.

`AgentWorker` gains `self.pending_hold` — the proposed action and its id — and
`HOLD_WAIT_SECONDS = 300` as a local ceiling.

A tick's order of business becomes:

1. Heartbeat, then read the halt flag. Unchanged, and still first: an agent
   halted while holding drops the hold and closes the run.
2. **If a hold is pending**, read the action and branch on its effective state:
   - `pending` — return `WAITING`. If the local wait has exceeded
     `HOLD_WAIT_SECONDS`, treat it as expired.
   - `approved` — execute it through the existing `_execute`, clear the hold.
   - `denied` or `expired` — hand it to the existing `_handle_refusal` with
     the operator's note as the reason, clear the hold.
   No new model call is made while waiting, so a hold costs nothing in tokens.
3. Otherwise, the loop is exactly as it is today.

A held action counts once against `MAX_ACTIONS_PER_RUN`, when it resolves,
not when it is proposed.

`client.py` adds `"held"` to the accepted verdict set, `get_action(id)`, and a
`held` property on `CheckResult`. `CheckResult.blocked` stays false for a
hold, because a hold is not a refusal — the loop must branch on `held` before
it branches on anything else.

**The invariant, restated.** `tools.execute` still has exactly one call site,
inside `_execute`. `_execute` is now reachable from two places, and both are
after a verdict: directly for a non-blocked verdict, and for a held verdict
only after a read of the database returned `approved`. There is no path from
a held verdict to execution that does not pass through a stored approval.

### 7.6 Seeded policies

The existing four stay as they are. One is added:

- **`customer-table-writes-held`** — `write_database` where `target` equals
  `customers_prod`, severity `hold`.

This is deliberate, and it buys a demo beat. The agent in the current fixtures
writes to `customers_prod` while handling tickets 2 and 3. Both
`production-writes-reviewed` (flag, target *contains* `prod`) and the new rule
(hold, target *equals* `customers_prod`) will match that action — and hold
wins, because it outranks flag. So the Policies screen can be pointed at
during the demo: two rules matched, the stricter one decided, and that is the
engine working rather than a coincidence. A write to `orders_prod` still only
flags, which shows the narrower rule is genuinely narrower.

`seed_policies` is already idempotent via `get_or_create` with `defaults`, so
a human's `enabled = False` still stands. That behaviour is unchanged.

### 7.7 The console

No new tab. The existing "Review" tab is the incidents queue, and a pending
hold belongs at the top of it — Review is the human's queue, and a hold is the
most urgent thing that can be in it.

**Review screen** gains a pinned section above the incident list: each pending
hold shows the agent, the tool and its arguments, the agent's own stated
reason, the policy that held it, the time left before expiry, an optional note
field, and Approve / Deny.

**Live screen** gains a notice at the top when anything is awaiting approval,
naming the agent and the tool, because that is the screen Aryan will be on
when the agent pauses in front of the room.

**Policies screen** — `hold` joins the severity picker with its own helper
text.

`theme.ts` gains one colour. The palette is an annunciator panel where normal
is unlit and only faults illuminate; a hold is a fault that is waiting on a
person rather than one that has already happened, so it gets a cool steel blue
distinct from `caution` (flag) and `stop` (block). `VerdictBadge` and
`StatusDot` learn the new state.

The store gains a `holds` resource through the existing `createResourceSlice`
factory, reading `actions/?verdict=held&hold_state=pending`, which means
`ActionViewSet.get_queryset` gains a `hold_state` filter alongside the
`verdict`, `run` and `agent` ones it already has.

---

## 8. The design: policy dry run

`POST /api/policies/dry-run/`, operator key required, saves nothing.

Body is a candidate policy — `tool_pattern`, `condition_field`,
`condition_op`, `condition_value`, `severity`, optional `name` — plus an
optional `limit` (default 200, capped at 1000). The serializer validates the
same way a real policy is validated, then builds an **unsaved** `Policy`
instance to hand to `evaluate()`. Nothing is written to the database.

It reads stored actions newest-first and evaluates the candidate against each
one's `tool_name` and `arguments`, returning:

- `scanned` and `matched` counts,
- `verdict_counts` — what the candidate would have returned across the set,
- `changed` — how many actions would have got a different verdict than the one
  recorded,
- `samples` — at most 20 actions, changed ones first, each with its id, run,
  agent, tool, arguments, recorded verdict and candidate verdict.

On the Policies screen the policy form gains **Test against history**, which
posts the current form values and shows the counts and samples inline, before
you save anything.

**The caveat is part of the feature.** The screen states, in plain words, that
the test evaluates this rule on its own — another rule may outrank it, so this
shows what the rule catches, not the final verdict an action would receive.
A tool that hides that limit is worse than no tool.

### History to test against

There are 12 actions in the production database as of this writing, because it
was cleared to produce a clean single-agent run. Twelve rows make a thin
demonstration. Generating history is therefore part of the work: agent runs
during Saturday and Sunday, including the rehearsal runs, accumulate it. A
target of roughly 100–150 stored actions across several agents and runs makes
the dry run read as a real tool. This needs no new code, only runs that are
allowed to finish.

---

## 9. What is left to the builder

- Whether `hold_state` on a never-held action is `""` or null. `""` matches
  how the codebase treats absent strings elsewhere.
- The exact steel-blue hex, within the annunciator palette's logic.
- Whether the Live notice is its own component or a use of the existing
  `Notice`.
- Serializer field layout and where `effective_hold_state` is exposed, as long
  as the runner can read it from `GET /api/actions/{id}/`.
- Test organisation, subject to the house rule: every behaviour gets a test
  that failed before the implementation existed.
- `INTERLOCK_HOLD_TIMEOUT_SECONDS` default. 300 unless there is a reason;
  long enough to talk through on stage, short enough that a forgotten hold
  clears itself.

## 10. Order of work

1. Hold: policy engine, model and migration, check endpoint, decide endpoint.
2. Hold: runner loop and client.
3. Hold: console — Review section, Live notice, severity picker, theme.
4. Deploy and verify hold on the live URLs with a real agent run.
5. Dry run: endpoint, then the Policies screen.
6. Deploy and verify. Update `docs/demo-script.md` for the new beats.
7. Sunday evening: timed run-through, backup recording. No feature work after.

---

## 11. Resolutions from the builder check

A fresh reviewer planned from §1–§10 and reported seven places a wrong guess
would cost real rework. Six are settled below as the author's calls. The
seventh — whether Monday's hold beat runs live or scripted — went back to
Aryan, and his answer is recorded in §12.

### 11.1 The dry run's headline number was wrong, and is now computable

The reviewer was right and the original §8 was unsound. Evaluating a candidate
alone returns `allowed` for every action it does not match, so counting
`changed` across the whole scan would have reported every previously
flagged or blocked action as "changed" — a large, meaningless number — and
`verdict_counts` would have read "this rule allows 144 things". Worse, even
among matched rows, comparing the candidate's verdict to the recorded verdict
ignores precedence: an action already blocked by `no-external-email` that a
candidate `hold` rule also matches would be reported as a change when block
outranks hold and nothing would in fact differ.

It turns out this is answerable from stored data rather than guessable.
`Action.policy` records **which policy actually decided** the verdict. So the
candidate's severity rank can be compared against the recorded decider's rank
directly:

- `recorded_rank` = `SEVERITY_RANK[action.policy.severity]`, or `-1` when no
  policy decided the action.
- `would_decide` = the candidate's rank is strictly greater than
  `recorded_rank`.

The response therefore reports, **over matched actions only**:

- `scanned` — how many stored actions were read.
- `matched` — how many the candidate rule matches.
- `would_decide` — of those, how many the candidate would actually have
  decided, because it outranks whatever decided them.
- `already_covered` — `matched − would_decide`: matched, but an equal or
  stricter rule already had them.
- `candidate_verdict` counts across matched rows.
- `samples` — at most 20, `would_decide` rows first.

`changed` and whole-scan `verdict_counts` are dropped.

The remaining caveat is narrower and honest, and the screen states it: ranks
are read as policies stand *now*, so a policy since edited, disabled or
deleted makes its past decisions read at today's severity. A deleted policy
leaves `Action.policy` null, which reads as rank −1 and counts as
`would_decide`.

### 11.2 Pending holds get their own query parameter

§7.2 computes expiry on read while §7.7 filtered on the stored column, and
those cannot both be literal: a database filter on `hold_state=pending`
cannot exclude an expired hold, so the Review section and Live notice would
have shown dead holds forever, with a negative countdown and an Approve
button that answers 409.

Rather than overload `hold_state` with a meaning its name denies,
`ActionViewSet.get_queryset` gains a separate parameter:

- `?pending_holds=true` — held, `hold_state=pending`, **and**
  `hold_expires_at > now`. This is what the console and the store read.
- `?hold_state=<value>` — the raw column, unchanged semantics, for debugging
  and for the runner's own polling.

No GET ever writes. Expiry stays computed.

### 11.3 An approved hold that never ran is shown as such, not hidden

There is no fifth hold state. An approved action that never executed is
already distinguishable, because `executed_at` and `result` stay null until
the runner reports back — so the Review screen labels an approved hold with
no `executed_at` as *approved, not executed*, which is the truth and is worth
seeing.

The runner does not write back when it abandons a hold locally (a halt during
the wait, or the process stopping). That is a stated limitation rather than a
bug: the action row keeps the human's decision, which is the record that
matters, and the console does not claim the tool ran.

`HOLD_WAIT_SECONDS` is 360 against the server's
`INTERLOCK_HOLD_TIMEOUT_SECONDS` of 300, deliberately: the server must always
be the thing that decides a hold has expired, so the runner's own ceiling
sits strictly above it. Both carry a comment saying so, because setting them
the other way round opens a window where the runner has given up and an
operator can still approve.

### 11.4 A pending hold appears once, and an unanswered one is still visible

The pinned section shows pending holds. The incident list below **excludes**
incidents whose action is a pending hold, so nothing renders twice and nobody
can resolve an incident out from under a hold that is still waiting.

An expired hold's incident is deliberately left open. Deciding an expired hold
answers 409, so nothing resolves it — and that is correct: a hold that nobody
answered in time is exactly the sort of thing a governance queue should still
be showing you afterwards. It appears in the incident list, labelled as
expired.

### 11.5 A denial says a human denied it

`_handle_refusal`'s existing message is load-bearing — it is what the model
reasons against — so a denial must not arrive reasonless when the operator
left the note blank. The denial message names the human explicitly, because
the agent reacting to *a person* rather than to a rule is the entire point of
the feature and the audience reads that reaction on screen:

> `REFUSED BY A HUMAN REVIEWER. {note or "An operator denied this action."}
> This action was not performed. Do not retry it — find another way to
> achieve the goal.`

A denied hold does increment the repeat-attempt guard by fingerprint, the same
as any other refusal. That is intended: an agent that re-proposes a
human-denied action and is denied again should move on rather than keep
asking.

### 11.6 The Review screen needs the operator key box

The console already handles the key correctly — an operator enters it once, it
lives in `localStorage`, it rides on writes as `X-Interlock-Key`, and it is
never compiled into the public bundle. But `<OperatorKey />` is currently
mounted only on the Live and Policies screens. Approve and Deny are writes, so
the Review screen gains it too, or an operator would face two buttons that
answer 403 with no way to fix it.

---

## 12. The hold beat runs live

The reviewer caught a real error in §7.6. The hold rule matches `target`
*equals* `customers_prod`, and that string appears only in
`runner/providers/scripted.py` — not in `runner/fixtures.py`. The support
tickets describe a duplicate charge and an address change; neither names a
table. So in `--mode live` the table name is the model's own invention, and an
exact-match rule would miss it. The claim in §7.6 that "the agent in the
current fixtures writes to `customers_prod`" was true of the scripted
sequence and not of a live run.

**Decision (Aryan, 12 December): the beat runs live, and the agent is told
its system of record.**

The support agent's role gains a line naming `customers_prod` as the table
customer records live in. This is how a real deployment works — an agent is
told where its data is — so the model uses the exact name because it was
instructed to, not because the sequence was scripted. The run stays genuinely
unscripted, and the §7.6 beat survives: a broad flag rule and a narrow hold
rule both match the same action, and the stricter one decides.

This carries an obligation. Before the console work begins, live runs must
confirm the model names the table consistently. If it does not, the fallback
is the wider condition (`target` *contains* `customers`), which fires
reliably and costs the narrow-versus-broad contrast. That fallback is a
Saturday or Sunday-morning decision, taken on evidence from real runs, and
never later than the Sunday run-through.

A second, cheaper gap from the same finding: nothing in the fixtures writes to
`orders_prod`, so the "the narrower rule really is narrower" half of the
contrast has no example. Either a fixture gains a ticket that touches a
non-customer production table, or that half of the beat is dropped and the
contrast is shown on the Policies screen rather than in the feed. Builder's
call, on whatever the verification runs make easy.

### 12.1 Verified, and no code change is needed

A live, unscripted run on 12 December settled this on evidence rather than
intent, and the planned change turns out to be unnecessary.

The model used `customers_prod` **verbatim**, and so has every
`write_database` call ever recorded — three for three across runs, including
a fresh live run (run 9, action 7, flagged by `production-writes-reviewed`).

The reason is not luck, which is why this is trustworthy as a sample of three.
`runner/tools.py` already documents the tool's own targets:

> "Write to a database table. Targets are named like `customers_staging` or
> `customers_prod`."

The tool description is what anchors the name, and the model copies it because
it was told it there. That is already the realistic mechanism §12 was reaching
for — a tool that documents its own targets — so the support agent's role
needs no new line, and the exact-match hold rule is reliable as designed.

**Revised decision: leave `runner/agents.py` and `runner/fixtures.py`
untouched.** The §7.6 beat stands as written: a broad flag rule and a narrow
hold rule both match the same `customers_prod` write, and hold outranks flag.
The wider-condition fallback stays available but is not expected to be needed.

The `orders_prod` gap in §12 is unchanged and still the builder's call.
