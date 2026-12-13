# 学生一体化成绩系统 · 同事审核版 v2.3.2

请在本仓库 Releases 的 v2.3.2 下载与电脑匹配的 ZIP，解压后阅读安装说明。Windows 版适用于 64 位 Windows 10/11，Mac 版适用于运行 macOS 14 或以上版本的 Apple 芯片和 Intel 电脑。两个平台均可离线录入，无需另装 Python。

审核版使用独立的本机草稿目录。首次安装不附带学生名单、成绩、课程档案或导出记录。再次安装会保留本机此前录入的审核数据。请用模拟名单试用，不要把可识别学生的信息上传至公开仓库。

## 审核重点

1. 设置课程、班级、平时和期末权重。各题可分别设置满分。
2. 在成绩录入页调整窗口，勾选“仅看录入列”。录入平时分和各小题后，等自动保存完成再重开。
3. 在统计页勾选项目，翻阅预览后再保存 PDF。试留一道题空白，核对参与统计的人数。零分需明确填写 0。
4. 分别保存独立成绩单、完整 Excel 工作簿和 Word 达成度报告。知识点与目标题组的期末得分率和综合达成度分开计算。

5. 在“基本设置”里填写第一班名称。点一次“新增教学班”就增加一行，输入新班名，再点一次可建第三班。在表中选中一行后改名，班数保持不变。

只有空班可以删除。预留空行不计作数据。学生信息、重修标记、平时成绩、小题得分（含 0 分）或单班分析意见都会锁定删除。每门课至少保留一个班。删除空班或整门课都需确认，系统会先备份整门课。

各班共用试卷、目标和权重，在“成绩录入”选择分班或合班录入。合班导入新学生时请带班级、学号和姓名列。已有学生可用唯一学号匹配。回到“基本设置”可看各班录入进度。在窗口上方独立选择“当前班”或“全部合并”后输出。修读性质可选正常或重修。成绩单保留全部学生。统计 PDF 默认不含重修，可另选口径。完整 Excel 的统计主表和达成度报告不计重修，工作簿另表保存重修成绩。合并时按学生汇总，空白预留行不计入人数，正式导出前检查重复学号和缺分。合并工作簿仅供审核，不能同步回单班。

## 构建与验证

Windows 使用 GitHub Actions 的 Windows review build，安装器按当前用户安装。Mac 使用原生 AppKit，编译时启用 REVIEW_BUILD。两端共用统计、工作簿、成绩单和达成度报告模块。脚本 scripts/review_parity.py 在临时目录生成模拟成绩，校验成绩回读并输出文件内容摘要，不使用实际课程记录。

统计 PDF 使用 Noto Sans SC 的常规字重静态实例 Review Sans，随包提供 SIL Open Font License，见 assets/ReviewSans-OFL.txt。字体源自 https://github.com/google/fonts/tree/main/ofl/notosanssc 。

在 Mac 上打包时，先用带有双架构扩展模块的 Python 环境，在独立目录下用 PyInstaller 生成 backend_cli，再运行 scripts/build_mac_review.sh。构建前设置 V 指向空的临时目录。二进制依赖需同时包含 arm64 和 x86_64，单架构 Pillow 不能直接用于 universal2 打包。

```bash
python3 -m PyInstaller --console --onedir --target-arch universal2 --name backend_cli \
  --distpath "$V/runtime" --workpath "$V/work" --specpath "$V/spec" \
  --collect-all openpyxl --collect-all docx --collect-all lxml --collect-data reportlab \
  --add-data "$PWD/assets/ReviewSans.ttf:assets" --add-data "$PWD/assets/ReviewSans-OFL.txt:assets" \
  --exclude-module tkinter --exclude-module fontTools --exclude-module pypdfium2 backend_cli.py
bash scripts/build_mac_review.sh
```

Windows 安装、启动及输出测试在 GitHub 的 Windows Server 2022 x64 环境运行。安装包未使用商业发布者证书签名，Mac 安装包未做 Apple 公证。请在符合单位设备管理要求的电脑上试用。
