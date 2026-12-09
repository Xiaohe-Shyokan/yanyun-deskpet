# 燕云桌宠 (yanyun-deskpet)

将《燕云十六声》玩家角色及其多套外观方案，转化为可陪伴工作与学习的桌面宠物生成框架。

## 在 Windows 上安装

1. 双击 `YanyunDeskpet-Setup-x64-<版本>.exe`。安装器会检查电脑能否运行 x64 应用，并要求 Windows 10 1809 或更新版本。
2. 点“下一步”，接受默认目录 `%LOCALAPPDATA%\Programs\YanyunDeskpet`，或在目录选择页点“浏览”自选位置。升级时向导会预填已有的安装目录。点“安装”会将桌宠和 Python、Qt、图像库等运行组件一起装到选定目录。安装与启动可离线完成，使用当前用户权限。
3. 点“完成”即可启动。开始菜单的“燕云桌宠使用说明”可以打开这份 README，也可在 Windows 设置的“应用”里卸载桌宠。

也可以从 PowerShell 运行 `.\YanyunDeskpet-Setup-x64-0.4.0.exe '/DIR=D:\Apps\YanyunDeskpet'` 预填安装目录。 [Inno Setup 安装参数](https://jrsoftware.org/inno-setup/documentation/topic_setupcmdline.htm)

首次启动会在主屏幕右下角显示原创灯笼。窗口透明并常驻顶层，空白处可以点到后方应用。

- 鼠标移到灯笼上，状态条右侧会出现“⋯ 菜单”。移动到按钮并点击可打开快捷菜单。菜单收起、鼠标离开后，状态条显示今日按键数，番茄钟运行时改为显示专注或休息倒计时。
- “陪伴模式”可切换待机、学习和工作。“更换外观”提供三套灯笼样例。学习模式按设定间隔播放翻页。工作模式按键时交替播放角色的左手和右手姿态。换装保留模式、计时和计数。
- 从快捷菜单选择“设置…”可调整翻页、番茄钟和工作待机间隔。开启按键统计后，工作模式下默认 15 秒没有按键就显示待机，再次按键会回到工作姿态。可将待机间隔设为 0 来关闭自动待机。设置窗口可查看今日、本次和历史累计次数。
- 按住角色开始移动时会播放拖动动画，松手后回到当前陪伴模式。导入多个动作后可以在“待机姿态”和“拖动姿态”选择。把光标放在角色上滚动可缩放。
- 从快捷菜单或右键系统托盘图标选择显示、隐藏或退出。托盘图标可能在任务栏的隐藏图标区内。

## 发一句话，让 AI 助手给出角色素材方案

选择你常用的 AI 助手，例如豆包工作、Codex、Kimi CLI 或 MiniMax 的 CLI。按所选工具的方式打开或授权读取燕云桌宠安装目录，也可以把其中的 `角色生成指南.md` 作为附件发送。默认安装目录是 `%LOCALAPPDATA%\Programs\YanyunDeskpet`。

> 请读取燕云桌宠安装目录或消息附件中的《角色生成指南.md》，先提醒我选择画风，再按指南列出需要的参考图、动作素材、分项生图提示词和导入文件名。

助手按这份指南提示你选漫画、像素或自定义画风，再根据画风和陪伴场景给出截图要求和素材清单。桌宠的「角色素材导入… → 复制 AI 助手指令」可复制带实际文件路径的一句话，也适用于自选安装目录。 [角色生成指南](角色生成指南.md)

## 把生成的素材用到桌宠上

按指南约定的文件名把成品放在同一个文件夹，例如 `idle.gif`、`reading.png` 和 `page_turn.gif`。鼠标移到桌宠上，打开「⋯ 菜单 → 角色素材导入… → 选择素材文件夹…」。桌宠会匹配动作并打开预览，确认后点「保存并应用」。尝试单张 `idle.png` 时，桌宠会给它加上轻微的呼吸运动。已有其他命名的素材可逐项选择。重启会恢复当前角色。

安装目录里的 `examples\motion-reference` 是可直接导入的参考素材。选这个文件夹即可试用站姿呼吸、两种特殊待机、三种拖动、翻页和左右手按键。导入新版翻页素材需要至少 1 秒、8 帧不同的画面。已保存的短翻页素材会继续显示阅读姿态，重新导入合格的动图即可恢复翻页。 [动作规格与 GIF](角色生成指南.md#动作约束和参考样片)

从安装目录的 `examples\pose-references` 中选一个子文件夹导入。`kneeling` 是跪坐翻书，`side-lying` 是侧卧翻书，两套都带有阅读循环、1.44 秒的翻页动图和指尖轻压键帽的工作素材。`chenyin` 和 `dufeng` 分别是「沉吟」和「独枫」待机，可以单独导入，也可以将其中的 `idle.gif` 用作自己角色的默认待机。 [四套姿态样片](examples/pose-references)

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

无界面测试可用 `.\.venv\Scripts\python.exe -m unittest discover -s tests`，覆盖角色导入、动作播放、菜单状态和统计规则。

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
