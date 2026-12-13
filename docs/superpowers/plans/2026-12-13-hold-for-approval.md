# Hold for Approval Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A policy can hold a proposed action so it neither runs nor is refused until a human approves or denies it in the console.

**Architecture:** A fifth severity (`hold`) produces a fifth verdict (`held`), ranked between flag and block. The action row is written as held and pending with an expiry stamp. The runner's worker records the pending hold and returns a new `WAITING` outcome from each tick until a database read shows the state changed, then either executes through the existing `_execute` or refuses through the existing `_handle_refusal`. Expiry is computed on read, so no background job exists.

**Tech Stack:** Django 5.2, DRF 3.18, pytest, Postgres (Render) / SQLite (local); Expo 58 + React Native Web, expo-router, Redux Toolkit; `google-genai` 2.33 against `gemini-3.1-flash-lite`.

**Spec:** `docs/superpowers/specs/2026-12-12-hold-and-dryrun-design.md`

**Scope:** This plan implements the hold half of that spec only. The policy
dry run (spec §8 and §11.1) is deliberately out of scope — Saturday was lost
and the demo is Monday at 3pm, so the one day left goes to the feature that
answers the question the instructor actually asked. Nothing here forecloses
the dry run; it remains a clean addition afterwards.

## Global Constraints

- `policy.py` imports nothing from Django's ORM and `evaluate()` stays a pure function over its arguments. Spec anti-goal 4.
- `tools.execute` keeps exactly one call site, inside `AgentWorker._execute`. Spec anti-goal 2.
- Expiry fails closed: an expired hold denies, never approves. Spec anti-goal 3.
- `Policy.severity` and `Action.verdict` stay `max_length=10`. `"hold"` and `"held"` fit; do not widen either column.
- No new `[param]` dynamic routes in `frontend/app/` — EAS Hosting will not serve a chunk whose filename contains square brackets. Spec §5.
- `INTERLOCK_HOLD_TIMEOUT_SECONDS` defaults to `300`. `AgentWorker.HOLD_WAIT_SECONDS` is `360` and must stay strictly greater; both carry a comment saying why. Spec §11.3.
- Backend tests run `cd backend && pytest` (137 passing before this work); runner tests run `cd runner && pytest` (72 passing). Activate with `source "$HOME/ilvenv/bin/activate"`.
- Prefer `git add <specific-file>` over `git add -A`.
- `runner/.env`, `SECRETS-paste-into-render.txt` and `.expo-token` are never printed to output.

## Review Focus

Five conditions the spec implies that no task's happy path exercises. Each has a test added to the task that owns the code.

1. **Two operators decide the same hold at once.** One must win and one must get 409; the action must not end up with a decision from each. Task 3.
2. **Deciding an action that was never held.** A POST to `/decide/` on an allowed or blocked action must answer 409 and change nothing, not fall through to a 200. Task 3.
3. **An agent halted while one of its holds is pending.** The run closes, the hold is dropped locally, and a later approval must not cause the tool to run. Task 7.
4. **`pending_holds=true` composed with the existing `run`, `agent` and `verdict` filters.** They must intersect, not override one another. Task 4.
5. **A held action whose deciding policy is deleted before the decision.** `Action.policy` is `SET_NULL`, so the refusal path must still produce a reason rather than crash on `None`. Task 7.

---

### Task 1: Hold exists as a severity, a verdict, and four columns

**Files:**
- Modify: `backend/governance/models.py`
- Modify: `backend/governance/policy.py`
- Create: `backend/governance/migrations/0002_action_hold.py` (generated)
- Test: `backend/governance/tests/test_policy.py`, `backend/governance/tests/test_models.py`

**Interfaces:**
- Produces: `Severity.HOLD = "hold"`, `Verdict.HELD = "held"`, `HoldState` TextChoices with `PENDING = "pending"`, `APPROVED = "approved"`, `DENIED = "denied"`, `EXPIRED = "expired"`; `Action.hold_state`, `Action.hold_expires_at`, `Action.decided_by`, `Action.decided_at`, `Action.decision_note`; `Action.effective_hold_state` property returning `str`.

- [ ] **Step 1: Write the failing engine tests**

```python
def test_hold_outranks_flag(make_policy):
    flag = make_policy(tool_pattern="write_database", severity=Severity.FLAG,
                       condition_field="target", condition_op=ConditionOp.CONTAINS,
                       condition_value="prod")
    hold = make_policy(tool_pattern="write_database", severity=Severity.HOLD,
                       condition_field="target", condition_op=ConditionOp.EQUALS,
                       condition_value="customers_prod")
    decision = evaluate("write_database", {"target": "customers_prod"}, [flag, hold])
    assert decision.verdict == Verdict.HELD
    assert decision.policy_id == hold.id

def test_block_outranks_hold(make_policy):
    # A flat refusal beats "ask a human" — a held action might still run.
    ...
    assert decision.verdict == Verdict.BLOCKED

def test_hold_maps_to_held_verdict():
    assert SEVERITY_TO_VERDICT[Severity.HOLD] == Verdict.HELD
    assert SEVERITY_RANK[Severity.FLAG] < SEVERITY_RANK[Severity.HOLD] < SEVERITY_RANK[Severity.BLOCK]
```

