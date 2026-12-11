# What Interlock is, in plain words

## The situation

Companies are starting to give AI agents real jobs. Not chatbots that answer
questions — agents that *do* things. Read the customer database. Update a
record. Send an email. Call another system's API.

To do those jobs, an agent needs permission to do them. So it gets an account,
or a key, or a connection to the database, and then it goes off and works.

Here is the problem. Almost every company that has done this can tell you what
an agent *did*, afterwards, by reading a log. Almost none of them can stop it
in the moment.

That difference sounds small. It is the whole thing.

## Why "afterwards" is not good enough

Imagine hiring someone on their first day and saying: you have the keys to
everything, go ahead, and at the end of the week I'll read a list of what you
touched.

You would never do that with a person. You would give them access to the
things they need, and you would have someone check before anything serious
happened. Not because you assume they are malicious — almost nobody is — but
because new people misunderstand things, and some mistakes cannot be taken
back.

An AI agent is permanently on its first day. It does not know which customer
is litigious, which table is the live one, or that the person asking for their
records by email is not the person who owns the account. It is working from
what it can read, and it is doing its best.

A log tells you what it did. It is a record of a decision that has already
happened. If an agent emailed a customer's private data to an outside address
at 4am, the log is where you find out — the next morning, if someone is
looking.

## The idea

There is a moment, every single time, between an agent *deciding* to do
something and the thing *happening*.

The agent has worked out its next step. It has chosen a tool and filled in the
details. And then, a fraction of a second later, the tool runs.

Everything useful lives in that gap. Interlock puts a check there.

Before any action runs, the agent has to describe it: which tool, what
arguments, and why it wants to. That description goes to a server, the server
compares it against the organisation's rules, and it answers one of three
ways:

- **Allowed.** Go ahead. The action is recorded, so it is never invisible.
- **Flagged.** Go ahead, but a human is being told about it right now.
- **Stopped.** Do not do this. The action never happens.

The agent cannot skip the check, because the check is what gives it the
result it needs in order to continue.

## What happens when something is stopped

This is the part people find surprising.

When an action is refused, the agent is not simply halted with an error. It is
told *why* — which rule refused it, and what that rule is about. That
explanation comes back through the same channel the tool's result would have
arrived on.

So the agent reads something like: *"Policy 'no-external-email' blocked this
use of send_email: argument 'recipient' does not end with '@northwind.com'."*

And then it has to think again.

In practice what happens is that the agent finds another way to do its actual
job. In our demonstration, an agent trying to send a customer's records to a
personal Gmail address is refused, and then sends the same request to the
internal records team instead — which is both allowed and, as it happens, the
correct way to handle a data request.

Nobody told it to do that. It was given a goal, refused one route, and found a
better one. That is the behaviour good governance should produce: not agents
that are blocked from working, but agents that work within limits.

## What the rules look like

A rule is deliberately simple to read and simple to write, because the people
who should be writing them are not always engineers:

> When **send_email** is called and **recipient** **does not end with**
> **@northwind.com** → **stop it**

Four other things a rule can do: record it, flag it for a human, stop it, or
stop it *and* shut the agent down entirely.

Rules can be changed while agents are running, and the change takes effect on
the agent's very next action. Turning off the external-email rule means the
email that was refused a minute ago now goes through. That is worth seeing,
because it makes it obvious the rule is what is doing the work — not a
hardcoded restriction buried in the agent's code.

## What you can see

- **Live.** Every agent, what it is working on right now, and the stream of
  actions as they happen. Ordinary work is dim. The things that were flagged
  or stopped are the only things that light up.
- **Runs.** One agent pursuing one goal, step by step, with the agent's own
  stated reasoning at each step. This is how you answer "what on earth was it
  thinking" without guessing.
- **Policies.** The rules, in plain sentences, each with a switch.
- **Review.** The short list of things that need a person's decision.

A human can also halt any agent outright, and start it again.

## What this does not solve

Worth saying plainly, because a governance tool that oversells itself is worse
than none.

Interlock checks actions inside the agent's own wrapper. That means it
governs agents that are built to use it. An agent that reached the database
directly, going around its wrapper, would not be seen — in the same way a
security guard on the front door does not help if there is an open window.

The production answer is to move the check to the resource itself: the
database proxy, the API gateway, the mail relay. Then nothing reaches the
resource without passing a policy check, whatever the agent does. The design
here is deliberately the same shape, so that move is a change of location and
not a rewrite.

Halting is cooperative for the same reason: the server marks an agent halted
and the agent stops at its next step, because the server cannot reach into
another machine and kill a process. The server does refuse everything a
halted agent sends, so a halted agent can take no further action even if it
ignores the instruction.

## The short version

Agents are being given real permissions. Logs tell you what they did.
Interlock decides what they may do, one action at a time, before it happens —
and tells the agent why, so it can find a better way.
