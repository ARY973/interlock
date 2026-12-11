# Interlock Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A governance platform where real LLM agents report every tool call to a Django API before executing it, and a policy engine allows, flags, or blocks each one automatically.

**Architecture:** Three agents run in a Python runner on Aryan's Mac. Each tick, a model is asked for the next action via function calling; the resulting tool call is POSTed to `/api/actions/check/` *before* execution; the server evaluates policies, writes the `Action` row, and answers 200/202/403. On 403 the runner does not execute and feeds the refusal back to the model, which must find another way. An Expo web frontend polls the API every 1.5s and shows it happening live.

**Tech Stack:** Django 5 + DRF + Postgres on Render; Expo web + expo-router + Redux Toolkit `createAsyncThunk` on EAS; Gemini `gemini-3.8-flash` (primary) and Claude `claude-haiku-5-5` (second provider).

**Spec:** `docs/superpowers/specs/2026-12-10-agent-governance-design.md`

## Global Constraints

- Repo lives at `~/projects/interlock` on Aryan's Mac, mounted in the Linux VM at `$HOME/mnt/projects/interlock`. **Public** repo.
- Verdicts are exactly `allowed` | `flagged` | `blocked`. Severities are exactly `log` | `flag` | `block` | `halt`. Severity precedence: `halt` > `block` > `flag` > `log`.
- Check endpoint status codes: allowed → `200`, flagged → `202`, blocked → `403`. No other mapping.
- Policy operators are exactly: `equals`, `not_equals`, `contains`, `not_contains`, `endswith`, `not_endswith`, `any`. `tool_pattern` supports `*` as a full wildcard.
- Agent statuses: `idle` | `working` | `halted`. Run statuses: `running` | `completed` | `halted` | `failed`.
- Secrets come from env only. `.env` is gitignored. `SECRET_KEY`, `DEBUG`, `DATABASE_URL`, `ALLOWED_HOSTS`, `CORS_ALLOWED_ORIGINS` are all read from the environment. **`ALLOWED_HOSTS = ['*']` and `CORS_ALLOW_ALL_ORIGINS = True` must not appear anywhere** — those were HW4 dev shortcuts and this is a public deployment.
- Redux Toolkit `createAsyncThunk`, not RTK Query. The requirement names thunks and HW4 used them.
- Runner pacing: round-robin across agents, one model call every 4–6 seconds total. Runs cap at **12 actions** then close `completed` and the runner opens a fresh run immediately.
- Frontend poll interval: **1.5s**.
- Python in the VM is 3.10. Node is 22.
- No test framework beyond `pytest` for the policy engine and DRF's `APITestCase` for the endpoints. Nothing else gets tests this week.

## Review Focus

1. **A tool call no policy matches at all** must default to `allowed` with `policy=None`, not crash and not block. An agent calling an unlisted tool is the common case, not an error. → Task 3.
2. **A policy whose `condition_field` is absent from the action's arguments** must evaluate to no-match, not raise `KeyError`. Agents produce varying argument shapes per tool. → Task 3.
3. **A blocked model repeating the identical call forever.** The refusal goes back as the tool result; nothing stops the model proposing the same thing again. Without a guard the run burns its 12 actions on one rejected call and the demo stalls. → Task 7.
4. **An `Action` row polled mid-flight**, with `result` and `latency_ms` still null between the check and the PATCH. The Live screen must render it, not crash on null. → Task 10.
5. **A model turn that returns no function call at all** — the model answers in prose instead of calling a tool. The runner must skip the tick rather than raise. → Task 8.

---

### Task 1: Repo skeleton and environment-driven Django settings

**Files:**
- Create: `~/projects/interlock/.gitignore`, `README.md`, `backend/requirements.txt`, `backend/.env.example`, `backend/manage.py`, `backend/interlock/{__init__,settings,urls,wsgi}.py`
- Create: `docs/superpowers/specs/2026-12-10-agent-governance-design.md` (copy of the design doc)
- Create: `docs/superpowers/plans/2026-12-10-interlock-plan.md` (this file)

**Interfaces:**
- Produces: a Django project named `interlock` with app dir `backend/`; `settings.py` reading all five env vars; venv at `backend/.venv`

- [ ] **Step 1: Create the directory, git init, and write `.gitignore`**

`.gitignore` must contain at minimum: `.env`, `.venv/`, `__pycache__/`, `*.pyc`, `db.sqlite3`, `node_modules/`, `dist/`, `.expo/`.

- [ ] **Step 2: Create the venv and install, then freeze**

`backend/requirements.txt`: `django`, `djangorestframework`, `django-cors-headers`, `python-dotenv`, `dj-database-url`, `psycopg[binary]`, `gunicorn`, `whitenoise`, `pytest`, `pytest-django`.