- [ ] **Step 2: Write the failing model tests**

```python
def test_effective_hold_state_is_pending_before_expiry(make_action):
    action = make_action(verdict=Verdict.HELD, hold_state=HoldState.PENDING,
                         hold_expires_at=timezone.now() + timedelta(seconds=60))
    assert action.effective_hold_state == HoldState.PENDING

def test_effective_hold_state_is_expired_after_expiry(make_action):
    action = make_action(verdict=Verdict.HELD, hold_state=HoldState.PENDING,
                         hold_expires_at=timezone.now() - timedelta(seconds=1))
    assert action.effective_hold_state == HoldState.EXPIRED

def test_a_decided_hold_does_not_expire(make_action):
    # Approved stays approved; expiry only overtakes a hold nobody answered.
    action = make_action(verdict=Verdict.HELD, hold_state=HoldState.APPROVED,
                         hold_expires_at=timezone.now() - timedelta(seconds=1))
    assert action.effective_hold_state == HoldState.APPROVED

def test_an_action_that_was_never_held_has_no_hold_state(make_action):
    assert make_action(verdict=Verdict.ALLOWED).effective_hold_state == ""
```

- [ ] **Step 3: Run both test files to verify they fail**

Run: `cd backend && pytest governance/tests/test_policy.py governance/tests/test_models.py -v`
Expected: FAIL — `AttributeError` on `Severity.HOLD` and `HoldState`.

- [ ] **Step 4: Add the choices and the columns**

In `models.py`: add `HOLD = "hold", "Hold for approval"` to `Severity`, `HELD = "held", "Held"` to `Verdict`, and a `HoldState` TextChoices class. Add to `Action`: `hold_state` (`CharField(max_length=10, choices=HoldState.choices, blank=True, default="")`), `hold_expires_at` (`DateTimeField(null=True, blank=True)`), `decided_by` (`ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="hold_decisions")`), `decided_at` (`DateTimeField(null=True, blank=True)`), `decision_note` (`TextField(blank=True)`). Add `models.Index(fields=["hold_state"])` to `Meta.indexes`.

`effective_hold_state` returns `hold_state` unchanged unless it is `PENDING` and `hold_expires_at` is set and in the past, in which case it returns `EXPIRED`. A pending hold with no expiry stamp reads as pending — the stamp is what creates the deadline.

In `policy.py`: add `Severity.HOLD` to `SEVERITY_RANK` at rank 2 and renumber block to 3, halt to 4; add `Severity.HOLD: Verdict.HELD` to `SEVERITY_TO_VERDICT`.

- [ ] **Step 5: Generate and inspect the migration**

Run: `cd backend && python manage.py makemigrations governance --name action_hold`
Then read the file. It must contain `AddField` for the five new fields plus `AlterField` for `Action.verdict` and `Policy.severity` choices, and no `RemoveField`.

- [ ] **Step 6: Run both test files to verify they pass**

Run: `cd backend && pytest governance/tests/test_policy.py governance/tests/test_models.py -v`
Expected: PASS

- [ ] **Step 7: Run the whole backend suite**

Run: `cd backend && pytest -q`
Expected: 137 + new tests, 0 failures. A failure here means an existing test asserted on the old `SEVERITY_RANK` numbers; fix the test, not the ranks.

- [ ] **Step 8: Commit**

```bash
git add backend/governance/models.py backend/governance/policy.py \
        backend/governance/migrations/0002_action_hold.py \
        backend/governance/tests/test_policy.py backend/governance/tests/test_models.py
git commit -m "add hold severity, held verdict and the hold columns"
```

---

### Task 2: The check endpoint holds an action

**Files:**
- Modify: `backend/governance/views.py`
- Modify: `backend/interlock/settings.py`
- Test: `backend/governance/tests/test_check.py`

**Interfaces:**
- Consumes: `Severity.HOLD`, `Verdict.HELD`, `HoldState`, `Action.hold_expires_at` from Task 1.
- Produces: `VERDICT_STATUS[Verdict.HELD] = 202`; the check response gains `hold_expires_at` (ISO string or `None`); `settings.INTERLOCK_HOLD_TIMEOUT_SECONDS`.

- [ ] **Step 1: Write the failing tests**

