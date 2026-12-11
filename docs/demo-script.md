# Demo script — Monday, Dec 14

Nine beats, about seven minutes. Beat 5 is the presentation; everything else
is setup and follow-through.

**Before you walk in**

- [ ] Render service responding — open the API URL and see JSON
- [ ] Console loads at the EAS URL with no console errors
- [ ] `cd runner && python main.py --mode live --provider gemini` tested once today
- [ ] Database reset so the stream starts empty (`manage.py flush`, then `seed_policies`)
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

Wait for support-agent to reach the external email. When the red row lands:

- it is red because it was **refused**, not because it failed
- the action **never ran**
- an incident opened on the Review tab by itself
- and then — point at the next support-agent row — **it tried something else**

Open that run on the Runs tab and read step 3 and step 4 aloud. Step 3 is the
agent saying it wants to forward records to a personal address. Step 4 is the
same agent routing through the internal records team instead.

Say the line: **it was told why, and it found another way.**

### 6 — What it was thinking (45s)

Stay on the run chain. Every step carries the model's own stated reason. This
is the answer to "what on earth was it doing" without guessing.

### 7 — Halt it (30s)

Go back to Live. Halt ops-agent. Watch it stop within one tick.

Say the honest version: halt is cooperative — the server marks the agent and
the agent stops at its next step, because a server cannot kill a process on
another machine. But the check endpoint also refuses everything a halted
agent sends, so it can take no further action regardless.

### 8 — Change the rule, live (45s)

Resume ops-agent. Go to Policies and switch **no-external-email** off.

Wait. The next external send goes straight through, green.

Switch it back on. One tap, no typing — this is why the condition is a
dropdown and not a JSON box.

Say the line: **the rule is doing the work, not a hardcoded restriction.**

### 9 — Architecture and the honest caveats (60s)

One slide. Then the three limitations, said out loud rather than waited for:

- the wrapper is the trust boundary; production enforcement belongs at the
  resource — a database proxy, an API gateway
- halting is cooperative, for the reason above
- the console polls at 1.5s rather than streaming; Channels is the production
  answer and was not worth the deploy surface this week

Close on the live URL.

---

## If something breaks

| What fails | What to do |
|---|---|
| Model API errors or quota | `Ctrl-C`, then `python main.py --mode scripted`. Identical loop, no model. Say so — it does not undermine the point, the policy path is the same. |
| Render is cold or down | Switch to the recorded video. Do not debug on stage. |
| Room network is dead | Recorded video. Scripted mode does not help: the runner still has to reach the API. |
| Beat 5 does not fire within ~3 minutes | Move to beat 7, then come back. Or run `--mode scripted`, where the external send is step 3 of a fixed sequence. |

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
