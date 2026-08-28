"""Central model-client construction boundary."""

from job_notifier.llm.factory import create_openai_client

__all__ = ["create_openai_client"]
