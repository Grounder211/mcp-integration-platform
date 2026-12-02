import logging
import re
import structlog

_JWT = re.compile(r"eyJ[\w-]+\.[\w-]+\.[\w-]+")
_BEARER = re.compile(r"(?i)bearer\s+[\w.\-]+")
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
_KEY = re.compile(r"AIza[\w-]{20,}")
SENSITIVE_KEYS = {"password", "token", "access_token", "secret", "authorization", "api_key",
                  "body", "jwt_secret", "gemini_api_key", "cookie"}


def redact_str(s: str) -> str:
    s = _JWT.sub("[jwt]", s)
    s = _BEARER.sub("Bearer [redacted]", s)
    s = _KEY.sub("[key]", s)
    return _EMAIL.sub("[email]", s)


def redact(obj):
    if isinstance(obj, dict):
        return {k: ("[redacted]" if str(k).lower() in SENSITIVE_KEYS else redact(v)) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [redact(v) for v in obj]
    if isinstance(obj, str):
        return redact_str(obj)
    return obj


def _redact_processor(_, __, event_dict):
    return redact(event_dict)


class RedactFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        record.msg = redact_str(record.getMessage())
        record.args = ()
        return True


def setup_logging(level: int = logging.INFO) -> None:
    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.processors.add_log_level,
            structlog.processors.TimeStamper(fmt="iso"),
            _redact_processor,
            structlog.processors.JSONRenderer(),
        ],
        logger_factory=structlog.stdlib.LoggerFactory(),
        wrapper_class=structlog.stdlib.BoundLogger,
        cache_logger_on_first_use=False,
    )
    lg = logging.getLogger("gateway")
    lg.setLevel(level)
    if not any(isinstance(f, RedactFilter) for f in lg.filters):
        lg.addFilter(RedactFilter())
    if not lg.handlers and not logging.getLogger().handlers:
        logging.basicConfig(level=level, format="%(message)s")


def get_logger():
    return structlog.get_logger("gateway")
