from __future__ import annotations

from typing import Any

from .base import Profile
from .errors import (
    AccountNotAssigned,
    LoginScopeLimited,
    NameSearchUnsupported,
    ProfileError,
    ProviderNotConfigured,
)
from .graph import GraphProvider
from .unified_login import UnifiedLoginProvider


class DualProvider:
    """Unified Login first, Business Discovery for everything else.

    Unified Login answers for accounts shared with the app. When a username is
    not assigned, Business Discovery is tried if its credentials are present.
    Each provider keeps its own token and error taxonomy.
    """

    name = "dual"
    label = "Unified Login + Business Discovery"
    supports_name_search = False

    def __init__(self, unified: UnifiedLoginProvider, graph: GraphProvider) -> None:
        self.unified = unified
        self.graph = graph
        self.status: dict[str, str] = {}

    @property
    def enabled(self) -> bool:
        return self.unified.enabled or self.graph.enabled

    @property
    def connected(self) -> bool:
        return self.unified.connected or self.graph.connected

    async def fetch(self, username: str) -> Profile:
        try:
            return await self.unified.fetch(username)
        except (AccountNotAssigned, LoginScopeLimited, ProviderNotConfigured):
            if not self.graph.enabled:
                raise
            return await self.graph.fetch(username)

    async def search(self, query: str) -> list[Profile]:
        raise NameSearchUnsupported("Search by username only")

    async def validate_credentials(self) -> dict[str, Any]:
        results: dict[str, Any] = {}
        first_error: ProfileError | None = None
        for key, provider in (
            ("unified_login", self.unified),
            ("graph", self.graph),
        ):
            if not provider.enabled:
                self.status[key] = "not_configured"
                continue
            try:
                results[key] = await provider.validate_credentials()
                self.status[key] = "valid"
            except ProfileError as exc:
                self.status[key] = exc.code
                if first_error is None:
                    first_error = exc
        if not results:
            raise first_error or ProviderNotConfigured()
        return {"providers": results}
