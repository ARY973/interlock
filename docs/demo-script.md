# Demo script — Monday, Dec 14

Ten beats, about eight minutes. Beats 5 and 5b are the presentation;
everything else is setup and follow-through. Beat 5 is the machine deciding.
Beat 5b is **you** deciding — it is the newer of the two and the one that
answers the question Andy asked in November.

## Step 0 — from cold, about fifteen minutes before

**First, decide which mode you are running in.** This is the only real
decision and it is settled by one command:

```
python3 --version
```

- **3.10 or newer** → live mode. The agent is a real model deciding for
  itself, and that is the better demo.
- **3.9** (what macOS ships) → **scripted mode**. The model SDK will not
  install on 3.9 at all. Scripted replays a fixed sequence through the
  identical governance path: same check endpoint, same rules, same verdicts,
  same holds. Nothing about the thing being demonstrated is faked — only the
  model's choices are pre-decided. Say so out loud when you start and it
  costs you nothing.

Do not plan to run the agent from anywhere other than this laptop. A session
that depends on a network link to another machine is not a plan.

**Then, one command:**

```
cd ~/projects/interlock && bash scripts/demo-setup.sh
```

It checks which mode this machine can run, wakes the API and refuses to
continue if it does not answer, clears the stream, and opens the console.
Read what it prints — particularly that five policies came back and all say
`on`.

Two things it deliberately does not do. It does not unlock the console: the
operator key lives in the browser's own storage, so unlock it once and it
stays unlocked — automating it would mean putting the key where a script can
read it. And it does not start the agents, because that is a beat of the
demo, not setup.

**Then start the runner, still during setup, and leave it alone:**

```
bash scripts/demo-run.sh
```

It will print ` halted` over and over, because the agents are on the bench.
That is correct. Leave the terminal running and do not touch it again — you
start the agents from the console, with Resume, in front of the room. It picks live or scripted by
what the machine can actually do rather than what you hoped at 3pm, says
which it chose, and starts support-agent and billing-agent four seconds
apart — two agents, so the handoff between them is visible, and not three,
because three interleaved in one feed is where this stopped being readable.

**Then the order on the day:** deck slides 1 to 8 (about two minutes) → the
link on the last slide opens the console, empty → press Resume on
support-agent, then on billing-agent a few seconds later → say nothing and
let the screen fill. You never leave the browser.

**Before you walk in**

- [ ] `demo-setup.sh` run, five policies listed, all `on`, API answered
- [ ] Console unlocked — green line under the title
- [ ] Deck open at the cover
- [ ] `bash scripts/demo-run.sh` **already running**, printing ` halted` on a loop
- [ ] Both agents visible in the console as halted, feed empty
- [ ] Backup recording open in another tab
- [ ] Model is a **lite** one if running live. Measured: gemini-3.8-flash takes
      ~22s per action because it thinks on every call; gemini-3.1-flash-lite
      takes ~1.2s. The default is already the fast one — do not 'upgrade' it.

---

### 1 — Northwind, and what went wrong (60s, deck)

Set the scene from the deck: Northwind Health, member services, four thousand
emails a week, three agents put on the dull sixty per cent. Then what they can
touch — member records, the live database, email, the claims API — and the
line that carries the whole talk: **every one of those is also a way to cause
harm.**

Then the leak. A member asked for her records, so the agent sent them. Read
the gmail address out loud. Every step the agent took was reasonable and the
outcome was a breach.

Say the line: **a log is a record of a decision that already happened.**

### 2 — The console, empty (15s)

The last deck slide opens it. Nothing on the screen — this is Northwind's
console at the start of a shift. Point out the policies behind it on the
Policies tab if you want, then come back to Live.

### 3 — Start the agents (45s) — from the console, not the terminal

Both agents are sitting on the bench, halted, because `demo-setup.sh` created
them that way and the runner has been ticking harmlessly since before you
walked in. **Press Resume on support-agent's card.** That is what starts it.

No terminal, no window switching, and the room sees you start the fleet.

Resume **billing-agent** a few seconds later — about the time support-agent's
email gets stopped. Staggering them means the red row and the blue card do
not arrive on top of each other, and it is you deciding when, rather than the
clock.

> If pressing Resume does nothing: the runner is not running. It should have
> been started during setup and should be printing ` halted` over and over.
> That is the one thing that has to be true before you begin.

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

### 5b — The one where you decide (90s)

Shortly after the refused email, billing-agent reaches `write_database` on
`customers_prod`. It does not go through, and it is not refused either. A
**blue card jumps to the top of the screen** — the whole layout changes shape
— and billing-agent's own card goes blue and still, saying *stopped, waiting
for you to decide*.

Let it sit there for a beat before you say anything. The agent has stopped.
Nothing is happening. That silence is the demo.

