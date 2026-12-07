from datetime import datetime, timezone

from django.views.decorators.debug import sensitive_variables

from . import llm_clients, tiebreak_graph

OLLAMA_MODELS_CODE = [
    "qwen3-coder:30b",
    "qwen2.5-coder:32b",
    "deepseek-coder-v2:16b",
]

OLLAMA_MODELS_GENERAL = [
    "llama3.1:8b",
    "llama3.2:3b",
    "qwen2.5:7b",
    "mistral-nemo:12b",
]

BYOK_MODEL_POOL = "byok"

NO_VALID_OPTIONS = tiebreak_graph.NO_VALID_OPTIONS


def tiebreak_result(*, model_pool, models_used=(), models=(), vote_count=None, error=None, error_message=None):
    vote_count = dict(vote_count or {})
    winner, tied = _winner_from_votes(vote_count)
    return {
        "attempted_at": datetime.now(timezone.utc).isoformat(),
        "model_pool": model_pool,
        "models_used": list(models_used),
        "models": list(models),
        "vote_count": vote_count,
        "winner": winner,
        "tied": tied,
        "valid_votes": sum(vote_count.values()),
        "error": error,
        "error_message": error_message,
    }


def run_llm_tiebreak_decision(*, labeling_guide, question_text, options, contexts):
    models, pool = _ollama_models_for(contexts)
    return _vote(
        model_pool=pool,
        models=models,
        ask=llm_clients.ollama_generate,
        labeling_guide=labeling_guide,
        question_text=question_text,
        options=options,
        contexts=contexts,
    )


@sensitive_variables("api_key")
def run_llm_tiebreak_decision_byok(*, provider, api_key, labeling_guide, question_text, options, contexts):
    model_name = llm_clients.PROVIDER_MODEL_MAP.get(provider)
    if not model_name:
        return tiebreak_result(
            model_pool=BYOK_MODEL_POOL,
            error="UNSUPPORTED_PROVIDER",
            error_message=f"Provedor de IA não suportado: {provider}.",
        )

    return _vote(
        model_pool=BYOK_MODEL_POOL,
        models=[model_name],
        ask=lambda model, prompt: llm_clients.cloud_completion(model, api_key, prompt),
        secret=api_key,
        labeling_guide=labeling_guide,
        question_text=question_text,
        options=options,
        contexts=contexts,
    )


@sensitive_variables("secret")
def _vote(*, model_pool, models, ask, labeling_guide, question_text, options, contexts, secret=None):
    final = tiebreak_graph.run(
        models=models,
        ask=ask,
        secret=secret,
        labeling_guide=labeling_guide,
        question_text=question_text,
        options=options,
        contexts=contexts,
    )

    if final.get("error"):
        return tiebreak_result(
            model_pool=model_pool,
            models_used=final.get("models_used", []),
            error=final["error"],
            error_message=final.get("error_message"),
        )

    return tiebreak_result(
        model_pool=model_pool,
        models_used=final["models_used"],
        models=final["ordered_results"],
        vote_count=final["vote_count"],
    )


def _ollama_models_for(contexts):
    has_code_context = any(
        str((context or {}).get("context_type") or "").strip().lower() == "code"
        for context in (contexts or [])
    )
    if has_code_context:
        return OLLAMA_MODELS_CODE, "code"
    return OLLAMA_MODELS_GENERAL, "general"


def _winner_from_votes(vote_count):
    if not vote_count:
        return None, False
    max_votes = max(vote_count.values())
    top_options = [option for option, count in vote_count.items() if count == max_votes]
    if len(top_options) == 1:
        return top_options[0], False
    return None, True