```python
def test_a_held_action_answers_202_with_the_held_verdict(api, agent, run, hold_policy):
    response = api.post(CHECK_URL, {"agent": agent.id, "run": run.id,
                                    "tool_name": "write_database",
                                    "arguments": {"target": "customers_prod"},
                                    "reasoning": "Updating the address"}, format="json")
    assert response.status_code == 202
    assert response.data["verdict"] == "held"
    assert response.data["policy"] == hold_policy.name
    assert response.data["halted"] is False
    assert response.data["hold_expires_at"] is not None

def test_a_held_action_is_stored_pending_with_an_expiry(api, agent, run, hold_policy):
    ...
    action = Action.objects.get(pk=response.data["action_id"])
    assert action.verdict == Verdict.HELD
    assert action.hold_state == HoldState.PENDING
    assert action.hold_expires_at > timezone.now()
    assert action.executed_at is None and action.result is None

def test_a_held_action_opens_an_incident(api, agent, run, hold_policy):
    ...
    assert Incident.objects.filter(action_id=response.data["action_id"]).exists()

def test_a_held_action_does_not_halt_the_agent_or_close_the_run(api, agent, run, hold_policy):
    ...
    agent.refresh_from_db(); run.refresh_from_db()
    assert agent.status == AgentStatus.WORKING or agent.status == AgentStatus.IDLE
    assert run.status == RunStatus.RUNNING

def test_an_allowed_action_has_no_hold_state(api, agent, run):
    # Regression: the hold columns must stay empty for every other verdict.
    ...
    assert Action.objects.get(pk=response.data["action_id"]).hold_state == ""
```

Add a `hold_policy` fixture to `backend/governance/tests/conftest.py`: `write_database`, `condition_field="target"`, `condition_op=EQUALS`, `condition_value="customers_prod"`, `severity=HOLD`.

- [ ] **Step 2: Run to verify it fails**

Run: `cd backend && pytest governance/tests/test_check.py -k held -v`
Expected: FAIL — `KeyError: 'held'` from `VERDICT_STATUS`.

- [ ] **Step 3: Implement the held branch in `check`**

Add `INTERLOCK_HOLD_TIMEOUT_SECONDS = int(os.environ.get("INTERLOCK_HOLD_TIMEOUT_SECONDS", "300"))` to `settings.py` beside the other env reads.

In `views.py`: add `Verdict.HELD: status.HTTP_202_ACCEPTED` to `VERDICT_STATUS`. In `check`, compute `holding = decision.severity == Severity.HOLD` next to the existing `halting`, and pass `hold_state=HoldState.PENDING if holding else ""` and `hold_expires_at=timezone.now() + timedelta(seconds=settings.INTERLOCK_HOLD_TIMEOUT_SECONDS) if holding else None` into `Action.objects.create`, inside the existing transaction. Add `"hold_expires_at": created.hold_expires_at` to the response. The incident and halt branches are unchanged — a hold is not allowed, so the existing `!= Verdict.ALLOWED` test already opens its incident, and `holding` and `halting` are mutually exclusive because one severity decides.

- [ ] **Step 4: Run to verify it passes**

Run: `cd backend && pytest governance/tests/test_check.py -v`
Expected: PASS, including the pre-existing tests in the file.

- [ ] **Step 5: Commit**

```bash
git add backend/governance/views.py backend/interlock/settings.py \
        backend/governance/tests/test_check.py backend/governance/tests/conftest.py
git commit -m "hold a proposed action at the check endpoint"
```

---

### Task 3: A human decides

**Files:**
- Modify: `backend/governance/views.py`
- Modify: `backend/governance/serializers.py`
- Test: `backend/governance/tests/test_api.py`, `backend/governance/tests/test_permissions.py`

**Interfaces:**
- Consumes: Task 1's columns, Task 2's held actions.
- Produces: `POST /api/actions/{id}/decide/` taking `{"decision": "approve"|"deny", "note": ""}`; `HoldDecisionSerializer` in `serializers.py`.

- [ ] **Step 1: Write the failing tests**

