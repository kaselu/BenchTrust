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


class CompareReportsTool(Tool):
    """Supply before and after as complete receipts, generic reports or B39 reports."""

    def __init__(self) -> None:
        super().__init__(
            ToolCard(
                id="compare_reports",
                name="compare_reports",
                description="比较两份核验回执或同类报告的来源、指标与结论。仅说明差异。 Supply before and after as complete receipts, generic reports or B39 reports.",
                input_params={
                    "type": "object",
                    "properties": {
                        "payload": {
                            "type": "object",
                            "description": 'Supply before and after as complete receipts, generic reports or B39 reports. Example {"before":{"project_id":"p","metrics":{"ratio":0.8},"source_sha256":"aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"},"after":{"project_id":"p","metrics":{"ratio":0.9},"source_sha256":"bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"}}',
                        }
                    },
                    "required": ["payload"],
                    "additionalProperties": False,
                },
            )
        )

    async def invoke(self, inputs: dict, **kwargs: object) -> dict:
        """Return one bounded receipt."""
        return await _run("compare_reports", inputs)

    async def stream(self, inputs: dict, **kwargs: object) -> AsyncIterator[dict]:
        """Stream one complete receipt."""
        yield await self.invoke(inputs, **kwargs)
