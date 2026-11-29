"""One lazily built NodeRings client pair, shared by every tool of a toolkit."""

from __future__ import annotations

import threading

from noderings import AsyncNodeRings, NodeRings

from ._version import __version__

USER_AGENT = f"langchain-noderings/{__version__}"


class ClientProvider:
    """Builds the sync and async SDK clients on first use.

    Nothing is read from the environment until a tool runs, so importing the
    package or building a toolkit without a token works. Clients passed in are
    used as they are.
    """

    def __init__(
        self,
        *,
        token: str | None = None,
        organization_id: str | None = None,
        base_url: str | None = None,
        client: NodeRings | None = None,
        async_client: AsyncNodeRings | None = None,
    ) -> None:
        self._token = token
        self._organization_id = organization_id
        self._base_url = base_url
        self._client = client
        self._async_client = async_client
        self._lock = threading.Lock()

    def __repr__(self) -> str:  # never show the token
        return "ClientProvider()"

    @property
    def sync(self) -> NodeRings:
        with self._lock:
            if self._client is None:
                self._client = NodeRings(
                    self._token,
                    organization_id=self._organization_id,
                    base_url=self._base_url,
                    user_agent=USER_AGENT,
                )
            return self._client

    @property
    def async_(self) -> AsyncNodeRings:
        with self._lock:
            if self._async_client is None:
                self._async_client = AsyncNodeRings(
                    self._token,
                    organization_id=self._organization_id,
                    base_url=self._base_url,
                    user_agent=USER_AGENT,
                )
            return self._async_client