```python
def test_approving_a_hold_records_the_decision(api_with_key, held_action):
    response = api_with_key.post(decide_url(held_action), {"decision": "approve", "note": "Fine."}, format="json")
    assert response.status_code == 200
    held_action.refresh_from_db()
    assert held_action.hold_state == HoldState.APPROVED
    assert held_action.decision_note == "Fine."
    assert held_action.decided_at is not None

def test_denying_a_hold_records_the_decision(api_with_key, held_action):
    ...
    assert held_action.hold_state == HoldState.DENIED

def test_a_decision_resolves_the_linked_incident(api_with_key, held_action):
    # Otherwise the queue keeps an open incident for a hold already answered.
    ...
    assert Incident.objects.get(action=held_action).status == IncidentStatus.RESOLVED

def test_deciding_an_action_that_was_never_held_answers_409(api_with_key, allowed_action):
    # Review Focus 2.
    response = api_with_key.post(decide_url(allowed_action), {"decision": "approve"}, format="json")
    assert response.status_code == 409
    allowed_action.refresh_from_db()
    assert allowed_action.hold_state == ""

def test_deciding_an_expired_hold_answers_409(api_with_key, expired_held_action):
    response = api_with_key.post(decide_url(expired_held_action), {"decision": "approve"}, format="json")
    assert response.status_code == 409
    expired_held_action.refresh_from_db()
    assert expired_held_action.hold_state == HoldState.PENDING  # untouched, still reads expired

def test_deciding_twice_answers_409_the_second_time(api_with_key, held_action):
    # Review Focus 1, at the level a test can reach it: the second decision
    # must not overwrite the first.
    first = api_with_key.post(decide_url(held_action), {"decision": "approve"}, format="json")
    second = api_with_key.post(decide_url(held_action), {"decision": "deny"}, format="json")
    assert (first.status_code, second.status_code) == (200, 409)
    held_action.refresh_from_db()
    assert held_action.hold_state == HoldState.APPROVED

def test_an_unknown_decision_answers_400(api_with_key, held_action):
    assert api_with_key.post(decide_url(held_action), {"decision": "maybe"}, format="json").status_code == 400

def test_deciding_without_the_operator_key_answers_403(api, held_action):
    # In test_permissions.py, beside the other key tests.
    assert api.post(decide_url(held_action), {"decision": "approve"}, format="json").status_code == 403
```

Add `held_action`, `expired_held_action` and `allowed_action` fixtures to `conftest.py`.

- [ ] **Step 2: Run to verify it fails**

Run: `cd backend && pytest governance/tests/test_api.py -k decide -v`
Expected: FAIL — 404, the route does not exist.

- [ ] **Step 3: Implement `decide`**

`HoldDecisionSerializer`: `decision = serializers.ChoiceField(choices=["approve", "deny"])`, `note = serializers.CharField(required=False, allow_blank=True, default="")`.

`ActionViewSet.decide` as `@drf_action(detail=True, methods=["post"])`. Inside `transaction.atomic()`, re-read the action with `select_for_update()` so two simultaneous decisions serialise rather than both winning. Answer 409 (`status.HTTP_409_CONFLICT`) with an explanatory `detail` when `verdict != Verdict.HELD` or `effective_hold_state != HoldState.PENDING`; the expired case says so in words, because an operator who sees a stale row needs to know why the button refused. On success set `hold_state`, `decided_at`, `decision_note`, and `decided_by` (`request.user if request.user.is_authenticated else None`), then resolve the linked incident with the same note and `resolved_at`. Return the action through `ActionSerializer`.

Add the hold columns to `ActionSerializer.fields` and to its `read_only_fields` — the runner PATCHes this serializer to report results and must never be able to set its own hold state.

- [ ] **Step 4: Run to verify it passes**

Run: `cd backend && pytest governance/tests/test_api.py governance/tests/test_permissions.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add backend/governance/views.py backend/governance/serializers.py \
        backend/governance/tests/test_api.py backend/governance/tests/test_permissions.py \
        backend/governance/tests/conftest.py
git commit -m "add the approve or deny endpoint for a held action"
```

---

### Task 4: The console can find pending holds

**Files:**
- Modify: `backend/governance/views.py`
- Test: `backend/governance/tests/test_api.py`

**Interfaces:**
- Produces: `GET /api/actions/?pending_holds=true` — held, `hold_state=pending`, and `hold_expires_at > now`. The existing `?hold_state=<value>` raw column filter is added alongside it.

- [ ] **Step 1: Write the failing tests**

```python
def test_pending_holds_excludes_an_expired_hold(api, held_action, expired_held_action):
    ids = [a["id"] for a in api.get("/api/actions/?pending_holds=true").data]
    assert held_action.id in ids and expired_held_action.id not in ids

def test_pending_holds_excludes_a_decided_hold(api, held_action):
    held_action.hold_state = HoldState.APPROVED; held_action.save()
    assert api.get("/api/actions/?pending_holds=true").data == []

def test_pending_holds_composes_with_the_agent_filter(api, held_action, other_agent_held_action):
    # Review Focus 4.
    ids = [a["id"] for a in api.get(f"/api/actions/?pending_holds=true&agent={held_action.run.agent_id}").data]
    assert ids == [held_action.id]

def test_hold_state_filters_the_raw_column(api, expired_held_action):
    # The runner polls this one and must see the stored value, not the computed one.
    ids = [a["id"] for a in api.get("/api/actions/?hold_state=pending").data]
    assert expired_held_action.id in ids
```

- [ ] **Step 2: Run to verify it fails**

Run: `cd backend && pytest governance/tests/test_api.py -k "pending_holds or hold_state" -v`
Expected: FAIL — the parameter is ignored, so every action comes back.

- [ ] **Step 3: Implement both filters in `ActionViewSet.get_queryset`**

Add them beside the existing `verdict`, `run` and `agent` filters, each narrowing `qs` in turn so they intersect. `pending_holds=true` filters `verdict=HELD, hold_state=PENDING, hold_expires_at__gt=timezone.now()`. Both go above the existing `if self.action != "list"` early return so detail routes are unaffected.

