"""One acyclic LangGraph invocation per submission. No transcript or checkpointer."""

from dataclasses import dataclass
from operator import add
from typing import Annotated, TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.runtime import Runtime
from langsmith import tracing_context

from ..config import Settings
from . import bedrock
from .contracts import QUESTIONS, AnalysisInput, Extraction, missing
from .examples import fixture
from .outcomes import Outcome, outcome, source_issue
from .priority import assess, explain
from .weather import Weather, WeatherService


@dataclass
class Context:
    settings: Settings
    weather: WeatherService


class State(TypedDict, total=False):
    body: AnalysisInput
    inference: bedrock.Inference
    extraction: Extraction
    weather: Weather
    assessment: dict
    steps: Annotated[list[str], add]
    result: dict


def validate_input(state: State):
    body = state["body"]
    update = {"steps": ["validate_input"]}
    if body.facts is not None:
        update["inference"] = bedrock.Inference("manual")
    elif bedrock.UNSAFE.search(body.text):
        update["inference"] = bedrock.Inference("manual", error="unsafe_input")
    elif issue := source_issue(body.text):
        update["inference"] = bedrock.Inference(
            "manual",
            error="invalid_extraction",
            diagnostic=issue.reason,
            validation_field=issue.field,
        )
    return update


def extract_report(state: State, runtime: Runtime[Context]):
    text = state["body"].text
    settings = runtime.context.settings
    if settings.ai_mode == "live":
        call = bedrock.invoke(text, settings)
    elif settings.ai_mode == "mock":
        match = fixture(text)
        call = bedrock.Inference(
            "mock",
            content=match.model_dump_json() if match else None,
            error=None if match else "unknown_fixture",
        )
    else:
        call = bedrock.Inference("manual", error="manual_mode")
    return {"inference": call, "steps": ["extract_report"]}


def validate_extraction(state: State):
    call = state["inference"]
    body = state["body"]
    result = Extraction()
    if body.facts is not None:
        result = Extraction(**body.facts.model_dump())
    elif not call.error:
        try:
            result = bedrock.validate_output(call.content, body.text)
        except (TypeError, ValueError):
            call.error = "invalid_extraction"
    call.content = None
    return {"extraction": result, "inference": call, "steps": ["validate_extraction"]}


def identify_missing_information(state: State):
    extraction = state["extraction"]
    fields = missing(extraction, state["body"].coordinates)
    extraction.missing_information = fields
    extraction.clarification_questions = [QUESTIONS[k] for k in fields]
    return {"extraction": extraction, "steps": ["identify_missing_information"]}


def fetch_weather(state: State, runtime: Runtime[Context]):
    ctx = runtime.context
    return {
        "weather": ctx.weather.lookup(state["body"].coordinates, ctx.settings),
        "steps": ["fetch_weather"],
    }


def assess_priority(state: State, runtime: Runtime[Context]):
    weather = state.get("weather") or Weather(
        mode=runtime.context.settings.weather_mode, reason="clarification_required"
    )
    return {
        "assessment": assess(state["extraction"], weather),
        "weather": weather,
        "steps": ["assess_priority"],
    }


def generate_explanation(state: State):
    result = state["assessment"]
    return {
        "assessment": {**result, "priority_explanation": explain(result, state["weather"])},
        "steps": ["generate_explanation"],
    }


def prepare_human_review(state: State, runtime: Runtime[Context]):
    call = state["inference"]
    facts = state["extraction"]
    decision = outcome(facts, call.error, call.diagnostic)
    result = {
        "semantic_outcome": decision,
        "report_id": state["body"].report_id,
        "extraction": facts,
        "missing_fields": facts.missing_information,
        "clarification_questions": facts.clarification_questions,
        "weather": state.get("weather")
        or Weather(mode=runtime.context.settings.weather_mode, reason="manual_entry_required"),
        "suggested_priority": None,
        "priority_explanation": None,
        "weather_available": False,
        **state.get("assessment", {}),
        "provider": call.provider,
        "model_id": call.model_id,
        "validation_detail": call.diagnostic,
        "stop_reason": call.stop_reason,
        "inference_attempts": call.attempts if call.provider == "bedrock" else 0,
        "inference_latency_ms": call.latency_ms,
        "input_tokens": call.input_tokens,
        "output_tokens": call.output_tokens,
        "fallback_used": bool(call.error),
        "fallback_reason": call.error,
        "next_action": "manual_entry"
        if call.error and decision != Outcome.CLARIFICATION_REQUIRED
        else "clarify"
        if facts.missing_information
        else "human_review",
        "simulation_mode": True,
        "requires_human_review": True,
        "workflow_steps": state["steps"] + ["prepare_human_review"],
    }
    return {"result": result}


def build_graph():
    graph = StateGraph(State, context_schema=Context)
    for node in (
        validate_input,
        extract_report,
        validate_extraction,
        identify_missing_information,
        fetch_weather,
        assess_priority,
        generate_explanation,
        prepare_human_review,
    ):
        graph.add_node(node)
    graph.add_edge(START, "validate_input")
    graph.add_conditional_edges(
        "validate_input", lambda s: "validate_extraction" if "inference" in s else "extract_report"
    )
    graph.add_edge("extract_report", "validate_extraction")
    graph.add_edge("validate_extraction", "identify_missing_information")

    def route(state: State):
        if state["inference"].error:
            return "prepare_human_review"
        if state["extraction"].missing_information:
            return "assess_priority"
        return "fetch_weather"

    graph.add_conditional_edges("identify_missing_information", route)
    graph.add_edge("fetch_weather", "assess_priority")
    graph.add_edge("assess_priority", "generate_explanation")
    graph.add_edge("generate_explanation", "prepare_human_review")
    graph.add_edge("prepare_human_review", END)
    return graph.compile()


GRAPH = build_graph()


def analyze(body: AnalysisInput, settings: Settings, weather: WeatherService) -> dict:
    with tracing_context(enabled=False):
        return GRAPH.invoke(
            {"body": body}, {"recursion_limit": 12}, context=Context(settings, weather)
        )["result"]
