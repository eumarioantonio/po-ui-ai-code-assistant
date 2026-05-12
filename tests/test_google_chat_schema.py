"""Property-based tests for GoogleChatRequest schema.

Uses Hypothesis to validate correctness properties of the Pydantic schemas.
"""

from __future__ import annotations

import uuid

from hypothesis import given, settings
from hypothesis import strategies as st

from app.schemas import GoogleChatRequest


# Feature: google-chat-internal-llm-and-sse-analysis, Property 1: GoogleChatRequest aceita payloads mínimos com defaults corretos
@given(message=st.text(min_size=1))
@settings(max_examples=100)
def test_property_google_chat_request_minimal_payload_defaults(message: str) -> None:
    """Property 1: For any valid (non-empty) message string, creating a
    GoogleChatRequest with only the ``message`` field must:

    (a) be accepted without validation error,
    (b) have ``model`` as ``None``,
    (c) have ``api_key`` as ``None``,
    (d) have ``channel`` equal to ``"dev_assistant"``,
    (e) have ``thread_id`` as a valid UUID string.

    Validates: Requirements 2.1, 2.4, 2.5
    """
    req = GoogleChatRequest(message=message)

    # (a) No error — if we got here, validation passed.

    # (b) model defaults to None
    assert req.model is None, f"Expected model=None, got {req.model!r}"

    # (c) api_key defaults to None
    assert req.api_key is None, f"Expected api_key=None, got {req.api_key!r}"

    # (d) channel defaults to "dev_assistant"
    assert req.channel == "dev_assistant", f"Expected channel='dev_assistant', got {req.channel!r}"

    # (e) thread_id is a valid UUID string
    assert isinstance(req.thread_id, str), f"Expected thread_id to be str, got {type(req.thread_id)}"
    try:
        uuid.UUID(req.thread_id)
    except ValueError:
        raise AssertionError(f"thread_id is not a valid UUID: {req.thread_id!r}")
