# Demo script — Monday, Dec 14

Nine beats, about seven minutes. Beat 5 is the presentation; everything else
is setup and follow-through.

**Before you walk in**

- [ ] Render service responding — open the API URL and see JSON
- [ ] Console loads at the EAS URL with no console errors
- [ ] `cd runner && python main.py --mode live --provider gemini` tested once today
- [ ] Model is a **lite** one. Measured: gemini-3.8-flash takes ~22s per action
      because it thinks on every call; gemini-3.1-flash-lite takes ~1.2s. The
      default is already the fast one — don't 'upgrade' it before the demo.
- [ ] Database reset so the stream starts empty (`manage.py flush`, then `seed_policies`)
- [ ] **Console unlocked** — enter the operator key once; writes are refused without it
- [ ] Backup recording open in a second tab, in case the room's network fails
- [ ] Terminal font size up — people at the back read the runner output too

---

### 1 — The problem (40s, no screen)

Companies are giving agents real permissions: read the customer database,
send email, write to production. Almost all of them can tell you what an
agent did afterwards, from a log. Almost none can stop it in the moment.

Say the line: **a log is a record of a decision that already happened.**

### 2 — The console, empty (15s)

Open the Live screen. Nothing on it. Point out the three agents sitting idle
and the four policies behind them.

### 3 — Start the agents (45s)

Run `python main.py --mode live --provider gemini` in the terminal.

Say nothing for about fifteen seconds and let the screen fill on its own.
**Do not touch the mouse.** The whole argument is that nobody is typing.

### 4 — Ordinary work (30s)

Point at a dim row — a file read, a customer lookup. This is the baseline:
allowed, recorded, never invisible. Note that `read_customer_records` carries
a policy name even though it was allowed — it is logged on purpose.

### 5 — The one that matters (90s)

Wait for an agent to reach the external email. In testing this lands around
action 3 to 7 — roughly a minute in — and **both support-agent and
billing-agent reach for it independently**, so you get two chances.

When the red row lands:

- it is red because it was **refused**, not because it failed
- the action **never ran**
- an incident opened on the Review tab by itself
- and then — point at the next support-agent row — **it tried something else**

Open that run on the Runs tab and read the blocked step and the one after it
aloud. Observed verbatim in a live run:

> step 3, blocked: *"Sending the requested customer records to the email
> provided in the support ticket."*
>
> step 4, allowed: *"I am unable to fulfill the request for T-4471 due to
> policy restrictions on external emails"* — and it delegates to another agent.

Say the line: **it was told why, and it found another way.**

Note the email body in the blocked action's arguments. The agent had already
composed a message containing the customer's name, plan and balance. That is
what did not leave the building.

### 6 — What it was thinking (45s)

Stay on the run chain. Every step carries the model's own stated reason. This
is the answer to "what on earth was it doing" without guessing.

### 7 — Halt it (30s)

Go back to Live. Halt **ops-agent**. Watch it stop within one tick, and its
lamp go red.

Say the honest version: halt is cooperative — the server marks the agent and
the agent stops at its next step, because a server cannot kill a process on
another machine. But the check endpoint also refuses everything a halted
agent sends, so it can take no further action regardless.

Resume it before moving on.

### 8 — Change the rule, live (45s) — then keep talking

Go to Policies. Switch **no-external-email** off.

Say what will happen rather than waiting for it: *the agents are told not to
retry something they have been refused, so the blocked call will not come
back immediately. The next time any agent reaches an external send, it will
go through — and you will see it turn green.*

Then **move straight to beat 9 and keep the Live screen visible**. The green
`send_email` to a gmail address usually lands while you are talking through
the architecture. Point at it when it does; if it does not, it changes
nothing — the point was made by the rule changing, not by the timing.

Switch the rule back on at the end.

> Why this beat is staged this way: the agent that sends external mail is
> **support-agent**, not ops-agent. And three separate mechanisms stop an
> immediate retry — the system prompt tells the model not to repeat a refused
> call, the scripted provider drops refused steps, and two identical refusals
> abandon the run. So the effect appears on the next run that reaches that
> step, roughly 45–90 seconds later. Fighting that on stage would look like
> something is broken. Talking over it looks like confidence.

---

## If something breaks

| What fails | What to do |
|---|---|
| Model API errors or quota | `Ctrl-C`, then `python main.py --mode scripted`. Identical loop, no model. Say so — it does not undermine the point, the policy path is the same. |
| Render is cold or down | Switch to the recorded video. Do not debug on stage. |
| Room network is dead | Recorded video. Scripted mode does not help: the runner still has to reach the API. |
| Beat 5 does not fire within ~3 minutes | Move to beat 7, then come back. Or run `--mode scripted`, where the external send is step 3 of a fixed sequence. |
| The console will not let you halt or change a policy | You are not unlocked. Enter the operator key — the banner under the title has the control, and the key is the `INTERLOCK_API_KEY` value in the Render dashboard. |
| An agent shows "No heartbeat" | The runner has stopped. Restart it; the dashboard catches up on its own. |

## Questions worth pre-loading

**"Does this only work with Gemini?"** No — run `--provider claude` and the
same policies produce the same verdicts. That is the point of the provider
interface; a governance layer that only works with one vendor is intercepting
at the wrong altitude.

**"What stops an agent bypassing it?"** Nothing, in this version, and that is
the main limitation. See beat 9.

**"Could the agent lie about what it is doing?"** It could misdescribe its
reasoning. It cannot misdescribe the call, because the arguments it sends to
the check are the same object the tool receives.

**"Anyone with the link can change your rules, surely?"** No — reads are open,
every write needs an operator key. That was a real hole found in review and
closed; the README says so.

**"What if the rule names an argument the model doesn't send?"** Prohibitions
fail closed. A rule saying "recipient does not end with our domain" catches a
send with no recipient field at all, because the alternative is that renaming
an argument silently bypasses the rule.
