"""Configuration for rules-engine-service."""

from __future__ import annotations

import os

SERVICE_NAME = "rules-engine-service"
SERVICE_TITLE = "SRT Declarative Rules & AST Engine Service"
SERVICE_VERSION = "1.0.0"

MAX_AST_DEPTH = int(os.getenv("RULES_MAX_AST_DEPTH", "16"))
MAX_AST_NODES = int(os.getenv("RULES_MAX_AST_NODES", "128"))
MAX_REGEX_LENGTH = int(os.getenv("RULES_MAX_REGEX_LENGTH", "256"))
MAX_REGEX_INPUT_LENGTH = int(os.getenv("RULES_MAX_REGEX_INPUT_LENGTH", "4096"))
MAX_RULES_COUNT = int(os.getenv("RULES_MAX_RULES_COUNT", "200"))
