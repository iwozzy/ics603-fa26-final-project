"""Gateway-reported costs for the nonstreaming evaluation runner."""

import math
from contextvars import ContextVar
from decimal import Decimal, InvalidOperation
from typing import override

import httpx2
from pydantic_ai.messages import ModelMessage, ModelResponse
from pydantic_ai.models import ModelRequestParameters
from pydantic_ai.models.openai import OpenAIChatModel
from pydantic_ai.settings import ModelSettings
from pydantic_evals import Case, CaseLifecycle
from pydantic_evals.evaluators import EvaluatorContext

_cost_header: ContextVar[str | None] = ContextVar("gateway_cost_header", default=None)


async def capture_gateway_cost(response: httpx2.Response) -> None:
    """Capture only the cost header, without consuming the response body."""
    _cost_header.set(response.headers.get("x-litellm-response-cost"))


class GatewayCostChatModel(OpenAIChatModel):
    @override
    async def request(
        self,
        messages: list[ModelMessage],
        model_settings: ModelSettings | None,
        model_request_parameters: ModelRequestParameters,
    ) -> ModelResponse:
        token = _cost_header.set(None)
        try:
            response = await super().request(
                messages, model_settings, model_request_parameters
            )
            header = _cost_header.get()
            try:
                cost = Decimal(0) if header is None else Decimal(header)
            except InvalidOperation:
                raise ValueError("Invalid gateway response cost") from None
            if (
                not cost.is_finite()
                or cost < 0
                or (header is not None and "_" in header)
            ):
                raise ValueError("Invalid gateway response cost")
            telemetry_cost = float(cost)
            if not math.isfinite(telemetry_cost) or (cost != 0 and telemetry_cost == 0):
                raise ValueError("Invalid gateway response cost")
            # Set before instrumentation finishes so usage, spans and metrics
            # all prefer the gateway's charge over catalog pricing.
            response.usage.cost = cost
            return response
        finally:
            _cost_header.reset(token)


class GatewayCostLifecycle[InputsT](CaseLifecycle[InputsT, list[str], None]):
    def __init__(
        self, case: Case[InputsT, list[str], None], *, metric_name: str = "cost"
    ) -> None:
        super().__init__(case)
        self.metric_name = metric_name

    @override
    async def prepare_context(
        self, ctx: EvaluatorContext[InputsT, list[str], None]
    ) -> EvaluatorContext[InputsT, list[str], None]:
        # Span extraction drops zero and depends on trace sampling. Replace its
        # cost with the run's usage, captured by the task independently of spans.
        ctx.metrics[self.metric_name] = ctx.attributes.pop("gateway_cost")
        return ctx
