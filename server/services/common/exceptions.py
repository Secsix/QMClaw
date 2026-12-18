# SKELETON：签名与 docstring 为契约，实现由目标机重建（见 REBUILD.md）
"""
services/common/exceptions.py - 公共异常定义

所有服务共享的异常类型。
"""

class ServiceError(Exception):
    """服务基类异常"""

    def __init__(self, message: str, code: str='SERVICE_ERROR', details: dict=None):
        pass

    def to_dict(self):
        pass

class ConfigError(ServiceError):
    """配置错误"""

    def __init__(self, message: str, details: dict=None):
        pass

class APIError(ServiceError):
    """API 调用错误"""

    def __init__(self, message: str, status_code: int=500, details: dict=None):
        pass

class AuthenticationError(ServiceError):
    """认证错误"""

    def __init__(self, message: str='Authentication failed', details: dict=None):
        pass

class RateLimitError(ServiceError):
    """限流错误"""

    def __init__(self, message: str='Rate limit exceeded', retry_after: int=60, details: dict=None):
        pass

class TimeoutError(ServiceError):
    """超时错误"""

    def __init__(self, message: str='Request timeout', timeout: int=60, details: dict=None):
        pass

class ModelNotFoundError(ServiceError):
    """模型未找到"""

    def __init__(self, model_name: str, details: dict=None):
        pass

class ProviderNotAvailableError(ServiceError):
    """Provider 不可用"""

    def __init__(self, provider: str, details: dict=None):
        pass
