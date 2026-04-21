from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any, Optional


@dataclass
class IdempotencyRecord:
    key:              str
    request_hash:     str          # SHA-256 of method + path + body
    status_code:      int
    response_body:    bytes
    response_headers: dict[str, str]
    created_at:       float = field(default_factory=time.time)
    expires_at:       float = 0.0
