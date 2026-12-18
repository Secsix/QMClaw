# SKELETON：签名与 docstring 为契约，实现由目标机重建（见 REBUILD.md）
"""
services/image_service/ - 图像服务

提供图像分类和模型管理功能。
"""
from .server import ImageService
__all__ = ['ImageService']