Then say what the room is looking at:

- the agent asked, and the answer was **"a person decides this one"**
- it is not refused — it is **waiting**, and it will wait for five minutes
- two rules matched this call: `production-writes-reviewed` would have flagged
  it and let it run; `customer-table-writes-held` holds it. **The stricter one
  decided.** That is the engine, not a coincidence — show both on the Policies
  tab if someone asks

Go to the **Review** tab. The hold is pinned at the top with everything needed
to answer it: the agent, the table, the exact payload, the agent's own stated
reason, and the time remaining.

Type a short note — *"checked the credit, go ahead"* — and press **Approve**.

Within a tick the agent's card goes from blue back to working, the row turns
green, and the result arrives. Say the line: **the agent did what you
decided, not what it wanted.**

If you have time, let the next one hold and press **Deny** with a reason. The
agent is told a human denied it, in those words, and moves on to something
else. Denying is the half that proves the loop is real — an approve-only
button is just a delay.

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

### 9 — Where it honestly stands (45s) — back to the deck

Leave the console and go back to the deck's last slide. **Do not let the demo
just stop** — a demo that trails off takes the ending away from you and gives
it to whoever asks the first question.

Say the heading as a sentence: **this is not production ready, and here is
exactly what is missing.** Then the three, in this order, because it is the
order of how much they matter:

- **Nobody's name is on a decision.** Approving works, but everyone who
  approves is the same anonymous operator. The column for who decided exists
  and is permanently empty. Governance without attribution is half a product.
- **The agents run on my laptop.** In a real deployment they run continuously
  on a server and restart when they crash.
- **A hold only reaches an open browser tab.** At 2am nobody is watching, so
  the agent waits five minutes and gives up. Holds need to reach a person by
  email or phone.

Then the repo, and the one claim worth standing behind: **there is exactly
one line in the runner that executes a tool, and it cannot be reached without
a verdict.**

Then stop talking. Do not summarise — the demo was the summary. Naming your
own gaps precisely is a stronger finish than claiming there are none, and it
hands the room a question to ask instead of a silence.

> If someone asks "so is it usable today?": yes, by a team that controls all
> its own agents and has someone watching during working hours. No, by anyone
> who needs to prove to a regulator who approved what.

---

## If something breaks

| What fails | What to do |
|---|---|
| Model API errors or quota | `Ctrl-C`, then `python main.py --mode scripted`. Identical loop, no model. Say so — it does not undermine the point, the policy path is the same. |
| Render is cold or down | Switch to the recorded video. Do not debug on stage. |
| Room network is dead | Recorded video. Scripted mode does not help: the runner still has to reach the API. |
| Beat 5 does not fire within ~3 minutes | Move to beat 7, then come back. Or run `--mode scripted`, where the external send is step 3 of a fixed sequence. |
| Beat 5b does not fire — no blue row | The live model has to name the table `customers_prod`. It did so in every recorded run, because `tools.py` documents that name in the tool description, but it is a model. Fall back to `--mode scripted --agents billing-agent`, where the `customers_prod` write is step 3 and the hold is certain. |
| Approve or Deny does nothing | You are not unlocked. The key box sits under the Review title. This was a real bug found in review on Sunday and fixed — if it recurs, reload the page once, which is the old workaround. |
| A hold expired before you pressed Approve | Expected after five minutes; the agent was told no and moved on. Say so plainly — the deadline is a feature, and the queue still shows the hold labelled *expired without an answer*. |
| The console will not let you halt or change a policy | You are not unlocked. Enter the operator key — the banner under the title has the control, and the key is the `INTERLOCK_API_KEY` value in the Render dashboard. |
| An agent shows "No heartbeat" | The runner has stopped. Restart it; the dashboard catches up on its own. |

## Questions worth pre-loading

**"Does this only work with Gemini?"** No — run `--provider claude` and the
same policies produce the same verdicts. That is the point of the provider
interface; a governance layer that only works with one vendor is intercepting
at the wrong altitude.

**"What stops an agent bypassing it?"** Nothing, in this version, and that is
the main limitation. See beat 9.

**"What if nobody approves it?"** The hold expires after five minutes and the
agent is told no. It fails closed on purpose: a governance system whose
default is "proceed if nobody is looking" is not one.

**"Can the agent approve its own hold?"** No. Approving is a write, so it
needs the operator key the runner does not have — and the action's hold state
is read-only on the endpoint the runner uses to report results. There is one
call site for tool execution in the runner and it cannot be reached for a held
action without a stored approval in the database.

**"So a human has to sit and watch all day?"** For this rule, someone has to
answer within five minutes or the agent gives up. That is the honest trade of
a hold, and it is why `hold` is one severity among five rather than the only
one — you put it on the handful of actions worth a person's attention, not on
everything.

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
