# SKELETON：签名与 docstring 为契约，实现由目标机重建（见 REBUILD.md）
"""
Test script to send a Flask request directly to Python subprocess stdin.
"""
import json
import sys
msg = {'type': 'flask', 'cid': 'test123', 'action': 'quick_status', 'data': {'cid': 'test123'}}
