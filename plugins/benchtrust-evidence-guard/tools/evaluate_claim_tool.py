"""Native openJiuwen tools. File access is an explicit host capability."""

import asyncio
import os
from collections.abc import AsyncIterator

from openjiuwen.core.foundation.tool import Tool, ToolCard

from .engine import check


async def _run(operation: str, inputs: dict) -> dict:
    payload = (
        inputs["payload"]
        if type(inputs) is dict and set(inputs) == {"payload"}
        else None
    )
    return await asyncio.to_thread(
        check, operation, payload, os.getenv("EVIDENCE_GUARD_ROOT")
    )


class EvaluateClaimTool(Tool):
    """Bind the metric to source evidence before release. Optional scope, refs and conditions."""

    def __init__(self) -> None:
        super().__init__(
            ToolCard(
                id="evaluate_claim",
                name="evaluate_claim",
                description="将结构化数值结论绑定到指定证据并复算。非 pass 时停止交付。 Bind the metric to source evidence before release. Optional scope, refs and conditions.",
                input_params={
                    "type": "object",
                    "properties": {
                        "payload": {
                            "type": "object",
                            "description": 'Bind the metric to source evidence before release. Optional scope, refs and conditions. Example {"claim":{"metric":"percentage","value":80,"source":"A"},"evidence":[{"id":"A","data":{"part":4,"total":5}}]}',
                        }
                    },
                    "required": ["payload"],
                    "additionalProperties": False,
                },
            )
        )

    async def invoke(self, inputs: dict, **kwargs: object) -> dict:
        """Return one bounded receipt."""
        return await _run("evaluate_claim", inputs)

    async def stream(self, inputs: dict, **kwargs: object) -> AsyncIterator[dict]:
        """Stream one complete receipt."""
        yield await self.invoke(inputs, **kwargs)
