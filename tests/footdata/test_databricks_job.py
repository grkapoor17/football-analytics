import pytest

from footdata import databricks_job as dj
from footdata.sync import DatabricksAuthError, _databricks_token


class Resp:
    def __init__(self, status, body=None):
        self.status_code, self._body, self.text = status, body or {}, str(body)

    def json(self):
        return self._body


class Session:
    """Answers by (method, path); records calls."""

    def __init__(self, routes):
        self.routes, self.calls = routes, []

    def request(self, method, url, **kw):
        path = url.split(".com", 1)[-1] if ".com" in url else url.split("x", 1)[-1]
        self.calls.append((method, path, kw))
        return self.routes[(method, path)]


@pytest.fixture
def env(monkeypatch):
    monkeypatch.setenv("DATABRICKS_HOST", "https://x")
    monkeypatch.setenv("DATABRICKS_TOKEN", "dapi-test")
    _databricks_token.cache_clear()
    yield
    _databricks_token.cache_clear()


def patch_session(monkeypatch, routes):
    session = Session(routes)
    monkeypatch.setattr(dj.requests, "Session", lambda: session)
    return session


def test_start_finds_job_by_name_and_runs_it(env, monkeypatch):
    s = patch_session(monkeypatch, {
        ("GET", "/api/2.1/jobs/list"): Resp(200, {"jobs": [{"job_id": 7}]}),
        ("POST", "/api/2.1/jobs/run-now"): Resp(200, {"run_id": 99}),
    })
    out = dj.job_handler({"action": "start"})
    assert (out["job_id"], out["run_id"]) == (7, 99)
    assert s.calls[0][2]["params"] == {"name": "football_daily"}
    assert s.calls[1][2]["json"] == {"job_id": 7}


def test_start_refuses_ambiguous_job_name(env, monkeypatch):
    patch_session(monkeypatch, {("GET", "/api/2.1/jobs/list"): Resp(200, {"jobs": []})})
    with pytest.raises(RuntimeError, match="exactly one"):
        dj.job_handler({"action": "start"})


@pytest.mark.parametrize("state,done,ok", [
    ({"life_cycle_state": "RUNNING"}, False, False),
    ({"life_cycle_state": "TERMINATED", "result_state": "SUCCESS"}, True, True),
    ({"life_cycle_state": "TERMINATED", "result_state": "FAILED", "state_message": "Task dq failed"}, True, False),
    ({"life_cycle_state": "INTERNAL_ERROR"}, True, False),
])
def test_status(env, monkeypatch, state, done, ok):
    run = {"run_id": 99, "state": state, "run_page_url": "u",
           "tasks": [{"task_key": "dq", "state": {"result_state": "FAILED", "state_message": "DQ failed: x"}}] if state.get("result_state") == "FAILED" else []}
    patch_session(monkeypatch, {("GET", "/api/2.1/jobs/runs/get"): Resp(200, run)})
    out = dj.job_handler({"action": "status", "run_id": 99})
    assert (out["done"], out["succeeded"]) == (done, ok)
    if state.get("result_state") == "FAILED":
        assert "dq: DQ failed: x" in out["message"]


def test_rejected_token_raises_auth_error_and_clears_cache(env, monkeypatch):
    patch_session(monkeypatch, {("GET", "/api/2.1/jobs/list"): Resp(403, {"error": "no"})})
    with pytest.raises(DatabricksAuthError):
        dj.job_handler({"action": "start"})
    assert _databricks_token.cache_info().currsize == 0


def test_placeholder_token_fails_before_any_request(env, monkeypatch):
    monkeypatch.setenv("DATABRICKS_TOKEN", "set-me")
    s = patch_session(monkeypatch, {})
    with pytest.raises(DatabricksAuthError, match="placeholder"):
        dj.job_handler({"action": "start"})
    assert s.calls == []
