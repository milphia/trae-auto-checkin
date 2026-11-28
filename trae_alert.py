"""Trae 签到失败告警。

只在需要人处理或恢复时通知，成功签到默认不打扰。
支持本机 Windows Toast；通知渠道失败不影响签到结果。
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

CN_TZ = timezone(timedelta(hours=8))
STATE_VERSION = 1
ALERT_CODES = {"AUTH_REJECTED", "AUTH", "DECRYPT", "STATUS", "CLAIM", "RATE_LIMITED", "NETWORK", "ERROR"}


def _now() -> datetime:
    return datetime.now(CN_TZ)


def _today() -> str:
    return _now().strftime("%Y-%m-%d")


def _state_path() -> Path:
    configured = os.environ.get("TRAE_ALERT_STATE", "").strip()
    if configured:
        return Path(configured)
    return Path(__file__).resolve().parent / "alert-state.json"


def _load_state(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _save_state(path: Path, state: dict) -> None:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception:
        pass


def _toast(title: str, message: str) -> str | None:
    """发送 Windows Toast；失败返回固定原因，不抛出。"""
    if os.environ.get("TRAE_ALERT_TOAST", "1").strip() in ("0", "false", "False"):
        return None
    safe_title = re.sub(r"[<>&]", "", title)[:100]
    safe_message = re.sub(r"[<>&]", "", message)[:500]
    script = (
        "$ErrorActionPreference='Stop';"
        "[Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType=WindowsRuntime] > $null;"
        "[Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom.XmlDocument, ContentType=WindowsRuntime] > $null;"
        "$xml = New-Object Windows.Data.Xml.Dom.XmlDocument;"
        "$xml.LoadXml('<toast><visual><binding template=\"ToastGeneric\"><text>%s</text><text>%s</text></binding></visual></toast>');"
        "[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier('TraeAutoCheckin').Show("
        "[Windows.UI.Notifications.ToastNotification]::new($xml));"
    ) % (safe_title, safe_message)
    try:
        result = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
            capture_output=True, text=True, timeout=15, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        if result.returncode == 0:
            return None
    except Exception:
        pass
    return "Windows Toast 发送失败"


def _message(result: str, exc: BaseException | None, user_id: str) -> tuple[str, str]:
    title = "Trae 自动签到需要处理"
    detail = str(exc)[:300] if exc else result
    if result in ("AUTH_REJECTED", "AUTH"):
        title = "Trae 自动签到登录已失效"
        detail = "Trae 登录态不可用，请打开 Trae CN 重新登录。计划任务仍在，但会持续失败。"
    elif result in ("DECRYPT",):
        title = "Trae 自动签到解密失败"
        detail = "Trae 会话格式可能已变化，请更新 trae-auto-checkin 或先运行 doctor 检查。"
    elif result in ("RATE_LIMITED",):
        title = "Trae 今日签到限流"
        detail = f"服务端稍后仍拒绝领取（{detail}）。09:05 / 15:05 / 21:05 会自动补签。"
    elif result in ("NETWORK",):
        title = "Trae 自动签到网络异常"
        detail = f"网络请求失败（{detail}），补签任务会继续尝试。"
    return title, f"{detail}\n账号：{user_id}"


def notify_failure(result: str, exc: BaseException | None = None, user_id: str = "unknown") -> str | None:
    """失败通知：同一错误每天只发一次，避免补签任务重复打扰。"""
    if result not in ALERT_CODES:
        return None
    state_path = _state_path()
    state = _load_state(state_path)
    day = _today()
    last_day = state.get("last_alert_day")
    last_result = state.get("last_alert_result")
    if last_day == day and last_result == result:
        return None
    title, message = _message(result, exc, user_id)
    warnings = []
    warning = _toast(title, message)
    if warning:
        warnings.append(warning)
    state.update({"last_alert_day": day, "last_alert_result": result, "last_alert_at": _now().isoformat()})
    _save_state(state_path, state)
    return "; ".join(warnings) or None


def notify_recovered(user_id: str = "unknown") -> None:
    """失败后恢复成功时提示一次；正常情况下不发送。"""
    state_path = _state_path()
    state = _load_state(state_path)
    if not state.get("last_alert_day"):
        return
    _toast("Trae 自动签到已恢复", f"签到任务已恢复正常。\n账号：{user_id}")
    state.pop("last_alert_day", None)
    state.pop("last_alert_result", None)
    _save_state(state_path, state)
