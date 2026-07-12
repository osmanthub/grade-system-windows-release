# Project003_学生成绩分析评价App 项目经验记录

## 项目定位

维护学生课业成绩分析 Excel/App 模板，使参数、题目、成绩录入和分析结果联动。

## 原始项目名称

`学生课业成绩分析与评价的app`

## 已识别问题、分歧与踩坑

### 用户打开的实际文件才是验收对象

如果用户说没有改变，要确认改的是桌面或用户实际打开的 workbook，而不是只改仓库样例。

### 公式兼容性优先于技巧

FILTER、TEXTJOIN 等动态数组公式可能在用户表格环境报错；可把复杂逻辑移入隐藏辅助列，前台只保留短公式。

### 参数改动必须全链路联动

题目数量、题型、分值变化要同步影响成绩录入、统计分析、知识点分析和图表输出。

### 结构验证要具体

openpyxl readback 和 bad_formula_count 这类结构验证比肉眼猜测可靠。

### App 一体化流程要以同一个 workbook 为中心

Excel 统计和 Word 达成度报告不能各自维护一套数据。程序内录入学生成绩、知识点和培养目标后，应先写入同一个 Excel 工作簿，再由 Word 报告生成器读取该工作簿，这样课程名称、班级、题型、题目分值、学生得分和课程目标映射才能保持一致。

### 桌面程序打包要区分 macOS 与 Windows 产物

PyInstaller 不能在 macOS 上可靠交叉生成 Windows `.exe`。macOS 可在本机生成 `.app`；Windows 11 需要把同一项目复制到 Windows 后运行打包脚本生成 `.exe`。双击应用时当前工作目录不稳定，因此程序默认输出目录应使用用户文档目录，而不是 `Path.cwd()`。

### macOS Tkinter 冻结包要做真实窗口检查

本项目用 PyInstaller 冻结 Tkinter 后，`.app` 能启动但窗口内容为空白，不能作为交付物。更稳的 macOS 双击方案是终端启动版 `.app`：由 Finder 双击 `.app`，再让 Terminal 运行 `run_mac.command`，保证 Python、依赖、cwd 和 Tk GUI 都按普通用户会话运行。

### macOS 旧启动入口要彻底隔离

用户反馈 Mac 启动后是空白页时，原因不是业务界面构建失败，而是旧 PyInstaller 空白 `.app` 仍可能被 Finder/Launch Services 打开。最终交付目录必须只保留一个可用 `.app`，并使用新的 bundle id 与文件名，例如 `学生成绩分析评价Mac启动.app`；旧空白包移出最终目录或改成非 `.app` 扩展。

### macOS 启动器不能依赖固定相对层级

用户反馈 Mac 双击后没有反应时，原因是 `.app` 被复制到 `release/final/mac` 后，启动脚本按固定层级向上查找项目根目录失败，找不到 `run_mac.command`。修复方式是让启动器逐级向上搜索 `run_mac.command`，并让 `release/final` 自包含 `run_mac.command`、源码和依赖清单；使用说明必须提醒不要单独移动 `.app`。

### Tkinter 白屏时应切换到浏览器本地界面

用户多次反馈终端启动后仍打开空白页，日志却显示 Tkinter 界面构建完成，说明问题在 macOS/Python/Tk 的窗口渲染链路，而不是业务逻辑。最终修复是新增 `web_app.py`，用 `http.server` 在 `127.0.0.1` 启动本地网页表单，并复用同一套 Excel/Word 生成逻辑；Mac 和 Windows 启动入口都改为打开浏览器版，避免 Tkinter 白屏。

### macOS 最终交付应优先使用原生 AppKit 界面

用户明确拒绝网页形式后，不能继续把浏览器启动器作为主交付。当前可用路线是 `native_mac_app/main.swift` 的 Swift/AppKit 原生窗口，标签固定为 `基本设置`、`题型与目标`、`成绩录入`、`成绩统计报告`、`课程目标达成度分析`。`scripts/build_mac_app.command` 负责编译 Swift、复制 `backend_generate.py`、Excel/Word 后端脚本和 `.venv` 到 `.app` 资源目录，生成 `release/mac/学生一体化成绩系统.app`。后续修复必须优先验证这个原生 `.app`，不要再让用户点击旧的 `学生成绩分析评价Mac启动.app`。

### 生成入口拆分但数据源必须保持同一套

