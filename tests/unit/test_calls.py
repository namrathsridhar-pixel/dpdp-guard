"""Which addresses a program calls, and who answers them (scanners/calls.py; SPEC 5, point 1). Made-up code only."""

import pytest

from dpdp_guard.scanners import calls


def one(code, suffix=".js"):
    return [(c["method"], c["path"], c["host"]) for c in calls.found(code, suffix)]


@pytest.mark.parametrize("code, method, path, host", [
    ('fetch("/api/signup")', "GET", "/api/signup", ""),
    ('fetch("/api/signup", { method: "POST", body })', "POST", "/api/signup", ""),
    ("fetch(`${API}/orders/${id}?full=1`, {method: 'DELETE'})", "DELETE", "/orders/{}", ""),
    ('fetch(BASE + "/orders/" + id)', "ANY", "/orders/{}", ""),
    ('axios.post("/api/signup", form)', "POST", "/api/signup", ""),
    ('axios({ method: "put", url: "/api/orders" })', "PUT", "/api/orders", ""),
    ('$.ajax({ url: "/api/orders", type: "POST" })', "POST", "/api/orders", ""),
    ("this.http.get<Order[]>(`${this.base}/orders`)", "GET", "/orders", ""),
    ('apiClient.patch("/orders/17", x)', "PATCH", "/orders/{}", ""),
    ('fetch("http://localhost:3000/api/signup")', "GET", "/api/signup", ""),
    ('fetch("https://api.shop.example/v1/signup")', "GET", "/v1/signup", "api.shop.example"),
])  # fmt: skip
def test_a_call_is_read(code, method, path, host):
    assert one(code) == [(method, path, host)]


def test_a_call_in_python():
    assert one('requests.post(f"{BASE}/orders/{order_id}", json=x)', ".py") == [("POST", "/orders/{}", "")]


@pytest.mark.parametrize("code", [
    'const a = "/api/signup";', 'headers.get("Content-Type")', 'params.get("/x")', 'router.get("/orders", show)',
    'app.post("/signup", save)', 'cache.get("/orders")', 'map.delete("/orders")', 'import x from "/orders"',
    'fetch(url)', 'axios.get(address)', 'fetch("data:text/plain,hi")', 'history.push("/orders")', 'prefetch("/orders")',
    'localStorage.get("/orders")', 'apiClient.get("orders")',
])  # fmt: skip
def test_no_call(code):
    assert one(code) == []


def test_no_value_is_kept():
    code = 'fetch("/api/people/asha@mail.example/9876543210?pan=ABCPD1234E#x")'
    assert one(code) == [("GET", "/api/people/{}/{}", "")]


def answers(route, call):
    (m, p), (cm, cp) = route.split(" "), call.split(" ")
    return calls.answers({"method": m, "path": calls.normal(p)}, {"method": cm, "path": calls.shape(cp)[1], "host": ""})


@pytest.mark.parametrize("route, call", [
    ("POST /api/signup", "POST /api/signup"), ("POST /signup", "POST /api/signup"), ("POST /api/v2/signup", "POST /signup"),
    ("DELETE /orders/:id", "DELETE /orders/17"), ("GET /orders/<int:id>", "GET /api/orders/${id}"), ("ANY /orders/", "GET /orders"),
    ("GET /orders/{order_id}", "ANY /orders/{}"), ("GET /orders/[id]", "GET /orders/abc-1"),
])  # fmt: skip
def test_the_same_address(route, call):
    assert answers(route, call)


OTHER = [
    ("GET /signup", "POST /signup"), ("POST /signup", "POST /signin"), ("GET /orders", "GET /orders/17"), ("GET /orders/:id", "GET /orders"),
    ("GET /shop/orders", "GET /orders"), ("GET /orders", "GET /admin/orders"), ("GET /orders/:id/items", "GET /orders/17"),
    ("GET /:id", "GET /orders"), ("GET /:a/:b", "GET /x1/y1"), ("POST /order", "POST /orders"), ("GET /v1/orders", "GET /v2/orders"),
    ("GET /api", "GET /orders"), ("DELETE /orders/:id", "DELETE /invoices/17"), ("PUT /orders/:id", "PATCH /orders/17"),
    ("GET /orders/latest", "GET /orders/17"), ("GET /people/:id/orders", "GET /orders"), ("GET /orders", "GET /orders/latest"),
]  # fmt: skip


@pytest.mark.parametrize("route, call", OTHER)
def test_another_address(route, call):
    assert not answers(route, call)


def test_common_words_say_nothing_about_which_api_it_is():
    common = "/login /api/login /users /users/{} /v1/users/{} /health /api/v2/me /profile /auth/token /search /config /account/{} /upload /".split()
    assert (
        [p for p in common if calls.special(p)] == []
        and calls.special("/api/signup")
        and calls.special("/users/{}/orders")
    )


def test_a_call_that_the_same_code_answers_is_no_call_to_another_system():
    kept = calls.kept(
        [{"method": "post", "path": "/api/signup", "file": "a.js", "line": 3}],
        calls.found('axios.post("/api/signup"); fetch("/api/orders")', ".js"),
        False,
    )
    assert [c["path"] for c in kept["calls"]] == ["/api/orders"] and kept["routes"][0]["at"] == "a.js:3"


def test_the_address_of_a_named_server_is_never_kept():
    """The address of another company can hold anything, for example the name of a person (made up here)."""
    code = 'axios.post("https://crm.example.com/asha"); fetch("/api/orders")'
    assert [c["host"] for c in calls.found(code, ".js")] == ["", "crm.example.com"]
    kept = str(calls.kept([], calls.found(code, ".js"), False))
    assert "/api/orders" in kept and "crm" not in kept and "asha" not in kept and "host" not in kept
