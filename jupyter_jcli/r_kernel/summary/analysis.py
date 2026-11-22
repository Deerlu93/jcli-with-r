"""Bounded R syntax summaries; never execute code or resolve dynamic names."""

from functools import lru_cache

from tree_sitter import Node

_FIELDS = ("imports", "defines", "writes", "calls")
_MAX_ITEMS = 8


@lru_cache(maxsize=1)
def _parser():
    from tree_sitter_language_pack import get_parser

    return get_parser("r")


def summarize_r(source: str) -> dict:
    """Collect syntactic occurrences, including function bodies, in source order."""
    data = {"ast_parsed": False}
    for field in _FIELDS:
        data[field] = []
        data[f"{field}_truncated"] = False
    tree = _parser().parse(source.encode("utf-8"))
    if tree.root_node.has_error:
        return data

    def append(field: str, value: str) -> None:
        if value in data[field]:
            return
        if len(data[field]) == _MAX_ITEMS:
            data[f"{field}_truncated"] = True
        else:
            data[field].append(value)

    pending = [tree.root_node]
    while pending:
        node = pending.pop()
        if node.type == "binary_operator":
            operator = _text(node.child_by_field_name("operator"))
            if operator in {"<-", "<<-", "=", "->", "->>"}:
                target_field, value_field = ("rhs", "lhs") if operator.startswith("->") else ("lhs", "rhs")
                target = node.child_by_field_name(target_field)
                value = node.child_by_field_name(value_field)
                if target is not None:
                    append("writes", _text(target))
                    if target.type == "identifier" and value is not None and value.type == "function_definition":
                        append("defines", _text(target))
        elif node.type == "for_statement":
            variable = node.child_by_field_name("variable")
            if variable is not None:
                append("writes", _text(variable))
        elif node.type == "call":
            function = node.child_by_field_name("function")
            name = _call_name(function)
            if name:
                append("calls", name)
            if name in {"library", "require", "base::library", "base::require"}:
                package = _package_argument(node)
                if package:
                    append("imports", package)
        pending.extend(reversed(node.named_children))
    data["ast_parsed"] = True
    return data


def _text(node: Node | None) -> str:
    return node.text.decode("utf-8") if node is not None and node.text else ""


def _call_name(node: Node | None) -> str | None:
    if node is None:
        return None
    if node.type == "identifier":
        return _text(node)
    if node.type in {"namespace_operator", "extract_operator"}:
        left = _call_name(node.child_by_field_name("lhs"))
        right = node.child_by_field_name("rhs")
        if left and right is not None and right.type == "identifier":
            return left + _text(node.child_by_field_name("operator")) + _text(right)
    return None


def _package_argument(call: Node) -> str | None:
    arguments = call.child_by_field_name("arguments")
    if arguments is None:
        return None
    package = None
    character_only = False
    for argument in arguments.named_children:
        if argument.type != "argument":
            continue
        name = _text(argument.child_by_field_name("name"))
        value = argument.child_by_field_name("value")
        if name == "character.only" and _text(value) != "FALSE":
            character_only = True
        if name == "package" or (not name and package is None):
            package = value
    if package is None:
        return None
    if package.type == "identifier" and not character_only:
        return _text(package).strip("`")
    if package.type == "string":
        content = package.child_by_field_name("content")
        # Escape decoding would need R string semantics; omit ambiguous names.
        if content is not None and not content.named_children:
            return _text(content)
    return None