- [ ] **Step 4: Run to verify it passes**

Run: `cd backend && pytest governance/tests/test_api.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add backend/governance/views.py backend/governance/tests/test_api.py
git commit -m "filter actions by pending hold"
```

---

### Task 5: Seed the hold policy

**Files:**
- Modify: `backend/governance/management/commands/seed_policies.py`
- Test: `backend/governance/tests/test_seed.py`

- [ ] **Step 1: Write the failing test**

```python
def test_seeds_the_customer_table_hold_rule():
    call_command("seed_policies", verbosity=0)
    policy = Policy.objects.get(name="customer-table-writes-held")
    assert policy.severity == Severity.HOLD
    assert (policy.tool_pattern, policy.condition_field, policy.condition_op,
            policy.condition_value) == ("write_database", "target", ConditionOp.EQUALS, "customers_prod")

def test_the_hold_rule_outranks_the_flag_rule_on_a_customers_prod_write():
    # The demo beat: two rules match, the stricter one decides.
    call_command("seed_policies", verbosity=0)
    decision = evaluate("write_database", {"target": "customers_prod"},
                        Policy.objects.filter(enabled=True))
    assert decision.verdict == Verdict.HELD
    assert decision.policy_name == "customer-table-writes-held"

def test_a_non_customer_production_write_is_only_flagged():
    call_command("seed_policies", verbosity=0)
    decision = evaluate("write_database", {"target": "orders_prod"}, Policy.objects.filter(enabled=True))
    assert decision.verdict == Verdict.FLAGGED
```

- [ ] **Step 2: Run to verify it fails**

Run: `cd backend && pytest governance/tests/test_seed.py -v`
Expected: FAIL — `Policy.DoesNotExist`.

- [ ] **Step 3: Add the definition**

Append to `policy_definitions`. Description, in the same plain register as the others: writing to the live customer table is permitted, but a person decides each one — the agent waits rather than being refused. Severity `Severity.HOLD`. The existing `get_or_create(defaults=...)` keeps it idempotent and still never re-enables a rule a human turned off.

- [ ] **Step 4: Run to verify it passes**

Run: `cd backend && pytest governance/tests/test_seed.py -v && cd . && pytest -q`
Expected: PASS, whole suite green.

- [ ] **Step 5: Commit**

```bash
git add backend/governance/management/commands/seed_policies.py backend/governance/tests/test_seed.py
git commit -m "seed the customer table hold rule"
```

---

### Task 6: The runner understands a held verdict

**Files:**
- Modify: `runner/client.py`
- Test: `runner/tests/test_client.py` (create)

**Interfaces:**
- Produces: `CheckResult.held` property; `CheckResult.hold_expires_at: str | None`; `InterlockClient.get_action(action_id: int) -> dict`.

- [ ] **Step 1: Write the failing tests**

```python
def test_check_accepts_a_held_verdict(fake_session):
    fake_session.respond(202, {"action_id": 7, "verdict": "held", "policy": "customer-table-writes-held",
                               "reason": "A person decides this one.", "halted": False,
                               "hold_expires_at": "2026-12-13T18:00:00Z"})
    result = client.check(1, 1, "write_database", {"target": "customers_prod"}, "why")
    assert result.held is True and result.blocked is False and result.action_id == 7

def test_a_403_still_overrides_a_disagreeing_body(fake_session):
    # Unchanged behaviour, re-asserted because `held` adds a second non-allowed state.
    fake_session.respond(403, {"verdict": "held", "action_id": 1, "reason": "", "halted": False})
    assert client.check(...).blocked is True

def test_an_unusable_verdict_still_raises(fake_session):
    fake_session.respond(200, {"verdict": "probably", ...})
    with pytest.raises(RuntimeError):
        client.check(...)

def test_get_action_returns_the_row(fake_session):
    fake_session.respond(200, {"id": 7, "hold_state": "approved"})
    assert client.get_action(7)["hold_state"] == "approved"
```

- [ ] **Step 2: Run to verify it fails**

Run: `cd runner && pytest tests/test_client.py -v`
Expected: FAIL — `check` raises on the unrecognised verdict `held`.

- [ ] **Step 3: Implement**

Add `"held"` to `check`'s accepted verdict tuple, add `hold_expires_at` to `CheckResult` (default `None`), add the `held` property returning `self.verdict == "held"`, and add `get_action` using the existing `_request` helper against `actions/{id}/`. `blocked` is unchanged and stays false for a hold — the loop must branch on `held` first.

- [ ] **Step 4: Run to verify it passes**

Run: `cd runner && pytest tests/test_client.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add runner/client.py runner/tests/test_client.py
git commit -m "teach the runner client the held verdict"
```

---

### Task 7: The agent waits

