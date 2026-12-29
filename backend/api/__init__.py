"""API 蓝图注册入口。

约定：
- 每个蓝图只负责一组资源，路由集中在 `backend/api/<resource>.py`；
- 业务规则放在 `oilfield_core/`，蓝图只做参数校验、调用与响应组装。
"""
from .ai import bp as ai_bp
from .monitoring import bp as monitoring_bp
from .system import bp as system_bp

__all__ = ["register_api"]


def register_api(app) -> None:
    app.register_blueprint(system_bp)
    app.register_blueprint(monitoring_bp)
    app.register_blueprint(ai_bp)