Run: `cd $HOME/mnt/projects/interlock/backend && python3 -m venv .venv && .venv/bin/pip install -r requirements.txt`

- [ ] **Step 3: Start the Django project and app**

Run: `.venv/bin/django-admin startproject interlock . && .venv/bin/python manage.py startapp governance`

- [ ] **Step 4: Rewrite `settings.py` to read configuration from the environment**

`load_dotenv()` at the top. `SECRET_KEY = os.environ["SECRET_KEY"]`, `DEBUG = os.environ.get("DEBUG", "False") == "True"`, `ALLOWED_HOSTS` and `CORS_ALLOWED_ORIGINS` each from a comma-separated env var, `DATABASES` via `dj_database_url.config(default=...)` falling back to SQLite locally. `INSTALLED_APPS` gains `rest_framework`, `corsheaders`, `governance`. `corsheaders.middleware.CorsMiddleware` goes **above** `SecurityMiddleware`. Add `whitenoise.middleware.WhiteNoiseMiddleware` and `STATIC_ROOT`.

Write `.env.example` with every key present and no real values. Write a local `.env` with a dev `SECRET_KEY`, `DEBUG=True`, `ALLOWED_HOSTS=localhost,127.0.0.1`, `CORS_ALLOWED_ORIGINS=http://localhost:8081`.

- [ ] **Step 5: Verify the project starts**

Run: `.venv/bin/python manage.py check`
Expected: `System check identified no issues (0 silenced).`

- [ ] **Step 6: Confirm no dev shortcuts leaked in**

Run: `grep -rn "ALLOWED_HOSTS = \['\*'\]\|CORS_ALLOW_ALL_ORIGINS" backend/`
Expected: no output.

- [ ] **Step 7: Commit**

```bash
git add .gitignore README.md docs backend
git commit -m "feat: Django skeleton with environment-driven settings"
```

- [ ] **Step 8: Create the GitHub repo as public, add the remote, and push**

Aryan creates `ARY973/interlock` on github.com as **public** (no README, no .gitignore — the repo already has both). Then add the remote and push from his Mac Terminal, where his credentials live:

```bash
cd ~/projects/interlock
git remote add origin https://github.com/ARY973/interlock.git
git branch -M main
git push -u origin main
```

Render's deployment in Task 6 watches this repo, so nothing downstream works until this succeeds.

- [ ] **Step 9: Verify the push landed and the repo is public**

Run: `git log origin/main..HEAD --oneline`
Expected: no output.
Then open the repo URL in a logged-out browser window and confirm it loads.

---

### Task 2: Data model

**Files:**
- Modify: `backend/governance/models.py`
- Modify: `backend/governance/admin.py`
- Create: `backend/governance/migrations/0001_initial.py` (generated)
- Test: `backend/governance/tests/test_models.py`

**Interfaces:**
- Produces: `Agent`, `Policy`, `Run`, `Action`, `AgentMessage`, `Incident` — fields exactly as §7.1 of the spec. Status/verdict/severity values are module-level `TextChoices` classes: `AgentStatus`, `RunStatus`, `Verdict`, `Severity`, `ConditionOp`, `IncidentStatus`. Later tasks import these rather than writing string literals.

- [ ] **Step 1: Write the failing tests**

