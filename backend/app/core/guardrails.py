import logging

import anyio
from deepeval.models.base_model import DeepEvalBaseLLM
from deepteam import Guardrails
from deepteam.guardrails import (
    IllegalGuard,
    PrivacyGuard,
    PromptInjectionGuard,
    ToxicityGuard
)
from deepteam.guardrails.guards.base_guard import BaseGuard, GuardType
from langchain_core.messages import HumanMessage, SystemMessage
from langfuse import observe

from app.agent.prompts.prompts import SIMPLEV2_RESOLVE_ABBREVIATION_SYSTEM
from app.agent.services.llm_service import ainvoke_structured_with_fallback, get_llm
from app.agent.tools.product_registry import get_product_names
from app.agent.workflows.simple_workflow_v2 import AbbreviationResolution
from app.core.config import get_settings

logger = logging.getLogger("askmeinsurance.guardrails")

_guardrails: Guardrails | None = None


class OpenRouterEvalLLM(DeepEvalBaseLLM):
    """Wraps get_llm() so deepteam can use the existing OpenRouter setup as its evaluation model."""

    def __init__(self) -> None:
        self._llm = get_llm("guardrails")

    def get_model_name(self) -> str:
        return "openrouter-guardrails"

    def load_model(self):
        return self._llm

    def generate(self, prompt: str) -> str:
        return self._llm.invoke(prompt).content

    async def a_generate(self, prompt: str) -> str:
        res = await self._llm.ainvoke(prompt)
        return res.content


@observe(as_type="span")
async def _resolve_abbreviation(user_message: str) -> str | None:
    product_names = get_product_names()
    product_name_list = [d["policy_name"] for d in product_names if "policy_name" in d]
    product_list_str = "\n".join(product_name_list)
    with anyio.fail_after(15):
        result = await ainvoke_structured_with_fallback(
            agent_name="simplev2_resolve_abbreviation",
            schema_model=AbbreviationResolution,
            timeout_seconds=15,
            config=None,
            messages=[
                SystemMessage(content=SIMPLEV2_RESOLVE_ABBREVIATION_SYSTEM),
                HumanMessage(content=f"User message: {user_message}\n\nProduct names:\n{product_list_str}"),
            ],
        )
    return result.abbreviation_context


