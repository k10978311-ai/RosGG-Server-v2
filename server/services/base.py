"""Service interface. Subclasses wrap the listeners that already exist."""

from abc import ABC, abstractmethod


class BaseService(ABC):
    name: str

    @abstractmethod
    async def start(self) -> None:
        """Begin listening or start a background thread. Must not block the event loop."""

    @abstractmethod
    async def stop(self) -> None:
        """Release what this service started. A second call is a no-op."""