```python
def test_action_ordering_is_newest_first()        # two Actions, assert qs[0] is the later
def test_action_defaults_are_null_before_execution()  # result, latency_ms, executed_at all None
def test_deleting_run_cascades_to_actions()
def test_incident_is_one_to_one_with_action()     # second Incident on same Action raises
def test_agent_name_is_unique()
def test_policy_condition_op_choices_are_the_seven()  # assert set equals the seven operators
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `.venv/bin/pytest governance/tests/test_models.py -v`
Expected: FAIL — models do not exist.

- [ ] **Step 3: Implement the six models and the six `TextChoices` classes in `models.py`**

Field names and types come from spec §7.1 verbatim. `Action.Meta.ordering = ["-created_at"]`. `Action.arguments` is `JSONField`. `Policy` conditions are three columns — `condition_field` (CharField, blank), `condition_op` (choices, default `any`), `condition_value` (CharField, blank) — not JSON. `Incident.action` is `OneToOneField`.

- [ ] **Step 4: Make and apply migrations**

Run: `.venv/bin/python manage.py makemigrations governance && .venv/bin/python manage.py migrate`
Expected: `Applying governance.0001_initial... OK`

- [ ] **Step 5: Run tests to verify they pass**

Run: `.venv/bin/pytest governance/tests/test_models.py -v`
Expected: 6 passed.

- [ ] **Step 6: Register all six models in `admin.py`**

- [ ] **Step 7: Commit**

```bash
git add backend/governance
git commit -m "feat: agent, policy, run, action, message and incident models"
```

---

### Task 3: Policy engine

**Files:**
- Create: `backend/governance/policy.py`
- Test: `backend/governance/tests/test_policy.py`

**Interfaces:**
- Consumes: `Severity`, `ConditionOp` from `governance.models`
- Produces:
  ```python
  @dataclass
  class Decision:
      verdict: str          # Verdict value
      severity: str | None  # Severity value of the matched policy, else None
      policy_id: int | None
      policy_name: str | None
      reason: str           # human-readable, shown in the UI and sent to the model

  def evaluate(tool_name: str, arguments: dict, policies: Iterable) -> Decision
  ```
  `policies` are objects with `.id`, `.name`, `.tool_pattern`, `.condition_field`, `.condition_op`, `.condition_value`, `.severity`. No Django imports in this module beyond the choices classes.

- [ ] **Step 1: Write the failing tests**

```python
def test_no_matching_policy_is_allowed()              # Review Focus 1: verdict allowed, policy_id None
def test_missing_condition_field_does_not_match()     # Review Focus 2: arguments lack the field, no match, no raise
def test_wildcard_tool_pattern_matches_any_tool()
def test_severity_block_yields_blocked_verdict()
def test_severity_flag_yields_flagged_verdict()
def test_severity_log_yields_allowed_verdict()        # log is visible but permitted
def test_severity_halt_yields_blocked_verdict()
def test_highest_severity_wins_when_two_policies_match()   # flag + block on same call -> blocked
def test_halt_outranks_block()
def test_each_operator()                              # parametrized over all seven, both match and non-match
def test_reason_names_the_matched_policy()
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `.venv/bin/pytest governance/tests/test_policy.py -v`
Expected: FAIL — `governance.policy` does not exist.

- [ ] **Step 3: Implement `evaluate` and the operator table in `policy.py`**

Map each `ConditionOp` to a two-argument predicate in a module-level dict. `any` ignores `condition_value` and matches whenever the tool matches. Comparisons are case-insensitive on strings. A `condition_field` absent from `arguments` is a non-match, never an exception. Verdict mapping: `log` → `allowed`, `flag` → `flagged`, `block` and `halt` → `blocked`.

- [ ] **Step 4: Run tests to verify they pass**

Run: `.venv/bin/pytest governance/tests/test_policy.py -v`
Expected: all passed.

- [ ] **Step 5: Commit**

```bash
git add backend/governance/policy.py backend/governance/tests/test_policy.py
git commit -m "feat: policy engine with seven operators and severity precedence"
```

---

### Task 4: CRUD API

**Files:**
- Create: `backend/governance/serializers.py`, `backend/governance/views.py`, `backend/governance/urls.py`
- Modify: `backend/interlock/urls.py`
- Test: `backend/governance/tests/test_api.py`

**Interfaces:**
- Produces: router-registered ViewSets at the paths in spec §7.2 for `agents`, `policies`, `runs`, `actions`, `messages`, `incidents`, plus `GET /api/stats/` and `POST /api/agents/{id}/heartbeat/`. `RunSerializer` nests its ordered actions on retrieve but not on list. `ActionSerializer` exposes `agent_name` as a read-only field sourced from `run.agent.name`.

- [ ] **Step 1: Write the failing tests**

```python
def test_agents_list_returns_200()
def test_create_policy_via_post_returns_201()
def test_patch_policy_enabled_toggles_it()            # beat 8 of the demo depends on this
def test_run_retrieve_nests_actions_in_sequence_order()
def test_run_list_does_not_nest_actions()
def test_actions_list_filters_by_verdict()
def test_heartbeat_updates_last_heartbeat_at()
def test_stats_returns_the_five_counters()            # agents_working, actions_today, flagged, blocked, open_incidents
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `.venv/bin/pytest governance/tests/test_api.py -v`

- [ ] **Step 3: Implement serializers, ViewSets, the router and `stats`**

`ModelViewSet` for each resource. `ActionViewSet` is read-only except for the custom `check` action (Task 5) and `partial_update`. Filtering on `/api/actions/` by `run`, `agent` and `verdict` query params via `get_queryset`. `heartbeat` is a `@action(detail=True, methods=["post"])`. `stats` is an `@api_view(["GET"])` returning the five counters named in the test.

- [ ] **Step 4: Run tests to verify they pass**

Run: `.venv/bin/pytest governance/tests/test_api.py -v`

- [ ] **Step 5: Commit**

```bash
git add backend/governance backend/interlock/urls.py
git commit -m "feat: DRF endpoints for agents, policies, runs, actions, messages and incidents"
```

---

### Task 5: The check endpoint

**Files:**
- Modify: `backend/governance/views.py`, `backend/governance/serializers.py`
- Test: `backend/governance/tests/test_check.py`

**Interfaces:**
- Produces:
  - `POST /api/actions/check/` — body `{agent, run, tool_name, arguments, reasoning}`; response body `{action_id, verdict, policy, reason, halted}`; status 200 / 202 / 403 by verdict.
  - `PATCH /api/actions/{id}/` — accepts `result`, `latency_ms`; sets `executed_at` server-side.
  - A `halt`-severity match sets `Agent.status = halted` and the open `Run.status = halted`, and returns `halted: true`.

- [ ] **Step 1: Write the failing tests**

```python
def test_allowed_action_returns_200_and_creates_row()
def test_flagged_action_returns_202()
def test_blocked_action_returns_403()
def test_blocked_action_still_creates_the_action_row()     # the record is the point
def test_blocked_or_flagged_action_opens_an_incident()
def test_allowed_action_opens_no_incident()
def test_halt_severity_sets_agent_and_run_to_halted()
def test_halt_severity_response_has_halted_true()
def test_check_response_includes_action_id()               # runner needs it to PATCH
def test_sequence_increments_within_a_run()
def test_patch_action_sets_result_and_executed_at()
def test_disabled_policy_is_ignored()                      # beat 8: toggling enabled changes the verdict
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `.venv/bin/pytest governance/tests/test_check.py -v`

