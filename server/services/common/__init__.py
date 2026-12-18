# SKELETON：签名与 docstring 为契约，实现由目标机重建（见 REBUILD.md）
"""
services/common/ - 公共模块

所有服务共享的工具和定义。
"""
from .logging import setup_logging, log_request, log_response, LogContext
from .config import Config, config
from .fallback_manager import FallbackManager, ConnectionState
from .exceptions import ServiceError, ConfigError, APIError, AuthenticationError, RateLimitError, TimeoutError, ModelNotFoundError, ProviderNotAvailableError
__all__ = ['setup_logging', 'log_request', 'log_response', 'LogContext', 'Config', 'config', 'FallbackManager', 'ConnectionState', 'ServiceError', 'ConfigError', 'APIError', 'AuthenticationError', 'RateLimitError', 'TimeoutError', 'ModelNotFoundError', 'ProviderNotAvailableError']
