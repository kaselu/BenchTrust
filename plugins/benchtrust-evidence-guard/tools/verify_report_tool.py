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


class VerifyReportTool(Tool):
    """Check project id, source_sha256 and metrics, or a B39 report with an archive."""

    def __init__(self) -> None:
        super().__init__(
            ToolCard(
                id="verify_report",
                name="verify_report",
                description="对照独立工程核验通用报告或 BenchTrust B39 及 B39.1 原始报告。 Check project id, source_sha256 and metrics, or a B39 report with an archive.",
                input_params={
                    "type": "object",
                    "properties": {
                        "payload": {
                            "type": "object",
                            "description": 'Check project id, source_sha256 and metrics, or a B39 report with an archive. Example {"report":"report.json","project":{"path":"project.zip"}}',
                        }
                    },
                    "required": ["payload"],
                    "additionalProperties": False,
                },
            )
        )

    async def invoke(self, inputs: dict, **kwargs: object) -> dict:
        """Return one bounded receipt."""
        return await _run("verify_report", inputs)

    async def stream(self, inputs: dict, **kwargs: object) -> AsyncIterator[dict]:
        """Stream one complete receipt."""
        yield await self.invoke(inputs, **kwargs)