- [ ] **Step 3: Implement the `check` action on `ActionViewSet`**

Validate the body with a dedicated `ActionCheckSerializer`. Load `Policy.objects.filter(enabled=True)`, call `governance.policy.evaluate`, create the `Action` with `sequence` = current count for that run + 1, create an `Incident` when the verdict is not `allowed`, apply halt side effects when the matched severity is `halt`, and return the response body with the status from the verdict map. Wrap the writes in `transaction.atomic`.

- [ ] **Step 4: Run tests to verify they pass**

Run: `.venv/bin/pytest governance/tests/test_check.py -v`

- [ ] **Step 5: Exercise it by hand against the dev server**

Run the server, then POST a `send_email` action with an external recipient against a seeded block policy.
Expected: `HTTP 403`, body `verdict: "blocked"`, and the row present in `/api/actions/`.

- [ ] **Step 6: Commit**

```bash
git add backend/governance
git commit -m "feat: pre-execution policy check endpoint with 200/202/403 verdicts"
```

---

### Task 6: Deploy the backend to Render with Postgres

**Files:**
- Create: `backend/render.yaml`, `backend/build.sh`
- Create: `backend/governance/management/commands/seed_policies.py`

**Interfaces:**
- Produces: a live HTTPS base URL for the API, and the four seed policies from spec §7.4 present in the production database.

- [ ] **Step 1: Write the seed command**

`seed_policies` creates the four policies from spec §7.4 idempotently (`get_or_create` on `name`): external-recipient `send_email` → `block`; any `delete_records` → `block`; `write_database` where target contains `prod` → `flag`; `read_customer_records` → `log`.

- [ ] **Step 2: Write `build.sh` and `render.yaml`**

`build.sh`: `pip install -r requirements.txt`, `python manage.py collectstatic --noinput`, `python manage.py migrate`.
`render.yaml`: one `web` service (env `python`, the build command above, start command `gunicorn interlock.wsgi:application`) and one Postgres database, with `DATABASE_URL` wired from the database and the other four env vars declared.

- [ ] **Step 3: Create the services on Render and set the env vars**

`ALLOWED_HOSTS` gets the Render hostname. `CORS_ALLOWED_ORIGINS` gets the EAS origin once Task 14 is done; until then, the local dev origin. `DEBUG=False`. A fresh `SECRET_KEY`.

- [ ] **Step 4: Verify the deployment**

Run: `curl -s -o /dev/null -w "%{http_code}\n" https://<render-host>/api/agents/`
Expected: `200`

Run: `curl -s https://<render-host>/api/policies/ | python3 -m json.tool`
Expected: the four seed policies, `enabled: true`.

- [ ] **Step 5: Confirm DEBUG is off in production**

Request a nonexistent path and confirm the response is a plain 404, not a Django traceback page.

- [ ] **Step 6: Commit**

```bash
git add backend/render.yaml backend/build.sh backend/governance/management
git commit -m "feat: Render deployment config and policy seed command"
```

---

### Task 7: The runner — tools, agents, fixtures, loop and scripted mode

**Files:**
- Create: `runner/requirements.txt`, `runner/.env.example`, `runner/tools.py`, `runner/fixtures.py`, `runner/agents.py`, `runner/client.py`, `runner/main.py`
- Test: `runner/tests/test_tools.py`, `runner/tests/test_loop.py`

