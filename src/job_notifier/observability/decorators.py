"""Typed LangSmith decorators for application boundary functions and methods."""

from collections.abc import Awaitable, Callable
from functools import wraps
from typing import Any, ParamSpec, TypeVar, cast

from langsmith import get_current_run_tree, traceable

P = ParamSpec("P")
R = TypeVar("R")
InputProcessor = Callable[[dict[str, Any]], dict[str, object]]
OutputProcessor = Callable[[object], dict[str, object]]


def trace_boundary(
    *,
    name: str,
    run_type: str,
    process_inputs: InputProcessor,
    process_outputs: OutputProcessor,
) -> Callable[[Callable[P, Awaitable[R]]], Callable[P, Awaitable[R]]]:
    """Preserve the wrapped callable's type while adding a LangSmith child span."""

    def decorate(
        function: Callable[P, Awaitable[R]],
    ) -> Callable[P, Awaitable[R]]:
        @wraps(function)
        async def redact_boundary_errors(*args: P.args, **kwargs: P.kwargs) -> R:
            try:
                return await function(*args, **kwargs)
            except Exception:
                run = get_current_run_tree()
                if run is not None:
                    run.end(error=f"{name} failed")
                raise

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
