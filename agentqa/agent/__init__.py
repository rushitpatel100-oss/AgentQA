"""Bounded customer-support agent and model-selection adapters."""
from .runtime import AgentRuntime, AgentResult, RefundIntent, OfflineSelector, BasicSelector
from .tools import ToolGateway
from .providers import OllamaSelector
__all__=["AgentRuntime","AgentResult","RefundIntent","OfflineSelector","BasicSelector","ToolGateway","OllamaSelector"]
