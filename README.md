# NearSiteTool V2.0

**通信批量站距、站轨距计算工具**是一款面向通信网络规划与铁路沿线站点分析的 Windows 桌面程序。

A Windows desktop tool for telecom site distance analysis, rail proximity checks, and coordinate conversion.
## 📌 软件简介 / Overview

这是一款用于工程规划建设中站点与站点、站点与线路最近距离批量匹配的工具，例如通信基站的站间距、站轨距匹配，以及坐标格式转换等功能。软件主要特点为「快」「准」「稳」。2万×2万级匹配实测 1 分钟以内；10万×10万级为设计目标，计划控制在 5 分钟内。软件支持 Excel 批量导入和结果生成。

A tool for batch matching the nearest distances between sites and between sites and routes in engineering planning and construction. Example uses include telecom base station spacing, site-to-rail distance matching, and coordinate format conversion. Its design focuses on speed, accuracy, and stability. A 20,000 × 20,000 match has been measured at under one minute; completing 100,000 × 100,000 matches within five minutes is a design target. Excel batch import and result generation are supported.

## ✨ 功能 / Features

- **批量邻站计算**：计算输入站点与搜索站点之间的邻站距离，支持最小距离匹配和距离上限。
- **批量站轨距计算**：计算站点到铁路线路的最近距离，并输出最近点坐标、线路名称和区间判定。
- **批量坐标转换**：支持常用坐标系互转及度分秒、十进制度数转换。
- **大批量处理**：采用分块与空间索引处理批量站点，支持进度显示和取消。
- **结果导出**：可输出 Excel 或 CSV 文件。
- **桌面集成**：提供 Windows 单文件 EXE 构建配置和应用图标。

## 📁 支持格式 / Supported Formats

| 功能 | 输入格式 |
|---|---|
| 批量邻站计算 | Excel（`.xlsx`、`.xls`） |
| 批量站轨距计算 | Excel（`.xlsx`、`.xls`）、CSV（`.csv`） |
| 批量坐标转换 | Excel（`.xlsx`、`.xls`）、CSV（`.csv`） |
| 轨道线路图层 | SHP、KML、KMZ、MIF、GeoJSON、JSON、CSV |
| 结果 | Excel（`.xlsx`）、CSV（`.csv`） |

站点表需要站名、经度和纬度字段。CSV 使用单表结构，字段映射在界面中完成。线路名称可从 KML 属性中读取；没有名称属性时，结果会标记为“未命名线路”。

邻站距离上限作为硬上限使用，匹配结果不会扩展到该范围之外。

## 🚀 快速开始 / Quick Start

### 使用已构建程序

从 GitHub Releases 下载 Windows 版本，解压后运行 `NearSiteToolV2.exe`。无需单独安装 Python。

### 运行源码

需要 Windows、Python 3.10 或更高版本。

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m app.main
```

## 🧑‍💻 开发与构建 / Development

运行测试：

```powershell
python -m pytest tests
```

构建单文件 EXE：

```powershell
python -m PyInstaller --clean build/build.spec
```

## 🗂️ 项目结构 / Project Structure

```text
app/       PySide6 桌面界面与交互
assets/    应用图标及公众号二维码
build/     PyInstaller 构建配置
core/      距离、坐标、线路解析及文件读写逻辑
tests/     内核与界面流程测试
```

## 📄 许可证 / License

本项目采用 **知识共享署名-非商业性使用 4.0 国际（CC BY-NC 4.0）** 许可协议。允许在遵守署名等条件的前提下共享和改编；不得用于商业目的。商业使用请联系作者获取单独授权。详情见 [`LICENSE`](LICENSE) 或 [许可协议页面](https://creativecommons.org/licenses/by-nc/4.0/)。

## 📞 联系方式 / Contact

- **作者 Author**：通信民工（Jerry Xu）
- **哔哩哔哩 Bilibili**：@通信民工（UID：482597398）
- **微信公众号 WeChat**：@通信民工（ComDesigner）
- **QQ**：853665220（@qq.com）
- **网站 Website**：[http://www.txmg.com](http://www.txmg.com)
- **著作 Book**：《5G网络规划与工程实践》（清华大学出版社出版，当当、京东、淘宝等平台均可购买）

