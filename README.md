# 燕云桌宠 (yanyun-deskpet)

将《燕云十六声》玩家角色及其多套外观方案，转化为可陪伴工作与学习的桌面宠物生成框架。

## 在 Windows 上安装

1. 双击 `YanyunDeskpet-Setup-x64-<版本>.exe`。安装器会检查电脑能否运行 x64 应用，并要求 Windows 10 1809 或更新版本。
2. 按中文提示选择“下一步”和“安装”。桌宠、Python、Qt 和图像库会一起装到 `%LOCALAPPDATA%\Programs\YanyunDeskpet`。整个安装及启动过程可离线完成，使用当前用户权限。
3. 点“完成”即可启动。之后可从开始菜单打开“燕云桌宠”，也可在 Windows 设置的“应用”里卸载。

安装向导使用上述默认路径。需要自选目录时，可以从 PowerShell 运行 `.\YanyunDeskpet-Setup-x64-0.1.0.exe '/DIR=D:\Apps\YanyunDeskpet'`，把版本号和目录替换成实际值。 [Inno Setup 安装参数](https://jrsoftware.org/inno-setup/documentation/topic_setupcmdline.htm)

当前版本使用原创占位灯笼。灯笼会出现在主屏幕右下角，窗口透明并常驻顶层，空白处可以点到后方应用。

- 按住角色拖动，把光标放在角色上滚动可缩放。
- 在系统托盘菜单取消或勾选“显示桌宠”。托盘图标可能位于任务栏的隐藏图标区。
- 从托盘或角色右键菜单选择“退出”。

## 开发者构建

在 Windows 上准备 x64 Python 3.13 和 Inno Setup 6.7.4，在仓库根目录打开 PowerShell。下面的 `--iscc` 填本机 Inno Setup 的实际编译器路径。首次安装构建依赖需要联网。 [Inno Setup 6.7.4](https://github.com/jrsoftware/issrc/releases/tag/is-6_7_4)

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install ".[windows-build]"
.\.venv\Scripts\python.exe .\packaging\windows\build.py --iscc "C:\Program Files (x86)\Inno Setup 6\ISCC.exe"
```

安装包输出到 `dist/windows/`。构建脚本用 PyInstaller 打包运行组件，再由 Inno Setup 生成单个安装程序。简体中文安装界面采用 Inno Setup 6.7.4 提供的社区翻译。 [翻译来源](https://github.com/jrsoftware/issrc/blob/is-6_7_4/Files/Languages/Unofficial/ChineseSimplified.isl) · [许可](packaging/windows/InnoSetup-LICENSE.txt)

从源码调试时可以在同一个虚拟环境直接启动。

```powershell
.\.venv\Scripts\python.exe -m yanyun_deskpet
```

## 运行底座

- 透明窗口、帧动画和 `pet.json` 素材读取代码源自 PetGen。运行器按透明帧生成鼠标命中区域，项目托盘提供显示、隐藏和退出。[PetGen 基线](https://github.com/ln2146/PetGen/tree/3b598d73400777169c08b2295948dc405a380540) · [MIT 许可](LICENSES/PetGen-MIT.txt)
- 桌面代码位于 `src/yanyun_deskpet/runtime/`，素材读取位于 `src/yanyun_deskpet/packages/`。占位素材随 Python 包安装，因此运行器可从任意工作目录启动。

## 首版目标

- **素材生成工具**：支持参考图采集向导、多角度参考管理、多风格（漫画 / 像素 / 自选）标准形象确认与模板化动作生成。
- **统一桌宠资源包规范**：角色、外观方案、风格版本与动作包分层管理，支持导入导出与版本切换。
- **桌面运行器**：支持待机（多姿态/自定义）、阅读翻书、坐桌前实时键盘联动与按键计数、拖动恢复及番茄钟陪伴。

## 文档

- [需求书（V0.3）](docs/PRD.md)：完整产品目标、首版范围（P0）、动作与计数规范、开发阶段（A–D）、验收标准（AC-01～AC-26）及开发前待确认事项（Q-01～Q-09）。
- 悬停菜单、状态条切换和独立设置窗口的设计见[桌宠快捷菜单交互](docs/PRD.md#91-桌宠快捷菜单交互)。

## 推进节奏

- **阶段 A**：在可运行的占位版上依次验证键盘反馈与计数、阅读翻页与番茄钟、角色多外观。
- **阶段 B**：生成闭环（参考图采集向导、真实生图后端接入、抠图切帧与预览校准）。
- **阶段 C**：首版整合（多外观切换、资源版本、导入导出、异常恢复与 P0 验收）。
- **阶段 D**：增强能力（更多后端、逐键统计分析、场景生成等 P1/P2）。