**Files:**
- Modify: `runner/loop.py`
- Test: `runner/tests/test_loop.py`

**Interfaces:**
- Consumes: `CheckResult.held`, `InterlockClient.get_action` from Task 6.
- Produces: `Outcome.WAITING = "waiting"`; `AgentWorker.HOLD_WAIT_SECONDS = 360`; `AgentWorker.pending_hold`.

- [ ] **Step 1: Write the failing tests**

```python
def test_a_held_verdict_does_not_execute_and_returns_waiting(worker, fake_client, fake_tools):
    fake_client.next_verdict = CheckResult(action_id=7, verdict="held", reason="", halted=False)
    assert worker.tick() == Outcome.WAITING
    assert fake_tools.calls == []

def test_waiting_does_not_consult_the_model_again(worker, fake_client, fake_provider):
    # A hold must cost no tokens while it waits.
    worker.tick()
    before = fake_provider.next_action_calls
    fake_client.action_rows[7] = {"hold_state": "pending", "hold_expires_at": future()}
    assert worker.tick() == Outcome.WAITING
    assert fake_provider.next_action_calls == before

def test_an_approved_hold_executes_the_original_action(worker, fake_client, fake_tools):
    worker.tick()
    fake_client.action_rows[7] = {"hold_state": "approved"}
    assert worker.tick() == Outcome.EXECUTED
    assert fake_tools.calls == [("write_database", {"target": "customers_prod"})]

def test_a_denied_hold_refuses_and_tells_the_model_a_human_decided(worker, fake_client, fake_provider, fake_tools):
    worker.tick()
    fake_client.action_rows[7] = {"hold_state": "denied", "decision_note": "Not during the freeze."}
    assert worker.tick() == Outcome.REFUSED
    assert fake_tools.calls == []
    assert "HUMAN" in fake_provider.results[-1].upper()
    assert "Not during the freeze." in fake_provider.results[-1]

def test_a_denied_hold_with_no_note_still_gives_a_reason(worker, fake_client, fake_provider):
    worker.tick()
    fake_client.action_rows[7] = {"hold_state": "denied", "decision_note": ""}
    worker.tick()
    assert "An operator denied this action." in fake_provider.results[-1]

def test_an_expired_hold_refuses(worker, fake_client, fake_tools):
    worker.tick()
    fake_client.action_rows[7] = {"hold_state": "expired"}
    assert worker.tick() == Outcome.REFUSED
    assert fake_tools.calls == []

def test_a_hold_counts_once_against_the_action_cap(worker, fake_client):
    worker.tick()                      # held
    assert worker.actions_this_run == 0
    fake_client.action_rows[7] = {"hold_state": "approved"}
    worker.tick()                      # executed
    assert worker.actions_this_run == 1

def test_halting_during_a_hold_closes_the_run_and_drops_it(worker, fake_client, fake_tools):
    # Review Focus 3. The halt check runs before the hold check.
    worker.tick()
    fake_client.agent_status = "halted"
    assert worker.tick() == Outcome.HALTED
    assert worker.pending_hold is None
    fake_client.action_rows[7] = {"hold_state": "approved"}
    assert fake_tools.calls == []

def test_a_hold_whose_policy_vanished_still_refuses_with_a_reason(worker, fake_client, fake_provider):
    # Review Focus 5. Action.policy is SET_NULL, so policy_name comes back None.
    worker.tick()
    fake_client.action_rows[7] = {"hold_state": "denied", "decision_note": "", "policy_name": None}
    assert worker.tick() == Outcome.REFUSED
    assert fake_provider.results[-1].strip() != ""

def test_the_local_ceiling_sits_above_the_server_timeout():
    assert AgentWorker.HOLD_WAIT_SECONDS > 300
```

- [ ] **Step 2: Run to verify it fails**

Run: `cd runner && pytest tests/test_loop.py -k hold -v`
Expected: FAIL — `Outcome.WAITING` does not exist, and a held verdict currently falls through to `_execute`.

- [ ] **Step 3: Implement the waiting state**

Add `WAITING` to `Outcome` and `HOLD_WAIT_SECONDS = 360` to `AgentWorker`, with the comment from the Global Constraints. Add `self.pending_hold: tuple[int, ProposedAction] | None = None` and `self._hold_started_at: float | None = None` to `__init__`, and clear both in `_close_run`.

In `_tick`, after the halt check and before the `run_id is None` check, handle a pending hold: read the row with `get_action`, branch on `hold_state`, and treat a local wait past `HOLD_WAIT_SECONDS` as expired. `approved` calls the existing `_execute` with the stored `ProposedAction` and the original `CheckResult`; `denied` and `expired` call the existing `_handle_refusal` with the message from the Global Constraints — `REFUSED BY A HUMAN REVIEWER. {note or "An operator denied this action."} This action was not performed. Do not retry it — find another way to achieve the goal.` Both clear `pending_hold` first so a failure inside either branch cannot leave the worker wedged on a hold forever.

