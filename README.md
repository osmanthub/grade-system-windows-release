# 学生一体化成绩系统 · 同事审核版 v2.2.4

请在本仓库 Releases 的 v2.2.4 下载与电脑匹配的 ZIP，解压后阅读安装说明。Windows 版适用于 64 位 Windows 10/11，Mac 版适用于 Apple 芯片和 Intel。两个平台均可离线录入，无需另装 Python。

审核版使用独立的本机草稿目录。首次安装不附带学生名单、成绩、课程档案或导出记录。再次安装会保留本机此前录入的审核数据。请用模拟名单试用，不要把可识别学生的信息上传至公开仓库。

## 审核重点

1. 设置课程、班级、平时和期末权重。各题可分别设置满分。
2. 在成绩录入页调整窗口，勾选“仅看录入列”。录入平时分和各小题后，等自动保存完成再重开。
3. 在统计页勾选项目，翻阅预览后再保存 PDF。试留一道题空白，核对参与统计的人数。零分需明确填写 0。
4. 分别保存独立成绩单、完整 Excel 工作簿和 Word 达成度报告。知识点与目标题组的期末得分率和综合达成度分开计算。

## 构建与验证

Windows 使用 GitHub Actions 的 Windows review build，安装器按当前用户安装。Mac 使用原生 AppKit，编译时启用 REVIEW_BUILD。两端共用统计、工作簿、成绩单和达成度报告模块。脚本 scripts/review_parity.py 在临时目录生成模拟成绩，校验成绩回读并输出文件内容摘要，不使用实际课程记录。

统计 PDF 使用 Noto Sans SC 的常规字重静态实例 Review Sans，随包提供 SIL Open Font License，见 assets/ReviewSans-OFL.txt。字体源自 https://github.com/google/fonts/tree/main/ofl/notosanssc 。
