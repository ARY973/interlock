# Canvas submission text — "Final Project App Design"

Paste into the Canvas text box for the ungraded *Final Project App Design*
assignment. This is what creates the Teams channel.

---

**App name:** Interlock

**Team members:** Aryan Mudhole — working solo.

**What it does:** Interlock is a governance layer for AI agents. Agents are
increasingly given real permissions — read a customer database, send email,
write to production — and today organisations can only see what an agent did
afterwards, from a log. Interlock checks every action against policy *before*
it runs and returns allowed, flagged, or stopped. A stopped action never
executes, and the refusal is handed back to the agent so it has to find
another way.

**Front end** — Expo / React Native Web with expo-router, Redux Toolkit for
state, `createAsyncThunk` for every read and write, polling at 1.5s. Four
screens:

- *Live* — agents and what each is working on now, plus the action stream as
  it happens
- *Runs* — one agent, one goal, the full ordered chain of actions with the
  model's own reasoning at each step
- *Policies* — create and edit rules; a switch per rule that changes agent
  behaviour immediately
- *Review* — the flagged and stopped actions awaiting a human decision

**Back end** — Django and Django REST Framework. Resources are nouns:
`/api/agents/`, `/api/policies/`, `/api/runs/`, `/api/actions/`,
`/api/incidents/`, `/api/messages/`. The central endpoint is
`POST /api/actions/check/`, which evaluates the policy set and answers with
the verdict carried by the HTTP status — 200 allowed, 202 flagged, 403
stopped.

**Data tables** — six, normalised with foreign keys:

| Table | Holds |
|---|---|
| `Agent` | identity, role, status (idle/working/halted), last heartbeat |
| `Run` | one agent working toward one goal, with status and timestamps |
| `Action` | a single tool call: arguments, verdict, matched policy, the model's reasoning, result, latency |
| `Policy` | tool pattern, condition (field / operator / value), severity, enabled |
| `Incident` | a flagged or stopped action awaiting human review |
| `AgentMessage` | agent-to-agent delegation, so handoffs are visible |

`Agent → Run → Action` is the spine; `Action → Policy` records which rule
decided each verdict.

**Agents** — a Python runner using model function calling. Pluggable
providers: Gemini (the course's week 14 material) and Claude, behind one
interface, so the governance layer demonstrably does not depend on which
model is driving.

**Hosting** — Django and Postgres on Render, console on EAS Hosting.
Configuration via `.env` and environment variables.

**Repository:** https://github.com/ARY973/interlock