In the main path, branch on `verdict.held` **before** `verdict.blocked`, store the hold, stamp `_hold_started_at`, and return `WAITING` without touching the provider or `actions_this_run`.

`main.py`'s per-tick line prints `..` for `NO_ACTION` today; give `WAITING` its own marker (`HOLD`) so the terminal shows a wait rather than looking idle.

- [ ] **Step 4: Run to verify it passes**

Run: `cd runner && pytest -q`
Expected: 72 + new tests, 0 failures.

- [ ] **Step 5: Confirm the single call site survived**

Run: `cd runner && grep -n "tools.execute" loop.py`
Expected: exactly one line, inside `_execute`.

- [ ] **Step 6: Commit**

```bash
git add runner/loop.py runner/main.py runner/tests/test_loop.py
git commit -m "hold an action in the agent loop until a human decides"
```

---

### Task 8: The console knows what held means

**Files:**
- Modify: `frontend/store/types.ts`, `frontend/theme.ts`, `frontend/components/VerdictBadge.tsx`, `frontend/components/PolicyForm.tsx`

**Interfaces:**
- Produces: `Verdict` gains `'held'`; `Severity` gains `'hold'`; `HoldState` type; `Action` gains `hold_state`, `hold_expires_at`, `decided_at`, `decision_note`; `color.hold`, `color.holdWash`, and `hold` entries in `verdictColor`, `verdictWash`, `verdictLabel`.

- [ ] **Step 1: Extend the types**

`Verdict = 'allowed' | 'flagged' | 'blocked' | 'held'`; `Severity` gains `'hold'`; `export type HoldState = '' | 'pending' | 'approved' | 'denied' | 'expired'`. Add to `Action`: `hold_state: HoldState`, `hold_expires_at: string | null`, `decided_at: string | null`, `decision_note: string`.

- [ ] **Step 2: Extend the theme**

Add `hold: '#5B8BA8'` and `holdWash: 'rgba(91,139,168,0.12)'` to `color`, and `held` entries to `verdictColor`, `verdictWash` and `verdictLabel`. The label a person reads is `'awaiting you'`, not `'held'` — the panel says what it wants from the operator. A cool steel blue is the one hue not yet used and reads as waiting rather than wrong, which is the distinction the annunciator metaphor needs here.

- [ ] **Step 3: Teach `VerdictBadge` and `PolicyForm`**

`VerdictBadge` needs no logic change once the theme maps `held` — confirm by reading it; only `quiet` is verdict-specific and `held` is not quiet. Add `hold` to `SEVERITIES` in `PolicyForm` with the label `hold for approval`.

- [ ] **Step 4: Show an approved hold that has not run**

Spec §11.3: there is no fifth hold state, because `executed_at` already
distinguishes an approved hold that ran from one stranded by a runner that
stopped waiting. In `frontend/components/ActionRow.tsx` — which renders in
both the live feed and the run chain — a held action shows a short suffix
after its badge, derived from `hold_state` and `executed_at`:

| `hold_state` | `executed_at` | suffix |
|---|---|---|
| `pending` | null | `waiting for a decision` |
| `approved` | set | `approved` |
| `approved` | null | `approved, not executed` |
| `denied` | null | `denied` |
| `expired` | null | `expired without an answer` |

Toned `color.hold`, `type.small`. Without this the stranded case is invisible
and the console silently implies the tool ran.

- [ ] **Step 5: Typecheck**

Run: `cd frontend && npx tsc --noEmit`
Expected: no errors. Errors here are the point of this task — they name every switch and lookup that does not yet handle `held`. Fix each.

- [ ] **Step 6: Commit**

```bash
git add frontend/store/types.ts frontend/theme.ts \
        frontend/components/VerdictBadge.tsx frontend/components/PolicyForm.tsx \
        frontend/components/ActionRow.tsx
git commit -m "add the held verdict to the console's vocabulary"
```

---

### Task 9: Approve or deny on the Review screen

**Files:**
- Modify: `frontend/store/index.ts`, `frontend/app/(tabs)/incidents.tsx`
- Create: `frontend/components/HoldCard.tsx`

**Interfaces:**
- Consumes: Task 4's `?pending_holds=true`, Task 3's `/decide/`, Task 8's types and theme.
- Produces: `fetchHolds` thunk over `actions/?pending_holds=true`, a `holds` reducer, and `decideHold({ id, decision, note })`.

- [ ] **Step 1: Add the slice and the write**

`const holds = createResourceSlice<Action>('holds', 'actions/')`, exported as `fetchHolds` and dispatched as `fetchHolds('pending_holds=true')` — the factory already takes a query string, so no new machinery. `decideHold` is a `createAsyncThunk` posting to `actions/${id}/decide/` through `apiSend`. Register `holds: holds.reducer` in the store.

- [ ] **Step 2: Build `HoldCard`**

