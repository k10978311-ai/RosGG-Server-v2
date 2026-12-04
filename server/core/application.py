"""Process lifecycle. HTTP stays on daemon threads. The gates stay on asyncio."""

import asyncio


class GatewayApplication:
    def __init__(self, service_manager) -> None:
        self.services = service_manager

    async def start(self) -> None:
        await self.services.start_all()

    async def stop(self) -> None:
        await self.services.stop_all()

    async def serve(self) -> None:
        try:
            await self.start()
            await self.services.wait()
        finally:
            await self.stop()

    def run(self) -> None:
        asyncio.run(self.serve())
