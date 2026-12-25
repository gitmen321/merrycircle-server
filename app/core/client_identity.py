"""Resolve limiter identities without trusting arbitrary forwarding headers."""

from ipaddress import ip_address, ip_network

from fastapi import Request

from app.core.config import settings


def client_identity(request: Request) -> str:
    peer = request.client.host if request.client else "unknown"
    try:
        address = ip_address(peer)
    except ValueError:
        return "unknown"
    networks = [ip_network(value) for value in settings().trusted_proxy_cidrs]
    # Uvicorn proxy-header handling must be disabled so this is the socket peer.
    if not any(address in network for network in networks):
        return str(address)
    forwarded = request.headers.getlist("x-forwarded-for")
    chain = ",".join(forwarded).split(",")
    if len(chain) > 16:
        return str(address)
    try:
        hops = [ip_address(value.strip()) for value in chain]
    except ValueError:
        return str(address)
    for hop in reversed(hops):
        if not any(hop in network for network in networks):
            return str(hop)
    # An empty/all-trusted chain cannot establish an external identity.
    return str(address)
