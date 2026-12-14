"""标准错误码与面向人类的异常对象。"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .config import redact_secret

# 12 个标准错误码，CLI 输出与测试断言都只认这些常量
E_FFMPEG_MISSING = "E_FFMPEG_MISSING"  # 未安装转码工具
E_ASR_KEY_MISSING = "E_ASR_KEY_MISSING"  # 需要云端转录但没配密钥
E_LLM_KEY_MISSING = "E_LLM_KEY_MISSING"  # 需要批量提炼但没配大模型密钥
E_COOKIE_LOCKED = "E_COOKIE_LOCKED"  # 浏览器 Cookie 库被占用
E_COOKIE_INVALID = "E_COOKIE_INVALID"  # Cookie 已过期或格式不对
E_DOUYIN_403 = "E_DOUYIN_403"  # 抖音拒绝访问
E_WECHAT_BLOCKED = "E_WECHAT_BLOCKED"  # 公众号要求验证或被风控
E_NO_MEDIA = "E_NO_MEDIA"  # 页面/视频里没有可取的内容
E_PARTIAL_CONTENT = "E_PARTIAL_CONTENT"  # 只拿到部分内容
E_SIYUAN_OFFLINE = "E_SIYUAN_OFFLINE"  # 思源笔记连不上
E_PAID_BLOCKED = "E_PAID_BLOCKED"  # 需要付费能力但当前未开启
E_UNSUPPORTED_TARGET = "E_UNSUPPORTED_TARGET"  # 暂不支持的链接类型


@dataclass(repr=False)
class ClipError(Exception):
    """一次失败的完整上下文：原因、已保住的成果、下一步怎么办。"""

    code: str  # 标准错误码，取值见上方常量
    message: str  # 面向人类的一句话原因
    next_step: str  # 面向人类的下一步操作建议
    saved_artifacts: list[str] = field(default_factory=list)  # 已保住的本地文件路径
    help_ref: str = ""  # 排查手册锚点，留空则按错误码自动生成

    def __post_init__(self) -> None:
        # 让 str(exc) 能直接打印原因，而不是空字符串
        Exception.__init__(self, self.message)
        if not self.help_ref:
            self.help_ref = f"docs/TROUBLESHOOTING.md#{self.code.lower()}"

    def to_dict(self) -> dict[str, Any]:
        """转成结构化失败结果，供 CLI JSON 输出与上层重试判断。"""
        return {
            "ok": False,
            "error_code": self.code,
            "message": redact_secret(self.message),
            "saved_artifacts": list(self.saved_artifacts),
            "next_step": redact_secret(self.next_step),
            "help_ref": self.help_ref,
        }

    def format_human(self) -> str:
        """先讲原因和成果，再讲下一步，最后附错误码与手册链接。"""
        lines = [f"出错了：{redact_secret(self.message)}"]
        if self.saved_artifacts:
            lines.append("已保存的成果：")
            lines.extend(f"  - {path}" for path in self.saved_artifacts)
        else:
            lines.append("已保存的成果：暂无")
        lines.append(f"下一步：{redact_secret(self.next_step)}")
        lines.append(f"错误码：{self.code}")
        lines.append(f"排查手册：{self.help_ref}")
        return "\n".join(lines)
