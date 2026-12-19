"""LangChain NVIDIA Nemotron model wrapper with lazy init and safe fallback.

Uses `ChatNVIDIA` from `langchain-nvidia-ai-endpoints` configured solely from
environment variables in `config.py`. Because `ChatNVIDIA` probes `/v1/models`
during construction, the client initializes lazily on the first escalated
anomaly and falls back cleanly if the API key is missing, unreachable, or fails.
"""

from collections.abc import Callable
from typing import Any

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_nvidia_ai_endpoints import ChatNVIDIA
from pydantic import BaseModel, ConfigDict, Field

from app.core.config import Settings, get_settings
from app.core.logging import get_logger
from app.schemas.incidents import Severity

logger = get_logger(__name__)

_PLACEHOLDER_KEY = "your_nvidia_api_key_here"

ChatModelFactory = Callable[[Settings], BaseChatModel]


class LLMPredictionPayload(BaseModel):
    """Minimal schema requested from Nemotron via with_structured_output().

    Keeping incident_id, source, and timestamps out of this schema ensures the
    LLM never invents identifiers or spoofs prediction provenance.
    """

    model_config = ConfigDict(extra="forbid")

    likely_cause: str = Field(
        min_length=1,
        description="Concise likely root cause for the industrial sensor anomaly.",
    )
    failure_probability: float = Field(
        ge=0.0,
        le=1.0,
        description="Estimated probability of equipment failure between 0.0 and 1.0.",
    )
    urgency: Severity = Field(
        description="Operational urgency: WARNING or CRITICAL.",
    )
    reasoning_summary: str = Field(
        min_length=1,
        description="Brief explanation referencing the observed sensor readings.",
    )


def has_real_api_key(settings: Settings) -> bool:
    """Return True when a non-empty, non-placeholder NVIDIA API key is set."""
    if settings.nvidia_api_key is None:
        return False
    key = settings.nvidia_api_key.get_secret_value().strip()
    return bool(key) and key != _PLACEHOLDER_KEY


def _default_model_factory(settings: Settings) -> BaseChatModel:
    """Instantiate ChatNVIDIA with a single request timeout."""
    api_key = (
        settings.nvidia_api_key.get_secret_value()
        if settings.nvidia_api_key is not None
        else ""
    )
    return ChatNVIDIA(
        model=settings.nemotron_model,
        api_key=api_key,
        base_url=settings.nemotron_base_url.rstrip("/"),
        temperature=0.1,
        max_completion_tokens=1024,
        timeout=settings.nemotron_timeout_seconds,
        # Disable long thinking traces so structured JSON returns in ~1-2s.
        model_kwargs={"chat_template_kwargs": {"enable_thinking": False}},
    )


class NemotronClient:
    """Provides a lazily initialized LangChain ChatNVIDIA runnable."""

    def __init__(
        self,
        settings: Settings | None = None,
        model_factory: ChatModelFactory | None = None,
    ) -> None:
        self._settings = settings or get_settings()
        self._model_factory = model_factory or _default_model_factory
        self._model: BaseChatModel | None = None

    @property
    def is_configured(self) -> bool:
        """Return True when a real NVIDIA API key is available."""
        return has_real_api_key(self._settings)

    def get_model(self) -> BaseChatModel | None:
        """Lazily create and cache the plain ChatNVIDIA model, or return None.

        Returns the plain chat model (instead of `with_structured_output`) so
        PredictiveAgent can parse JSON with `PydanticOutputParser` without
        sending unsupported `guided_json` parameters to NVIDIA endpoints.
        """
        if not self.is_configured:
            logger.info("Nemotron API key not configured; deterministic fallback active.")
            return None

        if self._model is not None:
            return self._model

        try:
            self._model = self._model_factory(self._settings)
            return self._model
        except Exception as exc:
            logger.warning(
                "Failed to initialize ChatNVIDIA (%s); deterministic fallback active.",
                exc,
            )
            return None
