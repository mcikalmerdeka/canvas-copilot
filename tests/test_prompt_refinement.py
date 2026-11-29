"""Tests for the prompt-refinement pipeline.

The refine pipeline is pure and client-injected, so these tests pin the exact
system/user payloads and output validation without touching the network.
"""

from __future__ import annotations

import json
import logging
from types import SimpleNamespace

import pytest

import canvas_copilot.modes.prompt_generation as pg
import canvas_copilot.modes.prompt_refinement as prf
from canvas_copilot.modes.prompt_formats import EDIT_EXEMPLAR, get_format


class RecordingResponses:
    """Fake `client.responses` that records kwargs and returns a canned output."""

    def __init__(self, output_text: str) -> None:
        self.output_text = output_text
        self.calls: list[dict] = []

    def create(self, **kwargs):
        self.calls.append(kwargs)
        return SimpleNamespace(output_text=self.output_text)


class RecordingClient:
    """Fake OpenAI client exposing only `.responses.create`."""

    def __init__(self, output_text: str = "REVISED PROMPT") -> None:
        self.responses = RecordingResponses(output_text)


class TestConstants:
    def test_refine_constants(self) -> None:
        assert prf.PIPELINE_REFINE == "refine"
        assert prf.REFINEMENT_HISTORY_LIMIT == 12


class TestRefineSystemPrompt:
    def test_text_system_prompt_contains_exemplar_and_rewrite_rules(self) -> None:
        for format_id in ("format_1", "format_2"):
            prompt = prf.build_refine_system_prompt(format_id)
            assert get_format(format_id)["exemplar_text"] in prompt
            lowered = prompt.lower()
            assert "complete revised prompt" in lowered
            assert "same format" in lowered
            assert "preserve" in lowered
            assert "do not" in lowered

    def test_json_system_prompt_demands_a_valid_json_object(self) -> None:
        prompt = prf.build_refine_system_prompt("format_3")
        assert get_format("format_3")["exemplar_text"] in prompt
        assert "single valid JSON object" in prompt

    def test_edit_system_prompt_contains_edit_exemplars(self) -> None:
        prompt = prf.build_refine_system_prompt("edit")
        assert EDIT_EXEMPLAR in prompt
        assert "edit" in prompt.lower()
        assert "complete revised prompt" in prompt.lower()

    def test_unknown_format_raises_key_error(self) -> None:
        with pytest.raises(KeyError):
            prf.build_refine_system_prompt("format_9")


class TestRefineUserContent:
    def test_user_content_contains_current_prompt_request_and_history(self) -> None:
        content = prf.build_refine_user_content(
            "CURRENT BODY",
            "make it warmer",
            history=["tighten the framing"],
        )
        assert isinstance(content, str)
        assert "CURRENT PROMPT" in content
        assert "CURRENT BODY" in content
        assert "EARLIER REFINEMENT REQUESTS" in content
        assert "tighten the framing" in content
        assert "NEW REFINEMENT REQUEST" in content
        assert "make it warmer" in content
        assert "complete revised prompt" in content.lower()

    def test_user_content_omits_the_history_block_when_empty(self) -> None:
        content = prf.build_refine_user_content("CURRENT BODY", "make it warmer")
        assert "EARLIER REFINEMENT REQUESTS" not in content

    def test_history_keeps_only_the_most_recent_twelve_requests(self) -> None:
        history = [f"request-{index:02d}" for index in range(15)]
        assert prf.recent_requests(history) == [f"request-{index:02d}" for index in range(3, 15)]

        content = prf.build_refine_user_content("CURRENT", "new request", history=history)
        assert "request-00" not in content
        assert "request-01" not in content
        assert "request-02" not in content
        assert "request-03" in content
        assert "request-14" in content

    def test_recent_requests_strips_blanks(self) -> None:
        assert prf.recent_requests(["  first  ", "", "   ", "second"]) == ["first", "second"]

    def test_user_content_attaches_an_image_part_when_a_url_is_given(self) -> None:
        content = prf.build_refine_user_content(
            "CURRENT BODY",
            "make it warmer",
            image_url="https://example.test/source.png",
        )
        assert isinstance(content, list)
        assert content[0]["type"] == "input_text"
        assert "CURRENT BODY" in content[0]["text"]
        assert content[1] == {
            "type": "input_image",
            "image_url": "https://example.test/source.png",
        }


class TestGenerateRefinedPrompt:
    def test_uses_model_configuration_and_cleans_output(self) -> None:
        client = RecordingClient(output_text="```markdown\nREVISED BODY\n```")
        result = prf.generate_refined_prompt(
            client,
            "format_2",
            "CURRENT BODY",
            "make it warmer",
            history=["tighten the framing"],
        )

        call = client.responses.calls[0]
        assert call["model"] == pg.MODEL
        assert call["reasoning"] == {"effort": pg.REASONING_EFFORT}
        assert call["max_output_tokens"] == pg.MAX_OUTPUT_TOKENS
        messages = call["input"]
        assert messages[0]["role"] == "system"
        assert messages[0]["content"] == prf.build_refine_system_prompt("format_2")
        assert messages[1]["role"] == "user"
        assert "CURRENT BODY" in messages[1]["content"]
        assert "make it warmer" in messages[1]["content"]
        assert result == "REVISED BODY"

    def test_blank_current_prompt_is_rejected_before_the_call(self) -> None:
        client = RecordingClient()
        with pytest.raises(ValueError, match="current prompt"):
            prf.generate_refined_prompt(client, "format_1", "   ", "make it warmer")
        assert client.responses.calls == []

    def test_blank_request_is_rejected_before_the_call(self) -> None:
        client = RecordingClient()
        with pytest.raises(ValueError, match="request"):
            prf.generate_refined_prompt(client, "format_1", "CURRENT", "   ")
        assert client.responses.calls == []

    def test_empty_model_output_is_rejected(self) -> None:
        client = RecordingClient(output_text="   ")
        with pytest.raises(RuntimeError, match="empty"):
            prf.generate_refined_prompt(client, "format_1", "CURRENT", "make it warmer")

    def test_invalid_json_is_rejected_for_format_3(self) -> None:
        client = RecordingClient(output_text="not json")
        with pytest.raises(ValueError, match="JSON"):
            prf.generate_refined_prompt(client, "format_3", "CURRENT", "make it warmer")

    def test_valid_json_passes_for_format_3(self) -> None:
        payload = json.dumps({"task": "Image Generation", "style": {"mood": "calm"}})
        client = RecordingClient(output_text=payload)
        assert (
            prf.generate_refined_prompt(client, "format_3", "CURRENT", "make it warmer")
            == payload
        )

    def test_forwards_the_image_url(self) -> None:
        client = RecordingClient()
        prf.generate_refined_prompt(
            client,
            "edit",
            "CURRENT",
            "remove the sign",
            image_url="https://example.test/source.png",
        )
        parts = client.responses.calls[0]["input"][1]["content"]
        assert parts[1] == {
            "type": "input_image",
            "image_url": "https://example.test/source.png",
        }

    def test_start_and_finish_are_logged(self, caplog) -> None:
        client = RecordingClient(output_text="REVISED BODY")
        with caplog.at_level(logging.INFO, logger="canvas_copilot.modes.prompt_refinement"):
            prf.generate_refined_prompt(client, "format_1", "CURRENT", "make it warmer")

        messages = [
            record.getMessage()
            for record in caplog.records
            if record.name == "canvas_copilot.modes.prompt_refinement"
        ]
        assert any(message.startswith("Prompt refinement started") for message in messages)
        assert any(message.startswith("Prompt refinement finished") for message in messages)
