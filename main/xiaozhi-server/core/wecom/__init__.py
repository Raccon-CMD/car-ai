"""消息推送模块 - 支持 Server酱 / 企微应用 / 企微群 Webhook"""

import json
import logging
import requests
from typing import Any, Dict, Optional

from config.logger import setup_logging

TAG = __name__
logger = setup_logging()


class NotificationClient:
    """消息推送客户端"""

    def __init__(self, provider: str = "serverchan", **kwargs):
        self.provider = provider
        self.sendkey = kwargs.get("serverchan_sendkey", "")
        self.wecom_config = kwargs.get("wecom", {})
        self.webhook_url = kwargs.get("webhook_url", "")

    def send_text(self, title: str, content: str) -> bool:
        """发送消息"""
        if self.provider == "serverchan":
            return self._send_serverchan(title, content)
        elif self.provider == "wecom_webhook":
            return self._send_wecom_webhook(title, content)
        elif self.provider == "wecom_app":
            return self._send_wecom_app(title, content)
        else:
            logger.bind(tag=TAG).warning(f"不支持的推送服务: {self.provider}")
            return False

    def _send_serverchan(self, title: str, content: str) -> bool:
        """Server酱推送"""
        url = f"https://sctapi.ftqq.com/{self.sendkey}.send"
        payload = {"title": title, "desp": content}
        try:
            resp = requests.post(url, json=payload, timeout=10)
            result = resp.json()
            if result.get("code") == 0:
                logger.bind(tag=TAG).info(f"Server酱推送成功: {title}")
                return True
            logger.bind(tag=TAG).error(f"Server酱推送失败: {result}")
            return False
        except Exception as e:
            logger.bind(tag=TAG).error(f"Server酱推送异常: {e}")
            return False

    def _send_wecom_webhook(self, title: str, content: str) -> bool:
        """企微群 Webhook 推送"""
        if not self.webhook_url:
            logger.bind(tag=TAG).warning("企微 Webhook URL 未配置")
            return False

        msg = {
            "msgtype": "markdown",
            "markdown": {"content": f"## {title}\n\n{content}"},
        }
        try:
            resp = requests.post(self.webhook_url, json=msg, timeout=10)
            result = resp.json()
            if result.get("errcode") == 0:
                logger.bind(tag=TAG).info(f"企微 Webhook 推送成功: {title}")
                return True
            logger.bind(tag=TAG).error(f"企微 Webhook 推送失败: {result}")
            return False
        except Exception as e:
            logger.bind(tag=TAG).error(f"企微 Webhook 推送异常: {e}")
            return False

    def _send_wecom_app(self, title: str, content: str) -> bool:
        """企微应用消息"""
        corpid = self.wecom_config.get("corpid", "")
        corpsecret = self.wecom_config.get("corpsecret", "")
        agentid = self.wecom_config.get("agentid", "")
        touser = self.wecom_config.get("touser", "@all")

        if not corpid or not corpsecret:
            logger.bind(tag=TAG).warning("企微应用配置不完整")
            return False

        token_url = f"https://qyapi.weixin.qq.com/cgi-bin/gettoken?corpid={corpid}&corpsecret={corpsecret}"
        try:
            token_resp = requests.get(token_url, timeout=10)
            token = token_resp.json().get("access_token", "")
            if not token:
                return False
        except Exception:
            return False

        url = f"https://qyapi.weixin.qq.com/cgi-bin/message/send?access_token={token}"
        msg = {
            "touser": touser,
            "msgtype": "markdown",
            "agentid": agentid,
            "markdown": {"content": f"## {title}\n\n{content}"},
        }
        try:
            resp = requests.post(url, json=msg, timeout=10)
            return resp.json().get("errcode") == 0
        except Exception:
            return False


# 全局单例
_client: Optional[NotificationClient] = None


def get_client(config: dict = None) -> NotificationClient:
    """获取推送客户端"""
    global _client
    if _client is None:
        notif = config.get("plugins", {}).get("notification", {}) if config else {}
        _client = NotificationClient(
            provider=notif.get("provider", "serverchan"),
            serverchan_sendkey=notif.get("serverchan_sendkey", ""),
            wecom=notif.get("wecom", {}),
            webhook_url=notif.get("webhook_url", ""),
        )
    return _client


def notify_exception(event: dict, config: dict = None) -> bool:
    """异常上报通知"""
    client = get_client(config)
    title = "异常上报通知"
    content = (
        f"> 设备：{event.get('device_id', '')}\n\n"
        f"> 任务：{event.get('task_id', '')}\n\n"
        f"> 类型：{event.get('exception_type', '')}\n\n"
        f"> 描述：{event.get('description', '')}\n\n"
        f"> 位置：{event.get('location', '')}"
    )
    return client.send_text(title, content)


def notify_status_update(device_id: str, task_id: str, status_label: str, config: dict = None) -> bool:
    """节点更新通知"""
    client = get_client(config)
    title = "押运节点更新"
    content = (
        f"> 设备：{device_id}\n\n"
        f"> 任务：{task_id}\n\n"
        f"> 节点：{status_label}"
    )
    return client.send_text(title, content)
