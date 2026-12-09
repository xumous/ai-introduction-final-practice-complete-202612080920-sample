# -*- coding: utf-8 -*-
"""domain 包 —— 每个项目独有的业务逻辑。

本包只暴露 engine.bp（Flask Blueprint），由 core.server.create_app 挂载到 /api 下。
把“业务”与“基础设施”分开，既方便单独测试，也保证 30 个项目结构一致。
"""
