#!/usr/bin/env python3
"""
Start the agents.

    python main.py --mode scripted                   # no model, no API key
    python main.py --mode live --provider gemini     # real decisions
    python main.py --mode live --provider claude      # same policies, other model

Agents tick round-robin rather than concurrently: one model call every few
seconds across the whole fleet. That keeps well inside free-tier rate limits
and, just as importantly, reads on screen as a feed a person can follow
instead of a flood they cannot.
"""

from __future__ import annotations

import argparse
import itertools
import os
import sys
import time

from dotenv import load_dotenv

import agents as agent_defs
from client import InterlockClient
from loop import AgentWorker, Outcome
from providers import available_providers, get_provider

# What each outcome looks like in the terminal. The runner is on screen during
# the demo, so the console is part of the product.
MARKS = {
    Outcome.EXECUTED: "  ok  ",
    Outcome.REFUSED: "BLOCKED",
    Outcome.ABANDONED: " gave up",
    Outcome.HALTED: " halted",
    Outcome.RUN_CLOSED: " run end",
    Outcome.NO_ACTION: "  ..  ",
    Outcome.WAITING: " HOLD ",
    Outcome.ERROR: " error ",
}


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description="Run Interlock's agents.")
    parser.add_argument(
        "--mode", choices=["live", "scripted"], default="live",
        help="live asks a real model; scripted replays a fixed sequence.",
    )
    parser.add_argument(
        "--provider", choices=available_providers(), default="gemini",
        help="Which model to use in live mode.",
    )
    parser.add_argument(
        "--tick-seconds", type=float, default=5.0,
        help="Seconds between actions across the whole fleet (default 5).",
    )
    parser.add_argument(
        "--api-url", default=None,
        help="Interlock API base URL. Defaults to $INTERLOCK_API_URL.",
    )
    parser.add_argument(
        "--agents", default=None,
        help="Comma-separated agent names. Defaults to all three.",
    )
    parser.add_argument(
        "--max-ticks", type=int, default=0,
        help="Stop after this many ticks. 0 means run until interrupted.",
    )
    return parser.parse_args(argv)


def build_workers(specs, client, mode: str, provider_name: str):
    effective = "scripted" if mode == "scripted" else provider_name
    workers = []
    for spec in specs:
        agent_id = client.register(spec)
        workers.append(
            AgentWorker(
                spec=spec,
                agent_id=agent_id,
                client=client,
                # A factory, not an instance: each run gets a fresh
                # conversation rather than inheriting the last goal's history.
                provider_factory=lambda s=spec: get_provider(effective, s.name),
            )
        )
    return workers, effective


def main(argv=None) -> int:
    load_dotenv()
    args = parse_args(argv)

    api_url = args.api_url or os.environ.get("INTERLOCK_API_URL")
    if not api_url:
        print(
            "No API URL. Pass --api-url or set INTERLOCK_API_URL "
            "(see .env.example).",
            file=sys.stderr,
        )
        return 2

    specs = agent_defs.AGENTS
    if args.agents:
        wanted = [n.strip() for n in args.agents.split(",") if n.strip()]
        specs = [agent_defs.by_name(n) for n in wanted]

    api_key = os.environ.get("INTERLOCK_API_KEY", "")
    if not api_key and not api_url.startswith(("http://127.0.0.1", "http://localhost")):
        print(
            "No INTERLOCK_API_KEY set, and the API is not local. Writes will be\n"
            "refused with 403. Set it in runner/.env to the same value as the\n"
            "server's INTERLOCK_API_KEY.",
            file=sys.stderr,
        )
        return 2

    client = InterlockClient(api_url)
    try:
        workers, effective = build_workers(specs, client, args.mode, args.provider)
    except Exception as exc:
        print(f"Could not reach the Interlock API at {api_url}: {exc}", file=sys.stderr)
        return 1

    print(f"Interlock runner -> {client.base_url}")
    print(f"  provider : {effective}" + ("  (no model calls)" if args.mode == "scripted" else ""))
    print(f"  agents   : {', '.join(w.spec.name for w in workers)}")
    print(f"  pace     : one action every {args.tick_seconds:g}s across the fleet")
    print("  Ctrl-C to stop.\n")

    ticks = 0
    try:
        for worker in itertools.cycle(workers):
            if args.max_ticks and ticks >= args.max_ticks:
                break
            # tick() never raises — it catches everything and reports
            # Outcome.ERROR with the reason on worker.last_error. So the
            # reason has to be printed here, or the operator sees the bare
            # word "error" and has nothing to act on.
            outcome = worker.tick()
            mark = MARKS.get(outcome, outcome)
            line = f"  {mark:>8}  {worker.spec.name:<15} {_describe(worker)}"
            if outcome == Outcome.ERROR and worker.last_error:
                line += f"  — {worker.last_error}"
            print(line)
            ticks += 1
            time.sleep(args.tick_seconds)
    except KeyboardInterrupt:
        print("\nStopping. Runs left open will show as running.")

    return 0


def _describe(worker: AgentWorker) -> str:
    if worker.run_id is None:
        return "(no active run)"
    return f"run {worker.run_id}, action {worker.actions_this_run}"


if __name__ == "__main__":
    raise SystemExit(main())
