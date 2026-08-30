"""Typed LangSmith decorators for application boundary functions and methods."""

from collections.abc import Awaitable, Callable
from functools import wraps
from time import perf_counter
from typing import Any, ParamSpec, TypeVar, cast

from langsmith import get_current_run_tree, traceable

from job_notifier.observability.usage import (
    record_llm_call_completed,
    record_llm_call_started,
)

P = ParamSpec("P")
R = TypeVar("R")
InputProcessor = Callable[[dict[str, Any]], dict[str, object]]
OutputProcessor = Callable[[object], dict[str, object]]
ErrorProcessor = Callable[[Exception], tuple[str, dict[str, object]]]


def trace_boundary(
    *,
    name: str,
    run_type: str,
    process_inputs: InputProcessor,
    process_outputs: OutputProcessor,
    process_error: ErrorProcessor | None = None,
) -> Callable[[Callable[P, Awaitable[R]]], Callable[P, Awaitable[R]]]:
    """Preserve the wrapped callable's type while adding a LangSmith child span."""

    def decorate(
        function: Callable[P, Awaitable[R]],
    ) -> Callable[P, Awaitable[R]]:
        @wraps(function)
        async def redact_boundary_errors(*args: P.args, **kwargs: P.kwargs) -> R:
            is_llm_call = run_type == "llm"
            if is_llm_call:
                record_llm_call_started()
            started_at = perf_counter()
            try:
                result = await function(*args, **kwargs)
            except Exception as error:
                if is_llm_call:
                    record_llm_call_completed(
                        duration_ms=round((perf_counter() - started_at) * 1_000),
                        failed=True,
                    )
                run = get_current_run_tree()
                if run is not None:
                    error_message = f"{name} failed"
                    error_output: dict[str, object] | None = None
                    if process_error is not None:
                        try:
                            error_message, error_output = process_error(error)
                        except Exception:
                            error_output = None
                    run.end(outputs=error_output, error=error_message)
                raise
            if is_llm_call:
                record_llm_call_completed(
                    duration_ms=round((perf_counter() - started_at) * 1_000),
                    failed=False,
                )
            return result

        traced = traceable(
            name=name,
            run_type=cast(Any, run_type),
            process_inputs=process_inputs,
            process_outputs=process_outputs,
            exceptions_to_handle=(Exception,),
        )(redact_boundary_errors)
        return cast(Callable[P, Awaitable[R]], traced)

    return decorate


__all__ = ["trace_boundary"]
