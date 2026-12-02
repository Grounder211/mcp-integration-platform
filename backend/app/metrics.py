from prometheus_client import CollectorRegistry, Counter, Histogram

REGISTRY = CollectorRegistry()
TOOL_LATENCY = Histogram("gateway_tool_latency_seconds", "Tool call latency", ["tool"], registry=REGISTRY)
TOOL_CALLS = Counter("gateway_tool_calls_total", "Tool calls", ["tool", "status"], registry=REGISTRY)
TOOL_ERRORS = Counter("gateway_tool_errors_total", "Tool errors", ["tool"], registry=REGISTRY)
AUTH_FAILURES = Counter("gateway_auth_failures_total", "Auth failures", ["reason"], registry=REGISTRY)
LLM_TOKENS = Counter("gateway_llm_tokens_total", "LLM tokens", ["direction"], registry=REGISTRY)
LLM_COST = Counter("gateway_llm_cost_usd_total", "LLM cost USD", registry=REGISTRY)
INJECTION = Counter("gateway_injection_flagged_total", "Tool outputs flagged for injection", registry=REGISTRY)
RATE_LIMITED = Counter("gateway_rate_limited_total", "Rate limited requests", registry=REGISTRY)

HTTP_REQUESTS = Counter("gateway_http_requests_total", "HTTP requests", ["method", "route", "status"], registry=REGISTRY)
