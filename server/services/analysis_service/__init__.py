# SKELETON：签名与 docstring 为契约，实现由目标机重建（见 REBUILD.md）
"""
services/analysis_service/ - 数据分析服务

提供数据分析和绘图功能。
"""
from .server import AnalysisService
__all__ = ['AnalysisService']