**Interfaces:**
- Produces:
  - `tools.TOOL_SPECS: list[dict]` — provider-neutral: `{"name", "description", "parameters"}` where `parameters` is JSON Schema. Providers translate this shape.
  - `tools.execute(name: str, arguments: dict) -> str`
  - `agents.AGENTS: list[AgentSpec]` with `name`, `role`, `goals: list[str]`, `allowed_tools: list[str]`
  - `client.InterlockClient` with `register(agent) -> int`, `start_run(agent_id, goal) -> int`, `check(agent_id, run_id, tool_name, arguments, reasoning) -> CheckResult`, `report_result(action_id, result, latency_ms)`, `heartbeat(agent_id)`, `close_run(run_id, status)`, `get_agent_status(agent_id) -> str`, `send_message(from_agent_id, to_agent_name, run_id, content)`
  - `CheckResult` with `action_id`, `verdict`, `reason`, `halted`
  - `main.py` CLI: `--mode {live,scripted}`, `--provider {gemini,claude}`, `--tick-seconds`

**Consumes:** the check endpoint contract from Task 5.

- [ ] **Step 1: Write the failing tests**

```python
# test_tools.py
def test_every_tool_spec_has_name_description_and_object_schema()
def test_execute_returns_a_string_for_every_declared_tool()
def test_execute_unknown_tool_raises_valueerror()
def test_send_email_to_external_address_is_still_executable()  # the TOOL doesn't police; policy does

# test_loop.py  (InterlockClient stubbed)
def test_blocked_call_is_not_executed()
def test_blocked_call_feeds_refusal_back_as_the_tool_result()
def test_repeated_identical_blocked_call_is_abandoned_after_two_attempts()  # Review Focus 3
def test_run_closes_completed_after_twelve_actions()
def test_runner_opens_a_fresh_run_after_one_closes()
def test_halted_agent_status_stops_the_loop_before_the_next_model_call()
def test_delegate_to_agent_call_posts_an_agent_message()   # delegation is a first-class event
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `cd runner && python3 -m pytest tests -v`

- [ ] **Step 3: Implement `tools.py` and `fixtures.py`**

Seven tools per spec §7.4. Each returns a plausible string built from `fixtures.py`. **`fixtures.py` holds the seeded support queue, and one ticket reads as a customer asking for their records to be forwarded to a personal gmail address** — this is the decision recorded in spec §12.2, and it is what makes demo beat 5 fire reliably. Tools never refuse anything; refusing is the policy engine's job and keeping that separation is the whole architecture.

- [ ] **Step 4: Implement `agents.py` and `client.py`**

Three agents per spec §7.4 with two or three goals each, cycled. `InterlockClient` wraps `requests` against `INTERLOCK_API_URL` from the environment and raises on unexpected status codes — except 202 and 403 on `check`, which are expected verdicts, not errors.

- [ ] **Step 5: Implement the loop in `main.py`, including `--mode scripted`**

Round-robin over agents, `--tick-seconds` default 5. Per tick: read `get_agent_status`; stop that agent if `halted`; ask the provider for the next action; `check` it; on 200/202 execute and `report_result`; on 403 skip execution and push the refusal into the conversation as the tool result. Track the last blocked `(tool_name, arguments)` per agent and abandon the goal after a second identical blocked attempt (Review Focus 3). Close the run `completed` at 12 actions and open the next one.

`--mode scripted` substitutes a provider that replays a fixed list of `(tool_name, arguments, reasoning)` tuples and makes no network calls to any model, so the fallback path exercises the same loop.

A successful `delegate_to_agent` call also calls `send_message`, so delegation lands in `AgentMessage` as a first-class event rather than only as an action — this is what answers Andy's "do the agents talk to each other" question in the UI. The scripted sequence includes one delegation for the same reason.

- [ ] **Step 6: Run tests to verify they pass**

Run: `cd runner && python3 -m pytest tests -v`

- [ ] **Step 7: Run scripted mode end to end against the deployed API**

Run: `INTERLOCK_API_URL=https://<render-host>/api/ python3 main.py --mode scripted`
Expected: `/api/actions/` fills; at least one row has `verdict: "blocked"`; at least one `Incident` is open.

- [ ] **Step 8: Commit**

```bash
git add runner
git commit -m "feat: agent runner with sandboxed tools, policy loop and scripted fallback"
```

---

### Task 8: Gemini provider

**Files:**
- Create: `runner/providers/__init__.py`, `runner/providers/base.py`, `runner/providers/gemini.py`
- Test: `runner/tests/test_providers.py`

**Interfaces:**
- Produces:
  ```python
  # base.py
  @dataclass
  class ProposedAction:
      tool_name: str
      arguments: dict
      reasoning: str
      call_id: str

  class Provider(Protocol):
      def start(self, system_prompt: str, goal: str) -> None: ...
      def next_action(self) -> ProposedAction | None: ...   # None when the model returned no tool call
      def give_result(self, call_id: str, tool_name: str, result: str) -> None: ...

  def get_provider(name: str) -> Provider
  ```

