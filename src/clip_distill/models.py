"""统一的数据模型：所有采集器都输出同一个 `ExtractResult`。"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Literal

# 纯 BGM / 低信息量转录的统一提醒文案（采集与落库校验共用，避免跨层依赖）
LOW_INFO_WARNING = "转录有效文字过少，可能为纯背景音乐或画面烧录字幕"

# 内容完整度：全文 / 只有音频（待转录）/ 部分缺失 / 彻底失败
Coverage = Literal["full", "audio_only", "partial", "failed"]

# 内容类型：网页文章 / 视频 / 音频 / 图文笔记 / 本地文件
ContentType = Literal["article", "video", "audio", "note_images", "local"]


@dataclass
class ExtractResult:
    """一次采集的完整结果，字段含义见下方注释。"""

    source_key: str  # 去重用的唯一来源标识（平台 + 原始 ID）
    platform: str  # 平台名，如 douyin / bilibili / wechat / web
    url: str  # 原始链接
    title: str  # 标题，取不到时由调用方兜底
    author: str = ""  # 作者或账号名
    content_type: ContentType = "article"  # 内容类型
    duration: int = 0  # 音视频时长（秒），非音视频为 0
    text: str = ""  # 正文或字幕原文
    description: str = ""  # 简介、摘要等补充说明
    cached: bool = False  # 是否直接命中了本地缓存
    coverage: Coverage = "full"  # 内容完整度
    partial: bool = False  # 是否部分成功（正文可用但有缺块）
    missing_reason: str = ""  # 缺块原因，面向人类的一句话
    paid_service_used: str = ""  # 用掉的付费服务，空串表示全免费
    warnings: list[str] = field(default_factory=list)  # 非致命质量提醒（如低信息量/纯 BGM）

    def to_dict(self) -> dict[str, Any]:
        """转成可直接序列化（JSON / YAML Frontmatter）的字典。"""
        return asdict(self)
