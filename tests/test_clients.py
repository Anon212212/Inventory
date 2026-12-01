from estate import graph
from estate.graph import ArmClient


class Resp:
    def __init__(self, status, body, headers=None):
        self.status_code, self._body, self.headers = status, body, headers or {}
        self.text = str(body)

    def json(self):
        return self._body


class Session:
    def __init__(self, responses):
        self.responses, self.calls = list(responses), []

    def request(self, method, url, params=None, json=None, headers=None, timeout=None):
        self.calls.append((method, url, params, json))
        return self.responses.pop(0)


def test_resource_graph_paging_and_throttle(monkeypatch):
    monkeypatch.setattr(graph.time, "sleep", lambda s: None)
    s = Session([
        Resp(429, {}, {"x-ms-user-quota-resets-after": "00:00:02"}),
        Resp(200, {"data": [{"a": 1}], "$skipToken": "tok"}),
        Resp(200, {"data": [{"a": 2}]}),
    ])
    rows = ArmClient(lambda: "t", session=s).resource_graph("Resources", ["sub1"])
    assert rows == [{"a": 1}, {"a": 2}]
    assert s.calls[2][3]["options"]["$skipToken"] == "tok"
    assert s.calls[1][3]["subscriptions"] == ["sub1"]


def test_arm_get_all_follows_next_link():
    s = Session([Resp(200, {"value": [1], "nextLink": "https://management.azure.com/next"}), Resp(200, {"value": [2]})])
    assert ArmClient(lambda: "t", session=s).get_all("/subscriptions", "2022-12-01") == [1, 2]
    assert s.calls[1][1] == "https://management.azure.com/next"
