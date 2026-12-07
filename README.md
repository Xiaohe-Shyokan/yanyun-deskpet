# 燕云桌宠 (yanyun-deskpet)

将《燕云十六声》玩家角色及其多套外观方案，转化为可陪伴工作与学习的桌面宠物生成框架。

## 在 Windows 上启动

当前版本对应 PHOB-58 的启动任务。桌宠会以一盏原创占位灯笼出现在主屏幕右下角。窗口透明并常驻顶层，空白处可以点到后方应用。

在 Windows x64 上安装 Python 3.13 后，在仓库根目录运行 PowerShell。使用 Python 3.12 时，将下方的 `-3.13` 改为 `-3.12`。首次安装会下载构建和运行依赖，随后可离线启动。

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install .
.\.venv\Scripts\yanyun-deskpet.exe
```

- 按住角色拖动，把光标放在角色上滚动可缩放。
- 在系统托盘菜单取消或勾选“显示桌宠”。托盘图标可能位于任务栏的隐藏图标区。
- 从托盘或角色右键菜单选择“退出”。

如需生成可安装的 Python wheel，在上述虚拟环境中运行下方命令。素材和 PetGen 许可已随包附带。

```powershell
.\.venv\Scripts\python.exe -m pip wheel . --no-deps --wheel-dir dist
.\.venv\Scripts\python.exe -m pip install .\dist\yanyun_deskpet-0.1.0-py3-none-any.whl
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

## 推进节奏

- **阶段 A**：在可运行的占位版上依次验证键盘反馈与计数、阅读翻页与番茄钟、角色多外观。
- **阶段 B**：生成闭环（参考图采集向导、真实生图后端接入、抠图切帧与预览校准）。
- **阶段 C**：首版整合（多外观切换、资源版本、导入导出、异常恢复与 P0 验收）。
- **阶段 D**：增强能力（更多后端、逐键统计分析、场景生成等 P1/P2）。