用户要求把“统计与生成”拆成两个标签后，界面上应分别提供 `生成 Excel 成绩统计报告` 和 `生成 Word 课程目标达成度分析报告`。实现上仍应复用 `backend_generate.py` 一次生成 Excel 与 Word，避免两个按钮各自维护配置、成绩或课程目标映射，导致统计工作簿和达成度报告不一致。

### macOS 原生界面要按真实窗口截图验收

AppKit 的 `NSStackView` 如果没有明确宽度和左对齐约束，控件会按固有宽度居中或压缩，导致页面看起来不像 Mac 工具。修复时要给表格、报告预览和页头设置稳定宽度，用浅色圆角分区、统一按钮、输出目录选择器和可滚动文本预览面板，并用 Computer Use 查看真实窗口，而不是只看编译通过。

### AppKit 启动必须用 AppDelegate 持有窗口控制器

直接在顶层创建 `MainWindowController` 并 `app.run()` 可能出现进程已启动但辅助功能接口看不到窗口的情况，用户侧表现容易接近“点了没反应”。原生 App 应使用 `NSApplicationDelegate` 在 `applicationDidFinishLaunching` 中创建并强持有窗口控制器，同时调用 `makeKeyAndOrderFront`。打包后要用 `System Events` 或 Computer Use 验证窗口数量、窗口标题和页面内容。

### 最终 release 目录只能保留一个可双击入口

旧 PyInstaller/Tk/Web 启动器残留在 `release/mac` 时，用户容易误点旧入口并再次遇到空白页或终端启动问题。当前最终入口只应是 `release/mac/学生一体化成绩系统.app`；旧版启动器应改名为 `.disabled` 或移出最终目录，README 和最终回复也只指向新 App。

### 整表粘贴要按表头映射而不是固定列号

教师通常会从 Excel 复制包含表头、期末成绩、总评成绩、题型总分的整张表。原生 App 的粘贴逻辑应识别 `学号`、`姓名`、`性别`、`平时分`、`Q1...Qn` 等表头，自动跳过计算列，仍兼容无表头的简单格式。

### Word 达成度报告要保留模板章节顺序

用户提供的课程目标达成度报告模板核心是课程说明、课程目标、班级与考评信息、表1至表6、公式说明、总体达成度结论、教学改进和原始成绩附表。App 自动生成报告时可以用课程目标、题组、分值和权重替代模板中的毕业要求指标点，但章节顺序和总体达成度数值必须明确保留。

### App 与 Excel 一致性要做成显式同步

用户会同时在 App 和生成的 Excel 工作簿中修改成绩。不能口头承诺“自动保持一致”，除非实现文件监听和冲突处理。当前更稳的方式是：App 内修改后生成 Excel；Excel 内修改后用 `从 Excel 同步成绩` 明确读回 App。导入脚本不能只依赖 Excel 公式缓存，因为刚由 openpyxl 生成的工作簿可能没有计算值，应在缓存为空时从 `参数设置` 直接展开题型、题号和分值。

验证 Excel 导入时不能与生成同一个 workbook 的命令并行执行，否则可能在 openpyxl 写入 ZIP 包过程中读到半成品文件并触发 `EOFError`。验证顺序必须是先生成完成，再导入读取。

### 成绩统计预览图要符合报告页排版

用户不接受过长的多段条形图。成绩统计页更适合放紧凑的“直方图 + 正态曲线”预览，下面的 Excel 图表页再保留更完整的成绩分布、性别、题型、单题、知识点和课程目标图表。

### 原生 App 表格页要统一内容宽度并允许纵向滚动

用户强调“表格与表格之间也要整齐排列”时，不能只让每个表格按自身内容自适应。AppKit 中 `NSStackView`、`NSScrollView` 和表格分区如果混用 `greaterThanOrEqualToConstant` 与自适应宽度，会导致上下表格边缘看起来不齐。修复方式是给页头、分区、按钮行、提示条、表格滚动区使用同一套固定内容宽度，分区内部再用统一 inset 计算正文宽度；当多个表格上下排列导致默认窗口高度不足时，页面外层使用顶部起排的纵向滚动视图，而不是压缩表格高度。

### 表格方向键导航要保存正在编辑的 field editor 文本

用户希望像电子表格一样用上下左右方向键切换输入位置。AppKit 的 `NSTextField` 编辑中内容可能还在共享 field editor 里，方向键处理时不能只读 `stringValue`，否则刚输入的分数或题型内容可能在切换单元格时丢失。正确做法是用自定义 `NSTextField` 接管方向键，先从 `currentEditor()?.string` 读取当前编辑文本并写回模型，再跳到下一个可编辑单元格；成绩表中还要跳过期末成绩、总评成绩和题型总分等自动计算列。

