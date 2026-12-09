"""Desempate por LLM como um grafo LangGraph.

START → validate_options ─┬─ erro ────────────────────────────→ END
                          └→ build_prompt ─┬─ erro ───────────→ END
                                           └→ ask_model × N → tally → END

`ask_model` roda uma vez por modelo (fan-out com `Send`); os votos se juntam
em `model_results` pelo reducer e `tally` conta. O vencedor e o formato final
ficam com `llm_tiebreak.tiebreak_result`, que continua sendo o contrato.

A função que chama o modelo (`ask`) e a chave (`secret`) vão pelo `config`, não
pelo estado: o estado é o que um checkpointer gravaria, e a chave não pode ir
parar lá."""

import operator
import os
from collections import Counter
from typing import Annotated, Any, Callable, TypedDict

from django.views.decorators.debug import sensitive_variables
from langchain_core.runnables import RunnableConfig
from langgraph.graph import END, START, StateGraph
from langgraph.types import Send

from .llm_prompt import UnsupportedContext, build_prompt, format_contexts, normalized_options, parse_vote

NO_VALID_OPTIONS = ("NO_VALID_OPTIONS", "Não há opções válidas para a pergunta decisiva.")

_MAX_ERROR_LENGTH = 500


class TiebreakState(TypedDict, total=False):
    labeling_guide: str | None
    question_text: str | None
    options: list
    contexts: list
    models: list[str]

    options_by_key: dict[str, Any]
    models_used: list[str]
    prompt: str
    model_results: Annotated[list[dict], operator.add]  # um item por ramo de ask_model
    ordered_results: list[dict]  # model_results na ordem de `models`
    vote_count: dict[str, int]

    error: str | None
    error_message: str | None


class AskModelInput(TypedDict):
    model: str
    prompt: str
    options_by_key: dict[str, Any]


def run(*, models, ask: Callable[[str, str], Any], labeling_guide, question_text, options, contexts, secret=None):
    """Roda o grafo e devolve o estado final (ver `TiebreakState`)."""
    return _graph().invoke(
        {
            "labeling_guide": labeling_guide,
            "question_text": question_text,
            "options": options,
            "contexts": contexts,
            "models": list(models),
        },
        config={
            "configurable": {"ask": ask, "secret": secret},
            "max_concurrency": _max_concurrency(),
        },
    )


def _validate_options(state: TiebreakState):
    options_by_key = normalized_options(state["options"])
    if not options_by_key:
        code, message = NO_VALID_OPTIONS
        return {"error": code, "error_message": message, "models_used": []}
    return {"options_by_key": options_by_key, "models_used": state["models"]}


def _build_prompt(state: TiebreakState):
    try:
        contexts_text = format_contexts(state["contexts"])
    except UnsupportedContext as exc:
        return {"error": exc.code, "error_message": exc.message}

    prompt = build_prompt(
        state["labeling_guide"],
        contexts_text,
        state["question_text"],
        list(state["options_by_key"].values()),
    )
    return {"prompt": prompt}


@sensitive_variables("secret")
def _ask_model(task: AskModelInput, config: RunnableConfig):
    configurable = config["configurable"]
    ask, secret = configurable["ask"], configurable.get("secret")
    model_name = task["model"]

    try:
        raw_response = ask(model_name, task["prompt"])
    except Exception as exc:
        result = {
            "model": model_name,
            "status": "error",
            "vote": None,
            "error": _redact(str(exc), secret),
        }
        return {"model_results": [result]}

    vote = parse_vote(raw_response, task["options_by_key"])
    result = {
        "model": model_name,
        "status": "ok" if vote else "invalid_vote",
        "vote": vote,
        "raw_response": str(raw_response).strip() if raw_response is not None else "",
    }
    return {"model_results": [result]}


def _tally(state: TiebreakState):
    # Os ramos em paralelo podem terminar em qualquer ordem; o resultado segue
    # a ordem da lista de modelos.
    position = {model: idx for idx, model in enumerate(state["models"])}
    results = sorted(state.get("model_results", []), key=lambda r: position.get(r["model"], len(position)))
    votes = Counter(result["vote"] for result in results if result["vote"])
    return {"ordered_results": results, "vote_count": dict(votes)}


def _stop_on_error(next_node):
    def route(state: TiebreakState):
        return END if state.get("error") else next_node

    return route


def _fan_out(state: TiebreakState):
    if state.get("error"):
        return END
    if not state["models"]:
        return "tally"
    return [
        Send("ask_model", {"model": model, "prompt": state["prompt"], "options_by_key": state["options_by_key"]})
        for model in state["models"]
    ]


def _redact(text, secret):
    if secret:
        text = text.replace(secret, "[REDACTED]")
    return text[:_MAX_ERROR_LENGTH]


def _max_concurrency():
    # Padrão 1: o Ollama local carrega um modelo por vez sem estourar memória.
    # Para provedores na nuvem dá para subir (LLM_TIEBREAK_MAX_CONCURRENCY=4).
    return max(1, int(os.getenv("LLM_TIEBREAK_MAX_CONCURRENCY", "1")))


_COMPILED = None


def _graph():
    global _COMPILED
    if _COMPILED is None:
        builder = StateGraph(TiebreakState)
        builder.add_node("validate_options", _validate_options)
        builder.add_node("build_prompt", _build_prompt)
        builder.add_node("ask_model", _ask_model)
        builder.add_node("tally", _tally)

        builder.add_edge(START, "validate_options")
        builder.add_conditional_edges(
            "validate_options", _stop_on_error("build_prompt"), ["build_prompt", END]
        )
        builder.add_conditional_edges("build_prompt", _fan_out, ["ask_model", "tally", END])
        builder.add_edge("ask_model", "tally")
        builder.add_edge("tally", END)
        _COMPILED = builder.compile()
    return _COMPILED
