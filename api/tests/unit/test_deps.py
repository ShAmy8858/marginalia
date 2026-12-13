"""The caller's address for rate limits: which header entries are believed, and how it is kept."""

from __future__ import annotations

from starlette.requests import Request

from marginalia.api.deps import address_kind, caller_key, client_ip, proxy_hops


def _request(peer: str, forwarded: str | None = None) -> Request:
    headers = [(b"x-forwarded-for", forwarded.encode())] if forwarded is not None else []
    return Request({"type": "http", "headers": headers, "client": (peer, 1234)})


def test_without_trusted_proxies_only_the_peer_counts() -> None:
    assert client_ip(_request("10.0.0.1", "203.0.113.9"), 0) == "10.0.0.1"


def test_trusted_hops_are_counted_from_the_right() -> None:
    # The client wrote the first entry; the one proxy we trust appended the last.
    request = _request("10.0.0.1", "198.51.100.1, 203.0.113.9")
    assert client_ip(request, 1) == "203.0.113.9"
    assert client_ip(request, 2) == "198.51.100.1"


def test_a_spoofed_header_cannot_choose_the_address() -> None:
    request = _request("10.0.0.1", "1.2.3.4, 5.6.7.8, 203.0.113.9")
    assert client_ip(request, 1) == "203.0.113.9"


def test_missing_header_falls_back_to_the_peer() -> None:
    assert client_ip(_request("10.0.0.1"), 1) == "10.0.0.1"
    assert client_ip(_request("10.0.0.1", " , "), 1) == "10.0.0.1"


def test_rate_limit_keys_never_contain_the_address() -> None:
    key = caller_key("203.0.113.9")
    assert "203.0.113.9" not in key
    assert len(key) == 32
    assert key == caller_key("203.0.113.9")
    assert key != caller_key("203.0.113.10")


def test_proxy_report_names_kinds_and_suggests_hops_without_addresses() -> None:
    # A visitor, the edge proxy's public address, then an internal hop added last.
    hops, suggested = proxy_hops(_request("10.0.0.1", "1.2.3.4, 9.9.9.9, 10.16.0.5"))
    assert [(hop.from_right, hop.kind) for hop in hops] == [
        (1, "internal"),
        (2, "public"),
        (3, "public"),
    ]
    assert suggested == 2
    assert proxy_hops(_request("10.0.0.1"))[1] == 0
    assert address_kind("100.64.0.1") == "internal"
    assert address_kind("not-an-ip") == "invalid"