进一步验证后发现，仅重写 `NSTextField.keyDown` 不足以覆盖表格编辑态方向键。AppKit 的表格单元格进入编辑后，方向键命令通常由共享的 field editor 通过 `NSTextFieldDelegate.control(_:textView:doCommandBy:)` 下发。因此方向键导航必须同时处理 `moveUp:`、`moveDown:`、`moveLeft:`、`moveRight:`、`insertTab:` 和 `insertBacktab:`，并在移动后主动 `makeFirstResponder` 到目标单元格的输入框。

此类修复不能只靠编译通过。应保留小型导航自检：模拟成绩录入表从 `平时成绩` 按右方向键，确认它跳过 `期末成绩`、`总评成绩` 和题型总分等计算列，进入 `Q1`，并确认移动前输入值已经写回模型。

用户继续反馈“方向键切换后表格定位消失”时，根因是方向键处理过程中仍触发了编辑结束后的整表刷新或过早抢焦点，目标单元格视图会被 AppKit 销毁。修复方向是：方向键移动只保存当前单元格，不刷新或重载成绩表；先让当前 field editor 结束，再在下一轮主循环进入目标单元格输入框；移动流程结束后再释放导航标记。

基本设置页的课程、班级、学期、人数、权重和输出目录不是 `NSTableView` 单元格，不能复用带表格定位标识的单元格导航。应给这些字段单独使用表单导航输入框，通过同一个 `control(_:textView:doCommandBy:)` field editor 命令入口处理 `moveUp:`、`moveDown:`、`moveLeft:`、`moveRight:`、`insertTab:` 和 `insertBacktab:`；移动前同样必须保存 field editor 当前文本，移动后只给目标输入框焦点和插入光标，不整框选中，保持 macOS 输入体验。

### 可分享安装包不能依赖开发机环境

用户要求“发给别人也能安装运行”时，不能把本机 `.venv` 直接复制进 App 就算完成。macOS venv 里的 `bin/python3` 可能只是指向 `/Library/Developer/CommandLineTools/usr/bin/python3` 的符号链接，发给没有 Command Line Tools 的电脑会失败。更稳的做法是把 Excel/Word 后端做成可执行后端运行时，并由原生前端优先调用该后端；若使用 PyInstaller，`--onefile` 在受限 macOS 环境可能触发系统信号量权限错误，放进 `.app` 时优先使用 `--onedir`。Windows 版也必须打包当前入口，不能继续打包旧的 `web_app.py` 或旧 Tk 简化入口；Windows 可分享版应在 Windows 11 上用 PyInstaller 生成自包含目录，再用 Inno Setup 生成安装包，同时保留便携 zip 作为无管理员权限时的交付物。

### 学生成绩同步必须按题号定位而不是按固定列号

用户强调“输入的各个题目成绩和学生信息不要随着同步或者系统自动操作弄乱，弄错”后，确认旧实现中 `Q1` 固定第 17 列、固定 10 个题型槽位的假设会在新增题型后读写错位。正确做法是由 `成绩录入` 第 4 行标题公式或计算后文本识别 `Q1...Qn` 对应列，生成、导入和 Word 报告读取都使用同一个列定位函数；如果题号缺失或重复，应停止同步而不是猜测。App 写回前还要校验题型、题目数量、学生身份、重复学号和每行成绩数量，避免错误工作簿覆盖当前界面数据。

### 每门课应生成独立课程流程文件夹并记录到 App

用户要求不同课程生成一套流程文件并能后期继续修改时，不能只输出散落的 Excel/Word。更稳的结构是每门课一个课程文件夹，固定包含 `课程配置.json`、`课程流程记录.json`、Excel 成绩统计表和 Word 达成度报告；App 本地维护 `Application Support/学生一体化成绩系统/课程记录索引.json`，生成成功后记录最近课程，后续通过选择 `课程配置.json` 恢复课程设置、学生成绩和题组关系。这样 App、Excel 和 Word 都有可追踪的数据源。

### 成绩表固定列调整必须集中定义

用户要求在学号前加入“序号”列时，不能只改 App 表格或 Excel 表头。成绩录入固定列会影响 Excel 公式、数据分析引用、后端写入、Excel 导入、Word 报告读取和剪贴板粘贴。应在 `workbook_layout.py` 中集中定义序号、学号、姓名、性别、平时分、期末分、总评分和题型总分起始列，所有模块引用同一套常量；粘贴带表头数据时还要识别并跳过 `序号`，避免把序号误写成学号。

