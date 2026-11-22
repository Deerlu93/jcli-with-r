"""Output-area state tests using the shared protocol recordings."""

import json
from pathlib import Path

from jupyter_jcli.outputs.state import collect_output_messages


FIXTURE = Path(__file__).parent / "fixtures" / "iopub-messages.json"


def _messages(case: str) -> list[dict]:
    return json.loads(FIXTURE.read_text())[case]


def test_deferred_clear_happens_on_next_visible_output():
    outputs = collect_output_messages(_messages("deferred_clear"), "owned")
    assert outputs == [
        {"output_type": "stream", "name": "stderr", "text": "new"}
    ]


def test_trailing_deferred_clear_does_not_remove_existing_output():
    outputs = collect_output_messages(_messages("trailing_clear"), "owned")
    assert outputs[0]["text"] == "keep"


def test_immediate_clear_removes_outputs():
    assert collect_output_messages(_messages("immediate_clear"), "owned") == []


def test_update_replaces_matching_display():
    outputs = collect_output_messages(_messages("dynamic"), "owned")
    assert len(outputs) == 2
    assert outputs[0]["data"]["text/plain"] == "plot 3"
    assert outputs[0]["metadata"] == {"updated": True}
    assert outputs[1]["data"]["text/plain"] == "plot 2"


def test_foreign_request_messages_are_ignored():
    outputs = collect_output_messages(_messages("foreign"), "owned")
    assert [output["text"] for output in outputs] == ["owned"]


def test_deferred_clear_survives_update_until_new_output():
    display = {
        "header": {"msg_type": "display_data"},
        "parent_header": {"msg_id": "owned"},
        "content": {
            "data": {"text/plain": "old"},
            "metadata": {"revision": 1},
            "transient": {"display_id": "display-1"},
        },
    }
    clear = {
        "header": {"msg_type": "clear_output"},
        "parent_header": {"msg_id": "owned"},
        "content": {"wait": True},
    }
    update = {
        "header": {"msg_type": "update_display_data"},
        "parent_header": {"msg_id": "owned"},
        "content": {
            "data": {"text/plain": "updated"},
            "metadata": {"revision": 2},
            "transient": {"display_id": "display-1"},
        },
    }
    stream = {
        "header": {"msg_type": "stream"},
        "parent_header": {"msg_id": "owned"},
        "content": {"name": "stdout", "text": "next"},
    }

    updated = collect_output_messages([display, clear, update], "owned")
    assert len(updated) == 1
    assert updated[0]["data"] == {"text/plain": "updated"}
    assert updated[0]["metadata"] == {"revision": 2}
    assert collect_output_messages([display, clear, update, stream], "owned") == [
        {"output_type": "stream", "name": "stdout", "text": "next"}
    ]


def test_update_execute_result_preserves_type_count():
    messages = [
        {
            "header": {"msg_type": "execute_result"},
            "parent_header": {"msg_id": "owned"},
            "content": {
                "data": {"text/plain": "old"},
                "metadata": {"revision": 1},
                "execution_count": 7,
                "transient": {"display_id": "result-1"},
            },
        },
        {
            "header": {"msg_type": "update_display_data"},
            "parent_header": {"msg_id": "owned"},
            "content": {
                "data": {"text/plain": "new"},
                "metadata": {"revision": 2},
                "transient": {"display_id": "result-1"},
            },
        },
    ]
    output = collect_output_messages(messages, "owned")[0]
    assert output["output_type"] == "execute_result"
    assert output["execution_count"] == 7
    assert output["data"] == {"text/plain": "new"}
    assert output["metadata"] == {"revision": 2}
