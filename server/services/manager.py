"""Start services in order and stop them in reverse when one of them fails."""

from __future__ import annotations

import asyncio
import logging

logger = logging.getLogger(__name__)


class ServiceManager:
    def __init__(self) -> None:
        self.services = []
        self.started = []
        self.stop_event = asyncio.Event()

    def register(self, service) -> None:
        self.services.append(service)

    async def start_all(self) -> None:
        try:
            for service in self.services:
                logger.info("Starting %s", service.name)
                await service.start()
                self.started.append(service)
        except Exception:
            logger.exception("Startup failed")
            await self.stop_all()
            raise

    async def stop_all(self) -> None:
        for service in reversed(self.started):
            try:
                await service.stop()
            except Exception:
                logger.exception("Failed to stop %s", service.name)
        self.started.clear()

    async def wait(self) -> None:
        """Block until a long-running service task ends, or until ``stop_event`` is set."""
        tasks = [task for task in (getattr(service, "task", None) for service in self.started) if task is not None]
        if not tasks:
            await self.stop_event.wait()
            return
        done, _pending = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        for task in done:
            if task.cancelled():
                continue
            error = task.exception()
            if error is not None:
                raise error
