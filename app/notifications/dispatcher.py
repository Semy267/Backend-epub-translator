import logging
from typing import Any
from app.notifications.base import NotificationProvider
from app.notifications.telegram import TelegramNotifier

logger = logging.getLogger(__name__)


class NotificationDispatcher:
    """Dispatches notifications across registered notification providers."""

    def __init__(self, providers: list[NotificationProvider] | None = None):
        self._providers: list[NotificationProvider] = (
            providers if providers is not None else [TelegramNotifier()]
        )

    def register_provider(self, provider: NotificationProvider) -> None:
        self._providers.append(provider)

    async def dispatch(self, event_type: str, payload: dict[str, Any]) -> dict[str, bool]:
        results: dict[str, bool] = {}
        for provider in self._providers:
            try:
                success = await provider.send(event_type, payload)
                results[provider.name] = success
            except Exception as exc:
                logger.error("Provider %s crashed during async dispatch: %s", provider.name, exc)
                results[provider.name] = False
        return results

    def dispatch_sync(self, event_type: str, payload: dict[str, Any]) -> dict[str, bool]:
        results: dict[str, bool] = {}
        for provider in self._providers:
            try:
                if hasattr(provider, "send_sync"):
                    success = provider.send_sync(event_type, payload)
                else:
                    import asyncio
                    success = asyncio.run(provider.send(event_type, payload))
                results[provider.name] = success
            except Exception as exc:
                logger.error("Provider %s crashed during sync dispatch: %s", provider.name, exc)
                results[provider.name] = False
        return results


# Global singleton dispatcher instance
default_dispatcher = NotificationDispatcher()