### AppKit 页面滚动页不要把内容栈拉满视口高度

用户指出“总标题与内容大小分布不协调”时，根因可能不是字体本身，而是外层滚动页把 document 或 NSStackView 拉到视口高度，导致 section card 被分配多余高度。页面滚动容器应填满标签页，但内容栈只按自身内容高度布局，并给页头、分区卡片、表单行设置垂直 hugging/compression resistance；这样每个标签页都能滚动，同时卡片不会出现大面积空白。

### macOS 打包验签要区分 App 内容和 FinderInfo 元数据

本项目的 `.app` 内容签名和分享 zip 解压后的 App 可以通过 `codesign --verify --deep --strict`，但 Finder/LaunchServices 或 `hdiutil` 失败路径可能给 `.app` 根目录重新写入空的 `com.apple.FinderInfo`，使裸目录再次严格验签失败。打包脚本应在最终复制、压缩和尝试 dmg 后再次清理根目录 FinderInfo；验收时优先验证分享 zip 解压后的 App、桌面 App 实际启动窗口和内置后端读写能力，不要把可清理的 Finder 元数据误判为业务代码失败。

### 桌面实际 App 和 release App 必须逐一验明

用户反馈“桌面上的 App 没有新按钮”时，不能只看源码或 `release/mac`。本项目经常同时存在 `/Users/osmant/Desktop/学生一体化成绩系统.app`、`release/mac/学生一体化成绩系统.app`、旧备份 App 和安装镜像。验收时必须对用户实际双击的桌面 App 运行 `strings` 或 `shasum`，确认它包含新按钮文本或新逻辑标记；替换时先 `pkill -x GradeSystem`，备份旧桌面 App，再用 `ditto --norsrc --noextattr --noqtn` 复制 release App，最后递归清理 FinderInfo 并重新签名。

### 成绩录入必须有独立自动保存草稿

用户实际录入成绩时，不应要求先生成 Excel 或 Word 才保存。正式课程文件夹适合归档和共享，但日常输入需要本地自动草稿：macOS 写入 `~/Library/Application Support/学生一体化成绩系统/自动保存草稿.json`，Windows 写入 `%APPDATA%\学生一体化成绩系统\自动保存草稿.json`。自动保存应覆盖基本设置、题型、知识点、课程目标、学生信息、粘贴成绩、Excel 导入和表格单元格编辑；退出前要结束当前 field editor 并强制写一次。草稿保存应保留半输入学生行，正式 Excel/Word 生成仍只使用有效学生行。

### 多科目处理不能共用单一草稿

用户需要在多门课之间随时切换录入时，单个 `自动保存草稿.json` 会互相覆盖。正确结构是一个科目草稿索引加每科目一个草稿文件：macOS 使用 `Application Support/学生一体化成绩系统/科目草稿索引.json` 和 `科目草稿/`，Windows 使用 `%APPDATA%` 下同名结构。UI 顶部应常驻“当前科目”选择栏，提供新建科目、保存当前科目和科目下拉切换；切换前必须结束当前编辑器并保存当前科目，切换后恢复该科目的基本设置、题型、知识点、课程目标和学生成绩。旧单一草稿需要迁移为默认科目，避免升级后用户已有录入丢失。

### Windows 分享包要明确区分构建包和最终安装包

在 macOS 上不能可靠地直接生成 Windows 11 的 `.exe` 或 Inno Setup 安装包。Mac 端可交付的是“Windows11 打包版”完整构建包，里面包含 `windows_app.py`、后端脚本、`scripts\build_windows_exe.bat`、`scripts\windows_installer.iss`、说明文档和 Windows 图标，但必须排除 macOS `.venv`、build 缓存和 macOS release 产物。验收时先在 Mac 上运行 `windows_app.py --self-test` 和解压包自检，真正的 `学生一体化成绩系统_Setup.exe` 必须在 Windows 11 电脑上运行打包脚本生成；如果安装了 Inno Setup 才会生成安装器，否则至少生成便携 zip。

### Windows Setup 生成不能只依赖 Inno Setup