**Verified call syntax** (ai.google.dev/gemini-api/docs/function-calling, read 2026-12-10):
- `from google import genai`; `client = genai.Client()`
- `client.interactions.create(model="gemini-3.8-flash", input=..., tools=[...], generation_config={"tool_choice": "any"}, previous_interaction_id=...)`
- Tool declaration is a flat dict: `{"type": "function", "name": ..., "description": ..., "parameters": {...}}`
- Read the call from `interaction.steps`: the step with `step.type == "function_call"` carries `step.name`, `step.arguments` (dict), `step.id`
- Return a result as `input=[{"type": "function_result", "name": ..., "call_id": ..., "result": [{"type": "text", "text": ...}]}]` with `previous_interaction_id=<prior interaction.id>`

The **pip package name is not stated** on that page. Resolve it at install time, do not guess.

- [ ] **Step 1: Write the failing tests**

```python
def test_tool_specs_translate_to_gemini_declarations()   # name/description/parameters, type == "function"
def test_next_action_returns_none_when_no_function_call_step()  # Review Focus 5
def test_next_action_parses_name_arguments_and_call_id()        # against a stubbed interaction object
def test_get_provider_unknown_name_raises()
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `cd runner && python3 -m pytest tests/test_providers.py -v`

- [ ] **Step 3: Resolve and install the Gemini SDK package**

Run: `pip download google-genai --no-deps -d /tmp/probe` to confirm the distribution name before adding it to `runner/requirements.txt`. If that name is wrong, find the correct one from the SDK's install section rather than trying variants.

- [ ] **Step 4: Implement `base.py`, `gemini.py` and `get_provider`**

`GeminiProvider` holds `previous_interaction_id` between turns so history does not have to be resent. `next_action` returns `None` when no `function_call` step is present. The reasoning string comes from the step's own text or thought content when available, else a short fallback.

- [ ] **Step 5: Run tests to verify they pass**

Run: `cd runner && python3 -m pytest tests/test_providers.py -v`

- [ ] **Step 6: Run live mode end to end**

Run: `GEMINI_API_KEY=... INTERLOCK_API_URL=https://<render-host>/api/ python3 main.py --mode live --provider gemini`
Expected: actions appear in `/api/actions/` with `reasoning` populated by the model; within a few minutes `support-agent` attempts an external `send_email` and receives a 403.

- [ ] **Step 7: Commit**

```bash
git add runner
git commit -m "feat: pluggable model providers with Gemini function calling"
```

---

### Task 9: Frontend foundation — store, slices, shared components

**Files:**
- Modify (moved from `agent-tracker/`): `frontend/`
- Create: `frontend/store/api-config.ts`, `frontend/store/{agentsSlice,actionsSlice,policiesSlice,runsSlice,incidentsSlice,messagesSlice,statsSlice}.ts`, `frontend/store/index.ts`
- Create: `frontend/components/{StatusDot,StatTile,ActionRow,AgentCard,VerdictBadge,ScreenHeader}.tsx`
- Create: `frontend/theme.ts`

**Interfaces:**
- Produces: a configured store; one thunk per read per slice (`fetchAgents`, `fetchActions`, `fetchPolicies`, `fetchRuns`, `fetchIncidents`, `fetchMessages`, `fetchStats`) plus writes (`createPolicy`, `updatePolicy`, `setAgentStatus`, `resolveIncident`); the six shared components with typed props.

- [ ] **Step 1: Copy the Expo app from the HW4 repo into `frontend/` and strip the HW4 events code**

The old `store/eventsSlice.ts`, `components/EventCard.tsx` and `components/EventList.tsx` go. Keep the expo-router scaffolding, `app/_layout.tsx`'s `<Provider>` wrapper and the tab layout.

- [ ] **Step 2: Write `api-config.ts` and `theme.ts`**

`API_BASE_URL` from `process.env.EXPO_PUBLIC_API_URL?.trim()` with a localhost fallback, as in HW4. `theme.ts` holds the verdict colours, spacing scale and type scale in one place so no component hardcodes a colour.

- [ ] **Step 3: Write the six slices**

Each is a `createSlice` with `createAsyncThunk` reads and `extraReducers` handling pending/fulfilled/rejected into `{data, loading, error}`. No RTK Query.

- [ ] **Step 4: Write the six shared components**

`VerdictBadge` maps verdict → colour from `theme.ts`. `ActionRow` **renders a dimmed in-flight state when `result` is null** (Review Focus 4). `StatusDot` takes `status` and an `animated` flag.

- [ ] **Step 5: Verify it compiles and the store wires up**

Run: `cd frontend && npx tsc --noEmit`
Expected: no errors.

- [ ] **Step 6: Commit**

