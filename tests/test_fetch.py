import httpx

from chine.fetch import HttpClient


def client(handler, **kwargs):
    slept = []
    http = HttpClient(transport=httpx.MockTransport(handler), sleep=slept.append, **kwargs)
    return http, slept


def test_retry_after_on_429():
    calls = []

    def handler(request):
        calls.append(request)
        if len(calls) == 1:
            return httpx.Response(429, headers={"retry-after": "7"})
        return httpx.Response(200, json={"ok": True})

    http, slept = client(handler, interval=0)
    assert http.get_json("https://api.example.org/x") == {"ok": True}
    assert len(calls) == 2 and 7.0 in slept


def test_interval_per_host():
    http, slept = client(lambda r: httpx.Response(200, text="ok"), interval=0, intervals={"slow.example.org": 5})
    http.get("https://slow.example.org/a")
    http.get("https://slow.example.org/b")
    http.get("https://fast.example.org/c")
    assert len(slept) == 1 and 4 < slept[0] <= 5


def test_429_without_retry_after_waits_long():
    answers = [
        httpx.Response(
            429, headers={"server": "cloudflare", "content-type": "application/json"}, json={"message": "slow"}
        ),
        httpx.Response(200, json={"id": 1}),
    ]
    http, slept = client(lambda r: answers.pop(0), interval=0)
    assert http.get_json("https://api.discogs.com/releases/1") == {"id": 1}
    assert slept == [15.0]  # no Retry-After: a rate limit window is often a minute
