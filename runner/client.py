"""
The runner's side of the API.

Deliberately thin. The one thing worth noticing: `check` treats 202 and 403 as
answers rather than errors, because they are. A 403 here is the system working
exactly as intended, so raising on it would be wrong.
"""

from __future__ import annotations

import os
from dataclasses import dataclass

import requests

TIMEOUT_SECONDS = 20


@dataclass
class CheckResult:
    action_id: int | None
    verdict: str
    reason: str
    halted: bool
    hold_expires_at: str | None = None

    @property
    def blocked(self) -> bool:
        return self.verdict == "blocked"

    @property
    def held(self) -> bool:
        """
        Waiting for a human, which is neither permitted nor refused.

        `blocked` stays false for a hold, so the loop must ask this first.
        """
        return self.verdict == "held"


class InterlockClient:
    def __init__(
        self,
        base_url: str,
        timeout: int = TIMEOUT_SECONDS,
        api_key: str | None = None,
    ):
        # Tolerate a base URL given with or without its trailing slash.
        self.base_url = base_url.rstrip("/") + "/"
        self.timeout = timeout
        self.session = requests.Session()
        self._agent_ids: dict[str, int] = {}

        # Reads are open; every write needs the operator key. Without it a
        # deployed Interlock answers 403 to the runner, which is the correct
        # behaviour and a confusing one, so main.py checks for it at startup.
        key = api_key if api_key is not None else os.environ.get("INTERLOCK_API_KEY", "")
        if key:
            self.session.headers["X-Interlock-Key"] = key

    # --- plumbing ------------------------------------------------------------

    def _url(self, path: str) -> str:
        return self.base_url + path.lstrip("/")

    def _request(self, method: str, path: str, *, expected=(200, 201), **kwargs):
        response = self.session.request(
            method, self._url(path), timeout=self.timeout, **kwargs
        )
        if response.status_code not in expected:
            raise RuntimeError(
                f"{method} {path} -> {response.status_code}: {response.text[:300]}"
            )
        return response

    # --- agents --------------------------------------------------------------

    def register(self, spec) -> int:
        """
        Idempotent: an agent that already exists is reused rather than
        duplicated, so the runner can be restarted without wreckage.
        """
        existing = self._request("GET", "agents/").json()
        for agent in existing:
            self._agent_ids[agent["name"]] = agent["id"]
        if spec.name in self._agent_ids:
            return self._agent_ids[spec.name]

        created = self._request(
            "POST", "agents/",
            json={"name": spec.name, "role": spec.role, "description": spec.role},
        ).json()
        self._agent_ids[spec.name] = created["id"]
        return created["id"]

    def agent_id_for(self, name: str) -> int | None:
        if name not in self._agent_ids:
            for agent in self._request("GET", "agents/").json():
                self._agent_ids[agent["name"]] = agent["id"]
        return self._agent_ids.get(name)

    def get_agent_status(self, agent_id: int) -> str:
        return self._request("GET", f"agents/{agent_id}/").json()["status"]

    def set_status(self, agent_id: int, status: str) -> None:
        self._request("PATCH", f"agents/{agent_id}/", json={"status": status})

    def heartbeat(self, agent_id: int) -> None:
        self._request("POST", f"agents/{agent_id}/heartbeat/")

    # --- runs ----------------------------------------------------------------

    def start_run(self, agent_id: int, goal: str) -> int:
        return self._request(
            "POST", "runs/", json={"agent": agent_id, "goal": goal}
        ).json()["id"]

    def close_run(self, run_id: int, status: str) -> None:
        self._request("PATCH", f"runs/{run_id}/", json={"status": status})

    # --- the check ------------------------------------------------------------

    def check(
        self, agent_id: int, run_id: int, tool_name: str, arguments: dict, reasoning: str
    ) -> CheckResult:
        response = self.session.post(
            self._url("actions/check/"),
            json={
                "agent": agent_id,
                "run": run_id,
                "tool_name": tool_name,
                "arguments": arguments,
                "reasoning": reasoning,
            },
            timeout=self.timeout,
        )
        # 200 allowed, 202 flagged or held, 403 blocked. All of them are
        # answers. A 2xx means the action was recorded and the body's verdict
        # decides; 403 means refused outright.
        if response.status_code not in (200, 202, 403):
            raise RuntimeError(
                f"check -> {response.status_code}: {response.text[:300]}"
            )

        payload = response.json()
        verdict = payload.get("verdict")

        # The status code is the stronger signal and the body is advisory.
        # If they ever disagree, believe the refusal: for the one decision
        # this product exists to make, the safe direction is not to execute.
        if response.status_code == 403 and verdict != "blocked":
            verdict = "blocked"
        if verdict not in ("allowed", "flagged", "held", "blocked"):
            raise RuntimeError(f"check returned an unusable verdict: {verdict!r}")

        return CheckResult(
            action_id=payload.get("action_id"),
            verdict=verdict,
            reason=payload.get("reason", ""),
            halted=bool(payload.get("halted")),
            hold_expires_at=payload.get("hold_expires_at"),
        )

    def get_action(self, action_id: int) -> dict:
        """
        Read one action back.

        This is how a waiting agent learns a human decided: it polls the row
        rather than being called back, because the server cannot reach into
        the runner's process.
        """
        return self._request("GET", f"actions/{action_id}/").json()

    def report_result(self, action_id: int, result: str, latency_ms: int) -> None:
        self._request(
            "PATCH", f"actions/{action_id}/",
            json={"result": result, "latency_ms": latency_ms},
        )

    # --- messages -------------------------------------------------------------

    def send_message(
        self, from_agent_id: int, to_agent_name: str, run_id: int, content: str
    ) -> None:
        to_id = self.agent_id_for(to_agent_name)
        if to_id is None:
            return  # delegating to an agent that is not registered is a no-op
        self._request(
            "POST", "messages/",
            json={
                "from_agent": from_agent_id,
                "to_agent": to_id,
                "run": run_id,
                "content": content,
            },
        )
