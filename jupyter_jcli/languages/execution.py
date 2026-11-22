"""Language checks for the shared execution path; no kernel protocol here."""


def kernel_language(kernel) -> str:
    info = kernel.kernel_info
    if not isinstance(info, dict):
        return ""
    return str(info.get("language_info", {}).get("name", "")).lower()


def check_file_language(kernel, declared: str | None) -> None:
    """Reject explicit Python/R mismatches before sending user code."""
    actual = kernel_language(kernel)
    expected = (declared or "").lower()
    if actual in {"python", "r"} and expected in {"python", "r"} and actual != expected:
        raise ValueError(f"File language {expected!r} does not match kernel language {actual!r}")