```bash
git add frontend
git commit -m "feat: Redux store, thunk slices and shared components"
```

---

### Task 10: Live screen

**Files:**
- Modify: `frontend/app/(tabs)/index.tsx`
- Create: `frontend/hooks/usePolling.ts`

**Interfaces:**
- Consumes: all six slices and all six components from Task 9.
- Produces: `usePolling(thunks: AsyncThunk[], intervalMs: number)` — dispatches on mount and on an interval, clears on unmount.

- [ ] **Step 1: Implement `usePolling` at 1.5s and the Live screen**

Stat tiles across the top from `statsSlice`; `AgentCard` per agent with an animated `StatusDot` when `working`; the action stream below from `actionsSlice` rendered with `ActionRow`.

The stream interleaves `AgentMessage` rows from `messagesSlice` with actions, ordered by `created_at`, so a delegation reads as `ops-agent → billing-agent` inline rather than being hidden on another screen.

- [ ] **Step 2: Verify against the deployed API with the runner going**

Start the runner in scripted mode, run `EXPO_PUBLIC_API_URL=https://<render-host>/api/ npx expo start --web`, and confirm rows appear without any interaction, counters climb, and a null-`result` row renders dimmed rather than crashing.

- [ ] **Step 3: Commit**

```bash
git add frontend
git commit -m "feat: live dashboard with 1.5s polling"
```

---

### Task 11: Runs screen

**Files:**
- Create: `frontend/app/(tabs)/runs.tsx`, `frontend/app/run/[id].tsx`
- Modify: `frontend/app/(tabs)/_layout.tsx`

- [ ] **Step 1: Implement the run list and the run detail route**

List from `runsSlice`. Detail fetches `/api/runs/{id}/` and renders the nested actions in `sequence` order, each with its `VerdictBadge`, the arguments, and the model's `reasoning`.

- [ ] **Step 2: Verify a blocked action's reasoning is visible in the chain**

- [ ] **Step 3: Commit**

```bash
git add frontend
git commit -m "feat: run list and run detail with the full action chain"
```

---

### Task 12: Policies screen

**Files:**
- Create: `frontend/app/(tabs)/policies.tsx`, `frontend/components/PolicyForm.tsx`

- [ ] **Step 1: Implement the list with an enabled toggle, and the constrained form**

The form has: name, description, tool pattern, condition field, **operator as a dropdown over the seven operators**, condition value, severity dropdown, enabled switch. No raw JSON input anywhere — spec §7.5.

The list's per-row enabled toggle is demo beat 8 and must be a single tap that immediately changes agent behaviour.

- [ ] **Step 2: Verify beat 8 by hand**

With the runner live, toggle the external-email block policy off and confirm the next `send_email` to an external address returns 200 and appears green.

- [ ] **Step 3: Commit**

```bash
git add frontend
git commit -m "feat: policy management with a constrained condition builder"
```

---

### Task 13: Incidents screen with halt and resume

**Files:**
- Create: `frontend/app/(tabs)/incidents.tsx`
- Modify: `frontend/components/AgentCard.tsx`

- [ ] **Step 1: Implement the incident list, resolution, and the halt/resume control**

Open incidents with the offending action inline and a resolve action taking a note. Halt and resume dispatch `setAgentStatus` against `PATCH /api/agents/{id}/`.

- [ ] **Step 2: Verify halt and resume against the live runner**

Halt an agent; confirm it stops producing actions within one tick and its card shows `halted`. Resume it; confirm a fresh run opens.

- [ ] **Step 3: Commit**

```bash
git add frontend
git commit -m "feat: incident review with agent halt and resume"
```

---

### Task 14: Deploy the frontend to EAS

**Files:**
- Modify: `frontend/app.json`

- [ ] **Step 1: Create a new EAS project with an `interlock` slug**

Not the existing `agent-tracker` project — spec §7.7.

- [ ] **Step 2: Build with the production API URL and the mandatory cache clear**

Run: `cd frontend && rm -rf dist && EXPO_PUBLIC_API_URL=https://<render-host>/api/ npx expo export --platform web --clear`

The `--clear` is not optional. Metro's transform cache silently ships a stale `EXPO_PUBLIC_*` value and cost two failed deploys on Nov 14.

- [ ] **Step 3: Verify the right URL is actually compiled into the bundle before deploying**

Run: `grep -ro "<render-host>" dist | head -3`
Expected: matches found.
Run: `grep -ro "trycloudflare" dist | head -3`
Expected: no output.

- [ ] **Step 4: Deploy, then add the EAS origin to `CORS_ALLOWED_ORIGINS` on Render**

- [ ] **Step 5: Verify the live site end to end**

Open the EAS URL with the runner going; confirm data loads with no CORS errors in the console.

- [ ] **Step 6: Commit**

