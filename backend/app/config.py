"""集中配置：所有环境变量在此声明，带合理默认值。

用 pydantic-settings 读取 ``.env`` 与进程环境变量；字段名即环境变量名
（大小写不敏感）。默认值保持与旧代码完全一致，接入后行为不变。
"""

from __future__ import annotations

from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # 应用元信息
    app_title: str = "校园智能助手 API"
    app_version: str = "0.2.0"
    app_description: str = (
        "校园政策问答：检索融合 + 可溯源引用 + 阈值拒答，检索复用 campus_rag 主链路。"
    )

    # 检索主链路根目录（engine.py 用）
    campus_rag_root: str = r"D:\01_工作\校园智能助手\campus_rag"

    # 跨域白名单，逗号分隔（3100 用于本地生产构建预览）
    cors_origins: str = (
        "http://localhost:3000,http://127.0.0.1:3000,"
        "http://localhost:3100,http://127.0.0.1:3100"
    )

    # 运行
    log_level: str = "INFO"
    request_id_header: str = "X-Request-ID"
    # 结构化日志目录（相对 backend 或绝对路径），空字符串则只输出到控制台
    log_dir: str = "_logs"

    @property
    def cors_origins_list(self) -> list[str]:
        return [item.strip() for item in self.cors_origins.split(",") if item.strip()]


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """进程内单例；测试可用 get_settings.cache_clear() 重置。"""
    return Settings()
