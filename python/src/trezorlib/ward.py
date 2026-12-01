
from __future__ import annotations

import typing as t
from typing import TYPE_CHECKING, Callable, NamedTuple, Optional

from . import messages
from .ward_trie import OP_COMMIT, OP_REVERT, Link

if TYPE_CHECKING:
    import protobuf

    from .client import Session
    from .ward_trie import WardTrie

# (to_counter, to_root, limit) -> up to `limit` links ending at that state, NEWEST FIRST.
# A link is (from_counter, from_root, to_counter, to_root, auth_commit).
LinkSource = Callable[[int, Optional[bytes], int], list]


def sync(session: "Session", wm_challenge: bytes | None = None) -> messages.WardSyncAck:
    """Open a sync round: the device mints the nonce the WM signs. The ack's `counter` also tells a
    caller that lost a write's response whether it landed."""
    return session.call(
        messages.WardSync(wm_challenge=wm_challenge), expect=messages.WardSyncAck
    )


def _fields(params: dict) -> dict:
    """A wrapper's own parameters, minus the session, as message fields of the same names."""
    return {k: v for k, v in params.items() if k != "session"}


def ingest_attestation(
    session: "Session",
    from_counter: int,
    from_root: Optional[bytes],
    to_counter: int,
    to_root: Optional[bytes],
    wm_signature: bytes,
    timestamp: int = 0,
) -> messages.WardIngestAttestationAck:
    """Deliver the WM's signed transition into its head for the open round. Genesis is
    `(0, empty) -> (0, empty)`."""
    msg = messages.WardIngestAttestation(**_fields(locals()))
    return session.call(msg, expect=messages.WardIngestAttestationAck)


def verify_chain(
    session: "Session",
    link_source: LinkSource,
    max_links_per_ack: int = 64,
) -> messages.WardVerifyChainAck:
    """Adopt the attested head by walking back from it to the device's own head.

    `link_source(to_counter, to_root, limit)` returns contiguous links ending at that state,
    newest first; returning none ends the walk with a failure.
    """
    return _chain_walk(
        session,
        messages.WardVerifyChain(),
        link_source,
        max_links_per_ack,
        messages.WardVerifyChainAck,
        "the chain walk",
    )


# Links with WM attestations are ~250 bytes each; 16 keep a page well inside the 8704-byte buffer.
_ACCEPTANCE_PAGE = 16


def _chain_walk(
    session: "Session",
    msg: "protobuf.MessageType",
    link_source: LinkSource,
    max_links_per_ack: int,
    expected: type,
    what: str,
    acceptance_source: "AcceptanceSource | None" = None,
) -> t.Any:
    """Send `msg`, answer the device's `WardChainRequest`s from `link_source`, and return the
    final response, which must be an `expected`. A request with `with_acceptance` gets each
    link's archived WM attestation from `acceptance_source`, in smaller pages."""
    res = session.call(msg)
    while isinstance(res, messages.WardChainRequest):
        receipts = bool(res.with_acceptance) and acceptance_source is not None
        limit = min(max_links_per_ack, _ACCEPTANCE_PAGE) if receipts else max_links_per_ack
        links = link_source(res.to_counter, res.to_root, limit)
        res = session.call(
            messages.WardChainLinkAck(
                links=[
                    messages.WardChainLink(
                        from_counter=fc,
                        from_root=fr,
                        to_counter=tc,
                        to_root=tr,
                        auth_commit=ac,
                        acceptance=(
                            acceptance_source(fc, fr, tc, tr)
                            if receipts and acceptance_source is not None
                            else None
                        ),
                    )
                    # the operation is host-side bookkeeping, never on the wire
                    for (fc, fr, tc, tr, ac) in (lnk[:5] for lnk in links)
                ]
            )
        )
    if not isinstance(res, expected):
        raise RuntimeError(f"unexpected response to {what}: {res}")
    return res
