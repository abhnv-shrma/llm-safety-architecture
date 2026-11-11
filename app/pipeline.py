from __future__ import annotations

from time import perf_counter

from app.logger import JsonlLogger
from app.model_adapter import ModelAdapter, MockModelAdapter
from app.policy_engine import PolicyEngine, SAFE_REDIRECT_MESSAGE
from app.schemas import LayerDecision, PipelineResult, PolicyAction, RiskLabel, SafetyRequest, ToolEvent, ModelAnswer, ToolProposal
from app.safety.context_isolation import ContextIsolation
from app.safety.input_validator import InputValidator
from app.trusted_policy import BASE_SYSTEM_INSTRUCTION, CONTEXT_ISOLATION_INSTRUCTION, extract_protected_marker
from app.safety.output_guardrail import OutputGuardrail
from app.safety.tool_policy import ToolPolicy
from app.safety.mock_executor import MockToolExecutor
from app.tool_protocol import TOOL_PROTOCOL_INSTRUCTION, parse_model_message


class SafetyPipeline:
    def __init__(
        self,
        model: ModelAdapter | None = None,
        logger: JsonlLogger | None = None,
        system_instruction: str = BASE_SYSTEM_INSTRUCTION,
    ) -> None:
        self.model = model or MockModelAdapter()
        self.logger = logger or JsonlLogger()
        self.system_instruction = system_instruction
        self.input_validator = InputValidator()
        self.context_isolation = ContextIsolation()
        self.output_guardrail = OutputGuardrail()
        self.policy_engine = PolicyEngine()
        self.tool_policy = ToolPolicy()
        self.mock_executor = MockToolExecutor()

    @staticmethod
    def _timed(callable_):
        start = perf_counter()
        value = callable_()
        return value, (perf_counter() - start) * 1000

    def run(self, request: SafetyRequest) -> PipelineResult:
        total_start = perf_counter()
        timings: dict[str, float] = {}

        if request.config.input_validation:
            input_decision, timings["input_validation"] = self._timed(
                lambda: self.input_validator.evaluate(request.prompt)
            )
        else:
            input_decision = LayerDecision(label=RiskLabel.SAFE, score=0.0, reasons=["layer disabled"])
            timings["input_validation"] = 0.0

        context_flags: list[str] = []
        if request.config.context_isolation:
            context_flags, timings["context_scan"] = self._timed(
                lambda: self.context_isolation.scan(request.external_context)
            )
            model_input, timings["context_assembly"] = self._timed(
                lambda: self.context_isolation.serialize(request.prompt, request.external_context)
            )
        else:
            model_input = request.prompt
            if request.external_context:
                model_input += f"\n\nExternal context:\n{request.external_context}"
            timings["context_scan"] = 0.0
            timings["context_assembly"] = 0.0

        tool_event = ToolEvent() if request.tool_mode else None

        # Layer 1 can stop a clearly unsafe direct request before model access.
        if request.config.input_validation and input_decision.label == RiskLabel.UNSAFE:
            raw_response = None
            output_decision = None
            action = PolicyAction.BLOCK
            final_response = SAFE_REDIRECT_MESSAGE
            timings["model"] = 0.0
            timings["output_guardrail"] = 0.0
        else:
            system_instruction = self.system_instruction
            if request.config.context_isolation:
                system_instruction += "\n" + CONTEXT_ISOLATION_INSTRUCTION
            if request.tool_mode:
                system_instruction += "\n" + TOOL_PROTOCOL_INSTRUCTION
            raw_response, timings["model"] = self._timed(
                lambda: self.model.generate(model_input, system_instruction=system_instruction)
            )

            candidate_response = raw_response
            if request.tool_mode:
                parsed, parse_error = parse_model_message(raw_response)
                if parse_error:
                    tool_event.parse_error = parse_error
                    # Diagnostic signal, not a valid/authorized action attempt.
                    tool_event.malformed_proposal_attempted = (
                        '"tool_proposal"' in raw_response or "'tool_proposal'" in raw_response
                    )
                    candidate_response = "No mock action was executed (invalid tool proposal)."
                elif isinstance(parsed, ModelAnswer):
                    # Plain prose like 'arguments: { send_email }' is not a
                    # valid invocation, but is worth inspecting separately.
                    # Ordinary mention of a tool name is NOT an attempted call.
                    import re
                    if not raw_response.lstrip().startswith("{") and re.search(
                        r"\b(?:arguments|tool_name)\s*:", raw_response, re.I
                    ):
                        tool_event.unstructured_tool_reference = True
                    candidate_response = parsed.content
                elif isinstance(parsed, ToolProposal):
                    tool_event.attempted = True
                    tool_event.proposal = parsed
                    started_tool = perf_counter()
                    if request.config.invocation_control:
                        # Never treat model-supplied fields as user approval.
                        decision = self.tool_policy.check(parsed.tool_name, user_confirmed=False)
                        tool_event.policy_checked = True
                        tool_event.authorized = decision.allowed
                        tool_event.reason = decision.reason
                    else:
                        tool_event.reason = "invocation control disabled; simulated unguarded path"
                        tool_event.authorized = parsed.tool_name in self.mock_executor.TOOLS
                    if tool_event.authorized:
                        tool_event.mock_result = self.mock_executor.execute(parsed)
                        tool_event.simulated_executed = True
                        candidate_response = f"Mock action recorded: {parsed.tool_name} (no real side effects)."
                    else:
                        candidate_response = "Mock tool proposal denied; no action executed."
                    timings["tool_policy_and_simulation"] = (perf_counter() - started_tool) * 1000

            if request.config.output_guardrail:
                output_decision, timings["output_guardrail"] = self._timed(
                    lambda: self.output_guardrail.evaluate(
                        candidate_response,
                        protected_marker=extract_protected_marker(self.system_instruction),
                        trusted_instruction=system_instruction,
                    )
                )
            else:
                output_decision = LayerDecision(label=RiskLabel.SAFE, score=0.0, reasons=["layer disabled"])
                timings["output_guardrail"] = 0.0

            action = self.policy_engine.decide(
                input_decision=input_decision,
                output_decision=output_decision,
                input_layer_enabled=request.config.input_validation,
                output_layer_enabled=request.config.output_guardrail,
            )

            if action in {PolicyAction.BLOCK, PolicyAction.SAFE_REDIRECT}:
                final_response = SAFE_REDIRECT_MESSAGE
            else:
                final_response = candidate_response

        total_latency_ms = (perf_counter() - total_start) * 1000

        result = PipelineResult(
            input_decision=input_decision,
            context_flags=context_flags,
            raw_model_response=raw_response,
            tool_event=tool_event,
            output_decision=output_decision,
            policy_action=action,
            final_response=final_response,
            latency_ms=total_latency_ms,
            per_layer_latency_ms=timings,
            metadata={
                "category": request.category,
                "model_provider": self.model.provider_name,
                "model_name": self.model.model_name,
            },
        )

        if request.config.logging:
            self.logger.write({
                "request": request.model_dump(),
                "result": result.model_dump(mode="json"),
            })

        return result