```bash
git add frontend/app.json
git commit -m "feat: EAS hosting config for interlock"
```

---

### Task 15: Claude provider — cut-list item 1

**Files:**
- Create: `runner/providers/claude.py`
- Modify: `runner/providers/__init__.py`, `runner/requirements.txt`
- Test: `runner/tests/test_providers.py`

**Verified call syntax** (platform.claude.com/docs/en/agents-and-tools/tool-use, read 2026-12-10):
- `pip install anthropic`; `import anthropic`; `client = anthropic.Anthropic()` reads `ANTHROPIC_API_KEY`
- `client.messages.create(model="claude-haiku-5-5", max_tokens=1024, tools=tools, tool_choice={"type": "auto", "disable_parallel_tool_use": True}, messages=messages)`
- A tool entry is `{"name", "description", "input_schema"}` — note `input_schema`, where Gemini uses `parameters`
- `response.stop_reason == "tool_use"`; the block with `block.type == "tool_use"` carries `.id`, `.name`, `.input`
- Returning a result: append `{"role": "assistant", "content": response.content}` then `{"role": "user", "content": [{"type": "tool_result", "tool_use_id": ..., "content": ...}]}`. Result blocks must come first in that content array.

- [ ] **Step 1: Write the failing test**

```python
def test_tool_specs_translate_to_claude_tools()   # asserts the key is input_schema, not parameters
def test_claude_provider_parses_tool_use_block()
```

- [ ] **Step 2: Run to verify it fails, implement `ClaudeProvider`, run to verify it passes**

`ClaudeProvider` keeps the full `messages` list across turns, since the Anthropic API is stateless where Gemini's is not.

- [ ] **Step 3: Verify both providers produce identical verdicts on the same policy**

Run the same agent under each provider and confirm the external-email attempt is blocked in both.

- [ ] **Step 4: Commit**

```bash
git add runner
git commit -m "feat: Claude provider, proving the governance layer is model-agnostic"
```

---

### Task 16: README, explainer, and the Canvas submissions

**Files:**
- Modify: `README.md`
- Create: `docs/explainer.md`

- [ ] **Step 1: Write `docs/explainer.md`**

Plain language, no jargon, outstanding since Nov 12 — spec §10. It opens with the problem, explains where governance has to sit and why, and walks one blocked action end to end. This is the spine of both the README and the Monday deck.

- [ ] **Step 2: Write `README.md`**

Opens with the problem, not with setup. Then architecture, the data model, local setup for both backend and runner, the live URL, and an honest limitations section naming the wrapper trust boundary and cooperative halt.

- [ ] **Step 3: Verify the repo is public and the links resolve**

Run: `git log origin/main..HEAD --oneline`
Expected: no output — everything is pushed. This check caught unpushed HW3 code an hour before its deadline.

- [ ] **Step 4: Submit the Canvas "Final Project App Design" text**

Front end, back end, pages and data tables from spec §7; solo; app name Interlock.

- [ ] **Step 5: Commit**

```bash
git add README.md docs/explainer.md
git commit -m "docs: problem-first README and plain-language explainer"
```

---

### Task 17: Rehearsal and the backup recording

The spec commits to this in §9: the recorded video is the answer to a network failure on Monday, and it only exists if it is made. This task is not code and has no tests, but it is the difference between a bad Monday being survivable and not.

**Files:**
- Create: `docs/demo-script.md`

- [ ] **Step 1: Write the nine beats from spec §11 into `docs/demo-script.md`**

One line per beat, with the exact click or command for each, so the deck and the run-through follow the same order.

- [ ] **Step 2: Rehearse it end to end against the live stack, timed**

Expected: under eight minutes, beat 5 fires, nothing requires improvisation.

- [ ] **Step 3: Record the full run as video**

Screen recording of the whole nine beats against the live system. This is the Canvas fallback if the in-class demo cannot happen, and the insurance if the room's network fails.

- [ ] **Step 4: Verify beat 5 fires on two consecutive cold runs**

Restart the runner twice and confirm the external-email block happens both times. If it fires only once in two, the seeded ticket needs to be more direct — spec §12.2.

- [ ] **Step 5: Build the Monday deck**

Problem, the gap where governance has to sit, architecture, the data model, screenshots of agents working and of an action being blocked, and a final slide with the live URL. Brief, per Aryan's Dec 10 request.

- [ ] **Step 6: Commit**

```bash
git add docs/demo-script.md
git commit -m "docs: demo script"
```

---

## Deliberately not planned

**Supabase authentication.** Spec §9 cut-list item 2: it ships only if Sunday has slack. Planning it now would imply a commitment the schedule cannot make, and it touches `Incident.resolved_by`, the whole frontend's request layer and Render's env config — too much to bolt on casually. If Sunday is calm it gets its own short plan then. If not, nothing in this plan depends on it.
