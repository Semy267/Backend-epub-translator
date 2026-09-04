from abc import ABC, abstractmethod
from typing import Any


class NotificationProvider(ABC):
    """Abstract base class for all notification providers."""

    name: str = "base"

    @abstractmethod
    async def send(self, event_type: str, payload: dict[str, Any]) -> bool:
        """
        Send a notification for the specified event and payload.

        Returns True if the notification was successfully sent, False otherwise.
        Must NEVER raise an unhandled exception that could crash the caller.
        """
        pass