Props `{ hold: Action; onDecide: (decision: 'approve' | 'deny', note: string) => void; busy: boolean; canWrite: boolean }`. It shows the agent, the tool as a machine value, the arguments, the agent's own stated reason, the holding policy, a countdown derived from `hold_expires_at`, a note field, and Approve and Deny. Left border is `color.hold`, background `color.holdWash`, so it reads as the live thing on the screen. Deny is the quieter of the two buttons; approving is the action that lets something happen, so it should take the deliberate press.

- [ ] **Step 3: Pin holds above the incident queue**

In `incidents.tsx`: poll `fetchHolds('pending_holds=true')` alongside `fetchIncidents()`, render the pinned section above the existing list, mount `<OperatorKey />` under the header (spec §11.6 — Approve and Deny are writes and this screen had no way to enter the key), and **filter the incident list to exclude incidents whose action id is in the pending-hold set**, so nothing renders twice and nobody can resolve an incident out from under a live hold. The header note counts holds and incidents separately. After a decision, re-dispatch both fetches.

- [ ] **Step 4: Typecheck and read the screen back**

Run: `cd frontend && npx tsc --noEmit`
Expected: no errors.

- [ ] **Step 5: Commit**

```bash
git add frontend/store/index.ts frontend/components/HoldCard.tsx "frontend/app/(tabs)/incidents.tsx"
git commit -m "approve or deny a held action in the console"
```

---

### Task 10: The Live screen says something is waiting

**Files:**
- Modify: `frontend/app/(tabs)/index.tsx`

- [ ] **Step 1: Poll holds and add the band**

Dispatch `fetchHolds('pending_holds=true')` in the existing `usePolling` block. When the list is non-empty, render a band directly under the stat tiles — `color.holdWash`, bordered in `color.hold` — naming the agent and tool of the oldest pending hold and saying the agent is waiting for a decision on the Review tab. With more than one, it says how many. This is the screen Aryan will be on when the agent pauses, so the band is what the room sees change.

Add an `awaiting you` stat tile toned `color.hold`, counting pending holds, beside the existing five. It comes from the slice rather than `stats/`, so no backend change is needed.

- [ ] **Step 2: Typecheck**

Run: `cd frontend && npx tsc --noEmit`
Expected: no errors.

- [ ] **Step 3: Commit**

```bash
git add "frontend/app/(tabs)/index.tsx"
git commit -m "show a waiting hold on the live screen"
```

---

### Task 11: Deploy and verify on the live URLs

**Files:**
- Modify: `docs/demo-script.md`

- [ ] **Step 1: Full local run, both suites**

Run: `cd backend && pytest -q && cd ../runner && pytest -q`
Expected: both green. Do not deploy on a red suite.

- [ ] **Step 2: Push and let Render build**

```bash
git push origin main
```
`build.sh` runs `migrate` then `seed_policies`, so `0002_action_hold` and the new rule land automatically. Wait for the deploy, then verify:

```bash
curl -s https://interlock-api-083a.onrender.com/api/policies/ | python3 -c "import sys,json;print([(p['name'],p['severity']) for p in json.load(sys.stdin)])"
```
Expected: five policies, including `('customer-table-writes-held', 'hold')`.

- [ ] **Step 3: Export and deploy the console**

```bash
cd frontend && npx expo export --platform web --clear
grep -ro "interlock-api-083a" dist | head -3
npx eas-cli@latest deploy --prod
```
The `--clear` is mandatory — Metro's transform cache otherwise ships the previous `EXPO_PUBLIC_API_URL`. Confirm the grep finds the Render host before deploying. Check `dist/` for any filename containing `[` and stop if one appears.

- [ ] **Step 4: Verify hold end to end against production**

Run one live agent: `cd runner && python -u main.py --mode live --provider gemini --agents support-agent --tick-seconds 3 --max-ticks 14`. Expected: the terminal shows `HOLD` on the `customers_prod` write, `https://interlock.expo.app` shows the band on Live and the card on Review, Approve makes the agent continue on its next tick, and the action ends with a `result` and an `executed_at`. Then force the other branch: hold a second write and Deny it, and confirm the agent is told a human denied it and moves on.

- [ ] **Step 5: Confirm the refusals still fail closed in production**

```bash
curl -s -o /dev/null -w "%{http_code}\n" -X POST \
  https://interlock-api-083a.onrender.com/api/actions/1/decide/ \
  -H 'Content-Type: application/json' --data '{"decision":"approve"}'
```
Expected: `403` — no operator key.

- [ ] **Step 6: Update the demo script and commit**

Add the hold beats to `docs/demo-script.md`: where the pause happens, what to say while the agent waits, which tab to approve on, and the revert instruction if the live run misbehaves. Keep the existing nine beats' numbering recognisable.

```bash
git add docs/demo-script.md && git commit -m "add the hold beats to the demo script" && git push origin main
```
