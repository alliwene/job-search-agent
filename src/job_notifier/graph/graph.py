"""One reusable LangGraph workflow shared by scheduled and manual runs."""

from typing import Any

from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph

from job_notifier.graph.context import RunContext
from job_notifier.graph.nodes.deduplicate_jobs import deduplicate_jobs
from job_notifier.graph.nodes.finalize import finalize
from job_notifier.graph.nodes.generate_queries import generate_queries
from job_notifier.graph.nodes.hard_filter_jobs import hard_filter_jobs
from job_notifier.graph.nodes.load_profile import load_profile
from job_notifier.graph.nodes.normalize_jobs import normalize_jobs
from job_notifier.graph.nodes.notify import notify
from job_notifier.graph.nodes.persist_results import persist_results
from job_notifier.graph.nodes.score_jobs import score_jobs
from job_notifier.graph.nodes.search_jobs import search_jobs
from job_notifier.graph.nodes.select_jobs import select_jobs
from job_notifier.graph.routing import (
    after_deduplicate,
    after_filter,
    after_normalize,
    after_persist,
    after_profile,
    after_queries,
    after_score,
    after_search,
    after_selection,
)
from job_notifier.graph.state import JobSearchState


def build_job_search_graph() -> CompiledStateGraph[
    Any,
    RunContext,
    Any,
    Any,
]:
    """Compile the process-wide graph; per-user data arrives only through RunContext."""
    builder = StateGraph(
        JobSearchState,  # ty: ignore[invalid-argument-type]
        context_schema=RunContext,
    )
    builder.add_node("load_profile", load_profile)
    builder.add_node("generate_queries", generate_queries)
    builder.add_node("search", search_jobs)
    builder.add_node("normalize", normalize_jobs)
    builder.add_node("deduplicate", deduplicate_jobs)
    builder.add_node("filter", hard_filter_jobs)
    builder.add_node("score", score_jobs)
    builder.add_node("rank_select", select_jobs)
    builder.add_node("persist", persist_results)
    builder.add_node("notify", notify)
    builder.add_node("finalize", finalize)

    builder.add_edge(START, "load_profile")
    builder.add_conditional_edges(
        "load_profile",
        after_profile,
        {"generate_queries": "generate_queries", "finalize": "finalize"},
    )
    builder.add_conditional_edges(
        "generate_queries",
        after_queries,
        {"search": "search", "persist": "persist"},
    )
    builder.add_conditional_edges(
        "search",
        after_search,
        {"normalize": "normalize", "finalize": "finalize"},
    )
    builder.add_conditional_edges(
        "normalize",
        after_normalize,
        {"deduplicate": "deduplicate", "finalize": "finalize"},
    )
    builder.add_conditional_edges(
        "deduplicate",
        after_deduplicate,
        {"filter": "filter", "finalize": "finalize"},
    )
    builder.add_conditional_edges(
        "filter",
        after_filter,
        {"score": "score", "finalize": "finalize"},
    )
    builder.add_conditional_edges(
        "score",
        after_score,
        {"rank_select": "rank_select", "finalize": "finalize"},
    )
    builder.add_conditional_edges(
        "rank_select",
        after_selection,
        {"persist": "persist", "finalize": "finalize"},
    )
    builder.add_conditional_edges(
        "persist",
        after_persist,
        {"notify": "notify", "finalize": "finalize"},
    )
    builder.add_edge("notify", "finalize")
    builder.add_edge("finalize", END)
    return builder.compile()


graph = build_job_search_graph()
