# 线路流量监控（TrafficMonitor）

一款轻量级 **Windows 多服务器 Linux 流量监控与套餐管理** 桌面工具。通过 SSH 连接 Linux 服务器，在 Windows 任务栏或独立窗口中实时查看上传/下载速率、今日与本月流量用量，以及基础/额外流量套餐余额。

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Platform](https://img.shields.io/badge/Platform-Windows%2010%2F11%20x64-0078D6.svg)](#下载与安装)
[![Python](https://img.shields.io/badge/Python-3.12%2B-3776AB.svg)](#从源码运行与打包)

---

## 界面预览

> 以下截图均使用示例数据渲染生成。

### 任务栏状态条
![任务栏状态条](预览/任务栏.png)

### 三套内置主题（晴空白 / 深海蓝 / 薄荷简约）
| 晴空白 | 深海蓝 |
| :---: | :---: |
| ![晴空白](预览/A-晴空白.png) | ![深海蓝](预览/B-深海蓝.png) |

| 薄荷简约 | 单台服务器详情 |
| :---: | :---: |
| ![薄荷简约](预览/C-薄荷简约.png) | ![单台详情](预览/D-单台详情.png) |

<details>
<summary>查看更多界面截图（按 IP 筛选、新增/编辑服务器、流量套餐与追加流量）</summary>

- **按 IP 快捷筛选**
  ![选中 IP](预览/G-选中IP.png)
- **首次启动界面**
  ![首次安装](预览/首次安装.png)
- **新增 / 编辑服务器**
  ![新增服务器](预览/E-新增服务器.png) ![修改 IP](预览/F-修改IP.png)
- **流量套餐设置与追加额外流量**
  ![流量套餐](预览/H-流量套餐.png) ![追加额外流量](预览/I-追加额外流量.png)

</details>

---

## 核心功能

- **多服务器统一监控**
  - 支持同时监控多台 Linux 服务器（IPv4 / IPv6，自定义 SSH 端口）。
  - 顶部支持按单个 IP 快捷切换视图或查看全部在线服务器汇总。
  - 实时速率约每 3 秒通过 `/sys/class/net/<iface>/statistics/` 采样一次，支持 60 点平滑速率曲线。
- **任务栏嵌入 + 独立窗口双模式**
  - 支持嵌入 Windows 任务栏显示紧凑流量条，鼠标悬停自动展开、单击固定、左右拖动调整位置。
  - 支持切换为独立桌面窗口、窗口置顶以及开机自动启动。
- **精细化流量套餐与跨月结转**
  - 支持为每台服务器分别配置 **基础流量** 与 **额外流量套餐**（GB / TB，十进制 `1 TB = 1000 GB`）。
  - 支持 4 种扣费与结转规则（基础优先/额外优先 × 额外余额跨月保留/每月重置）。
  - 支持 **追加额外流量**（保留当月用量与历史结转）和 **自定义充值周期**（从零开始统计），记录历史明细。
  - 用量达到 80% 橙色提醒、达到或超过 100% 红色告警。
- **vnStat 历史统计支持**
  - 自动读取服务器上的 `vnStat` 日/月/跨月统计数据，程序关闭期间也能在下次启动后按月历史自动补算结转。
  - 在 Debian / Ubuntu 服务器上支持经用户确认后一键安装并启用 `vnStat`（无 `vnStat` 时仍可查看实时速率和网卡累计）。
- **注重安全与隐私**
  - 首次连接服务器强制弹出 **SSH 主机密钥指纹核对**（TOFU）；若远端主机密钥发生变化会立即阻止登录。
  - 密码不会写入配置文件；仅在勾选「保存密码」且登录成功后存入当前用户的 **Windows 凭据管理器**。
  - 支持单独暂停监控、清除单台凭据或移除服务器，互不干扰。

---

## 下载与安装

前往本仓库的 [**Releases 页面**](../../releases) 下载最新版本（无需安装 Python）：

- **安装版（推荐）**：`TrafficMonitor-Setup-2.1.0-Windows-x64.msi`
  - 为当前 Windows 用户安装，自动创建桌面与开始菜单快捷方式，可在「Windows 设置 → 应用」中修复或卸载。
- **免安装绿色版**：`TrafficMonitor-Portable-2.1.0-Windows-x64.zip`
  - 解压后双击 `线路流量监控.exe` 即可运行。

> **系统要求**：64 位 Windows 10 或 Windows 11；被监控端为开启 SSH 密码登录的 Linux 服务器。

---

## 使用说明

1. **添加服务器**：首次启动点击「添加第一台服务器」，填写名称、IP、SSH 端口、用户名、密码及可选的流量套餐。
2. **核对主机指纹**：首次连接时，请与服务商或管理员核对弹窗中显示的 SSH 主机指纹，确认一致后再保存并登录。
3. **任务栏操作**：
   - 鼠标移至任务栏状态条上方自动展开面板，单击可固定展开。
   - 按住状态条左右拖动可调整在任务栏中的位置。
   - 右键状态条或点击面板右上角 `…` 可切换任务栏显示汇总/单台、切换独立窗口模式或开关开机自启。
4. **配置文件位置**：
   - 本机配置与充值历史保存于 `%APPDATA%\TrafficMonitor\servers.json`。
   - 卸载程序默认保留配置和凭据以便重装；如需彻底清除，卸载前请在软件内逐一移除服务器。

---

## 从源码运行与打包

### 1. 安装依赖并运行
建议使用 **Python 3.12（64 位 Windows）**：

```powershell
git clone https://github.com/justwyp95-cyber/TrafficMonitor.git
cd TrafficMonitor
pip install -r requirements.txt

# 启动程序
pythonw monitor.pyw
```

### 2. 运行自动化测试
```powershell
python verify.py
```

### 3. 自行打包 Windows 可执行文件与安装包
```powershell
pip install pyinstaller

# 1) 生成独立 exe（输出至 dist\TrafficMonitor.exe）
pyinstaller --clean TrafficMonitor.spec

# 2) 将生成好的公开版 exe 放到 dist\public\TrafficMonitor.exe 后打包绿色版 zip
New-Item -ItemType Directory -Force dist\public | Out-Null
Copy-Item dist\TrafficMonitor.exe dist\public\TrafficMonitor.exe
python package_windows.py

# 3) 生成 Windows Installer (.msi) 安装包（依赖 Python 3.12 标准库 msilib）
python build_installer.py
```

---

## 开源协议

本项目基于 [MIT License](LICENSE) 开源。
