"""Trae CN 每日签到自动领取脚本。

读取本机 Trae CN 桌面端已登录的会话，调用官方签到接口领取每日 Credits：
  POST /trae/api/v2/ug/checkin_credits/status   查询今日是否已签
  POST /trae/api/v2/ug/checkin_credits/claim    领取今日 Credits

不启动客户端、不弹窗、不写入 Trae 的任何文件。会话密文只在本进程内存中解密，
token 不会出现在输出或日志里。

用法：
  python checkin.py auto            查询状态，未签则领取
  python checkin.py silent          同 auto，结果写 checkin.log（配合 pythonw.exe）
  python checkin.py silent-poll     同 silent，但已签到时静默退出、不写日志
  python checkin.py status          只查询签到状态
  python checkin.py claim           直接领取（幂等，已签会返回 ALREADY）
  python checkin.py doctor          离线自检：文件、解密、网络（不领取）
  python checkin.py --help          查看全部参数
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
import re
import socket
import ssl
import subprocess
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

try:
    from trae_alert import notify_failure, notify_recovered
except Exception:
    def notify_failure(result, exc=None, user_id="unknown"):
        return None

    def notify_recovered(user_id="unknown"):
        return None

VERSION = "1.0.0"
DEFAULT_ENDPOINT = "https://api.trae.cn"
PROJECT_REPOSITORY = "https://github.com/milphia/trae-auto-checkin"
UPDATE_URL = PROJECT_REPOSITORY + "/releases/latest"
DOWNLOAD_URL = PROJECT_REPOSITORY + "/releases/latest/download/trae-auto-checkin.zip"
STATUS_PATH = "/trae/api/v2/ug/checkin_credits/status"
CLAIM_PATH = "/trae/api/v2/ug/checkin_credits/claim"
AUTH_KEY = "iCubeAuthInfo://icube.cloudide"
STORAGE_RELATIVE = Path("User/globalStorage/storage.json")
DEFAULT_LOG_NAME = "checkin.log"

CN_TZ = timezone(timedelta(hours=8))
TOKEN_LIMIT = 4096
TIMEOUT = 30
RETRY_DELAYS = (30, 120, 300)
RETRY_BUDGET = 540
RATE_LIMIT_CODES = {9074}

EXIT_OK = 0
EXIT_FAILED = 1
EXIT_AUTH = 2
EXIT_REINSTALL = 4


class CheckinError(Exception):
    """脚本内可预期的错误，message 可直接展示给用户。"""

    def __init__(self, message: str, code: str = "ERROR") -> None:
        super().__init__(message)
        self.code = code


class AuthError(CheckinError):
    def __init__(self, message: str) -> None:
        super().__init__(message, "AUTH")


# ---------------------------------------------------------------------------
# AES-128-CBC 解密（Trae 的会话信封：tc + 版本 + SHA-512(内容) + 内容）
# ---------------------------------------------------------------------------

_SBOX = [
    0x63, 0x7C, 0x77, 0x7B, 0xF2, 0x6B, 0x6F, 0xC5, 0x30, 0x01, 0x67, 0x2B, 0xFE, 0xD7, 0xAB, 0x76,
    0xCA, 0x82, 0xC9, 0x7D, 0xFA, 0x59, 0x47, 0xF0, 0xAD, 0xD4, 0xA2, 0xAF, 0x9C, 0xA4, 0x72, 0xC0,
    0xB7, 0xFD, 0x93, 0x26, 0x36, 0x3F, 0xF7, 0xCC, 0x34, 0xA5, 0xE5, 0xF1, 0x71, 0xD8, 0x31, 0x15,
    0x04, 0xC7, 0x23, 0xC3, 0x18, 0x96, 0x05, 0x9A, 0x07, 0x12, 0x80, 0xE2, 0xEB, 0x27, 0xB2, 0x75,
    0x09, 0x83, 0x2C, 0x1A, 0x1B, 0x6E, 0x5A, 0xA0, 0x52, 0x3B, 0xD6, 0xB3, 0x29, 0xE3, 0x2F, 0x84,
    0x53, 0xD1, 0x00, 0xED, 0x20, 0xFC, 0xB1, 0x5B, 0x6A, 0xCB, 0xBE, 0x39, 0x4A, 0x4C, 0x58, 0xCF,
    0xD0, 0xEF, 0xAA, 0xFB, 0x43, 0x4D, 0x33, 0x85, 0x45, 0xF9, 0x02, 0x7F, 0x50, 0x3C, 0x9F, 0xA8,
    0x51, 0xA3, 0x40, 0x8F, 0x92, 0x9D, 0x38, 0xF5, 0xBC, 0xB6, 0xDA, 0x21, 0x10, 0xFF, 0xF3, 0xD2,
    0xCD, 0x0C, 0x13, 0xEC, 0x5F, 0x97, 0x44, 0x17, 0xC4, 0xA7, 0x7E, 0x3D, 0x64, 0x5D, 0x19, 0x73,
    0x60, 0x81, 0x4F, 0xDC, 0x22, 0x2A, 0x90, 0x88, 0x46, 0xEE, 0xB8, 0x14, 0xDE, 0x5E, 0x0B, 0xDB,
    0xE0, 0x32, 0x3A, 0x0A, 0x49, 0x06, 0x24, 0x5C, 0xC2, 0xD3, 0xAC, 0x62, 0x91, 0x95, 0xE4, 0x79,
    0xE7, 0xC8, 0x37, 0x6D, 0x8D, 0xD5, 0x4E, 0xA9, 0x6C, 0x56, 0xF4, 0xEA, 0x65, 0x7A, 0xAE, 0x08,
    0xBA, 0x78, 0x25, 0x2E, 0x1C, 0xA6, 0xB4, 0xC6, 0xE8, 0xDD, 0x74, 0x1F, 0x4B, 0xBD, 0x8B, 0x8A,
    0x70, 0x3E, 0xB5, 0x66, 0x48, 0x03, 0xF6, 0x0E, 0x61, 0x35, 0x57, 0xB9, 0x86, 0xC1, 0x1D, 0x9E,
    0xE1, 0xF8, 0x98, 0x11, 0x69, 0xD9, 0x8E, 0x94, 0x9B, 0x1E, 0x87, 0xE9, 0xCE, 0x55, 0x28, 0xDF,
    0x8C, 0xA1, 0x89, 0x0D, 0xBF, 0xE6, 0x42, 0x68, 0x41, 0x99, 0x2D, 0x0F, 0xB0, 0x54, 0xBB, 0x16,
]
_INV_SBOX = [0] * 256
for _i, _v in enumerate(_SBOX):
    _INV_SBOX[_v] = _i

_KEY_XOR_P = bytes(
    [82, 9, 106, 213, 48, 54, 165, 56, 191, 64, 163, 158, 129, 243, 215, 251, 124, 227, 57, 130, 155,
     47, 255, 135, 52, 142, 67, 68, 196, 222, 233, 203, 84, 123, 148, 50, 166, 194, 35, 61, 238, 76,
     149, 11, 66, 250, 195, 78, 8, 46, 161, 102, 40, 217, 36, 178, 118, 91, 162, 73, 109, 139, 209, 37]
)
_KEY_XOR_F = bytes(
    [31, 221, 168, 51, 136, 7, 199, 49, 177, 18, 16, 89, 39, 128, 236, 95, 96, 81, 127, 169, 25, 181, 74,
     13, 45, 229, 122, 159, 147, 201, 156, 239, 160, 224, 59, 77, 174, 42, 245, 176, 200, 235, 187,
     60, 131, 83, 153, 97, 23, 43, 4, 126, 186, 119, 214, 38, 225, 105, 20, 99, 85, 33, 12, 125]
)


def _xtime(value: int) -> int:
    return ((value << 1) ^ 0x1B) & 0xFF if value & 0x80 else value << 1


def _mul(left: int, right: int) -> int:
    result = 0
    for _ in range(8):
        if right & 1:
            result ^= left
        left = _xtime(left)
        right >>= 1
    return result


def _expand_key(key: bytes) -> tuple[list[list[int]], int]:
    nk = len(key) // 4
    rounds = nk + 6
    words = [list(key[4 * i:4 * i + 4]) for i in range(nk)]
    rcon = 1
    for i in range(nk, 4 * (rounds + 1)):
        temp = list(words[i - 1])
        if i % nk == 0:
            temp = temp[1:] + temp[:1]
            temp = [_SBOX[b] for b in temp]
            temp[0] ^= rcon
            rcon = _xtime(rcon)
        elif nk > 6 and i % nk == 4:
            temp = [_SBOX[b] for b in temp]
        words.append([words[i - nk][j] ^ temp[j] for j in range(4)])
    return words, rounds


def _decrypt_block(words: list[list[int]], rounds: int, block: bytes) -> bytes:
    state = [[block[r + 4 * c] for c in range(4)] for r in range(4)]

    def add_round_key(rnd: int) -> None:
        for c in range(4):
            for r in range(4):
                state[r][c] ^= words[rnd * 4 + c][r]

    add_round_key(rounds)
    for rnd in range(rounds - 1, -1, -1):
        for r in range(4):
            state[r] = [state[r][(c - r) % 4] for c in range(4)]
        for r in range(4):
            for c in range(4):
                state[r][c] = _INV_SBOX[state[r][c]]
        add_round_key(rnd)
        if rnd:
            for c in range(4):
                a = [state[r][c] for r in range(4)]
                state[0][c] = _mul(a[0], 14) ^ _mul(a[1], 11) ^ _mul(a[2], 13) ^ _mul(a[3], 9)
                state[1][c] = _mul(a[0], 9) ^ _mul(a[1], 14) ^ _mul(a[2], 11) ^ _mul(a[3], 13)
                state[2][c] = _mul(a[0], 13) ^ _mul(a[1], 9) ^ _mul(a[2], 14) ^ _mul(a[3], 11)
                state[3][c] = _mul(a[0], 11) ^ _mul(a[1], 13) ^ _mul(a[2], 9) ^ _mul(a[3], 14)
    return bytes(state[r][c] for c in range(4) for r in range(4))


def aes128_cbc_decrypt(key: bytes, iv: bytes, data: bytes) -> bytes:
    if len(key) != 16 or len(iv) != 16 or len(data) % 16:
        raise AuthError("会话密文格式不受支持")
    words, rounds = _expand_key(key)
    out = bytearray()
    previous = iv
    for offset in range(0, len(data), 16):
        block = data[offset:offset + 16]
        decrypted = _decrypt_block(words, rounds, block)
        out += bytes(a ^ b for a, b in zip(decrypted, previous))
        previous = block
    return bytes(out)


def decrypt_envelope(value: str) -> dict:
    """解出 Trae 的会话信封，返回账号 JSON。"""
    try:
        raw = base64.b64decode(value, validate=True)
    except Exception as exc:
        raise AuthError("会话信封不是合法 Base64") from exc
    if len(raw) < 6 + 32 + 64 + 16:
        raise AuthError("会话信封过短")
    if raw[:2] != b"tc":
        raise AuthError("会话信封标识异常（可能 Trae 已升级）")
    key_material = raw[6:38]
    payload = raw[38:]
    digest = hashlib.sha512(key_material).digest() + bytes(a ^ b for a, b in zip(_KEY_XOR_F, _KEY_XOR_P))
    master = hashlib.sha512(digest).digest()
    plain = aes128_cbc_decrypt(master[:16], master[16:32], payload)
    padding = plain[-1]
    if 1 <= padding <= 16:
        plain = plain[:-padding]
    if len(plain) <= 64:
        raise AuthError("会话明文过短")
    body = plain[64:]
    if hashlib.sha512(body).digest() != plain[:64]:
        raise AuthError("会话完整性校验失败（Trae 可能已升级）")
    try:
        obj = json.loads(body.decode("utf-8"))
    except Exception as exc:
        raise AuthError("会话内容不是合法 JSON") from exc
    if not isinstance(obj, dict) or not isinstance(obj.get("token"), str) or not obj["token"]:
        raise AuthError("会话缺少 token 字段")
    return obj


def _valid_token(token: str) -> bool:
    return bool(token) and len(token) <= TOKEN_LIMIT and re.fullmatch(r"[A-Za-z0-9._~+/-]+=*", token) is not None


def _read_json(path: Path) -> dict:
    try:
        with path.open("r", encoding="utf-8") as handle:
            data = json.load(handle)
    except FileNotFoundError as exc:
        raise AuthError(f"未找到 Trae 会话文件：{path}") from exc
    except (OSError, json.JSONDecodeError) as exc:
        raise AuthError(f"无法读取 Trae 会话文件 {path}：{exc.__class__.__name__}") from exc
    if not isinstance(data, dict):
        raise AuthError("Trae 会话文件结构异常")
    return data


def find_storage_file() -> Path:
    override = os.environ.get("TRAE_USER_DATA_DIR")
    base = Path(override) if override else Path(os.environ.get("APPDATA", "")) / "Trae CN"
    return base / STORAGE_RELATIVE


def load_session(storage_path: Path) -> dict:
    data = _read_json(storage_path)
    value = data.get(AUTH_KEY)
    if not isinstance(value, str) or not value:
        raise AuthError("Trae 尚未登录，请先在客户端登录后重试")
    session = decrypt_envelope(value)
    token = session.get("token", "")
    if not _valid_token(token):
        raise AuthError("登录态 token 格式异常，请重新登录 Trae")
    return session


def session_user_id(session: dict) -> str:
    user_id = session.get("userId")
    return user_id if isinstance(user_id, str) and user_id else "unknown"


def resolve_device_id(storage_path: Path) -> str:
    """读取 Trae 实际用于请求头的设备 ID。

    `iCubeAuthInfo://icube-dc:<id>` 中的 `<id>` 是 Trae 设备注册服务使用的
    did；`telemetry.devDeviceId` 是遥测设备标识，两者并不等价。错误地发送后者
    可能被商业接口风控。
    """
    try:
        data = _read_json(storage_path)
    except AuthError:
        return ""
    for key in data:
        if key.startswith("iCubeAuthInfo://icube-dc:"):
            device_id = key.rsplit(":", 1)[-1]
            if device_id and device_id != "0":
                return device_id
    for key in ("device_id", "telemetry.devDeviceId"):
        value = data.get(key)
        if isinstance(value, str) and value and value != "0":
            return value
    return ""


def build_headers(token: str, device_id: str = "") -> dict:
    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Cloud-IDE-JWT {token}",
        "Accept": "application/json",
        "User-Agent": "trae-auto-checkin/" + VERSION,
    }
    if device_id:
        headers["x-device-id"] = device_id
    return headers


def post(url: str, headers: dict, payload: dict | None = None, timeout: int = TIMEOUT) -> tuple[int, object]:
    body = json.dumps(payload if payload is not None else {}).encode("utf-8")
    request = urllib.request.Request(url, data=body, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw = response.read(1 << 20)
            status = response.status
    except urllib.error.HTTPError as exc:
        raw = exc.read(1 << 20)
        status = exc.code
    except (urllib.error.URLError, socket.timeout, TimeoutError, OSError) as exc:
        raise CheckinError(f"网络错误：{_short_error(exc)}", "NETWORK") from exc
    try:
        parsed = json.loads(raw.decode("utf-8"))
    except Exception:
        parsed = {"raw": raw[:512].decode("utf-8", "replace")}
    return status, parsed


def _short_error(exc: Exception) -> str:
    reason = getattr(exc, "reason", None)
    text = str(reason) if reason is not None else str(exc)
    return text[:160] or exc.__class__.__name__


def _redact(text: str, secrets: tuple[str, ...] = ()) -> str:
    for secret in secrets:
        if secret and len(secret) > 8:
            text = text.replace(secret, "***")
    return text


def _beijing_now() -> datetime:
    return datetime.now(CN_TZ)


def _business_day() -> str:
    return _beijing_now().strftime("%Y-%m-%d")


def _exit_code(result: str) -> int:
    return EXIT_OK if result in ("CLAIMED", "ALREADY", "INACTIVE") else EXIT_FAILED


def _auth_exit_code(status: int, body: object) -> int | None:
    if status in (401, 402, 403) or (isinstance(body, dict) and body.get("code") in (401, 40100, 40300)):
        return EXIT_AUTH
    return None


def check_status(session: dict, endpoint: str, device_id: str) -> tuple[int, dict]:
    status, body = post(f"{endpoint}{STATUS_PATH}", build_headers(session["token"], device_id), {"req_source": 1})
    if status == 200 and isinstance(body, dict):
        return status, body
    if status in (401, 402, 403):
        raise AuthError("登录态已失效或被服务端拒绝，请打开 Trae 重新登录")
    raise CheckinError(f"签到状态查询失败（HTTP {status}）：{_describe_body(body)}", "STATUS")


def claim(session: dict, endpoint: str, device_id: str) -> tuple[int, dict]:
    status, body = post(f"{endpoint}{CLAIM_PATH}", build_headers(session["token"], device_id), {"req_source": 1})
    if status == 200 and isinstance(body, dict):
        return status, body
    if status in (401, 402, 403):
        raise AuthError("登录态已失效或被服务端拒绝，请打开 Trae 重新登录")
    raise CheckinError(f"签到领取失败（HTTP {status}）：{_describe_body(body)}", "CLAIM")


def _is_retryable_claim(status: int, body: object) -> bool:
    if status == 429 or status >= 500:
        return True
    if isinstance(body, dict) and body.get("code") in RATE_LIMIT_CODES:
        return True
    return False


def claim_with_retry(session: dict, endpoint: str, device_id: str) -> tuple[int, dict]:
    """领取遇到限流或临时网络错误时按固定退避重试，总时长受预算约束。"""
    started = time.monotonic()
    last_error: CheckinError | None = None
    delays = (0,) + RETRY_DELAYS
    for delay in delays:
        remaining = RETRY_BUDGET - (time.monotonic() - started)
        if delay > 0:
            if delay >= remaining:
                break
            time.sleep(delay)
        try:
            status, body = claim(session, endpoint, device_id)
        except CheckinError as exc:
            if exc.code != "NETWORK":
                raise
            last_error = exc
            continue
        if status == 200 and isinstance(body, dict) and body.get("code") == 0:
            return status, body
        if _is_retryable_claim(status, body):
            last_error = CheckinError(
                f"签到领取暂时不可用（HTTP {status}）：{_describe_body(body)}，稍后重试",
                "RATE_LIMITED",
            )
            continue
        return status, body
    if last_error:
        raise last_error
    raise CheckinError("签到领取重试已超时，请稍后再试", "RATE_LIMITED")


def _describe_body(body: object) -> str:
    if isinstance(body, dict):
        message = body.get("message") or body.get("msg")
        code = body.get("code")
        if message:
            return f"code={code} message={message}" if code is not None else str(message)
        if code is not None:
            return f"code={code}"
    return str(body)[:160]


def _format_time() -> str:
    return _beijing_now().strftime("%Y-%m-%d %H:%M:%S")


def _write_log(path: Path, line: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(line + "\n")


def run_status(session: dict, endpoint: str, device_id: str, quiet: bool = False) -> tuple[int, dict]:
    status, body = check_status(session, endpoint, device_id)
    enabled = body.get("enable") is True
    checked = body.get("checked_in") is True
    credits = body.get("credits")
    summary = {
        "result": "ALREADY" if checked else "READY",
        "enable": enabled,
        "checked_in": checked,
        "credits": credits if isinstance(credits, int) else None,
        "http": status,
    }
    if not quiet:
        print(json.dumps(summary, ensure_ascii=False))
    return EXIT_OK, summary


def run_claim(session: dict, endpoint: str, device_id: str, quiet: bool = False,
              retry: bool = False) -> tuple[int, dict]:
    status, body = claim_with_retry(session, endpoint, device_id) if retry else claim(session, endpoint, device_id)
    code = body.get("code") if isinstance(body, dict) else None
    data = body.get("data") if isinstance(body.get("data"), dict) else {}
    credits = body.get("credits")
    if not isinstance(credits, int):
        credits = data.get("credits")
    if code == 0:
        result = "CLAIMED"
    elif _is_already(body):
        result = "ALREADY"
    else:
        result = "ERROR"
    summary = {
        "result": result,
        "credits": credits if isinstance(credits, int) else None,
        "business_code": code,
        "message": body.get("message") if isinstance(body, dict) else None,
        "http": status,
    }
    if not quiet:
        print(json.dumps(summary, ensure_ascii=False))
    return _exit_code(result), summary


def _is_already(body: dict) -> bool:
    if not isinstance(body, dict):
        return False
    message = str(body.get("message") or body.get("msg") or "")
    return "已签" in message or "already" in message.lower()


def run_auto(session: dict, endpoint: str, device_id: str, quiet: bool = False,
             retry: bool = False) -> tuple[int, dict]:
    status, body = check_status(session, endpoint, device_id)
    enabled = body.get("enable") is True
    checked = body.get("checked_in") is True
    if not enabled:
        result = "INACTIVE"
        summary = {"result": result, "enable": False, "checked_in": checked}
    elif checked:
        result = "ALREADY"
        summary = {"result": result, "enable": True, "checked_in": True, "credits": body.get("credits")}
    else:
        return run_claim(session, endpoint, device_id, quiet=quiet, retry=retry)
    if not quiet:
        print(json.dumps(summary, ensure_ascii=False))
    return _exit_code(result), summary


def _log_line(summary: dict, user_id: str = "unknown") -> str:
    safe = {k: v for k, v in summary.items() if k not in ("token", "session")}
    return (
        f"{_format_time()} user={user_id} result={safe.get('result')} "
        f"http={safe.get('http')} credits={safe.get('credits')} code={safe.get('business_code')}"
    )


def run_silent(session: dict, endpoint: str, device_id: str, log_path: Path, poll: bool = False) -> int:
    try:
        code, summary = run_auto(session, endpoint, device_id, quiet=True, retry=True)
    except AuthError as exc:
        _write_log(
            log_path,
            f"{_format_time()} user={session_user_id(session)} "
            f"result=AUTH_REJECTED http=401 message={exc}",
        )
        notify_failure("AUTH_REJECTED", exc, session_user_id(session))
        return EXIT_AUTH
    except CheckinError as exc:
        _write_log(log_path, f"{_format_time()} result=ERROR code={exc.code} message={exc}")
        notify_failure(exc.code, exc, session_user_id(session))
        return EXIT_FAILED
    if poll and summary.get("result") == "ALREADY":
        return EXIT_OK
    _write_log(log_path, _log_line(summary, session_user_id(session)))
    if summary.get("result") in ("CLAIMED", "ALREADY", "INACTIVE"):
        notify_recovered(session_user_id(session))
    return code


def _doctor(storage_path: Path, endpoint: str, dry_run: bool) -> int:
    print(f"[1/4] storage: {storage_path}")
    needs_reinstall = _task_needs_reinstall()
    _update_hint(needs_reinstall)
    try:
        session = load_session(storage_path)
    except AuthError as exc:
        print(f"[2/4] 解密会话: 失败（{exc}）")
        return EXIT_AUTH
    device_id = resolve_device_id(storage_path)
    print(f"[2/4] 解密会话: 成功（userId={session_user_id(session)}，token 长度 {len(session['token'])}）")
    print(f"[3/4] 设备标识: {device_id or '未找到，使用空值'}")
    if dry_run:
        print("[4/4] dry-run：跳过网络请求")
        return EXIT_REINSTALL if needs_reinstall else EXIT_OK
    print(f"[4/4] 查询签到状态 {endpoint}{STATUS_PATH}")
    code, _ = run_status(session, endpoint, device_id)
    return code


def _task_needs_reinstall() -> bool:
    """比较计划任务动作与当前安装目录，提示普通更新后是否需要重装。"""
    try:
        result = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command",
             "$t=Get-ScheduledTask -TaskName 'TraeAutoCheckin' -TaskPath '\\' -ErrorAction SilentlyContinue;"
             "if($t){$t.Actions.Arguments}else{''}"],
            capture_output=True, text=True, timeout=10,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except Exception:
        return False
    expected = f'"{Path(__file__).resolve()}" silent'
    return result.stdout.strip() != expected


def _update_hint(needs_reinstall: bool | None = None) -> None:
    if needs_reinstall is None:
        needs_reinstall = _task_needs_reinstall()
    if needs_reinstall:
        print("[提示] 计划任务与当前安装目录不一致，需要重新运行 install.bat。")
    else:
        print("[提示] 计划任务已指向当前目录，无需重新运行 install.bat。")


def _usage() -> str:
    return (
        "checkin.py [auto|silent|silent-poll|status|claim|doctor] [--dry-run] [--endpoint URL] "
        "[--log FILE] [--storage FILE] [--device-id ID] [--timeout SECONDS]"
    )


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Trae CN 每日签到", prog="checkin.py")
    parser.add_argument("command", nargs="?", default="auto",
                        choices=["auto", "silent", "silent-poll", "status", "claim", "doctor", "version"])
    parser.add_argument("--dry-run", action="store_true", help="只做本地检查，不发送领取请求")
    parser.add_argument("--endpoint", default=os.environ.get("TRAE_ENDPOINT", DEFAULT_ENDPOINT))
    parser.add_argument("--log", default=os.environ.get("TRAE_SIGNIN_LOG", ""))
    parser.add_argument("--storage", default=os.environ.get("TRAE_STORAGE_FILE", ""))
    parser.add_argument("--device-id", default=os.environ.get("TRAE_DEVICE_ID", ""))
    parser.add_argument("--timeout", type=int, default=int(os.environ.get("TRAE_TIMEOUT", TIMEOUT)))
    parser.add_argument("--version", action="version", version=f"trae-auto-checkin {VERSION}")
    parser.add_argument("--updates", action="store_true", help="打印项目仓库与更新下载地址")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    if args.updates:
        print(f"repository={PROJECT_REPOSITORY}")
        print(f"latest_release={UPDATE_URL}")
        print(f"download={DOWNLOAD_URL}")
        return EXIT_OK
    if args.command == "version":
        print(VERSION)
        return EXIT_OK
    endpoint = args.endpoint.rstrip("/")
    storage = Path(args.storage) if args.storage else find_storage_file()
    log_path = Path(args.log) if args.log else Path(__file__).resolve().parent / DEFAULT_LOG_NAME
    try:
        if args.command == "doctor":
            return _doctor(storage, endpoint, args.dry_run)
        try:
            session = load_session(storage)
        except AuthError as exc:
            if args.command in ("silent", "silent-poll"):
                _write_log(
                    log_path,
                    f"{_format_time()} user=unknown result=AUTH_REJECTED http=local message={exc}",
                )
            raise
        device_id = args.device_id or resolve_device_id(storage)
        if args.command == "status":
            return run_status(session, endpoint, device_id)[0]
        if args.command == "claim":
            return run_claim(session, endpoint, device_id, retry=True)[0]
        if args.command in ("silent", "silent-poll"):
            return run_silent(session, endpoint, device_id, log_path, poll=args.command == "silent-poll")
        if args.dry_run:
            print(json.dumps({"result": "DRY_RUN", "enable": None, "checked_in": None}))
            return EXIT_OK
        return run_auto(session, endpoint, device_id)[0]
    except AuthError as exc:
        print(f"AUTH_REJECTED: {exc}", file=sys.stderr)
        notify_failure("AUTH_REJECTED", exc, "unknown")
        return EXIT_AUTH
    except CheckinError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return EXIT_FAILED
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    sys.exit(main())
