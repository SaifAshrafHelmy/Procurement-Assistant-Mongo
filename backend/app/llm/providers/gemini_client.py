"""Google Gemini provider — PLACEHOLDER skeleton.

Implements the ``LLMClient`` interface shape but the API calls are left as
``NotImplementedError`` until Gemini is selected. Finishing this is intended to
be quick: ``pip install google-generativeai`` and fill in the two methods.

Reference sketch (verify against the current SDK):

    import google.generativeai as genai
    genai.configure(api_key=...)
    model = genai.GenerativeModel(model_name, system_instruction=system)
    resp = model.generate_content(
        contents,
        generation_config={
            "temperature": temperature,
            "response_mime_type": "application/json",   # for complete_json
            "response_schema": json_schema,
        },
    )
    usage = TokenUsage(input_tokens=resp.usage_metadata.prompt_token_count,
                       output_tokens=resp.usage_metadata.candidates_token_count,
                       cached_input_tokens=resp.usage_metadata.cached_content_token_count)

Cost note: use a *-flash model for the FAST tier and a *-pro model for SMART;
Gemini context caching can further reduce the schema-card cost.
"""

from __future__ import annotations

from app.llm.base import LLMClient, LLMResult

_NOT_IMPLEMENTED = (
    "Gemini provider is a placeholder. Implement app/llm/providers/gemini_client.py "
    "and install the 'google-generativeai' package, then set LLM_PROVIDER=gemini."
)


class GeminiLLMClient(LLMClient):
    def __init__(self, *, api_key: str, fast_model: str = "", smart_model: str = "") -> None:
        super().__init__(fast_model=fast_model, smart_model=smart_model)
        if not api_key:
            raise ValueError("GOOGLE_API_KEY is required for the gemini provider.")
        self._api_key = api_key

    def complete(self, **kwargs) -> LLMResult:  # noqa: D102
        raise NotImplementedError(_NOT_IMPLEMENTED)

    def complete_json(self, **kwargs) -> tuple[dict, LLMResult]:  # noqa: D102
        raise NotImplementedError(_NOT_IMPLEMENTED)
