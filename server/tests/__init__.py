"""server 侧测试包。

存在这个 __init__.py 有两个用处：
1. ``python -m unittest discover -s tests -t .`` 能跑（否则 discover 报
   "Start directory is not importable"）；
2. 测试之间可以互相 import 辅助模块（如 ``tests.tempdirs``）。
"""
