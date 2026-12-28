"""Start the Databricks job football_daily and report on it, for the state machine.

After the sync step lands new raw files in the volume, the state machine calls:

    {"action": "start"}                 -> {"run_id": ..., "job_id": ..., "url": ...}
    {"action": "status", "run_id": ...} -> {"run_id", "done", "succeeded", "state", "message", "url"}

and loops Wait -> status until done. The job is found by name (DATABRICKS_JOB_NAME,
default football_daily), so redeploying the bundle never needs a Terraform change.

Uses the same token as the sync (DATABRICKS_TOKEN / DATABRICKS_TOKEN_PARAM). A rejected
token raises DatabricksAuthError, which the state machine doesn't retry.
"""

from __future__ import annotations

import os
import time

import requests

from footdata.sync import PLACEHOLDER_TOKEN, DatabricksAuthError, _databricks_token

DONE_STATES = {"TERMINATED", "SKIPPED", "INTERNAL_ERROR"}


class JobsApi:
    def __init__(self, host: str, token: str, session: requests.Session | None = None):
        if not token or token == PLACEHOLDER_TOKEN:
            raise DatabricksAuthError("Databricks token is not set (still the Terraform placeholder)")
        self.host = host.rstrip("/")
        self.token = token
        self.session = session or requests.Session()

    def _call(self, method: str, path: str, **kw) -> dict:
        for attempt in range(4):
            resp = self.session.request(
                method, f"{self.host}{path}", headers={"Authorization": f"Bearer {self.token}"}, timeout=30, **kw
            )
            if resp.status_code < 300:
                return resp.json()
            if resp.status_code in (401, 403):
                raise DatabricksAuthError(f"Databricks rejected the token ({resp.status_code}) on {path}: {resp.text[:200]}")
            if resp.status_code in (429, 500, 502, 503, 504) and attempt < 3:
                time.sleep(2 ** attempt * 2)
                continue
            raise RuntimeError(f"Jobs API {method} {path} failed: {resp.status_code} {resp.text[:300]}")
        raise AssertionError("unreachable")

    def find_job(self, name: str) -> int:
        jobs = self._call("GET", "/api/2.1/jobs/list", params={"name": name}).get("jobs", [])
        if len(jobs) != 1:
            raise RuntimeError(f"expected exactly one Databricks job named {name!r}, found {len(jobs)}")
        return jobs[0]["job_id"]

    def run_now(self, job_id: int) -> int:
        return self._call("POST", "/api/2.1/jobs/run-now", json={"job_id": job_id})["run_id"]

    def get_run(self, run_id: int) -> dict:
        return self._call("GET", "/api/2.1/jobs/runs/get", params={"run_id": run_id})


def summarize(run: dict) -> dict:
    state = run.get("state", {})
    life = state.get("life_cycle_state", "")
    result = state.get("result_state")
    failed_tasks = [
        f"{t['task_key']}: {t.get('state', {}).get('state_message', '')}".strip(": ")
        for t in run.get("tasks", [])
        if t.get("state", {}).get("result_state") not in (None, "SUCCESS")
    ]
    message = state.get("state_message", "")
    if failed_tasks:
        message = (message + " | " if message else "") + "; ".join(failed_tasks)
    return {
        "run_id": run["run_id"],
        "done": life in DONE_STATES,
        "succeeded": life in DONE_STATES and result == "SUCCESS",
        "state": result or life,
        "message": message[:1000],
        "url": run.get("run_page_url", ""),
    }


def job_handler(event: dict | None = None, context=None) -> dict:
    """Lambda entry point: {"action": "start"} or {"action": "status", "run_id": ...}."""
    event = event or {}
    try:
        api = JobsApi(os.environ["DATABRICKS_HOST"], _databricks_token())
        if event.get("action") == "start":
            job_id = api.find_job(os.environ.get("DATABRICKS_JOB_NAME", "football_daily"))
            run_id = api.run_now(job_id)
            return {"job_id": job_id, "run_id": run_id, "url": f"{api.host}/jobs/{job_id}/runs/{run_id}"}
        if event.get("action") == "status":
            return summarize(api.get_run(int(event["run_id"])))
        raise ValueError(f"unknown action: {event.get('action')!r}")
    except DatabricksAuthError:
        _databricks_token.cache_clear()
        raise