2026-06-26 用户按 Windows 打包流程操作后仍未生成 `Setup.exe`，说明“检测到 Inno Setup 才生成安装器”的流程对非开发电脑不够稳。Windows 打包主路径应先用 PyInstaller 生成应用目录，再用一个自定义 `windows_setup_launcher.py` 通过 PyInstaller `--onefile --add-data` 打成 `学生一体化成绩系统_Setup.exe`，由这个 Setup 复制应用到 `%LOCALAPPDATA%\Programs\学生一体化成绩系统` 并创建桌面、开始菜单和卸载快捷方式。Inno Setup 和 IExpress 只能作为备用路径，不应作为普通教师生成安装包的前置条件。打包脚本还应写出 `build\windows_setup_build.log`，这样用户反馈“没有生成 Setup”时可以直接定位失败在 Python、依赖、PyInstaller、主程序打包还是安装器打包阶段。

### Windows 最终安装包应由 Windows runner 生成

2026-06-26 用户再次确认 Windows 版本“完全没办法安装”，说明让用户或普通 Windows 电脑执行源码构建脚本仍然不符合“分享后直接安装”的目标。桌面上的 `学生一体化成绩系统_Windows11一键安装包生成版` 只有源码和脚本，不是最终安装包。更稳的发布链应使用 GitHub Actions `windows-2022` runner 或一台受控 Windows 11 构建机生成 `学生一体化成绩系统_Setup.exe` 和便携 zip，再把构建完成的产物发给普通用户。普通用户不能被要求安装 Python、PyInstaller、Inno Setup 或运行构建脚本。

## 可持续复用方法

隐藏辅助列、短可见公式、备份后修复、按真实 workbook 路径验证、一键生成前后用 openpyxl 回读关键单元格和报告达成度结果，打包后用系统打开命令验证应用能被桌面环境识别。

### 2026-07-12 - 成绩录入升级必须先保护用户草稿再替换桌面 App

用户的真实课程数据位于 `~/Library/Application Support/学生一体化成绩系统/`，桌面 `.app` 升级前必须做项目内带时间戳的只读副本，并用哈希清单确认源文件前后完全一致。批量学生信息导入不能直接替换 `students`：应先解析 Excel 制表符数据、按学号生成“匹配更新/新增/跳过”预览、拒绝重复或缺失学号，并在确认后优先占用预留空行，保留既有学生的平时分和逐题得分。Excel 公式应通过独立工作簿加表格计算引擎验证；App 回读只接受身份、平时分和 `Q1...Qn` 原始列，同步前保留草稿快照。macOS 打包如果因 FinderInfo 导致最终严格验签失败，应对无扩展属性副本重新签名后验收；最终必须验证桌面实际 App 的可见窗口和内置后端导入能力，而不能只看源码或 release 目录。

### 2026-07-12 - 完整 Word 报告预览不能以摘要 PDF 替代

课程目标达成度报告的核心是完整 Word 版的表格、课程目标映射、总体达成度和附表；只把页面摘要写入单页 PDF 会造成预览内容不完整。macOS 原生 App 应先生成正式 `.docx`，再使用 `QuickLookUI.QLPreviewView` 放入独立、可关闭的普通窗口显示完整文档。不要用未处理关闭回调的 `beginSheet` 承载报告预览，否则教师关闭窗口后可能无法回到正常操作流程。

### 2026-07-12 - 成绩统计预览应是可筛选的正式报告

成绩统计页面中的文字摘要和单张正态曲线只能用于页面快速核对，不能代替正式统计报告。教师需要先勾选统计项目，再生成多页固定版式 PDF；每个选中项目都应有统计表和对应图表，单题或分组较多时自动分页。PDF 预览应使用独立、可关闭窗口，不要再用 `beginSheet`，以免与主窗口的输入和保存操作相互阻塞。

### 2026-07-12 - 达成度报告附表必须保留逐题原始成绩

课程目标达成度报告中的原始成绩统计不能只保留平时、期末和总评汇总分，否则无法追溯课程目标对应题组的学生真实得分。附表应先列出学生身份和汇总成绩，再以横向表格按固定题号组输出 `Q1...Qn` 逐题得分；题目很多时自动续表，并在每张续表重复序号、学号和姓名以保持可读性。

当教师需要逐题成绩与汇总成绩直接横向对照时，不应把汇总表与逐题表拆开。每个题号分组的横向表应同时显示平时成绩、期末成绩、总评成绩和该分组的小题原始得分；对该明细表单独缩小字号，题目续表也重复所有汇总成绩列。

## 后续记录规则

- 本项目后续出现的新问题、新分歧、新修复方法，应继续追加到本文件。
- 如果经验对多个项目有效，再同步追加到全局复利与踩坑日志。
