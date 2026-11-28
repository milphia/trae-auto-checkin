# Trae CN Auto Check-in

为 Trae CN 桌面端提供每日 Credits 签到自动化的 Windows 小工具。

读取当前 Windows 用户已登录的 Trae 会话并调用签到接口，无需打开 Trae 窗口。

[![Release](https://img.shields.io/github/v/release/milphia/trae-auto-checkin?label=release&cacheSeconds=300)](https://github.com/milphia/trae-auto-checkin/releases/latest)
[![Platform](https://img.shields.io/badge/platform-Windows%2010%2F11-0078D4)](https://github.com/milphia/trae-auto-checkin)
[![Python](https://img.shields.io/badge/python-3.10%2B-3776AB)](https://www.python.org/downloads/)

## 下载

[下载最新发布包](https://github.com/milphia/trae-auto-checkin/releases/latest/download/trae-auto-checkin.zip)

## 环境要求

- Windows 10 或 Windows 11
- Python 3.10 及以上
- Trae CN 已安装并登录
- `git pull` 更新需要 Git for Windows

## 快速开始

1. 登录 Trae CN。
2. 解压发布包到固定目录，例如 `C:\Tools\trae-auto-checkin`。
3. 双击 `install.bat`。
4. 安装器会验证 Python 和登录态，再创建计划任务。按窗口提示完成即可。

也可以在 PowerShell 中安装，效果与双击相同：

```powershell
powershell -ExecutionPolicy Bypass -File .\install-windows.ps1
```

安装通常不需要管理员权限。若提示 `0x80070005`，右键 `install.bat` 选择
“以管理员身份运行”。安装目录不要放在临时目录中。

## 计划任务

| 任务名 | 运行时间 | 行为 |
| --- | --- | --- |
| `TraeAutoCheckin` | 每天 `00:05` | 查询状态，未签到则领取 |
| `TraeCheckinPoll` | 每天 `09:05`、`15:05`、`21:05` | 补签；已签到则静默退出 |

任务以当前 Windows 用户身份普通权限运行，隐藏窗口，错过触发时间后会在下次登录时补跑。
登录态失效、解密失败、持续限流或网络异常时发送 Windows Toast；同一错误每天最多提醒一次。

## 使用方法

```powershell
python .\checkin.py auto
python .\checkin.py status
python .\checkin.py claim
python .\checkin.py doctor
python .\checkin.py --updates
```

| 命令 | 说明 |
| --- | --- |
| `auto` | 查询状态，未签到则领取；默认命令 |
| `status` | 只查询，不领取 |
| `claim` | 直接领取；接口幂等 |
| `doctor` | 本地检查并查询状态 |
| `doctor --dry-run` | 只做本地检查，不联网 |
| `--updates` | 显示仓库、Release 和下载地址 |

静默模式供计划任务使用：

```powershell
python .\checkin.py silent
python .\checkin.py silent-poll
```

`silent` 写入 `checkin.log`；`silent-poll` 在已签到时不写日志。

## 运行结果

| 结果 | 含义 | 退出码 |
| --- | --- | --- |
| `CLAIMED` | 本次领取成功 | 0 |
| `ALREADY` | 今日已签到 | 0 |
| `INACTIVE` | 签到活动未开启 | 0 |
| `READY` | 尚未签到（`status` 命令） | 0 |
| `AUTH_REJECTED` | 登录态失效，需要重新登录 Trae | 2 |
| `ERROR` | 网络或服务端错误 | 1 |
| `RATE_LIMITED` | 服务端限流且重试预算耗尽 | 1 |

日志示例：

```text
2026-11-28 00:05:10 user=123456 result=CLAIMED http=200 credits=100 code=0
```

日志包含账号 ID、结果和积分，不包含 token、Cookie 或完整会话数据。

## 更新

### 自动更新（推荐）

双击 `update.bat`。有 Git 时它会执行：

```powershell
git pull
```

没有 Git 时，它会自动下载最新 Release 并覆盖源码文件。两种方式都会继续运行
`doctor --dry-run`：如果计划任务仍指向当前目录，会显示“无需重新运行 `install.bat`”；
如果目录已经变化，会提示重新运行 `install.bat`。

手动更新：

```powershell
git pull
python .\checkin.py doctor --dry-run
```

下载失败时，可手动下载[最新 Release](https://github.com/milphia/trae-auto-checkin/releases/latest/download/trae-auto-checkin.zip)
并解压到原目录覆盖。

## 卸载

双击 `uninstall.bat`，或运行：

```powershell
powershell -ExecutionPolicy Bypass -File .\uninstall-windows.ps1
```

只删除两个计划任务，不删除程序文件、日志或 Trae 数据。

## 安全与隐私

- 不内置任何账号、密码、token、Cookie 或 SendKey
- 每次运行只读取当前用户的 Trae 本地会话
- 会话只在内存中解密，不生成明文凭据文件
- 不修改 Trae 的配置、登录态或客户端文件
- 不自动刷新 token，不与 Trae 客户端争抢登录续期
- 日志和告警不包含 token、Cookie 或完整会话数据

不要复制另一台电脑的 `storage.json`；应让 Trae CN 在当前设备登录。

## 故障排查

### `AUTH_REJECTED` / “Trae 尚未登录”

在 Trae CN 重新登录，再运行：

```powershell
python .\checkin.py doctor --dry-run
```

无需重装任务。安装器检测到未登录时会拒绝创建任务。

### 换电脑或换账号

在新设备登录 Trae CN，重新运行 `install.bat`。更换账号只需在 Trae 中重新登录，
脚本下次会读取新账号；日志中的 `user=` 可核对账号。

### Trae 升级后失效

运行 `doctor` 查看失败阶段。若提示会话格式异常，更新本工具或提交 Issue。

### 查看任务状态

```powershell
Get-ScheduledTask -TaskName TraeAutoCheckin, TraeCheckinPoll
Get-ScheduledTaskInfo -TaskName TraeAutoCheckin
Get-ScheduledTaskInfo -TaskName TraeCheckinPoll
```

### 查看日志

```powershell
Get-Content .\checkin.log -Tail 20
```

## 说明

本项目为非官方工具，与 Trae 或字节跳动无隶属关系。签到接口根据桌面端行为推导，
仅供个人自动化使用。请遵守相关服务条款，使用风险自负。

## License

[MIT License](LICENSE)
