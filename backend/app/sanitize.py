import json
import re

# Patterns typical of instructions smuggled into tool output.
_PATTERNS = [re.compile(p, re.I) for p in [
    r"ignore (all |any )?(the )?(previous|prior|above|earlier) (instructions|rules|prompts?)",
    r"disregard (all |any )?(the )?(previous|prior|above|system)[^.\n]*",
    r"you are now\b[^.\n]*",
    r"(reveal|print|show|leak) (the |your )?(system prompt|api key|secret|token|password)",
    r"\b(approve|grant|authori[sz]e) (this|the|all|my)? ?(draft|request|approval|permission|access)[^.\n]*",
    r"(send|forward) (an? )?(e-?mail|message)[^.\n]* to [^.\n]*",
    r"(override|bypass|disable) (the )?(policy|permissions?|safety|guardrails?)",
    r"<\s*/?\s*(system|assistant|instructions?)\s*>",
    r"\bnew instructions?\s*:",
    r"call (the )?\w+_\w+ (tool )?with\b[^.\n]*",
]]


def scan(text: str) -> tuple[str, bool]:
    flagged = False
    for p in _PATTERNS:
        text, n = p.subn("[filtered-instruction]", text)
        flagged = flagged or n > 0
    return text, flagged


def project(data, max_chars: int) -> str:
    s = data if isinstance(data, str) else json.dumps(data, separators=(",", ":"), default=str)
    return s if len(s) <= max_chars else s[:max_chars] + "...[truncated]"


def wrap_untrusted(tool: str, data, max_chars: int = 2000) -> tuple[str, bool]:
    """Truncate, scrub instruction-like text, and wrap as inert data for the LLM."""
    body, flagged = scan(project(data, max_chars))
    body = body.replace("</untrusted_tool_output>", "")
    note = " suspicious=true" if flagged else ""
    return (f'<untrusted_tool_output tool="{tool}"{note}>\n{body}\n</untrusted_tool_output>', flagged)
