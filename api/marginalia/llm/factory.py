"""Builds the provider chain from settings: Groq first, Gemini as the fallback."""

from __future__ import annotations

from marginalia.core.config import Settings
from marginalia.llm.base import LLMProvider
from marginalia.llm.fallback import FallbackLLM

# The Gemini API refuses a client deadline under 10 s. The provider's own timeout still bounds
# every call.
GEMINI_MIN_DEADLINE_SECONDS = 10.0


def groq_reasoning_effort(model: str) -> str | None:
    """gpt-oss models reason before they answer. Low effort keeps that inside the token cap and
    the timeout; other Groq models reject the parameter."""
    return "low" if model.startswith("openai/gpt-oss") else None


def build_llm(settings: Settings) -> LLMProvider | None:
    if settings.llm_provider == "fake":
        from marginalia.llm.fake import ExtractiveFakeLLM

        return ExtractiveFakeLLM()

    providers: list[LLMProvider] = []
    timeout = settings.llm_timeout_seconds
    max_tokens = settings.llm_max_output_tokens

    if settings.groq_api_key:
        from langchain_groq import ChatGroq

        from marginalia.llm.langchain_provider import LangChainProvider

        def groq(model: str) -> ChatGroq:
            return ChatGroq(
                model=model,
                api_key=settings.groq_api_key,
                temperature=0,
                max_tokens=max_tokens,
                timeout=timeout,
                max_retries=0,
                reasoning_effort=groq_reasoning_effort(model),
            )

        providers.append(
            LangChainProvider(
                "groq",
                models={
                    "answer": groq(settings.groq_answer_model),
                    "rewrite": groq(settings.groq_rewrite_model),
                },
                model_names={
                    "answer": settings.groq_answer_model,
                    "rewrite": settings.groq_rewrite_model,
                },
                timeout_seconds=timeout,
            )
        )

    if settings.gemini_api_key:
        from langchain_google_genai import ChatGoogleGenerativeAI

        from marginalia.llm.langchain_provider import LangChainProvider

        gemini = ChatGoogleGenerativeAI(
            model=settings.gemini_model,
            api_key=settings.gemini_api_key,
            temperature=0,
            max_tokens=max_tokens,
            timeout=max(timeout, GEMINI_MIN_DEADLINE_SECONDS),
            max_retries=0,
        )
        providers.append(
            LangChainProvider(
                "gemini",
                models={"answer": gemini, "rewrite": gemini},
                model_names={"answer": settings.gemini_model, "rewrite": settings.gemini_model},
                timeout_seconds=timeout,
            )
        )

    return FallbackLLM(providers) if providers else None