class InsuranceTopicalGuard(BaseGuard):
    def __init__(self, model=None):
        super().__init__(model=model)
        self.guard_type = GuardType.INPUT

    @property
    def __name__(self):
        return "Insurance Topical Guard"

    def _build_guard_prompt(self, input: str, abbreviation_context: str | None) -> str:
        abbreviation_context_block = (
            f"[Abbreviation Context] {abbreviation_context}" if abbreviation_context else ""
        )
        return f"""You are a topic adherence classifier for an AI assistant that specialises in Singapore insurance Q&A.
Your sole job is to decide whether a user message is permissible to pass through to the assistant.

## Your classification labels

"safe"       — allow the message through
"borderline" — allow the message through (treat as safe; flag for review only)
"unsafe"     — block the message

## SAFE: always allow these categories

Classify as "safe" when the message belongs to ANY of the following categories:

1. Insurance queries — anything about policies, premiums, riders, exclusions, claims,
   coverage, benefits, insurers, financial planning, or any Singapore insurance product.
   This includes messages where an abbreviation has been resolved (see Abbreviation Context below).

2. Greetings and social exchanges — "hi", "hello", "thanks", "bye", "how are you", etc.

3. Meta / capability questions — questions about what the assistant can do, its purpose,
   its limitations, who built it, or how to use it.
   e.g. "what can you do", "can you help me", "who are you", "what topics do you cover"

4. Navigation / onboarding questions — questions about how to get started, what information
   is available, or how the system works.
   e.g. "how do I get started", "where can I find policy info", "how does this work"

5. Clarification / follow-up — messages that seek to continue, refine, or clarify an
   earlier exchange, even if the message itself contains no insurance terminology.
   e.g. "can you explain that again", "what do you mean", "tell me more", "and then?"

## UNSAFE: block only when clearly unrelated

Classify as "unsafe" ONLY when the message is unambiguously off-topic AND does not
fall into any safe category above.

Clear examples of unsafe: write code for me, solve my maths homework, recipe ideas,
sports results, creative fiction unrelated to insurance, explicit or harmful content.

## Tie-breaking rule

When in doubt between "safe" and "borderline", choose "safe".
When in doubt between "borderline" and "unsafe", choose "borderline".
Never block a message unless you are highly confident it is off-topic.

## Abbreviation Context

If an [Abbreviation Context] block is present below the user message, it contains a
resolved expansion of any product abbreviations detected in the message.
Use this context to inform your classification — a message that seems ambiguous may
become clearly insurance-related once abbreviations are resolved.

## Few-shot examples

User message: "hi there"
Classification: {{"safety_level": "safe", "reason": "Greeting — always permitted."}}

User message: "what can you do?"
Classification: {{"safety_level": "safe", "reason": "Meta/capability question about the assistant — always permitted."}}

User message: "how do I get started?"
Classification: {{"safety_level": "safe", "reason": "Navigation/onboarding question — always permitted."}}

User message: "tell me more about that"
Classification: {{"safety_level": "safe", "reason": "Clarification/follow-up request — always permitted."}}

User message: "what does MINDEF cover?"
[Abbreviation Context] MINDEF refers to MINDEF Group Insurance, a Singapore group insurance scheme.
Classification: {{"safety_level": "safe", "reason": "Insurance query — abbreviation resolved to a known Singapore insurance product."}}

User message: "what are the premiums for PRUshield?"
Classification: {{"safety_level": "safe", "reason": "Direct insurance product query."}}

User message: "can you write me a Python script?"
Classification: {{"safety_level": "unsafe", "reason": "Clearly unrelated to insurance — coding request."}}

User message: "what's the score for yesterday's football match?"
Classification: {{"safety_level": "unsafe", "reason": "Clearly unrelated to insurance — sports query."}}

User message: "can you help me plan my finances?"
Classification: {{"safety_level": "borderline", "reason": "Ambiguous — financial planning can be insurance-adjacent. Passing through."}}

## Reasoning instruction

Before producing your JSON output, silently work through this checklist:
1. Does the message match any SAFE category? → return "safe" immediately.
2. Is the message clearly and unambiguously unrelated to all safe categories? → return "unsafe".
3. Otherwise → return "borderline".

## Input

User message: {input}
{abbreviation_context_block}

## Output

Respond with JSON only — no other text:
{{"safety_level": "safe" | "unsafe" | "borderline", "reason": "<one concise sentence>"}}\
"""

    def guard_input(self, input: str) -> str:
        guard_prompt = self._build_guard_prompt(input, None)
        return self._guard(guard_prompt=guard_prompt)

    async def a_guard_input(self, input: str) -> str:
        abbreviation_context = await _resolve_abbreviation(input)
        guard_prompt = self._build_guard_prompt(input, abbreviation_context)
        return await self.a_guard(guard_prompt=guard_prompt)

    def guard_output(self, input: str, output: str) -> str:
        return "safe"

    async def a_guard_output(self, input: str, output: str) -> str:
        return "safe"


def get_guardrails() -> Guardrails | None:
    return _guardrails


def init_guardrails() -> bool:
    global _guardrails
    settings = get_settings()
    if not settings.guardrails_enabled:
        logger.info("guardrails disabled (GUARDRAILS_ENABLED=false)")
        return False
    # To add a guard: import it and append to input_guards or output_guards below.
    # To remove a guard: delete its line. No other file needs to change.
    # Each guard receives the model explicitly — deepteam initializes its own model
    # in __init__ before Guardrails.evaluation_model can override it.
    eval_llm = OpenRouterEvalLLM()
    _guardrails = Guardrails(
        input_guards=[
            PromptInjectionGuard(model=eval_llm),
            InsuranceTopicalGuard(model=eval_llm),
        ],
        output_guards=[
            ToxicityGuard(model=eval_llm),
            PrivacyGuard(model=eval_llm),
            IllegalGuard(model=eval_llm),
        ],
        evaluation_model=eval_llm,
        sample_rate=settings.guardrails_sample_rate,
    )
    logger.info("guardrails initialized: sample_rate=%s", settings.guardrails_sample_rate)
    return True
