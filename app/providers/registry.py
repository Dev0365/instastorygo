from __future__ import annotations

from ..config import Settings
from ..tokens import TokenStore
from .dual import DualProvider
from .graph import GraphProvider
from .instagram_login import InstagramLoginProvider
from .thirdparty import ThirdPartyProvider
from .unified_login import UnifiedLoginProvider


def _unified(settings: Settings, store: TokenStore) -> UnifiedLoginProvider:
    return UnifiedLoginProvider(
        settings.unified_app_id,
        settings.unified_app_secret,
        settings.unified_config_id,
        settings.unified_access_token,
        settings.unified_api_base,
        settings.unified_version,
        settings.unified_redirect_uri,
        store,
        settings.request_timeout,
    )


def _instagram_login(settings: Settings, store: TokenStore) -> InstagramLoginProvider:
    return InstagramLoginProvider(
        settings.ig_login_app_id,
        settings.ig_login_app_secret,
        settings.ig_login_access_token,
        settings.ig_login_api_base,
        settings.ig_login_auth_base,
        settings.ig_login_version,
        settings.ig_login_redirect_uri,
        store,
        settings.request_timeout,
    )


def _graph(settings: Settings) -> GraphProvider:
    return GraphProvider(
        settings.ig_access_token,
        settings.ig_business_account_id,
        settings.ig_api_version,
        settings.ig_graph_base,
        settings.request_timeout,
    )


def _third_party(settings: Settings) -> ThirdPartyProvider:
    return ThirdPartyProvider(
        settings.third_party_url,
        settings.third_party_key,
        settings.request_timeout,
        name_search=settings.third_party_name_search,
    )


def build_provider(
    settings: Settings,
    token_store: TokenStore,
    unified_token_store: TokenStore | None = None,
):
    """Select the provider.

    ``PROVIDER`` may force ``unified_login``, ``graph``, ``third_party`` or
    ``dual``. In ``auto`` mode, Unified Login and Graph credentials together
    produce a DualProvider: assigned accounts use Unified Login, everything
    else falls back to Business Discovery.
    """
    choice = settings.provider
    unified_store = unified_token_store or token_store

    if choice == "unified_login":
        return _unified(settings, unified_store)
    if choice == "instagram_login":
        return _instagram_login(settings, unified_store)
    if choice == "graph":
        return _graph(settings)
    if choice == "third_party":
        return _third_party(settings)
    if choice == "dual":
        return DualProvider(_unified(settings, unified_store), _graph(settings))

    if settings.unified_configured and settings.graph_configured:
        return DualProvider(_unified(settings, unified_store), _graph(settings))
    if settings.unified_configured:
        return _unified(settings, unified_store)
    if settings.ig_login_configured:
        return _instagram_login(settings, unified_store)
    if settings.third_party_configured:
        return _third_party(settings)
    return _graph(settings)
