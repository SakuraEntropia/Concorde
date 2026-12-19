"""User-supplied API credentials and transport. Never receives a Desk or a project path."""

import http.client
import json
import re
import ssl
import sys
from dataclasses import dataclass, field

from session import RequestIssue

MODELS = ("deepseek-flash", "deepseek-v4-pro")


def tls_context():
    ctx = ssl.create_default_context()
    if sys.platform == "darwin" and not ctx.cert_store_stats()["x509_ca"]:
        ctx.load_verify_locations(cafile="/etc/ssl/cert.pem")
    return ctx


@dataclass(frozen=True)
class Client:
    key: str = field(repr=False)
    model: str = MODELS[0]

    def __post_init__(self):
        if not re.fullmatch(r"[!-~]{12,256}", self.key) or self.model not in MODELS:
            raise RequestIssue("请检查 API Key 和模型。")

    def call(self, payload=None):
        conn = http.client.HTTPSConnection(
            "api.deepseek.com",
            context=tls_context(),
            timeout=100 if payload else 12,
        )
        try:
            conn.request(
                "POST" if payload else "GET",
                "/chat/completions" if payload else "/models",
                json.dumps(payload, ensure_ascii=False).encode() if payload else None,
                {
                    "Authorization": "Bearer " + self.key,
                    "Content-Type": "application/json",
                },
            )
            r = conn.getresponse()
            if r.status != 200:
                raise RequestIssue(
                    {
                        401: "Key 验证失败，请重新输入。",
                        402: "模型账户余额不足。",
                        403: "没有模型访问权限。",
                        429: "请求过于频繁，请稍后再试。",
                    }.get(r.status, f"模型请求失败（{r.status}）。")
                )
            data = json.loads(r.read(2000000))
            if not payload:
                if self.model not in [item["id"] for item in data["data"]]:
                    raise RequestIssue("当前账号不可用此模型。")
                return True
            choice = data["choices"][0]
            if choice["finish_reason"] != "stop":
                raise RequestIssue("乐谱未完整返回，请缩短曲长再试。")
            return json.loads(choice["message"]["content"])
        except RequestIssue:
            raise
        except (OSError, http.client.HTTPException):
            raise RequestIssue("无法连接云端模型，请检查网络或稍后再试。") from None
        except (KeyError, IndexError, ValueError, TypeError, RecursionError):
            raise RequestIssue("模型返回格式异常，请重试。") from None
        finally:
            conn.close()
