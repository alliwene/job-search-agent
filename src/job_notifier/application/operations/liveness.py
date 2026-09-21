"""Process liveness use case."""


class Liveness:
    async def execute(self) -> dict[str, str]:
        return {"status": "alive"}
