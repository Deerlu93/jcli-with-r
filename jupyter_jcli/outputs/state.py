"""Jupyter IOPub output-area state for one owned execution request."""

from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass, field


_VISIBLE_TYPES = {"stream", "display_data", "execute_result", "error"}


def _message_type(message: dict) -> str | None:
    return message.get("msg_type") or message.get("header", {}).get("msg_type")


def _visible_output(message_type: str, content: dict) -> dict | None:
    if message_type not in _VISIBLE_TYPES:
        return None
    output = deepcopy(content)
    output["output_type"] = message_type
    return output


@dataclass
class OutputState:
    """Apply clear/update semantics without persisting transient protocol data."""

    outputs: list[dict] = field(default_factory=list)
    _clear_pending: bool = False
    _display_indices: dict[str, list[int]] = field(default_factory=dict)

    def handle(self, message: dict, *, parent_msg_id: str | None = None) -> None:
        if parent_msg_id is not None:
            parent = message.get("parent_header", {}).get("msg_id")
            if parent != parent_msg_id:
                return

        message_type = _message_type(message)
        content = message.get("content", {})
        if message_type == "clear_output":
            if content.get("wait", False):
                self._clear_pending = True
            else:
                self._clear()
            return

        if message_type == "update_display_data":
            self._update_display(content)
            return

        output = _visible_output(message_type or "", content)
        if output is None:
            return
        self._apply_pending_clear()
        self.outputs.append(output)
        self._index_display(len(self.outputs) - 1, output)

    def snapshot(self) -> list[dict]:
        """Return a detached snapshot; a trailing deferred clear stays deferred."""
        return deepcopy(self.outputs)

    def _apply_pending_clear(self) -> None:
        if self._clear_pending:
            self._clear()

    def _clear(self) -> None:
        self.outputs.clear()
        self._display_indices.clear()
        self._clear_pending = False

    def _index_display(self, index: int, output: dict) -> None:
        transient = output.get("transient")
        if not isinstance(transient, dict):
            return
        display_id = transient.get("display_id")
        if isinstance(display_id, str) and display_id:
            self._display_indices.setdefault(display_id, []).append(index)

    def _update_display(self, content: dict) -> None:
        transient = content.get("transient")
        display_id = transient.get("display_id") if isinstance(transient, dict) else None
        if not isinstance(display_id, str) or not display_id:
            return
        for index in self._display_indices.get(display_id, []):
            output = self.outputs[index]
            output["data"] = deepcopy(content.get("data", {}))
            output["metadata"] = deepcopy(content.get("metadata", {}))


def collect_output_messages(messages: list[dict], parent_msg_id: str) -> list[dict]:
    """Collect visible outputs for one request from recorded IOPub messages."""
    state = OutputState()
    for message in messages:
        state.handle(message, parent_msg_id=parent_msg_id)
    return state.snapshot()
