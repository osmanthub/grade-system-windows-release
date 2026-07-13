import AppKit
import Foundation
import PDFKit
import QuickLookUI
import UniformTypeIdentifiers

enum ScoreEntryScale: String {
    case compact
    case standard
    case enlarged

    var rowHeight: CGFloat { self == .compact ? 28 : self == .standard ? 34 : 48 }
    var questionColumnWidth: CGFloat { self == .compact ? 70 : self == .standard ? 82 : 118 }
    var inputFontSize: CGFloat { self == .compact ? 12 : self == .standard ? 13 : 16 }
    var tableHeight: CGFloat { self == .compact ? 520 : self == .standard ? 680 : 860 }
}

enum PDFPreviewKind {
    case statistics

    var fileSuffix: String { "成绩统计报告预览" }

    var title: String { "成绩统计报告 PDF 预览" }
}

struct QuestionType {
    var name: String
    var count: Int
    var points: String
}

struct GroupItem {
    var name: String
    var questionIds: String
}

struct StudentRow {
    var studentId: String
    var name: String
    var gender: String
    var usual: String
    var scores: [String]
}

struct GradeChartBar {
    let label: String
    let value: Double
    let caption: String
    let color: NSColor
}

struct GradeChartSeries {
    let title: String
    let bars: [GradeChartBar]
    let maxValue: Double
    let unit: String
}

struct NormalDistributionPreview {
    let scores: [Double]
    let mean: Double
    let standardDeviation: Double
    let paperTotal: Double
}

enum StatisticsReportSection: String, CaseIterable, Hashable {
    case overview
    case distribution
    case gender
    case questionType
    case question
    case knowledge
    case target

    var label: String {
        switch self {
        case .overview: return "总体成绩统计"
        case .distribution: return "成绩分布与正态曲线"
        case .gender: return "男女生成绩统计"
        case .questionType: return "题型成绩统计"
        case .question: return "每道题得分率统计"
        case .knowledge: return "知识点达成统计"
        case .target: return "课程目标达成统计"
        }
    }
}

struct StatisticsReportRow {
    let label: String
    let value: String
}

struct StatisticsReportPage {
    let section: StatisticsReportSection
    let sectionTitle: String
    let rows: [StatisticsReportRow]
    let chartSeries: [GradeChartSeries]
    let normalDistribution: NormalDistributionPreview?
}

final class StatisticsReportPageView: NSView {
    let page: StatisticsReportPage
    let courseLine: String
    let pageNumber: Int
    let chartView = GradeChartPreviewView(frame: .zero)

    init(page: StatisticsReportPage, courseLine: String, pageNumber: Int) {
        self.page = page
        self.courseLine = courseLine
        self.pageNumber = pageNumber
        super.init(frame: NSRect(x: 0, y: 0, width: 595, height: 842))
        wantsLayer = true
        chartView.frame = NSRect(x: 52, y: 326, width: 491, height: 446)
        chartView.series = page.chartSeries
        chartView.normalDistribution = page.normalDistribution
        chartView.autoresizingMask = [.width]
        addSubview(chartView)
    }

    required init?(coder: NSCoder) {
        nil
    }

    override var isFlipped: Bool { true }

    override func draw(_ dirtyRect: NSRect) {
        super.draw(dirtyRect)
        NSColor.white.setFill()
        bounds.fill()

        let titleAttributes: [NSAttributedString.Key: Any] = [
            .font: NSFont.systemFont(ofSize: 19, weight: .semibold),
            .foregroundColor: NSColor.black
        ]
        let headingAttributes: [NSAttributedString.Key: Any] = [
            .font: NSFont.systemFont(ofSize: 15, weight: .semibold),
            .foregroundColor: NSColor.black
        ]
        let bodyAttributes: [NSAttributedString.Key: Any] = [
            .font: NSFont.systemFont(ofSize: 10.5),
            .foregroundColor: NSColor.black
        ]
        let captionAttributes: [NSAttributedString.Key: Any] = [
            .font: NSFont.systemFont(ofSize: 9),
            .foregroundColor: NSColor.darkGray
        ]

        "学生成绩统计报告".draw(in: NSRect(x: 52, y: 42, width: 491, height: 28), withAttributes: titleAttributes)
        courseLine.draw(in: NSRect(x: 52, y: 76, width: 491, height: 18), withAttributes: bodyAttributes)
        page.sectionTitle.draw(in: NSRect(x: 52, y: 116, width: 491, height: 24), withAttributes: headingAttributes)
        drawStatisticsTable(with: bodyAttributes)
        "自动生成时间：\(DateFormatter.localizedString(from: Date(), dateStyle: .medium, timeStyle: .short))    第 \(pageNumber) 页".draw(
            in: NSRect(x: 52, y: 800, width: 491, height: 16),
            withAttributes: captionAttributes
        )
    }

    private func drawStatisticsTable(with attributes: [NSAttributedString.Key: Any]) {
        let columns = 2
        let rowsPerColumn = max(1, Int(ceil(Double(page.rows.count) / Double(columns))))
        let cellWidth: CGFloat = 245.5
        let rowHeight: CGFloat = 23
        for (index, item) in page.rows.enumerated() {
            let column = index / rowsPerColumn
            let row = index % rowsPerColumn
            let rect = NSRect(x: 52 + CGFloat(column) * cellWidth, y: 150 + CGFloat(row) * rowHeight, width: cellWidth, height: rowHeight)
            NSColor(calibratedWhite: 0.9, alpha: 1).setStroke()
            NSBezierPath(rect: rect).stroke()
            item.label.draw(in: NSRect(x: rect.minX + 6, y: rect.minY + 4, width: rect.width * 0.58, height: 15), withAttributes: attributes)
            item.value.draw(in: NSRect(x: rect.minX + rect.width * 0.6, y: rect.minY + 4, width: rect.width * 0.36, height: 15), withAttributes: attributes)
        }
    }
}

struct CourseRecord {
    let courseName: String
    let className: String
    let term: String
    let courseDir: String
    let configPath: String
    let xlsxPath: String
    let docxPath: String
    let updatedAt: String
}

struct SubjectDraftRecord {
    let id: String
    let name: String
    let updatedAt: String
}

struct ClipboardColumnMapping {
    var studentId: Int?
    var name: Int?
    var gender: Int?
    var usual: Int?
    var questions: [Int?]

    static func simple(questionCount: Int) -> ClipboardColumnMapping {
        simple(questionCount: questionCount, hasLeadingIndex: false)
    }

    static func simple(questionCount: Int, hasLeadingIndex: Bool) -> ClipboardColumnMapping {
        let base = hasLeadingIndex ? 1 : 0
        return ClipboardColumnMapping(
            studentId: base,
            name: base + 1,
            gender: base + 2,
            usual: base + 3,
            questions: (0..<questionCount).map { base + 4 + $0 }
        )
    }
}

final class FlippedDocumentView: NSView {
    override var isFlipped: Bool { true }
}

final class NavigableTableTextField: NSTextField {
    weak var navigationDelegate: TableKeyboardNavigationDelegate?

    override func keyDown(with event: NSEvent) {
        guard event.modifierFlags.intersection([.command, .option, .control]).isEmpty else {
            super.keyDown(with: event)
            return
        }

        let key = event.specialKey
        let direction: TableNavigationDirection?
        switch key {
        case .upArrow:
            direction = .up
        case .downArrow:
            direction = .down
        case .leftArrow:
            direction = .left
        case .rightArrow:
            direction = .right
        case .tab:
            direction = event.modifierFlags.contains(.shift) ? .left : .right
        default:
            direction = nil
        }

        if let direction, navigationDelegate?.tableTextField(self, move: direction) == true {
            return
        }
        super.keyDown(with: event)
    }
}

final class NavigableFormTextField: NSTextField {
    weak var navigationDelegate: FormKeyboardNavigationDelegate?

    override func keyDown(with event: NSEvent) {
        guard event.modifierFlags.intersection([.command, .option, .control]).isEmpty else {
            super.keyDown(with: event)
            return
        }

        let direction: TableNavigationDirection?
        switch event.specialKey {
        case .upArrow:
            direction = .up
        case .downArrow:
            direction = .down
        case .leftArrow:
            direction = .left
        case .rightArrow:
            direction = .right
        case .tab:
            direction = event.modifierFlags.contains(.shift) ? .left : .right
        default:
            direction = nil
        }

        if let direction, navigationDelegate?.formTextField(self, move: direction, currentText: currentEditor()?.string) == true {
            return
        }
        super.keyDown(with: event)
    }
}

enum TableNavigationDirection {
    case up
    case down
    case left
    case right
}

protocol TableKeyboardNavigationDelegate: AnyObject {
    func tableTextField(_ field: NavigableTableTextField, move direction: TableNavigationDirection) -> Bool
}

protocol FormKeyboardNavigationDelegate: AnyObject {
    func formTextField(_ field: NavigableFormTextField, move direction: TableNavigationDirection, currentText: String?) -> Bool
}

final class GradeChartPreviewView: NSView {
    var series: [GradeChartSeries] = [] {
        didSet { needsDisplay = true }
    }
    var normalDistribution: NormalDistributionPreview? {
        didSet { needsDisplay = true }
    }

    override var isFlipped: Bool { true }

    override func draw(_ dirtyRect: NSRect) {
        super.draw(dirtyRect)
        NSColor.controlBackgroundColor.setFill()
        dirtyRect.fill()

        if let normalDistribution {
            drawNormalDistribution(normalDistribution)
            return
        }

        guard !series.isEmpty, series.contains(where: { !$0.bars.isEmpty }) else {
            drawEmptyState()
            return
        }

        let sectionGap: CGFloat = 18
        let content = bounds.insetBy(dx: 18, dy: 16)
        let sectionHeight = max(88, (content.height - sectionGap * CGFloat(max(series.count - 1, 0))) / CGFloat(max(series.count, 1)))
        var y = content.minY

        for chart in series {
            drawSeries(chart, rect: NSRect(x: content.minX, y: y, width: content.width, height: sectionHeight))
            y += sectionHeight + sectionGap
        }
    }

    private func drawEmptyState() {
        let text = "录入学生成绩后显示统计图预览"
        let attributes: [NSAttributedString.Key: Any] = [
            .font: NSFont.systemFont(ofSize: 13),
            .foregroundColor: NSColor.secondaryLabelColor
        ]
        let size = text.size(withAttributes: attributes)
        text.draw(at: NSPoint(x: (bounds.width - size.width) / 2, y: (bounds.height - size.height) / 2), withAttributes: attributes)
    }

    private func drawSeries(_ chart: GradeChartSeries, rect: NSRect) {
        let titleAttributes: [NSAttributedString.Key: Any] = [
            .font: NSFont.systemFont(ofSize: 13, weight: .semibold),
            .foregroundColor: NSColor.labelColor
        ]
        chart.title.draw(at: NSPoint(x: rect.minX, y: rect.minY), withAttributes: titleAttributes)

        guard !chart.bars.isEmpty else { return }
        let labelWidth: CGFloat = 86
        let valueWidth: CGFloat = 96
        let rowHeight: CGFloat = min(22, max(16, (rect.height - 26) / CGFloat(chart.bars.count)))
        let trackHeight: CGFloat = 8
        let maxValue = max(chart.maxValue, chart.bars.map(\.value).max() ?? 1, 1)
        var y = rect.minY + 26

        for bar in chart.bars {
            let labelAttributes: [NSAttributedString.Key: Any] = [
                .font: NSFont.systemFont(ofSize: 12),
                .foregroundColor: NSColor.secondaryLabelColor
            ]
            bar.label.draw(in: NSRect(x: rect.minX, y: y - 2, width: labelWidth - 10, height: rowHeight), withAttributes: labelAttributes)

            let trackRect = NSRect(
                x: rect.minX + labelWidth,
                y: y + (rowHeight - trackHeight) / 2,
                width: max(20, rect.width - labelWidth - valueWidth),
                height: trackHeight
            )
            let trackPath = NSBezierPath(roundedRect: trackRect, xRadius: 4, yRadius: 4)
            NSColor.separatorColor.withAlphaComponent(0.22).setFill()
            trackPath.fill()

            let width = trackRect.width * CGFloat(min(max(bar.value / maxValue, 0), 1))
            if width > 0 {
                let barRect = NSRect(x: trackRect.minX, y: trackRect.minY, width: max(width, 3), height: trackRect.height)
                let barPath = NSBezierPath(roundedRect: barRect, xRadius: 4, yRadius: 4)
                bar.color.setFill()
                barPath.fill()
            }

            let valueText = bar.caption.isEmpty ? "\(String(format: "%.1f", bar.value))\(chart.unit)" : bar.caption
            let valueAttributes: [NSAttributedString.Key: Any] = [
                .font: NSFont.monospacedDigitSystemFont(ofSize: 12, weight: .regular),
                .foregroundColor: NSColor.labelColor
            ]
            valueText.draw(in: NSRect(x: trackRect.maxX + 10, y: y - 2, width: valueWidth - 10, height: rowHeight), withAttributes: valueAttributes)
            y += rowHeight
        }
    }

    private func drawNormalDistribution(_ chart: NormalDistributionPreview) {
        let content = bounds.insetBy(dx: 26, dy: 22)
        let title = "期末成绩分布与正态曲线"
        let subtitle = "均值 \(chart.mean.clean)，标准差 \(chart.standardDeviation.clean)，样本 \(chart.scores.count) 人"
        let titleAttributes: [NSAttributedString.Key: Any] = [
            .font: NSFont.systemFont(ofSize: 13, weight: .semibold),
            .foregroundColor: NSColor.labelColor
        ]
        let subtitleAttributes: [NSAttributedString.Key: Any] = [
            .font: NSFont.systemFont(ofSize: 12),
            .foregroundColor: NSColor.secondaryLabelColor
        ]
        title.draw(at: NSPoint(x: content.minX, y: content.minY), withAttributes: titleAttributes)
        subtitle.draw(at: NSPoint(x: content.minX, y: content.minY + 20), withAttributes: subtitleAttributes)

        let plot = NSRect(x: content.minX + 16, y: content.minY + 52, width: content.width - 28, height: content.height - 82)
        guard chart.paperTotal > 0, plot.width > 100, plot.height > 60 else { return }

        let bands = histogramBands(scores: chart.scores, paperTotal: chart.paperTotal)
        let maxCount = max(bands.map(\.count).max() ?? 1, 1)
        let axisColor = NSColor.separatorColor.withAlphaComponent(0.65)
        axisColor.setStroke()
        let axis = NSBezierPath()
        axis.move(to: NSPoint(x: plot.minX, y: plot.maxY))
        axis.line(to: NSPoint(x: plot.maxX, y: plot.maxY))
        axis.move(to: NSPoint(x: plot.minX, y: plot.minY))
        axis.line(to: NSPoint(x: plot.minX, y: plot.maxY))
        axis.lineWidth = 1
        axis.stroke()

        let barGap: CGFloat = 7
        let barWidth = max(12, (plot.width - barGap * CGFloat(max(bands.count - 1, 0))) / CGFloat(max(bands.count, 1)))
        for (index, band) in bands.enumerated() {
            let x = plot.minX + CGFloat(index) * (barWidth + barGap)
            let height = plot.height * CGFloat(Double(band.count) / Double(maxCount)) * 0.78
            let rect = NSRect(x: x, y: plot.maxY - height, width: barWidth, height: height)
            NSColor.systemBlue.withAlphaComponent(0.42).setFill()
            NSBezierPath(roundedRect: rect, xRadius: 3, yRadius: 3).fill()

            let labelAttributes: [NSAttributedString.Key: Any] = [
                .font: NSFont.systemFont(ofSize: 10),
                .foregroundColor: NSColor.secondaryLabelColor
            ]
            band.label.draw(in: NSRect(x: x - 4, y: plot.maxY + 6, width: barWidth + 8, height: 14), withAttributes: labelAttributes)
            "\(band.count)".draw(in: NSRect(x: x, y: rect.minY - 16, width: barWidth, height: 12), withAttributes: labelAttributes)
        }

        if chart.scores.count >= 2, chart.standardDeviation > 0 {
            let curve = NSBezierPath()
            let startX = max(0, chart.mean - 3 * chart.standardDeviation)
            let endX = min(chart.paperTotal, chart.mean + 3 * chart.standardDeviation)
            let peak = normalDensity(chart.mean, mean: chart.mean, sd: chart.standardDeviation)
            let steps = 96
            for step in 0...steps {
                let score = startX + (endX - startX) * Double(step) / Double(steps)
                let density = normalDensity(score, mean: chart.mean, sd: chart.standardDeviation)
                let x = plot.minX + CGFloat(score / chart.paperTotal) * plot.width
                let y = plot.maxY - CGFloat(density / peak) * plot.height * 0.9
                if step == 0 { curve.move(to: NSPoint(x: x, y: y)) } else { curve.line(to: NSPoint(x: x, y: y)) }
            }
            NSColor.systemRed.withAlphaComponent(0.82).setStroke()
            curve.lineWidth = 2
            curve.stroke()
        }
    }

    private func histogramBands(scores: [Double], paperTotal: Double) -> [(label: String, count: Int)] {
        let step = paperTotal <= 60 ? 10.0 : 20.0
        var bands: [(String, Int)] = []
        var start = 0.0
        while start < paperTotal {
            let end = min(start + step, paperTotal)
            let count = scores.filter { $0 >= start && (end == paperTotal ? $0 <= end : $0 < end) }.count
            bands.append(("\(Int(start))-\(Int(end))", count))
            start = end
        }
        return bands
    }

    private func normalDensity(_ x: Double, mean: Double, sd: Double) -> Double {
        let z = (x - mean) / sd
        return exp(-0.5 * z * z) / (sd * sqrt(2 * Double.pi))
    }
}

enum AppTheme {
    static let pageBackground = NSColor(calibratedRed: 0.965, green: 0.968, blue: 0.973, alpha: 1.0)
    static let panelBackground = NSColor(calibratedRed: 0.992, green: 0.993, blue: 0.996, alpha: 1.0)
    static let groupedBackground = NSColor(calibratedRed: 0.948, green: 0.954, blue: 0.963, alpha: 1.0)
    static let inputBackground = NSColor(calibratedRed: 0.999, green: 0.999, blue: 1.0, alpha: 1.0)
    static let calculatedBackground = NSColor(calibratedRed: 0.942, green: 0.947, blue: 0.955, alpha: 1.0)
    static let border = NSColor(calibratedRed: 0.81, green: 0.835, blue: 0.868, alpha: 1.0)
    static let subtleBorder = NSColor(calibratedRed: 0.86, green: 0.88, blue: 0.905, alpha: 1.0)
    static let accent = NSColor.controlAccentColor
    static let softAccent = NSColor.controlAccentColor.withAlphaComponent(0.12)
}

final class MainWindowController: NSWindowController, NSTableViewDataSource, NSTableViewDelegate, TableKeyboardNavigationDelegate, FormKeyboardNavigationDelegate {
    let contentWidth: CGFloat = 1080
    let sectionInset: CGFloat = 12
    var sectionBodyWidth: CGFloat { contentWidth - sectionInset * 2 }
    let courseField = NavigableFormTextField(string: "高等几何")
    let classField = NavigableFormTextField(string: "2026级数学师范1班")
    let termField = NavigableFormTextField(string: "2025-2026学年第2学期")
    let studentCountField = NavigableFormTextField(string: "60")
    let usualWeightField = NavigableFormTextField(string: "0.30")
    let finalWeightField = NavigableFormTextField(string: "0.70")
    let outputField = NavigableFormTextField(string: "\(NSHomeDirectory())/Documents/学生课业成绩分析输出")
    let gradeSummaryText = NSTextView()
    let attainmentSummaryText = NSTextView()
    let questionTotalLabel = NSTextField(wrappingLabelWithString: "")
    let courseArchiveLabel = NSTextField(wrappingLabelWithString: "尚未生成课程流程文件。")
    let chartPreviewView = GradeChartPreviewView(frame: NSRect(x: 0, y: 0, width: 1040, height: 310))

    var questionTypes: [QuestionType] = [
        QuestionType(name: "选择题", count: 10, points: "2"),
        QuestionType(name: "填空题", count: 5, points: "4"),
        QuestionType(name: "计算题", count: 4, points: "10"),
        QuestionType(name: "证明题", count: 2, points: "10")
    ]
    var knowledgeItems: [GroupItem] = [
        GroupItem(name: "基础概念", questionIds: "Q1,Q2,Q3,Q11"),
        GroupItem(name: "计算方法", questionIds: "Q4,Q5,Q12,Q16,Q17"),
        GroupItem(name: "推理论证", questionIds: "Q18,Q19,Q20,Q21")
    ]
    var targetItems: [GroupItem] = [
        GroupItem(name: "课程目标1-理解基本概念", questionIds: "Q1,Q2,Q3,Q11,Q12"),
        GroupItem(name: "课程目标2-掌握计算方法", questionIds: "Q4,Q5,Q6,Q7,Q16,Q17,Q18"),
        GroupItem(name: "课程目标3-具备推理论证能力", questionIds: "Q8,Q9,Q10,Q19,Q20,Q21")
    ]
    var students: [StudentRow] = []
    var questionScores: [(qid: String, typeName: String, maxScore: Double)] = []
    var currentCourseRecord: CourseRecord?
    var recentCourseRecords: [CourseRecord] = []
    var subjectDrafts: [SubjectDraftRecord] = []
    var currentSubjectID = "default"
    var isUpdatingSubjectPopup = false
    var autosaveWorkItem: DispatchWorkItem?
    var isRestoringAutosave = false
    var scoreEntryScale: ScoreEntryScale = .standard
    var studentTableHeightConstraint: NSLayoutConstraint?
    var pdfPreviewWindow: NSWindow?
    var documentPreviewWindow: NSWindow?
    var selectedStatisticsSections = Set(StatisticsReportSection.allCases)
    var statisticsSectionCheckboxes: [StatisticsReportSection: NSButton] = [:]

    let subjectPopup = NSPopUpButton()
    let questionTypeTable = NSTableView()
    let knowledgeTable = NSTableView()
    let targetTable = NSTableView()
    let studentTable = NSTableView()
    let studentTableScroll = NSScrollView()
    let saveStatusLabel = NSTextField(labelWithString: "自动保存已就绪")
    let scoreEntryScaleControl = NSSegmentedControl(labels: ["紧凑", "标准", "放大"], trackingMode: .selectOne, target: nil, action: nil)
    var isNavigatingTableCell = false

    var basicSettingFields: [NavigableFormTextField] {
        [courseField, classField, termField, studentCountField, usualWeightField, finalWeightField, outputField]
    }

    convenience init() {
        let window = NSWindow(
            contentRect: NSRect(x: 0, y: 0, width: 1440, height: 940),
            styleMask: [.titled, .closable, .miniaturizable, .resizable],
            backing: .buffered,
            defer: false
        )
        window.title = "学生一体化成绩统计和教学目标达成度报告"
        window.minSize = NSSize(width: 1200, height: 780)
        window.backgroundColor = AppTheme.pageBackground
        window.isRestorable = false
        window.center()
        self.init(window: window)
        rebuildQuestionsAndStudents(resetStudents: true)
        buildUI()
        loadCourseIndex()
        loadSubjectIndex()
        restoreAutosavedDraft()
        updateSubjectPopup()
        updateCourseArchiveLabel()
    }

    func buildUI() {
        guard let content = window?.contentView else { return }
        configureBasicSettingFields()
        let rootStack = NSStackView()
        rootStack.translatesAutoresizingMaskIntoConstraints = false
        rootStack.orientation = .vertical
        rootStack.spacing = 10
        rootStack.alignment = .width
        content.addSubview(rootStack)

        rootStack.addArrangedSubview(subjectSwitcherView())

        let tabs = NSTabView()
        tabs.translatesAutoresizingMaskIntoConstraints = false
        rootStack.addArrangedSubview(tabs)
        NSLayoutConstraint.activate([
            rootStack.leadingAnchor.constraint(equalTo: content.leadingAnchor, constant: 14),
            rootStack.trailingAnchor.constraint(equalTo: content.trailingAnchor, constant: -14),
            rootStack.topAnchor.constraint(equalTo: content.topAnchor, constant: 14),
            rootStack.bottomAnchor.constraint(equalTo: content.bottomAnchor, constant: -14)
        ])

        tabs.addTabViewItem(tabItem("1. 基本设置", view: basicSettingsView()))
        tabs.addTabViewItem(tabItem("2. 题型与目标", view: questionAndGoalView()))
        tabs.addTabViewItem(tabItem("3. 成绩录入", view: scoreEntryView()))
        tabs.addTabViewItem(tabItem("4. 成绩统计报告", view: gradeStatisticsView()))
        tabs.addTabViewItem(tabItem("5. 课程目标达成度分析", view: attainmentAnalysisView()))
        tabs.selectTabViewItem(at: 0)
        DispatchQueue.main.async {
            tabs.selectTabViewItem(at: 0)
        }
    }

    func subjectSwitcherView() -> NSView {
        let container = NSView()
        container.wantsLayer = true
        container.layer?.backgroundColor = AppTheme.panelBackground.cgColor
        container.layer?.cornerRadius = 10
        container.layer?.borderColor = AppTheme.subtleBorder.cgColor
        container.layer?.borderWidth = 1
        container.translatesAutoresizingMaskIntoConstraints = false

        let label = NSTextField(labelWithString: "当前科目")
        label.font = NSFont.systemFont(ofSize: 12, weight: .semibold)
        label.textColor = .secondaryLabelColor
        label.translatesAutoresizingMaskIntoConstraints = false

        subjectPopup.target = self
        subjectPopup.action = #selector(subjectSelectionChanged)
        subjectPopup.controlSize = .small
        subjectPopup.font = NSFont.systemFont(ofSize: 12)
        subjectPopup.translatesAutoresizingMaskIntoConstraints = false

        let newButton = actionButton("新建科目", action: #selector(createNewSubject), primary: true, tooltip: "保存当前科目后，建立一门新的空白科目。")
        let saveButton = actionButton("保存当前科目", action: #selector(saveCurrentSubjectNow), tooltip: "立即保存当前科目的设置、学生和成绩。")
        let deleteButton = actionButton("删除当前科目", action: #selector(deleteCurrentSubject), tooltip: "删除当前科目的本地草稿；不会删除已导出的 Excel、Word 或报告。")
        newButton.translatesAutoresizingMaskIntoConstraints = false
        saveButton.translatesAutoresizingMaskIntoConstraints = false
        deleteButton.translatesAutoresizingMaskIntoConstraints = false

        saveStatusLabel.font = NSFont.systemFont(ofSize: 12)
        saveStatusLabel.textColor = .secondaryLabelColor
        saveStatusLabel.translatesAutoresizingMaskIntoConstraints = false

        container.addSubview(label)
        container.addSubview(subjectPopup)
        container.addSubview(newButton)
        container.addSubview(saveButton)
        container.addSubview(deleteButton)
        container.addSubview(saveStatusLabel)

        NSLayoutConstraint.activate([
            container.heightAnchor.constraint(equalToConstant: 44),
            label.leadingAnchor.constraint(equalTo: container.leadingAnchor, constant: 14),
            label.centerYAnchor.constraint(equalTo: container.centerYAnchor),
            subjectPopup.leadingAnchor.constraint(equalTo: label.trailingAnchor, constant: 10),
            subjectPopup.centerYAnchor.constraint(equalTo: container.centerYAnchor),
            subjectPopup.widthAnchor.constraint(greaterThanOrEqualToConstant: 260),
            newButton.leadingAnchor.constraint(equalTo: subjectPopup.trailingAnchor, constant: 10),
            newButton.centerYAnchor.constraint(equalTo: container.centerYAnchor),
            saveButton.leadingAnchor.constraint(equalTo: newButton.trailingAnchor, constant: 8),
            saveButton.centerYAnchor.constraint(equalTo: container.centerYAnchor),
            deleteButton.leadingAnchor.constraint(equalTo: saveButton.trailingAnchor, constant: 8),
            deleteButton.centerYAnchor.constraint(equalTo: container.centerYAnchor),
            saveStatusLabel.leadingAnchor.constraint(equalTo: deleteButton.trailingAnchor, constant: 12),
            saveStatusLabel.trailingAnchor.constraint(lessThanOrEqualTo: container.trailingAnchor, constant: -14),
            saveStatusLabel.centerYAnchor.constraint(equalTo: container.centerYAnchor)
        ])
        return container
    }

    func tabItem(_ title: String, view: NSView) -> NSTabViewItem {
        let item = NSTabViewItem(identifier: title)
        item.label = title
        item.view = view
        return item
    }

    func configureBasicSettingFields() {
        for field in basicSettingFields {
            field.delegate = self
            field.navigationDelegate = self
            field.isEditable = true
            field.isSelectable = true
            field.isBordered = true
            field.isBezeled = true
            field.bezelStyle = .roundedBezel
            field.drawsBackground = true
            field.backgroundColor = .textBackgroundColor
            field.focusRingType = .default
            field.font = NSFont.systemFont(ofSize: 12)
        }
    }

    func pageStack(in root: NSView, title: String, subtitle: String) -> NSStackView {
        root.wantsLayer = true
        root.layer?.backgroundColor = AppTheme.pageBackground.cgColor

        let scroll = NSScrollView()
        scroll.translatesAutoresizingMaskIntoConstraints = false
        scroll.drawsBackground = false
        scroll.borderType = .noBorder
        scroll.hasVerticalScroller = true
        scroll.hasHorizontalScroller = false
        scroll.autohidesScrollers = true

        let document = FlippedDocumentView()
        document.translatesAutoresizingMaskIntoConstraints = false
        scroll.documentView = document

        let stack = NSStackView()
        stack.translatesAutoresizingMaskIntoConstraints = false
        stack.orientation = .vertical
        stack.spacing = 14
        stack.alignment = .leading
        stack.setContentHuggingPriority(.required, for: .vertical)
        stack.setContentCompressionResistancePriority(.required, for: .vertical)
        document.addSubview(stack)
        root.addSubview(scroll)
        NSLayoutConstraint.activate([
            scroll.leadingAnchor.constraint(equalTo: root.leadingAnchor),
            scroll.trailingAnchor.constraint(equalTo: root.trailingAnchor),
            scroll.topAnchor.constraint(equalTo: root.topAnchor),
            scroll.bottomAnchor.constraint(equalTo: root.bottomAnchor),

            document.leadingAnchor.constraint(equalTo: scroll.contentView.leadingAnchor),
            document.trailingAnchor.constraint(equalTo: scroll.contentView.trailingAnchor),
            document.topAnchor.constraint(equalTo: scroll.contentView.topAnchor),
            document.widthAnchor.constraint(greaterThanOrEqualTo: scroll.contentView.widthAnchor),

            stack.centerXAnchor.constraint(equalTo: document.centerXAnchor),
            stack.topAnchor.constraint(equalTo: document.topAnchor, constant: 12),
            stack.widthAnchor.constraint(equalToConstant: contentWidth),
            document.bottomAnchor.constraint(equalTo: stack.bottomAnchor, constant: 14)
        ])
        stack.addArrangedSubview(pageHeader(title: title, subtitle: subtitle))
        return stack
    }

    func pageHeader(title: String, subtitle: String) -> NSView {
        let header = NSView()
        header.translatesAutoresizingMaskIntoConstraints = false
        header.wantsLayer = true
        header.layer?.backgroundColor = AppTheme.pageBackground.cgColor

        let titleLabel = NSTextField(labelWithString: title)
        titleLabel.translatesAutoresizingMaskIntoConstraints = false
        titleLabel.font = NSFont.systemFont(ofSize: 17, weight: .semibold)
        titleLabel.textColor = .labelColor
        titleLabel.alignment = .left

        let subtitleLabel = NSTextField(wrappingLabelWithString: subtitle)
        subtitleLabel.translatesAutoresizingMaskIntoConstraints = false
        subtitleLabel.font = NSFont.systemFont(ofSize: 12)
        subtitleLabel.textColor = .secondaryLabelColor
        subtitleLabel.alignment = .left

        header.addSubview(titleLabel)
        header.addSubview(subtitleLabel)
        NSLayoutConstraint.activate([
            header.widthAnchor.constraint(equalToConstant: contentWidth),
            titleLabel.leadingAnchor.constraint(equalTo: header.leadingAnchor),
            titleLabel.trailingAnchor.constraint(lessThanOrEqualTo: header.trailingAnchor),
            titleLabel.topAnchor.constraint(equalTo: header.topAnchor),
            subtitleLabel.leadingAnchor.constraint(equalTo: header.leadingAnchor),
            subtitleLabel.trailingAnchor.constraint(equalTo: header.trailingAnchor),
            subtitleLabel.topAnchor.constraint(equalTo: titleLabel.bottomAnchor, constant: 2),
            subtitleLabel.bottomAnchor.constraint(equalTo: header.bottomAnchor)
        ])
        header.setContentHuggingPriority(.required, for: .vertical)
        header.setContentCompressionResistancePriority(.required, for: .vertical)
        return header
    }

    func headingLabel(_ text: String, size: CGFloat = 13, weight: NSFont.Weight = .semibold) -> NSView {
        let row = NSStackView()
        row.orientation = .horizontal
        row.spacing = 0
        row.alignment = .centerY
        let label = NSTextField(labelWithString: text)
        label.font = NSFont.systemFont(ofSize: size, weight: weight)
        label.textColor = .labelColor
        label.alignment = .left
        label.setContentHuggingPriority(.required, for: .horizontal)
        let spacer = NSView()
        row.addArrangedSubview(label)
        row.addArrangedSubview(spacer)
        return row
    }

    func alignedButtonRow(_ buttons: [NSButton], width: CGFloat? = nil) -> NSStackView {
        let row = NSStackView()
        row.orientation = .horizontal
        row.spacing = 8
        row.alignment = .centerY
        for button in buttons { row.addArrangedSubview(button) }
        let spacer = NSView()
        row.addArrangedSubview(spacer)
        row.heightAnchor.constraint(equalToConstant: 28).isActive = true
        row.widthAnchor.constraint(equalToConstant: width ?? contentWidth).isActive = true
        return row
    }

    func actionButton(_ title: String, action: Selector, primary: Bool = false, tooltip: String? = nil) -> NSButton {
        let button = NSButton(title: title, target: self, action: action)
        button.bezelStyle = .rounded
        button.controlSize = .small
        button.font = NSFont.systemFont(ofSize: 12, weight: primary ? .semibold : .regular)
        button.toolTip = tooltip
        if primary, #available(macOS 10.14, *) {
            button.bezelColor = NSColor.controlAccentColor.withAlphaComponent(0.18)
        }
        return button
    }

    func helperText(_ text: String, width: CGFloat? = nil) -> NSTextField {
        let label = NSTextField(labelWithString: text)
        label.font = NSFont.systemFont(ofSize: 11)
        label.textColor = .secondaryLabelColor
        label.alignment = .left
        label.maximumNumberOfLines = 2
        label.lineBreakMode = .byWordWrapping
        label.widthAnchor.constraint(equalToConstant: width ?? sectionBodyWidth).isActive = true
        return label
    }

    func reportPreview(_ textView: NSTextView, height: CGFloat = 300) -> NSScrollView {
        textView.isEditable = false
        textView.isSelectable = true
        textView.drawsBackground = false
        textView.font = NSFont.monospacedSystemFont(ofSize: 13, weight: .regular)
        textView.textColor = .labelColor
        textView.textContainerInset = NSSize(width: 8, height: 8)
        textView.isHorizontallyResizable = false
        textView.isVerticallyResizable = true
        textView.autoresizingMask = [.width]
        textView.textContainer?.widthTracksTextView = true
        textView.textContainer?.containerSize = NSSize(width: sectionBodyWidth - 16, height: CGFloat.greatestFiniteMagnitude)

        let scroll = NSScrollView()
        scroll.documentView = textView
        scroll.drawsBackground = false
        scroll.hasVerticalScroller = true
        scroll.hasHorizontalScroller = false
        scroll.borderType = .noBorder
        scroll.heightAnchor.constraint(equalToConstant: height).isActive = true
        scroll.widthAnchor.constraint(equalToConstant: sectionBodyWidth).isActive = true
        return scroll
    }

    func infoStrip(_ label: NSTextField) -> NSView {
        label.font = NSFont.systemFont(ofSize: 12)
        label.textColor = .secondaryLabelColor
        label.alignment = .left
        label.maximumNumberOfLines = 2
        label.lineBreakMode = .byWordWrapping
        label.translatesAutoresizingMaskIntoConstraints = false

        let box = NSView()
        box.wantsLayer = true
        box.layer?.cornerRadius = 10
        box.layer?.backgroundColor = AppTheme.groupedBackground.cgColor
        box.layer?.borderColor = AppTheme.subtleBorder.cgColor
        box.layer?.borderWidth = 1
        box.addSubview(label)
        NSLayoutConstraint.activate([
            box.widthAnchor.constraint(equalToConstant: sectionBodyWidth),
            label.leadingAnchor.constraint(equalTo: box.leadingAnchor, constant: 12),
            label.trailingAnchor.constraint(equalTo: box.trailingAnchor, constant: -12),
            label.topAnchor.constraint(equalTo: box.topAnchor, constant: 7),
            label.bottomAnchor.constraint(equalTo: box.bottomAnchor, constant: -7)
        ])
        box.setContentHuggingPriority(.required, for: .vertical)
        box.setContentCompressionResistancePriority(.required, for: .vertical)
        return box
    }

    func formRow(_ label: String, _ field: NSTextField) -> NSStackView {
        let title = NSTextField(labelWithString: label)
        title.alignment = .left
        title.font = NSFont.systemFont(ofSize: 12, weight: .semibold)
        title.widthAnchor.constraint(equalToConstant: 112).isActive = true
        field.heightAnchor.constraint(equalToConstant: 26).isActive = true
        field.widthAnchor.constraint(greaterThanOrEqualToConstant: 540).isActive = true
        field.font = NSFont.systemFont(ofSize: 12)
        let row = NSStackView(views: [title, field])
        row.orientation = .horizontal
        row.spacing = 10
        row.alignment = .centerY
        row.setContentHuggingPriority(.required, for: .vertical)
        row.setContentCompressionResistancePriority(.required, for: .vertical)
        return row
    }

    func outputDirRow() -> NSStackView {
        let title = NSTextField(labelWithString: "输出目录")
        title.alignment = .left
        title.font = NSFont.systemFont(ofSize: 12, weight: .semibold)
        title.widthAnchor.constraint(equalToConstant: 112).isActive = true
        outputField.heightAnchor.constraint(equalToConstant: 26).isActive = true
        outputField.font = NSFont.systemFont(ofSize: 12)
        outputField.widthAnchor.constraint(greaterThanOrEqualToConstant: 420).isActive = true
        let chooser = actionButton("选择...", action: #selector(chooseOutputDirectory), tooltip: "选择 Excel 和 Word 报告保存位置。")
        let row = NSStackView(views: [title, outputField, chooser])
        row.orientation = .horizontal
        row.spacing = 10
        row.alignment = .centerY
        row.setContentHuggingPriority(.required, for: .vertical)
        row.setContentCompressionResistancePriority(.required, for: .vertical)
        return row
    }

    func sectionBox(_ title: String, _ inner: NSView) -> NSView {
        let content = NSStackView()
        content.translatesAutoresizingMaskIntoConstraints = false
        content.orientation = .vertical
        content.spacing = 10
        content.alignment = .width
        content.edgeInsets = NSEdgeInsets(top: 12, left: 12, bottom: 12, right: 12)
        content.wantsLayer = true
        content.layer?.cornerRadius = 10
        content.layer?.backgroundColor = AppTheme.panelBackground.cgColor
        content.layer?.borderColor = AppTheme.subtleBorder.cgColor
        content.layer?.borderWidth = 1
        content.widthAnchor.constraint(equalToConstant: contentWidth).isActive = true

        content.addArrangedSubview(headingLabel(title, size: 12, weight: .semibold))
        content.addArrangedSubview(inner)
        content.setContentHuggingPriority(.required, for: .vertical)
        content.setContentCompressionResistancePriority(.required, for: .vertical)
        return content
    }

    func basicSettingsView() -> NSView {
        let root = NSView()
        let stack = pageStack(
            in: root,
            title: "基本设置",
            subtitle: "先填写课程、班级、学期、学生人数和成绩权重；后续成绩表、统计工作簿和 Word 报告都会引用这些信息。"
        )

        let grid = NSStackView()
        grid.orientation = .vertical
        grid.spacing = 8
        grid.alignment = .leading
        grid.setContentHuggingPriority(.required, for: .vertical)
        grid.setContentCompressionResistancePriority(.required, for: .vertical)
        grid.addArrangedSubview(formRow("课程名称", courseField))
        grid.addArrangedSubview(formRow("班级", classField))
        grid.addArrangedSubview(formRow("学期", termField))
        grid.addArrangedSubview(formRow("学生人数", studentCountField))
        grid.addArrangedSubview(formRow("平时分权重", usualWeightField))
        grid.addArrangedSubview(formRow("期末权重", finalWeightField))
        grid.addArrangedSubview(outputDirRow())

        let hint = NSTextField(wrappingLabelWithString: "默认已经配置常见题型和课程目标。一般只需修改课程名称、班级、学期、学生人数，然后到“成绩录入”填写学生成绩。")
        hint.font = NSFont.systemFont(ofSize: 12)
        hint.textColor = .secondaryLabelColor
        stack.addArrangedSubview(sectionBox("课程与评价参数", grid))
        stack.addArrangedSubview(hint)

        stack.addArrangedSubview(sectionBox("课程流程文件", courseArchivePanel()))
        stack.addArrangedSubview(alignedButtonRow([
            actionButton("应用学生人数并生成成绩表", action: #selector(applyStudentCount), primary: true, tooltip: "按当前学生人数重建成绩录入行。"),
            actionButton("打开课程文件夹", action: #selector(openCurrentCourseFolder), tooltip: "打开当前课程保存的 Excel、Word、配置和流程记录文件夹。"),
            actionButton("打开最近课程", action: #selector(openRecentCourseConfig), tooltip: "从最近生成的课程流程记录中恢复界面数据。")
        ]))
        return root
    }

    func courseArchivePanel() -> NSStackView {
        let panel = NSStackView()
        panel.orientation = .vertical
        panel.spacing = 8
        panel.alignment = .width
        courseArchiveLabel.font = NSFont.systemFont(ofSize: 12)
        courseArchiveLabel.textColor = .secondaryLabelColor
        courseArchiveLabel.maximumNumberOfLines = 4
        panel.addArrangedSubview(infoStrip(courseArchiveLabel))
        panel.setContentHuggingPriority(.required, for: .vertical)
        panel.setContentCompressionResistancePriority(.required, for: .vertical)
        return panel
    }

    func questionAndGoalView() -> NSView {
        let root = NSView()
        let split = pageStack(
            in: root,
            title: "题型与目标",
            subtitle: "设置题型数量、每题分值、课程目标题组和知识点题组。第二、第三个表就是课程目标设置表和知识点设置表，题号按 Q1、Q2、Q3 通排。"
        )

        configureTable(questionTypeTable, columns: [
            ("name", "题型", 260),
            ("count", "题目数量", 180),
            ("points", "每题分值", 560)
        ])
        configureTable(knowledgeTable, columns: [
            ("name", "知识点", 320),
            ("questionIds", "题目序号", 680)
        ])
        configureTable(targetTable, columns: [
            ("name", "课程目标", 360),
            ("questionIds", "题目序号", 640)
        ])

        let questionTypePanel = NSStackView()
        questionTypePanel.orientation = .vertical
        questionTypePanel.spacing = 10
        questionTypePanel.alignment = .width
        questionTypePanel.setContentHuggingPriority(.required, for: .vertical)
        questionTypePanel.addArrangedSubview(infoStrip(questionTotalLabel))
        questionTypePanel.addArrangedSubview(alignedButtonRow([
            actionButton("新增题型", action: #selector(addQuestionType), tooltip: "增加一种新的期末考试题型。"),
            actionButton("删除题型", action: #selector(deleteQuestionType), tooltip: "删除当前选中的题型。"),
            actionButton("应用题型并重建成绩表", action: #selector(applyQuestionTypes), primary: true, tooltip: "题型数量或分值修改后，点击这里同步成绩录入列。")
        ], width: sectionBodyWidth))
        questionTypePanel.addArrangedSubview(scroll(questionTypeTable, height: 250, width: sectionBodyWidth))
        let questionTypeSection = sectionBox("期末考试题型设置", questionTypePanel)
        split.addArrangedSubview(questionTypeSection)
        split.setCustomSpacing(20, after: questionTypeSection)

        let goals = NSStackView()
        goals.orientation = .vertical
        goals.spacing = 14
        goals.alignment = .width
        goals.widthAnchor.constraint(equalToConstant: contentWidth).isActive = true
        goals.setContentHuggingPriority(.required, for: .vertical)
        let targetPanel = NSStackView()
        targetPanel.orientation = .vertical
        targetPanel.spacing = 10
        targetPanel.alignment = .width
        targetPanel.setContentHuggingPriority(.required, for: .vertical)
        targetPanel.addArrangedSubview(scroll(targetTable, height: 260, width: sectionBodyWidth))
        targetPanel.addArrangedSubview(alignedButtonRow([
            actionButton("+ 添加一行课程目标", action: #selector(addTarget), tooltip: "在课程目标表末尾增加一行，并自动定位到新行。"),
            actionButton("- 删除选中的课程目标", action: #selector(deleteTarget), tooltip: "先在表格里点选一行，再点击删除。")
        ], width: sectionBodyWidth))
        targetPanel.addArrangedSubview(helperText("删除前请先点选课程目标表中的一行；新增后会自动跳到新行，可直接填写课程目标和题号。", width: sectionBodyWidth))

        let knowledgePanel = NSStackView()
        knowledgePanel.orientation = .vertical
        knowledgePanel.spacing = 10
        knowledgePanel.alignment = .width
        knowledgePanel.setContentHuggingPriority(.required, for: .vertical)
        knowledgePanel.addArrangedSubview(scroll(knowledgeTable, height: 260, width: sectionBodyWidth))
        knowledgePanel.addArrangedSubview(alignedButtonRow([
            actionButton("+ 添加一行知识点", action: #selector(addKnowledge), tooltip: "在知识点表末尾增加一行，并自动定位到新行。"),
            actionButton("- 删除选中的知识点", action: #selector(deleteKnowledge), tooltip: "先在表格里点选一行，再点击删除。")
        ], width: sectionBodyWidth))
        knowledgePanel.addArrangedSubview(helperText("删除前请先点选知识点表中的一行；新增后会自动跳到新行，可直接填写知识点和题号。", width: sectionBodyWidth))

        goals.addArrangedSubview(sectionBox("课程目标设置表（课程目标-题目对应）", targetPanel))
        goals.addArrangedSubview(sectionBox("知识点设置表（知识点-题目对应）", knowledgePanel))
        split.addArrangedSubview(goals)
        return root
    }

    func scoreEntryView() -> NSView {
        let root = NSView()
        let stack = pageStack(
            in: root,
            title: "成绩录入",
            subtitle: "录入学号、姓名、性别、平时成绩和每道题得分；期末成绩、总评成绩和各题型总分会自动计算。"
        )

        stack.addArrangedSubview(alignedButtonRow([
            actionButton("新增学生", action: #selector(addStudent)),
            actionButton("删除学生", action: #selector(deleteStudent)),
            actionButton("重新计算", action: #selector(recalculateAndReload), tooltip: "刷新期末分、总评分、题型总分和预览统计。"),
            actionButton("批量导入学生信息", action: #selector(importStudentsFromClipboard), primary: true, tooltip: "从 Excel 复制学生信息后，先预览新增和匹配结果，再确认导入。")
        ]))
        stack.addArrangedSubview(alignedButtonRow([
            actionButton("选择输出文件夹", action: #selector(chooseOutputDirectory), tooltip: "选择当前成绩 Excel 和报告保存位置。"),
            actionButton("导出当前成绩到 Excel", action: #selector(exportScoresToExcel), primary: true, tooltip: "把当前学生成绩保存为 Excel 到指定输出文件夹。"),
            actionButton("从 Excel 同步成绩", action: #selector(importFromExcelWorkbook), tooltip: "从已经生成并修改过的 Excel 成绩工作簿读回 App。")
        ]))

        scoreEntryScaleControl.selectedSegment = 1
        scoreEntryScaleControl.target = self
        scoreEntryScaleControl.action = #selector(scoreEntryScaleChanged)
        scoreEntryScaleControl.controlSize = .small
        let scaleLabel = NSTextField(labelWithString: "录入显示")
        scaleLabel.font = NSFont.systemFont(ofSize: 12, weight: .semibold)
        let scaleRow = NSStackView(views: [scaleLabel, scoreEntryScaleControl, NSView()])
        scaleRow.orientation = .horizontal
        scaleRow.spacing = 10
        scaleRow.alignment = .centerY
        scaleRow.widthAnchor.constraint(equalToConstant: contentWidth).isActive = true
        stack.addArrangedSubview(scaleRow)

        let outputHint = NSTextField(wrappingLabelWithString: "导出的 Excel 会保存到“基本设置”中的输出目录；在 Excel 中修改并保存后，可点击“从 Excel 同步成绩”读回系统。")
        outputHint.font = NSFont.systemFont(ofSize: 12)
        outputHint.textColor = .secondaryLabelColor
        stack.addArrangedSubview(outputHint)

        configureStudentTable()
        configureStudentTableScroll()
        stack.addArrangedSubview(sectionBox("学生成绩表", studentTableScroll))
        let hint = NSTextField(wrappingLabelWithString: "可拖动表头边界调整列宽；“紧凑、标准、放大”会同步调整行高、字体和题目列宽。序号、期末成绩、总评成绩和题型总分自动计算。")
        hint.font = NSFont.systemFont(ofSize: 12)
        hint.textColor = .secondaryLabelColor
        stack.addArrangedSubview(hint)
        return root
    }

    func gradeStatisticsView() -> NSView {
        let root = NSView()
        let stack = pageStack(
            in: root,
            title: "成绩统计报告",
            subtitle: "查看期末平均分、最高分、最低分、及格率、成绩分布、男女生统计和题型统计，并生成 Excel 成绩统计工作簿。"
        )

        stack.addArrangedSubview(statisticsSectionSelectionView())
        stack.addArrangedSubview(sectionBox("成绩统计预览", reportPreview(gradeSummaryText, height: 260)))
        chartPreviewView.heightAnchor.constraint(equalToConstant: 230).isActive = true
        chartPreviewView.widthAnchor.constraint(equalToConstant: sectionBodyWidth).isActive = true
        chartPreviewView.wantsLayer = true
        chartPreviewView.layer?.cornerRadius = 8
        chartPreviewView.layer?.backgroundColor = NSColor.controlBackgroundColor.cgColor
        chartPreviewView.layer?.borderColor = NSColor.separatorColor.withAlphaComponent(0.22).cgColor
        chartPreviewView.layer?.borderWidth = 0.5
        stack.addArrangedSubview(sectionBox("统计图预览", chartPreviewView))
        let note = NSTextField(wrappingLabelWithString: "生成的 Excel 工作簿包含成绩录入、数据分析、知识点分析、图表输出和数学原理等工作表。")
        note.font = NSFont.systemFont(ofSize: 12)
        note.textColor = .secondaryLabelColor
        note.alignment = .left
        note.widthAnchor.constraint(equalToConstant: contentWidth).isActive = true
        stack.addArrangedSubview(note)
        stack.addArrangedSubview(alignedButtonRow([
            actionButton("刷新统计预览", action: #selector(recalculateAndReload)),
            actionButton("生成正式统计报告预览", action: #selector(previewStatisticsPDF)),
            actionButton("生成 Excel 成绩统计报告", action: #selector(generateGradeStatisticsReport), primary: true)
        ]))
        recalculateAndReload()
        return root
    }

    func statisticsSectionSelectionView() -> NSView {
        let content = NSStackView()
        content.orientation = .vertical
        content.spacing = 8
        content.alignment = .leading
        let description = helperText("勾选后，正式统计报告会自动生成该项目的统计表和图表；取消勾选的项目不会进入报告。", width: sectionBodyWidth)
        content.addArrangedSubview(description)

        for group in [Array(StatisticsReportSection.allCases.prefix(4)), Array(StatisticsReportSection.allCases.dropFirst(4))] {
            let row = NSStackView()
            row.orientation = .horizontal
            row.spacing = 18
            row.alignment = .centerY
            row.widthAnchor.constraint(equalToConstant: sectionBodyWidth).isActive = true
            for section in group {
                let checkbox = NSButton(checkboxWithTitle: section.label, target: self, action: #selector(statisticsSectionSelectionChanged(_:)))
                checkbox.identifier = NSUserInterfaceItemIdentifier(section.rawValue)
                checkbox.state = selectedStatisticsSections.contains(section) ? .on : .off
                checkbox.font = NSFont.systemFont(ofSize: 12)
                checkbox.widthAnchor.constraint(equalToConstant: 230).isActive = true
                statisticsSectionCheckboxes[section] = checkbox
                row.addArrangedSubview(checkbox)
            }
            row.addArrangedSubview(NSView())
            content.addArrangedSubview(row)
        }
        return sectionBox("统计项目", content)
    }

    @objc func statisticsSectionSelectionChanged(_ sender: NSButton) {
        guard let rawValue = sender.identifier?.rawValue,
              let section = StatisticsReportSection(rawValue: rawValue) else { return }
        if sender.state == .on {
            selectedStatisticsSections.insert(section)
        } else {
            selectedStatisticsSections.remove(section)
        }
        scheduleAutosave()
    }

    func syncStatisticsSectionCheckboxes() {
        for (section, checkbox) in statisticsSectionCheckboxes {
            checkbox.state = selectedStatisticsSections.contains(section) ? .on : .off
        }
    }

    func attainmentAnalysisView() -> NSView {
        let root = NSView()
        let stack = pageStack(
            in: root,
            title: "课程目标达成度分析",
            subtitle: "按课程目标和知识点题组计算达成情况，并生成 Word 版课程目标达成度分析报告。"
        )

        stack.addArrangedSubview(sectionBox("课程目标达成预览", reportPreview(attainmentSummaryText, height: 340)))
        let note = NSTextField(wrappingLabelWithString: "生成 Word 报告前会同步生成同一份 Excel 成绩工作簿，保证课程名称、班级、题型、题目分值、学生得分和课程目标映射来自同一套数据。")
        note.font = NSFont.systemFont(ofSize: 12)
        note.textColor = .secondaryLabelColor
        note.alignment = .left
        note.widthAnchor.constraint(equalToConstant: contentWidth).isActive = true
        stack.addArrangedSubview(note)
        stack.addArrangedSubview(alignedButtonRow([
            actionButton("刷新达成度预览", action: #selector(recalculateAndReload)),
            actionButton("预览完整 Word 达成度报告", action: #selector(previewAttainmentWordReport)),
            actionButton("生成 Word 课程目标达成度分析报告", action: #selector(generateAttainmentReport), primary: true)
        ]))
        recalculateAndReload()
        return root
    }

    func configureTable(_ table: NSTableView, columns: [(String, String, CGFloat)]) {
        table.dataSource = self
        table.delegate = self
        applyTableAppearance(table)
        table.allowsColumnResizing = true
        for column in table.tableColumns { table.removeTableColumn(column) }
        for item in columns {
            let col = NSTableColumn(identifier: NSUserInterfaceItemIdentifier(item.0))
            col.title = item.1
            col.width = item.2
            table.addTableColumn(col)
        }
    }

    func configureStudentTable() {
        studentTable.abortEditing()
        studentTable.dataSource = nil
        studentTable.delegate = nil
        applyTableAppearance(studentTable)
        for column in studentTable.tableColumns { studentTable.removeTableColumn(column) }
        let fixed: [(String, String, CGFloat)] = [
            ("index", "序号", 58),
            ("studentId", "学号", 110),
            ("name", "姓名", 110),
            ("gender", "性别", 70),
            ("usual", "平时成绩", 100),
            ("final", "期末成绩", 100),
            ("total", "总评成绩", 100)
        ]
        for item in fixed {
            let col = NSTableColumn(identifier: NSUserInterfaceItemIdentifier(item.0))
            col.title = item.1
            col.width = item.0 == "studentId" || item.0 == "name" ? max(item.2, scoreEntryScale.questionColumnWidth + 18) : item.2
            studentTable.addTableColumn(col)
        }
        for typeName in questionTypes.map({ $0.name }) {
            let col = NSTableColumn(identifier: NSUserInterfaceItemIdentifier("type:\(typeName)"))
            col.title = "\(typeName)总分"
            col.width = max(95, scoreEntryScale.questionColumnWidth + 10)
            studentTable.addTableColumn(col)
        }
        for question in questionScores {
            let col = NSTableColumn(identifier: NSUserInterfaceItemIdentifier("q:\(question.qid)"))
            col.title = "\(question.qid)(\(question.maxScore.clean))"
            col.width = scoreEntryScale.questionColumnWidth
            studentTable.addTableColumn(col)
        }
        studentTable.dataSource = self
        studentTable.delegate = self
    }

    func applyTableAppearance(_ table: NSTableView) {
        table.rowHeight = table === studentTable ? scoreEntryScale.rowHeight : 34
        table.intercellSpacing = NSSize(width: 1, height: 1)
        table.usesAlternatingRowBackgroundColors = false
        table.gridStyleMask = [.solidHorizontalGridLineMask, .solidVerticalGridLineMask]
        table.gridColor = AppTheme.subtleBorder.withAlphaComponent(0.82)
        table.backgroundColor = .clear
        table.selectionHighlightStyle = .none
        table.allowsEmptySelection = true
        table.allowsMultipleSelection = false
        table.allowsColumnReordering = false
        table.allowsColumnResizing = true
        table.columnAutoresizingStyle = .noColumnAutoresizing
        if #available(macOS 11.0, *) {
            table.style = .inset
        }
    }

    func scroll(_ table: NSTableView, height: CGFloat, width: CGFloat? = nil) -> NSScrollView {
        let scroll = NSScrollView()
        scroll.documentView = table
        scroll.hasVerticalScroller = true
        scroll.hasHorizontalScroller = true
        scroll.drawsBackground = true
        scroll.backgroundColor = AppTheme.panelBackground
        scroll.borderType = .noBorder
        scroll.contentView.drawsBackground = true
        scroll.contentView.backgroundColor = AppTheme.panelBackground
        scroll.autohidesScrollers = false
        scroll.heightAnchor.constraint(equalToConstant: height).isActive = true
        if let width {
            scroll.widthAnchor.constraint(equalToConstant: width).isActive = true
        }
        return scroll
    }

    func configureStudentTableScroll() {
        if studentTableScroll.documentView !== studentTable {
            studentTableScroll.documentView = studentTable
            studentTableScroll.hasVerticalScroller = true
            studentTableScroll.hasHorizontalScroller = true
            studentTableScroll.drawsBackground = true
            studentTableScroll.backgroundColor = AppTheme.panelBackground
            studentTableScroll.borderType = .noBorder
            studentTableScroll.contentView.drawsBackground = true
            studentTableScroll.contentView.backgroundColor = AppTheme.panelBackground
            studentTableScroll.autohidesScrollers = false
            studentTableScroll.widthAnchor.constraint(equalToConstant: sectionBodyWidth).isActive = true
            studentTableHeightConstraint = studentTableScroll.heightAnchor.constraint(equalToConstant: scoreEntryScale.tableHeight)
            studentTableHeightConstraint?.isActive = true
        }
    }

    @objc func scoreEntryScaleChanged() {
        switch scoreEntryScaleControl.selectedSegment {
        case 0: scoreEntryScale = .compact
        case 2: scoreEntryScale = .enlarged
        default: scoreEntryScale = .standard
        }
        studentTableHeightConstraint?.constant = scoreEntryScale.tableHeight
        configureStudentTable()
        studentTable.reloadData()
        scheduleAutosave()
    }

    func rebuildQuestionsAndStudents(resetStudents: Bool) {
        questionScores = []
        var q = 1
        for type in questionTypes {
            let points = parsePoints(type.points, count: type.count)
            for score in points {
                questionScores.append((qid: "Q\(q)", typeName: type.name, maxScore: score))
                q += 1
            }
        }
        let desiredCount = max(Int(studentCountField.stringValue) ?? 60, 1)
        if resetStudents || students.isEmpty {
            students = (0..<desiredCount).map { _ in StudentRow(studentId: "", name: "", gender: "", usual: "", scores: Array(repeating: "", count: questionScores.count)) }
        } else {
            if students.count < desiredCount {
                students.append(contentsOf: (students.count..<desiredCount).map { _ in StudentRow(studentId: "", name: "", gender: "", usual: "", scores: Array(repeating: "", count: questionScores.count)) })
            } else if students.count > desiredCount {
                students = Array(students.prefix(desiredCount))
            }
            for i in students.indices {
                if students[i].scores.count < questionScores.count {
                    students[i].scores.append(contentsOf: Array(repeating: "", count: questionScores.count - students[i].scores.count))
                } else if students[i].scores.count > questionScores.count {
                    students[i].scores = Array(students[i].scores.prefix(questionScores.count))
                }
            }
        }
    }

    func parsePoints(_ text: String, count: Int) -> [Double] {
        let trimmed = text.trimmingCharacters(in: .whitespacesAndNewlines)
        if trimmed.contains(",") || trimmed.contains("，") {
            let parts = trimmed.replacingOccurrences(of: "，", with: ",").split(separator: ",")
            let values = parts.compactMap { Double($0.trimmingCharacters(in: .whitespaces)) }
            if values.count == count { return values }
        }
        let value = Double(trimmed) ?? 0
        return Array(repeating: value, count: count)
    }

    func numberOfRows(in tableView: NSTableView) -> Int {
        if tableView === questionTypeTable { return questionTypes.count }
        if tableView === knowledgeTable { return knowledgeItems.count }
        if tableView === targetTable { return targetItems.count }
        if tableView === studentTable { return students.count }
        return 0
    }

    func tableView(_ tableView: NSTableView, viewFor tableColumn: NSTableColumn?, row: Int) -> NSView? {
        guard let tableColumn else { return nil }
        let id = tableColumn.identifier.rawValue
        let cell = NavigableTableTextField()
        cell.isBordered = false
        cell.drawsBackground = false
        cell.backgroundColor = .clear
        cell.delegate = self
        cell.navigationDelegate = self
        cell.font = NSFont.systemFont(ofSize: tableView === studentTable ? scoreEntryScale.inputFontSize : 13)
        cell.focusRingType = .default
        cell.alignment = .left
        cell.identifier = NSUserInterfaceItemIdentifier("\(ObjectIdentifier(tableView).hashValue)|\(row)|\(id)")

        if tableView === questionTypeTable {
            guard questionTypes.indices.contains(row) else { return nil }
            let item = questionTypes[row]
            styleTableInputCell(cell, editable: true)
            cell.stringValue = id == "name" ? item.name : id == "count" ? String(item.count) : item.points
            return paddedCell(cell)
        }
        if tableView === knowledgeTable {
            guard knowledgeItems.indices.contains(row) else { return nil }
            let item = knowledgeItems[row]
            styleTableInputCell(cell, editable: true)
            cell.stringValue = id == "name" ? item.name : item.questionIds
            return paddedCell(cell)
        }
        if tableView === targetTable {
            guard targetItems.indices.contains(row) else { return nil }
            let item = targetItems[row]
            styleTableInputCell(cell, editable: true)
            cell.stringValue = id == "name" ? item.name : item.questionIds
            return paddedCell(cell)
        }
        if tableView === studentTable {
            guard students.indices.contains(row) else { return nil }
            let student = students[row]
            let editable = isEditableStudentColumn(id)
            styleTableInputCell(cell, editable: editable)
            cell.font = editable
                ? NSFont.systemFont(ofSize: scoreEntryScale.inputFontSize)
                : NSFont.monospacedDigitSystemFont(ofSize: scoreEntryScale.inputFontSize, weight: .regular)
            cell.textColor = cell.isEditable ? .controlTextColor : .secondaryLabelColor
            cell.stringValue = studentValue(student, column: id, row: row)
            return paddedCell(cell)
        }
        return nil
    }

    func paddedCell(_ cell: NSTextField) -> NSView {
        let wrapper = NSView()
        wrapper.wantsLayer = true
        wrapper.layer?.backgroundColor = NSColor.clear.cgColor
        cell.translatesAutoresizingMaskIntoConstraints = false
        wrapper.addSubview(cell)
        NSLayoutConstraint.activate([
            cell.leadingAnchor.constraint(equalTo: wrapper.leadingAnchor, constant: 5),
            cell.trailingAnchor.constraint(equalTo: wrapper.trailingAnchor, constant: -5),
            cell.topAnchor.constraint(equalTo: wrapper.topAnchor, constant: 4),
            cell.bottomAnchor.constraint(equalTo: wrapper.bottomAnchor, constant: -4)
        ])
        return wrapper
    }

    func styleTableInputCell(_ cell: NSTextField, editable: Bool) {
        cell.isEditable = editable
        cell.isSelectable = true
        cell.focusRingType = editable ? .default : .none
        cell.font = NSFont.systemFont(ofSize: 13)
        if editable {
            cell.isBordered = true
            cell.isBezeled = true
            cell.bezelStyle = .roundedBezel
            cell.drawsBackground = true
            cell.backgroundColor = AppTheme.inputBackground
            cell.textColor = .controlTextColor
        } else {
            cell.isBordered = true
            cell.isBezeled = true
            cell.bezelStyle = .roundedBezel
            cell.drawsBackground = true
            cell.backgroundColor = AppTheme.calculatedBackground
            cell.textColor = .secondaryLabelColor
        }
    }

    func isEditableStudentColumn(_ id: String) -> Bool {
        return ["studentId", "name", "gender", "usual"].contains(id) || id.hasPrefix("q:")
    }

    func studentValue(_ student: StudentRow, column id: String, row: Int) -> String {
        if id == "index" { return "\(row + 1)" }
        if id == "studentId" { return student.studentId }
        if id == "name" { return student.name }
        if id == "gender" { return student.gender }
        if id == "usual" { return student.usual }
        if id == "final" { return finalScore(student).clean }
        if id == "total" { return totalScore(student).clean }
        if id.hasPrefix("type:") {
            return typeScore(student, typeName: String(id.dropFirst(5))).clean
        }
        if id.hasPrefix("q:") {
            let qid = String(id.dropFirst(2))
            if let idx = questionScores.firstIndex(where: { $0.qid == qid }) {
                return idx < student.scores.count ? student.scores[idx] : ""
            }
        }
        return ""
    }

    func controlTextDidEndEditing(_ obj: Notification) {
        guard let field = obj.object as? NSTextField else { return }
        guard let identifier = field.identifier?.rawValue else {
            if basicSettingFields.contains(where: { $0 === field }) {
                recalculateAndReload()
                scheduleAutosave()
            }
            return
        }
        if handlePastedBlockIfNeeded(from: field, identifier: identifier) {
            return
        }
        updateModelFromField(field, identifier: identifier, reloadTables: !isNavigatingTableCell, refresh: !isNavigatingTableCell)
        scheduleAutosave()
    }

    func handlePastedBlockIfNeeded(from field: NSTextField, identifier: String) -> Bool {
        let text = currentText(in: field)
        guard text.contains("\t") || text.contains("\n") || text.contains("\r") else { return false }
        let rows = parseClipboardRows(text)
        guard !rows.isEmpty, let location = tableLocation(from: identifier) else { return false }

        if location.table === studentTable, location.column <= firstQuestionColumnIndex() {
            DispatchQueue.main.async { [weak self] in
                guard let self else { return }
                self.studentTable.reloadData()
                self.presentStudentImportReview(for: text)
            }
            return true
        } else {
            applyClipboardGrid(rows, to: location.table, startRow: location.row, startColumn: location.column)
        }
        location.table.reloadData()
        if location.table === studentTable { studentCountField.stringValue = "\(students.count)" }
        recalculateAndReload()
        scheduleAutosave()
        return true
    }

    func firstQuestionColumnIndex() -> Int {
        studentTable.tableColumns.firstIndex { $0.identifier.rawValue.hasPrefix("q:") } ?? studentTable.numberOfColumns
    }

    func applyClipboardRowsToStudents(_ rows: [[String]], startRow: Int = 0) {
        let parsed = parsedClipboardStudents(from: rows)
        guard !parsed.isEmpty else { return }
        let requiredCount = max(students.count, startRow + parsed.count)
        if students.count < requiredCount {
            students.append(contentsOf: (students.count..<requiredCount).map { _ in StudentRow(studentId: "", name: "", gender: "", usual: "", scores: Array(repeating: "", count: questionScores.count)) })
        }
        for (offset, row) in parsed.enumerated() {
            students[startRow + offset] = row
        }
    }

    func parsedClipboardStudents(from rows: [[String]]) -> [StudentRow] {
        guard !rows.isEmpty else { return [] }
        let hasHeader = rowLooksLikeHeader(rows[0])
        let dataRows = hasHeader ? Array(rows.dropFirst()) : rows
        guard !dataRows.isEmpty else { return [] }
        let mapping = hasHeader
            ? clipboardColumnMapping(headers: rows[0])
            : inferredClipboardMapping(firstRow: dataRows[0], questionCount: questionScores.count)
        var parsed: [StudentRow] = []
        for parts in dataRows {
            let row = parseClipboardStudentRow(parts, mapping: mapping)
            let hasIdentity = !row.studentId.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty || !row.name.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
            if hasIdentity { parsed.append(row) }
        }
        return parsed
    }

    func applyClipboardGrid(_ rows: [[String]], to table: NSTableView, startRow: Int, startColumn: Int) {
        for (rowOffset, parts) in rows.enumerated() {
            let targetRow = startRow + rowOffset
            guard targetRow >= 0, targetRow < table.numberOfRows else { continue }
            var targetColumn = startColumn
            for value in parts {
                while targetColumn < table.numberOfColumns, !isEditableTableCell(table, column: targetColumn) {
                    targetColumn += 1
                }
                guard targetColumn < table.numberOfColumns else { break }
                updateModelValue(value, in: table, row: targetRow, column: targetColumn)
                targetColumn += 1
            }
        }
    }

    @discardableResult
    func updateModelValue(_ value: String, in table: NSTableView, row: Int, column: Int) -> Bool {
        guard row >= 0, column >= 0, column < table.numberOfColumns else { return false }
        let col = table.tableColumns[column].identifier.rawValue
        if table === questionTypeTable, row < questionTypes.count {
            if col == "name" { questionTypes[row].name = value }
            if col == "count" { questionTypes[row].count = Int(value) ?? questionTypes[row].count }
            if col == "points" { questionTypes[row].points = value }
            return true
        }
        if table === knowledgeTable, row < knowledgeItems.count {
            if col == "name" { knowledgeItems[row].name = value }
            if col == "questionIds" { knowledgeItems[row].questionIds = value }
            return true
        }
        if table === targetTable, row < targetItems.count {
            if col == "name" { targetItems[row].name = value }
            if col == "questionIds" { targetItems[row].questionIds = value }
            return true
        }
        if table === studentTable, row < students.count {
            if col == "studentId" { students[row].studentId = value }
            else if col == "name" { students[row].name = value }
            else if col == "gender" { students[row].gender = value }
            else if col == "usual" { students[row].usual = value }
            else if col.hasPrefix("q:"),
                    let idx = questionScores.firstIndex(where: { $0.qid == String(col.dropFirst(2)) }),
                    idx < students[row].scores.count {
                students[row].scores[idx] = value
            }
            return true
        }
        return false
    }

    @discardableResult
    func updateModelFromField(_ field: NSTextField, identifier: String, reloadTables: Bool, refresh: Bool) -> Bool {
        let parts = identifier.split(separator: "|", maxSplits: 2).map(String.init)
        guard parts.count == 3, let row = Int(parts[1]) else { return false }
        let col = parts[2]
        let value = currentText(in: field)
        var shouldRebuildStudentTable = false
        var didUpdate = false
        if identifier.contains("\(ObjectIdentifier(questionTypeTable).hashValue)") && row < questionTypes.count {
            if col == "name" { questionTypes[row].name = value }
            if col == "count" { questionTypes[row].count = Int(value) ?? questionTypes[row].count }
            if col == "points" { questionTypes[row].points = value }
            shouldRebuildStudentTable = true
            didUpdate = true
        } else if identifier.contains("\(ObjectIdentifier(knowledgeTable).hashValue)") && row < knowledgeItems.count {
            if col == "name" { knowledgeItems[row].name = value }
            if col == "questionIds" { knowledgeItems[row].questionIds = value }
            didUpdate = true
        } else if identifier.contains("\(ObjectIdentifier(targetTable).hashValue)") && row < targetItems.count {
            if col == "name" { targetItems[row].name = value }
            if col == "questionIds" { targetItems[row].questionIds = value }
            didUpdate = true
        } else if identifier.contains("\(ObjectIdentifier(studentTable).hashValue)") && row < students.count {
            if col == "studentId" { students[row].studentId = value }
            else if col == "name" { students[row].name = value }
            else if col == "gender" { students[row].gender = value }
            else if col == "usual" { students[row].usual = value }
            else if col.hasPrefix("q:"),
                    let idx = questionScores.firstIndex(where: { $0.qid == String(col.dropFirst(2)) }),
                    idx < students[row].scores.count {
                students[row].scores[idx] = value
            }
            didUpdate = true
        }
        if shouldRebuildStudentTable {
            rebuildQuestionsAndStudents(resetStudents: false)
            if reloadTables {
                configureStudentTable()
                questionTypeTable.reloadData()
            }
        }
        if refresh { recalculateAndReload() }
        if didUpdate { scheduleAutosave() }
        return didUpdate
    }

    func currentText(in field: NSTextField) -> String {
        if let editor = field.currentEditor() {
            return editor.string
        }
        return field.stringValue
    }

    func direction(from commandSelector: Selector) -> TableNavigationDirection? {
        switch commandSelector {
        case #selector(NSResponder.moveUp(_:)):
            return .up
        case #selector(NSResponder.moveDown(_:)):
            return .down
        case #selector(NSResponder.moveLeft(_:)):
            return .left
        case #selector(NSResponder.moveRight(_:)):
            return .right
        case #selector(NSResponder.insertTab(_:)):
            return .right
        case #selector(NSResponder.insertBacktab(_:)):
            return .left
        default:
            return nil
        }
    }

    func formTextField(_ field: NavigableFormTextField, move direction: TableNavigationDirection, currentText: String?) -> Bool {
        guard let index = basicSettingFields.firstIndex(where: { $0 === field }) else { return false }
        field.stringValue = currentText ?? self.currentText(in: field)

        let targetIndex: Int
        switch direction {
        case .up, .left:
            targetIndex = max(index - 1, 0)
        case .down, .right:
            targetIndex = min(index + 1, basicSettingFields.count - 1)
        }

        guard targetIndex != index else { return true }
        focusFormField(basicSettingFields[targetIndex])
        return true
    }

    func focusFormField(_ field: NavigableFormTextField) {
        DispatchQueue.main.async {
            self.window?.makeFirstResponder(field)
            DispatchQueue.main.async {
                guard let editor = field.currentEditor() else { return }
                editor.selectedRange = NSRange(location: (editor.string as NSString).length, length: 0)
            }
        }
    }

    func tableTextField(_ field: NavigableTableTextField, move direction: TableNavigationDirection) -> Bool {
        guard let identifier = field.identifier?.rawValue,
              let location = tableLocation(from: identifier) else { return false }
        guard let target = nextEditableCell(in: location.table, row: location.row, column: location.column, direction: direction) else { return true }

        updateModelFromField(field, identifier: identifier, reloadTables: false, refresh: false)
        isNavigatingTableCell = true
        location.table.window?.makeFirstResponder(location.table)
        DispatchQueue.main.async {
            self.focusEditableCell(in: location.table, row: target.row, column: target.column)
        }
        return true
    }

    func control(_ control: NSControl, textView: NSTextView, doCommandBy commandSelector: Selector) -> Bool {
        let direction = direction(from: commandSelector)
        guard let direction else { return false }

        if let field = control as? NavigableFormTextField {
            return formTextField(field, move: direction, currentText: textView.string)
        }

        guard let field = control as? NavigableTableTextField else { return false }
        field.stringValue = textView.string
        return tableTextField(field, move: direction)
    }

    func tableLocation(from identifier: String) -> (table: NSTableView, row: Int, column: Int)? {
        let parts = identifier.split(separator: "|", maxSplits: 2).map(String.init)
        guard parts.count == 3, let row = Int(parts[1]) else { return nil }
        guard let table = tableForIdentifierHash(parts[0]),
              let column = table.tableColumns.firstIndex(where: { $0.identifier.rawValue == parts[2] }) else { return nil }
        return (table, row, column)
    }

    func tableForIdentifierHash(_ hash: String) -> NSTableView? {
        let tables = [questionTypeTable, knowledgeTable, targetTable, studentTable]
        return tables.first { "\(ObjectIdentifier($0).hashValue)" == hash }
    }

    func moveFocus(in table: NSTableView, row: Int, column: Int, direction: TableNavigationDirection) {
        guard table.numberOfRows > 0, table.numberOfColumns > 0 else { return }
        guard let target = nextEditableCell(in: table, row: row, column: column, direction: direction) else { return }
        focusEditableCell(in: table, row: target.row, column: target.column)
    }

    func focusEditableCell(in table: NSTableView, row nextRow: Int, column nextColumn: Int) {
        guard nextRow >= 0, nextRow < table.numberOfRows, nextColumn >= 0, nextColumn < table.numberOfColumns else {
            isNavigatingTableCell = false
            return
        }

        table.selectRowIndexes(IndexSet(integer: nextRow), byExtendingSelection: false)
        table.scrollRowToVisible(nextRow)
        table.scrollColumnToVisible(nextColumn)

        DispatchQueue.main.async {
            guard nextRow < table.numberOfRows, nextColumn < table.numberOfColumns else {
                self.isNavigatingTableCell = false
                return
            }
            table.window?.makeFirstResponder(table)
            table.editColumn(nextColumn, row: nextRow, with: nil, select: true)
            DispatchQueue.main.async {
                guard nextRow < table.numberOfRows, nextColumn < table.numberOfColumns else {
                    self.isNavigatingTableCell = false
                    return
                }
                if let cellView = table.view(atColumn: nextColumn, row: nextRow, makeIfNecessary: true) {
                    let targetField = self.firstTextField(in: cellView)
                    if let targetField {
                        table.window?.makeFirstResponder(targetField)
                        targetField.selectText(nil)
                    }
                }
                self.isNavigatingTableCell = false
            }
        }
    }

    func firstTextField(in view: NSView) -> NSTextField? {
        if let field = view as? NSTextField { return field }
        for subview in view.subviews {
            if let field = firstTextField(in: subview) { return field }
        }
        return nil
    }

    func nextEditableCell(in table: NSTableView, row: Int, column: Int, direction: TableNavigationDirection) -> (row: Int, column: Int)? {
        var nextRow = row
        var nextColumn = column
        let maxSteps = max(table.numberOfRows * table.numberOfColumns, 1)

        for _ in 0..<maxSteps {
            let advanced = advanceCell(in: table, row: &nextRow, column: &nextColumn, direction: direction)
            guard advanced else { return nil }
            if isEditableTableCell(table, column: nextColumn) {
                return (nextRow, nextColumn)
            }
        }
        return nil
    }

    func advanceCell(in table: NSTableView, row: inout Int, column: inout Int, direction: TableNavigationDirection) -> Bool {
        switch direction {
        case .up:
            guard row > 0 else { return false }
            row -= 1
        case .down:
            guard row < table.numberOfRows - 1 else { return false }
            row += 1
        case .left:
            if column > 0 {
                column -= 1
            } else if row > 0 {
                row -= 1
                column = table.numberOfColumns - 1
            } else {
                return false
            }
        case .right:
            if column < table.numberOfColumns - 1 {
                column += 1
            } else if row < table.numberOfRows - 1 {
                row += 1
                column = 0
            } else {
                return false
            }
        }
        return true
    }

    func isEditableTableCell(_ table: NSTableView, column: Int) -> Bool {
        guard column >= 0, column < table.numberOfColumns else { return false }
        let id = table.tableColumns[column].identifier.rawValue
        if table === studentTable { return isEditableStudentColumn(id) }
        return table === questionTypeTable || table === knowledgeTable || table === targetTable
    }

    func scoreValue(_ text: String) -> Double {
        return Double(text.trimmingCharacters(in: .whitespacesAndNewlines)) ?? 0
    }

    func paperTotalScore() -> Double {
        questionScores.map { $0.maxScore }.reduce(0, +)
    }

    func updateQuestionTotalLabel() {
        let paperTotal = paperTotalScore()
        let typeParts = questionTypes.map { type -> String in
            let maxScore = questionScores.filter { $0.typeName == type.name }.map { $0.maxScore }.reduce(0, +)
            return "\(type.name)：\(type.count)题/\(maxScore.clean)分"
        }.joined(separator: "    ")
        questionTotalLabel.stringValue = "题目总数：\(questionScores.count)    试卷总分：\(paperTotal.clean)分    \(typeParts)"
    }

    func finalScore(_ student: StudentRow) -> Double {
        student.scores.map(scoreValue).reduce(0, +)
    }

    func typeScore(_ student: StudentRow, typeName: String) -> Double {
        var total = 0.0
        for (idx, q) in questionScores.enumerated() where q.typeName == typeName {
            if idx < student.scores.count { total += scoreValue(student.scores[idx]) }
        }
        return total
    }

    func totalScore(_ student: StudentRow) -> Double {
        let usualWeight = Double(usualWeightField.stringValue) ?? 0.3
        let finalWeight = Double(finalWeightField.stringValue) ?? 0.7
        return scoreValue(student.usual) * usualWeight + finalScore(student) * finalWeight
    }

    func validStudents() -> [StudentRow] {
        students.filter { !$0.studentId.trimmingCharacters(in: .whitespaces).isEmpty || !$0.name.trimmingCharacters(in: .whitespaces).isEmpty }
    }

    @objc func applyStudentCount() {
        rebuildQuestionsAndStudents(resetStudents: false)
        configureStudentTable()
        studentTable.reloadData()
        recalculateAndReload()
        scheduleAutosave()
        saveAutosavedDraft()
    }

    @objc func applyQuestionTypes() {
        rebuildQuestionsAndStudents(resetStudents: false)
        configureStudentTable()
        questionTypeTable.reloadData()
        studentTable.reloadData()
        recalculateAndReload()
        scheduleAutosave()
    }

    @objc func chooseOutputDirectory() {
        let panel = NSOpenPanel()
        panel.canChooseFiles = false
        panel.canChooseDirectories = true
        panel.allowsMultipleSelection = false
        panel.canCreateDirectories = true
        panel.directoryURL = URL(fileURLWithPath: outputField.stringValue, isDirectory: true)
        if panel.runModal() == .OK, let url = panel.url {
            outputField.stringValue = url.path
            scheduleAutosave()
        }
    }

    @objc func addQuestionType() { questionTypes.append(QuestionType(name: "新题型", count: 1, points: "10")); applyQuestionTypes() }
    @objc func deleteQuestionType() { if questionTypeTable.selectedRow >= 0 { questionTypes.remove(at: questionTypeTable.selectedRow); questionTypeTable.reloadData(); applyQuestionTypes() } }
    @objc func addKnowledge() {
        knowledgeItems.append(GroupItem(name: "新知识点", questionIds: "Q1"))
        knowledgeTable.reloadData()
        selectAndEditRow(in: knowledgeTable, row: knowledgeItems.count - 1)
        scheduleAutosave()
    }

    @objc func deleteKnowledge() {
        let row = knowledgeTable.selectedRow
        guard row >= 0, knowledgeItems.indices.contains(row) else {
            showAlert("请选择知识点", "请先在知识点表中点选要删除的一行，再点击“- 删除选中的知识点”。")
            return
        }
        knowledgeItems.remove(at: row)
        knowledgeTable.reloadData()
        selectNearbyRow(in: knowledgeTable, preferredRow: row, rowCount: knowledgeItems.count)
        recalculateAndReload()
        scheduleAutosave()
    }

    @objc func addTarget() {
        targetItems.append(GroupItem(name: "新课程目标", questionIds: "Q1"))
        targetTable.reloadData()
        selectAndEditRow(in: targetTable, row: targetItems.count - 1)
        scheduleAutosave()
    }

    @objc func deleteTarget() {
        let row = targetTable.selectedRow
        guard row >= 0, targetItems.indices.contains(row) else {
            showAlert("请选择课程目标", "请先在课程目标表中点选要删除的一行，再点击“- 删除选中的课程目标”。")
            return
        }
        targetItems.remove(at: row)
        targetTable.reloadData()
        selectNearbyRow(in: targetTable, preferredRow: row, rowCount: targetItems.count)
        recalculateAndReload()
        scheduleAutosave()
    }
    @objc func addStudent() { students.append(StudentRow(studentId: "", name: "", gender: "", usual: "", scores: Array(repeating: "", count: questionScores.count))); studentTable.reloadData(); scheduleAutosave() }
    @objc func deleteStudent() { if studentTable.selectedRow >= 0 { students.remove(at: studentTable.selectedRow); studentTable.reloadData(); recalculateAndReload(); scheduleAutosave() } }

    func selectAndEditRow(in tableView: NSTableView, row: Int) {
        guard row >= 0, row < tableView.numberOfRows else { return }
        tableView.selectRowIndexes(IndexSet(integer: row), byExtendingSelection: false)
        tableView.scrollRowToVisible(row)
        DispatchQueue.main.async {
            tableView.window?.makeFirstResponder(tableView)
            tableView.editColumn(0, row: row, with: nil, select: true)
        }
    }

    func selectNearbyRow(in tableView: NSTableView, preferredRow: Int, rowCount: Int) {
        guard rowCount > 0 else { return }
        let nextRow = min(max(preferredRow, 0), rowCount - 1)
        tableView.selectRowIndexes(IndexSet(integer: nextRow), byExtendingSelection: false)
        tableView.scrollRowToVisible(nextRow)
    }

    @objc func importStudentsFromClipboard() {
        guard let text = NSPasteboard.general.string(forType: .string), !text.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty else {
            showAlert("未检测到学生信息", "请先在 Excel、Numbers 或 WPS 中复制包含“学号、姓名、性别”的学生信息。")
            return
        }
        presentStudentImportReview(for: text)
    }

    func presentStudentImportReview(for text: String) {
        do {
            let plan = try runStudentImportPlan(text: text)
            let summary = plan["summary"] as? [String: Any] ?? [:]
            let preview = (plan["preview"] as? [[String: Any]] ?? []).prefix(8).map { row in
                let status = row["status"] as? String ?? ""
                let id = row["student_id"] as? String ?? ""
                let name = row["name"] as? String ?? ""
                return "\(status)  \(id)  \(name)"
            }.joined(separator: "\n")
            let alert = NSAlert()
            alert.messageText = "确认批量导入学生信息"
            alert.informativeText = "匹配更新：\(summary["matched"] as? Int ?? 0) 人；新增：\(summary["new"] as? Int ?? 0) 人；跳过：\(summary["skipped"] as? Int ?? 0) 行。\n\n\(preview.isEmpty ? "没有可导入的有效学生。" : preview)\n\n确认后会保留已有学生的平时分和题目成绩；导入前会自动保留一份本课程快照。"
            alert.addButton(withTitle: "确认导入")
            alert.addButton(withTitle: "取消")
            guard alert.runModal() == .alertFirstButtonReturn else { return }
            applyStudentImportPlan(plan)
        } catch {
            showAlert("学生信息未导入", "\(error.localizedDescription)\n\n现有学生成绩没有改变。")
        }
    }

    func runStudentImportPlan(text: String) throws -> [String: Any] {
        let payload: [String: Any] = [
            "text": text,
            "existing_students": students.map { ["student_id": $0.studentId, "name": $0.name, "gender": $0.gender, "usual": $0.usual, "scores": $0.scores] },
            "question_ids": questionScores.map(\.qid)
        ]
        let configURL = URL(fileURLWithPath: NSTemporaryDirectory()).appendingPathComponent("student_import_\(UUID().uuidString).json")
        defer { try? FileManager.default.removeItem(at: configURL) }
        try JSONSerialization.data(withJSONObject: payload, options: [.prettyPrinted]).write(to: configURL, options: [.atomic])

        if let backendExecutable = findBackendExecutable() {
            return try runBackendExecutable(backendExecutable, arguments: ["plan-students", configURL.path], currentDirectory: backendExecutable.deletingLastPathComponent())
        }
        guard let plannerURL = findProjectFile("student_import_plan.py") else {
            throw generationError("找不到学生信息导入模块。请使用完整的新版应用包。")
        }
        let process = Process()
        process.executableURL = URL(fileURLWithPath: pythonPath(near: plannerURL))
        process.arguments = [plannerURL.path, configURL.path]
        process.currentDirectoryURL = plannerURL.deletingLastPathComponent()
        let pipe = Pipe()
        process.standardOutput = pipe
        process.standardError = pipe
        try process.run()
        process.waitUntilExit()
        let output = String(data: pipe.fileHandleForReading.readDataToEndOfFile(), encoding: .utf8) ?? ""
        guard process.terminationStatus == 0,
              let data = output.data(using: .utf8),
              let result = try JSONSerialization.jsonObject(with: data) as? [String: Any],
              result["ok"] as? Bool == true else {
            throw generationError(output.isEmpty ? "学生信息预览失败。" : output)
        }
        return result
    }

    func applyStudentImportPlan(_ plan: [String: Any]) {
        guard let importedStudents = plan["students"] as? [[String: Any]] else {
            showAlert("学生信息未导入", "导入预览数据不完整，现有成绩没有改变。")
            return
        }
        saveImportSnapshot()
        students = decodeStudents(importedStudents)
        studentCountField.stringValue = "\(students.count)"
        configureStudentTable()
        studentTable.reloadData()
        recalculateAndReload()
        flushAndSaveCurrentSubject(reason: "学生信息批量导入完成")
    }

    func decodeStudents(_ items: [[String: Any]]) -> [StudentRow] {
        items.map { item in
            let rawScores = item["scores"] as? [String] ?? []
            var scores = Array(repeating: "", count: questionScores.count)
            for index in 0..<min(scores.count, rawScores.count) { scores[index] = rawScores[index] }
            return StudentRow(
                studentId: item["student_id"] as? String ?? "",
                name: item["name"] as? String ?? "",
                gender: item["gender"] as? String ?? "",
                usual: item["usual"] as? String ?? "",
                scores: scores
            )
        }
    }

    @objc func importFromExcelWorkbook() {
        let panel = NSOpenPanel()
        panel.canChooseFiles = true
        panel.canChooseDirectories = false
        panel.allowsMultipleSelection = false
        if #available(macOS 11.0, *) {
            panel.allowedContentTypes = [UTType(filenameExtension: "xlsx")].compactMap { $0 }
        } else {
            panel.allowedFileTypes = ["xlsx"]
        }
        panel.directoryURL = URL(fileURLWithPath: outputField.stringValue, isDirectory: true)
        if panel.runModal() != .OK { return }
        guard let url = panel.url else { return }
        do {
            saveImportSnapshot()
            let imported = try runWorkbookImport(url)
            applyImportedWorkbook(imported)
            flushAndSaveCurrentSubject(reason: "Excel 同步完成")
            showAlert("Excel 成绩已同步到 App", "已读取：\n\(url.path)\n\n现在可以在 App 中继续修改，或直接重新生成统计报告和 Word 达成度报告。")
        } catch {
            showAlert("Excel 同步失败", "\(error)")
        }
    }

    func runWorkbookImport(_ workbookURL: URL) throws -> [String: Any] {
        if let backendExecutable = findBackendExecutable() {
            let result = try runBackendExecutable(backendExecutable, arguments: ["import", workbookURL.path], currentDirectory: backendExecutable.deletingLastPathComponent())
            try validateImportedWorkbookPayload(result)
            return result
        }
        guard let importerURL = findProjectFile("backend_import_workbook.py") else {
            throw generationError("找不到 backend_import_workbook.py。请使用完整的新版应用包。")
        }
        let python = pythonPath(near: importerURL)
        let process = Process()
        process.executableURL = URL(fileURLWithPath: python)
        process.arguments = [importerURL.path, workbookURL.path]
        process.currentDirectoryURL = importerURL.deletingLastPathComponent()
        let pipe = Pipe()
        process.standardOutput = pipe
        process.standardError = pipe
        try process.run()
        process.waitUntilExit()
        let output = String(data: pipe.fileHandleForReading.readDataToEndOfFile(), encoding: .utf8) ?? ""
        guard process.terminationStatus == 0,
              let jsonData = output.data(using: .utf8),
              let result = try JSONSerialization.jsonObject(with: jsonData) as? [String: Any],
              result["ok"] as? Bool == true else {
            throw generationError(output.isEmpty ? "Excel 导入失败，但没有返回错误信息。" : output)
        }
        try validateImportedWorkbookPayload(result)
        return result
    }

    func applyImportedWorkbook(_ data: [String: Any]) {
        if let value = data["course_name"] as? String, !value.isEmpty { courseField.stringValue = value }
        if let value = data["class_name"] as? String, !value.isEmpty { classField.stringValue = value }
        if let value = data["usual_weight"] as? Double { usualWeightField.stringValue = String(format: "%.2f", value) }
        if let value = data["final_weight"] as? Double { finalWeightField.stringValue = String(format: "%.2f", value) }
        if let value = data["student_count"] as? Int { studentCountField.stringValue = "\(value)" }

        if let importedTypes = data["question_types"] as? [[String: Any]], !importedTypes.isEmpty {
            questionTypes = importedTypes.compactMap { item in
                guard let name = item["name"] as? String, !name.isEmpty else { return nil }
                let count = item["count"] as? Int ?? Int(item["count"] as? Double ?? 0)
                let points = item["points"] as? String ?? "0"
                return count > 0 ? QuestionType(name: name, count: count, points: points) : nil
            }
        }
        rebuildQuestionsAndStudents(resetStudents: true)

        if let importedKnowledge = data["knowledge_points"] as? [[String: Any]] {
            knowledgeItems = importedKnowledge.compactMap { item in
                guard let name = item["name"] as? String, !name.isEmpty else { return nil }
                return GroupItem(name: name, questionIds: item["question_ids"] as? String ?? "")
            }
        }
        if let importedTargets = data["target_points"] as? [[String: Any]] {
            targetItems = importedTargets.compactMap { item in
                guard let name = item["name"] as? String, !name.isEmpty else { return nil }
                return GroupItem(name: name, questionIds: item["question_ids"] as? String ?? "")
            }
        }
        if let importedStudents = data["students"] as? [[String: Any]], !importedStudents.isEmpty {
            students = importedStudents.map { item in
                let rawScores = item["scores"] as? [String] ?? []
                var scores = Array(repeating: "", count: questionScores.count)
                for index in 0..<min(scores.count, rawScores.count) { scores[index] = rawScores[index] }
                return StudentRow(
                    studentId: item["student_id"] as? String ?? "",
                    name: item["name"] as? String ?? "",
                    gender: item["gender"] as? String ?? "",
                    usual: item["usual"] as? String ?? "",
                    scores: scores
                )
            }
            studentCountField.stringValue = "\(students.count)"
        }
        configureStudentTable()
        questionTypeTable.reloadData()
        knowledgeTable.reloadData()
        targetTable.reloadData()
        studentTable.reloadData()
        recalculateAndReload()
        scheduleAutosave()
    }

    func parseClipboardRows(_ text: String) -> [[String]] {
        text
            .split(whereSeparator: \.isNewline)
            .map { line in
                line.split(separator: "\t", omittingEmptySubsequences: false)
                    .map { String($0).trimmingCharacters(in: .whitespacesAndNewlines) }
            }
            .filter { !$0.allSatisfy { $0.isEmpty } }
    }

    func normalizedHeader(_ text: String) -> String {
        text
            .lowercased()
            .replacingOccurrences(of: " ", with: "")
            .replacingOccurrences(of: "　", with: "")
            .replacingOccurrences(of: "（", with: "(")
            .replacingOccurrences(of: "）", with: ")")
    }

    func rowLooksLikeHeader(_ row: [String]) -> Bool {
        let normalized = row.map(normalizedHeader)
        let headerHits = normalized.filter { value in
            value == "序号" ||
            value == "编号" ||
            value.contains("学号") ||
            value.contains("姓名") ||
            value.contains("性别") ||
            value.contains("平时") ||
            value.contains("期末") ||
            value.contains("总评") ||
            questionHeaderIndex(value) != nil
        }
        return headerHits.count >= 2
    }

    func inferredClipboardMapping(firstRow row: [String], questionCount: Int) -> ClipboardColumnMapping {
        let hasLeadingIndex = firstClipboardColumnLooksLikeIndex(row)
        let base = hasLeadingIndex ? 1 : 0
        let genderColumn: Int
        let nameColumn: Int
        let studentIdColumn: Int?

        if looksLikeGender(valueAt(row, base + 2)) {
            studentIdColumn = base
            nameColumn = base + 1
            genderColumn = base + 2
        } else if looksLikeGender(valueAt(row, base + 1)) {
            studentIdColumn = nil
            nameColumn = base
            genderColumn = base + 1
        } else {
            studentIdColumn = base
            nameColumn = base + 1
            genderColumn = base + 2
        }

        let usualColumn = genderColumn + 1
        return ClipboardColumnMapping(
            studentId: studentIdColumn,
            name: nameColumn,
            gender: genderColumn,
            usual: usualColumn,
            questions: (0..<questionCount).map { usualColumn + 1 + $0 }
        )
    }

    func firstClipboardColumnLooksLikeIndex(_ row: [String]) -> Bool {
        guard row.count >= 4 else { return false }
        let first = valueAt(row, 0)
        guard let number = Int(first), number > 0, number < 10000 else { return false }
        if looksLikeGender(valueAt(row, 3)) { return true }
        if looksLikeGender(valueAt(row, 2)) { return true }
        let second = valueAt(row, 1)
        let third = valueAt(row, 2)
        return looksLikeStudentId(second) && !looksLikeStudentId(third)
    }

    func valueAt(_ row: [String], _ index: Int) -> String {
        guard index >= 0, index < row.count else { return "" }
        return row[index].trimmingCharacters(in: .whitespacesAndNewlines)
    }

    func looksLikeGender(_ value: String) -> Bool {
        let normalized = normalizedHeader(value)
        return normalized == "男" || normalized == "女" || normalized == "m" || normalized == "f" || normalized == "male" || normalized == "female"
    }

    func looksLikeStudentId(_ value: String) -> Bool {
        let trimmed = value.trimmingCharacters(in: .whitespacesAndNewlines)
        guard trimmed.count >= 4 else { return false }
        let digits = trimmed.filter { $0.isNumber }
        return digits.count >= 4
    }

    func clipboardColumnMapping(headers: [String]) -> ClipboardColumnMapping {
        var mapping = ClipboardColumnMapping(studentId: nil, name: nil, gender: nil, usual: nil, questions: Array(repeating: nil, count: questionScores.count))
        for (index, rawHeader) in headers.enumerated() {
            let header = normalizedHeader(rawHeader)
            if header.isEmpty { continue }
            if header == "序号" || header == "编号" || header == "index" || header == "no." || header == "no" {
                continue
            }
            if mapping.studentId == nil, header == "学号" || header.contains("学号") || header == "studentid" || header == "id" {
                mapping.studentId = index
                continue
            }
            if mapping.name == nil, header == "姓名" || header.contains("学生姓名") || header == "name" {
                mapping.name = index
                continue
            }
            if mapping.gender == nil, header == "性别" || header == "gender" {
                mapping.gender = index
                continue
            }
            if mapping.usual == nil, header.contains("平时") || header.contains("过程") || header == "usual" {
                mapping.usual = index
                continue
            }
            if header.contains("期末") || header.contains("总评") || header.contains("总分") || header.contains("平均") || header.contains("得分率") {
                continue
            }
            if let qIndex = questionHeaderIndex(header), qIndex >= 0, qIndex < questionScores.count {
                mapping.questions[qIndex] = index
            }
        }
        if !mapping.questions.contains(where: { $0 != nil }) {
            var cursor = max((mapping.usual ?? 3) + 1, 4)
            for qIndex in 0..<questionScores.count {
                while cursor < headers.count {
                    let header = normalizedHeader(headers[cursor])
                    if header.contains("期末") || header.contains("总评") || header.contains("总分") {
                        cursor += 1
                    } else {
                        break
                    }
                }
                mapping.questions[qIndex] = cursor < headers.count ? cursor : nil
                cursor += 1
            }
        }
        return mapping
    }

    func questionHeaderIndex(_ header: String) -> Int? {
        let cleaned = header
            .replacingOccurrences(of: "第", with: "")
            .replacingOccurrences(of: "题", with: "")
            .replacingOccurrences(of: "得分", with: "")
            .replacingOccurrences(of: "分", with: "")
        if cleaned.hasPrefix("q") {
            let digits = cleaned.dropFirst().prefix { $0.isNumber }
            if let number = Int(digits), number > 0 { return number - 1 }
        }
        if cleaned.hasPrefix("q") == false,
           let number = Int(cleaned.prefix { $0.isNumber }),
           number > 0,
           header.contains("题") {
            return number - 1
        }
        return nil
    }

    func parseClipboardStudentRow(_ parts: [String], mapping: ClipboardColumnMapping) -> StudentRow {
        func value(_ index: Int?) -> String {
            guard let index, index >= 0, index < parts.count else { return "" }
            return parts[index]
        }
        var scores = Array(repeating: "", count: questionScores.count)
        for qIndex in 0..<questionScores.count {
            scores[qIndex] = value(mapping.questions[qIndex])
        }
        return StudentRow(
            studentId: value(mapping.studentId),
            name: value(mapping.name),
            gender: value(mapping.gender),
            usual: value(mapping.usual),
            scores: scores
        )
    }

    func appSupportDirectory() -> URL {
        let base = FileManager.default.urls(for: .applicationSupportDirectory, in: .userDomainMask).first
            ?? URL(fileURLWithPath: NSHomeDirectory()).appendingPathComponent("Library/Application Support")
        let directory = base.appendingPathComponent("学生一体化成绩系统", isDirectory: true)
        try? FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true)
        return directory
    }

    func courseIndexURL() -> URL {
        appSupportDirectory().appendingPathComponent("课程记录索引.json")
    }

    func subjectIndexURL() -> URL {
        appSupportDirectory().appendingPathComponent("科目草稿索引.json")
    }

    func subjectDraftDirectory() -> URL {
        let directory = appSupportDirectory().appendingPathComponent("科目草稿", isDirectory: true)
        try? FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true)
        return directory
    }

    func autosaveDraftURL(subjectID: String? = nil) -> URL {
        let id = sanitizedSubjectID(subjectID ?? currentSubjectID)
        return subjectDraftDirectory().appendingPathComponent("\(id).json")
    }

    func scheduleAutosave() {
        if isRestoringAutosave { return }
        saveStatusLabel.stringValue = "正在自动保存..."
        autosaveWorkItem?.cancel()
        let item = DispatchWorkItem { [weak self] in
            self?.saveAutosavedDraft()
        }
        autosaveWorkItem = item
        DispatchQueue.main.asyncAfter(deadline: .now() + 0.6, execute: item)
    }

    func saveAutosavedDraft() {
        autosaveWorkItem?.cancel()
        autosaveWorkItem = nil
        var config = buildConfig(includeBlankStudents: true)
        config["autosaved_at"] = ISO8601DateFormatter().string(from: Date())
        config["subject_id"] = currentSubjectID
        var saved = false
        if let data = try? JSONSerialization.data(withJSONObject: config, options: [.prettyPrinted]) {
            do {
                try data.write(to: autosaveDraftURL(), options: [.atomic])
                saved = true
            } catch {
                saved = false
            }
        }
        upsertSubjectDraft(id: currentSubjectID, name: subjectDisplayName(from: config), updatedAt: config["autosaved_at"] as? String ?? "")
        saveSubjectIndex()
        updateSubjectPopup()
        let time = DateFormatter.localizedString(from: Date(), dateStyle: .none, timeStyle: .medium)
        saveStatusLabel.stringValue = saved ? "已自动保存 \(time)" : "自动保存失败，请点击“保存当前科目”重试"
    }

    func flushAndSaveCurrentSubject(reason: String) {
        window?.makeFirstResponder(nil)
        saveAutosavedDraft()
    }

    func saveImportSnapshot() {
        flushAndSaveCurrentSubject(reason: "导入前")
        let directory = subjectDraftDirectory().appendingPathComponent("导入前备份", isDirectory: true)
        try? FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true)
        let stamp = ISO8601DateFormatter().string(from: Date()).replacingOccurrences(of: ":", with: "-")
        let destination = directory.appendingPathComponent("\(sanitizedSubjectID(currentSubjectID))_\(stamp).json")
        try? FileManager.default.copyItem(at: autosaveDraftURL(), to: destination)
    }

    func restoreAutosavedDraft() {
        if subjectDrafts.isEmpty {
            migrateLegacyAutosaveIfNeeded()
        }
        if currentSubjectID == "default", let first = subjectDrafts.first {
            currentSubjectID = first.id
        }
        let url = autosaveDraftURL()
        guard let data = try? Data(contentsOf: url),
              let config = try? JSONSerialization.jsonObject(with: data) as? [String: Any] else { return }
        isRestoringAutosave = true
        applyConfigDictionary(config, autosaveAfterApply: false)
        isRestoringAutosave = false
    }

    func legacyAutosaveDraftURL() -> URL {
        appSupportDirectory().appendingPathComponent("自动保存草稿.json")
    }

    func loadSubjectIndex() {
        guard let data = try? Data(contentsOf: subjectIndexURL()),
              let items = try? JSONSerialization.jsonObject(with: data) as? [[String: Any]] else {
            subjectDrafts = []
            return
        }
        subjectDrafts = items.compactMap { item in
            guard let id = item["id"] as? String, !id.isEmpty else { return nil }
            return SubjectDraftRecord(
                id: id,
                name: item["name"] as? String ?? id,
                updatedAt: item["updated_at"] as? String ?? ""
            )
        }
    }

    func saveSubjectIndex() {
        let items = subjectDrafts.map { ["id": $0.id, "name": $0.name, "updated_at": $0.updatedAt] }
        if let data = try? JSONSerialization.data(withJSONObject: items, options: [.prettyPrinted]) {
            try? data.write(to: subjectIndexURL(), options: [.atomic])
        }
    }

    func upsertSubjectDraft(id: String, name: String, updatedAt: String) {
        let record = SubjectDraftRecord(id: id, name: name.isEmpty ? "未命名科目" : name, updatedAt: updatedAt)
        subjectDrafts.removeAll { $0.id == id }
        subjectDrafts.insert(record, at: 0)
    }

    func updateSubjectPopup() {
        isUpdatingSubjectPopup = true
        subjectPopup.removeAllItems()
        if subjectDrafts.isEmpty {
            subjectPopup.addItem(withTitle: "未命名科目")
            subjectPopup.lastItem?.representedObject = currentSubjectID
        } else {
            for record in subjectDrafts {
                subjectPopup.addItem(withTitle: record.name)
                subjectPopup.lastItem?.representedObject = record.id
            }
            if let index = subjectDrafts.firstIndex(where: { $0.id == currentSubjectID }) {
                subjectPopup.selectItem(at: index)
            }
        }
        isUpdatingSubjectPopup = false
    }

    func subjectDisplayName(from config: [String: Any]? = nil) -> String {
        let course = (config?["course_name"] as? String ?? courseField.stringValue).trimmingCharacters(in: .whitespacesAndNewlines)
        let klass = (config?["class_name"] as? String ?? classField.stringValue).trimmingCharacters(in: .whitespacesAndNewlines)
        let term = (config?["term"] as? String ?? termField.stringValue).trimmingCharacters(in: .whitespacesAndNewlines)
        let parts = [course, klass, term].filter { !$0.isEmpty }
        return parts.isEmpty ? "未命名科目" : parts.joined(separator: " - ")
    }

    func sanitizedSubjectID(_ id: String) -> String {
        let allowed = CharacterSet.alphanumerics.union(CharacterSet(charactersIn: "-_"))
        let scalars = id.unicodeScalars.map { allowed.contains($0) ? Character($0) : "_" }
        let value = String(scalars).trimmingCharacters(in: CharacterSet(charactersIn: "_"))
        return value.isEmpty ? "default" : value
    }

    func migrateLegacyAutosaveIfNeeded() {
        let legacy = legacyAutosaveDraftURL()
        guard FileManager.default.fileExists(atPath: legacy.path),
              !FileManager.default.fileExists(atPath: autosaveDraftURL(subjectID: "default").path),
              let data = try? Data(contentsOf: legacy),
              var config = try? JSONSerialization.jsonObject(with: data) as? [String: Any] else { return }
        config["subject_id"] = "default"
        if let out = try? JSONSerialization.data(withJSONObject: config, options: [.prettyPrinted]) {
            try? out.write(to: autosaveDraftURL(subjectID: "default"), options: [.atomic])
            upsertSubjectDraft(id: "default", name: subjectDisplayName(from: config), updatedAt: config["autosaved_at"] as? String ?? "")
            saveSubjectIndex()
        }
    }

    @objc func subjectSelectionChanged() {
        if isUpdatingSubjectPopup { return }
        guard let selectedID = subjectPopup.selectedItem?.representedObject as? String,
              selectedID != currentSubjectID else { return }
        flushAndSaveCurrentSubject(reason: "切换科目")
        loadSubjectDraft(id: selectedID)
    }

    @objc func saveCurrentSubjectNow() {
        flushAndSaveCurrentSubject(reason: "手动保存")
        showAlert("当前科目已保存", "已保存：\(subjectDisplayName())")
    }

    @objc func createNewSubject() {
        flushAndSaveCurrentSubject(reason: "新建科目前")
        currentSubjectID = "subject-\(UUID().uuidString)"
        resetForNewSubject()
        saveAutosavedDraft()
        updateSubjectPopup()
    }

    @objc func deleteCurrentSubject() {
        let alert = NSAlert()
        alert.messageText = "删除当前科目？"
        alert.informativeText = "仅删除本地草稿：\(subjectDisplayName())。\n\n已导出的 Excel、Word、PDF 和课程文件夹不会删除。"
        alert.addButton(withTitle: "删除")
        alert.addButton(withTitle: "取消")
        guard alert.runModal() == .alertFirstButtonReturn else { return }

        let draftURL = autosaveDraftURL()
        do {
            if FileManager.default.fileExists(atPath: draftURL.path) {
                try FileManager.default.removeItem(at: draftURL)
            }
            subjectDrafts.removeAll { $0.id == currentSubjectID }
            saveSubjectIndex()
            currentSubjectID = "subject-\(UUID().uuidString)"
            resetForNewSubject()
            saveAutosavedDraft()
            updateSubjectPopup()
            saveStatusLabel.stringValue = "已删除科目，已建立新的空白科目。"
        } catch {
            showAlert("删除科目失败", error.localizedDescription)
        }
    }

    func loadSubjectDraft(id: String) {
        currentSubjectID = id
        let url = autosaveDraftURL(subjectID: id)
        guard let data = try? Data(contentsOf: url),
              let config = try? JSONSerialization.jsonObject(with: data) as? [String: Any] else {
            resetForNewSubject()
            saveAutosavedDraft()
            return
        }
        isRestoringAutosave = true
        applyConfigDictionary(config, autosaveAfterApply: false)
        isRestoringAutosave = false
        currentCourseRecord = nil
        updateCourseArchiveLabel()
        updateSubjectPopup()
    }

    func resetForNewSubject() {
        isRestoringAutosave = true
        courseField.stringValue = "新科目"
        classField.stringValue = ""
        termField.stringValue = ""
        studentCountField.stringValue = "60"
        usualWeightField.stringValue = "0.30"
        finalWeightField.stringValue = "0.70"
        outputField.stringValue = "\(NSHomeDirectory())/Documents/学生课业成绩分析输出"
        selectedStatisticsSections = Set(StatisticsReportSection.allCases)
        syncStatisticsSectionCheckboxes()
        questionTypes = [
            QuestionType(name: "选择题", count: 10, points: "2"),
            QuestionType(name: "填空题", count: 5, points: "4"),
            QuestionType(name: "计算题", count: 4, points: "10"),
            QuestionType(name: "证明题", count: 2, points: "10")
        ]
        knowledgeItems = []
        targetItems = []
        students = []
        currentCourseRecord = nil
        rebuildQuestionsAndStudents(resetStudents: true)
        configureStudentTable()
        questionTypeTable.reloadData()
        knowledgeTable.reloadData()
        targetTable.reloadData()
        studentTable.reloadData()
        recalculateAndReload()
        updateCourseArchiveLabel()
        isRestoringAutosave = false
    }

    func loadCourseIndex() {
        let url = courseIndexURL()
        guard let data = try? Data(contentsOf: url),
              let items = try? JSONSerialization.jsonObject(with: data) as? [[String: Any]] else {
            recentCourseRecords = []
            return
        }
        recentCourseRecords = items.compactMap(courseRecord(from:))
        currentCourseRecord = recentCourseRecords.first
    }

    func saveCourseIndex() {
        let items = recentCourseRecords.map(courseRecordDictionary)
        if let data = try? JSONSerialization.data(withJSONObject: items, options: [.prettyPrinted]) {
            try? data.write(to: courseIndexURL())
        }
    }

    func rememberCourseRecord(from result: [String: Any]) {
        let record = CourseRecord(
            courseName: courseField.stringValue,
            className: classField.stringValue,
            term: termField.stringValue,
            courseDir: result["course_dir"] as? String ?? "",
            configPath: result["config_path"] as? String ?? "",
            xlsxPath: result["xlsx_path"] as? String ?? "",
            docxPath: result["docx_path"] as? String ?? "",
            updatedAt: ISO8601DateFormatter().string(from: Date())
        )
        guard !record.courseDir.isEmpty else { return }
        currentCourseRecord = record
        recentCourseRecords.removeAll { $0.courseDir == record.courseDir }
        recentCourseRecords.insert(record, at: 0)
        if recentCourseRecords.count > 20 {
            recentCourseRecords = Array(recentCourseRecords.prefix(20))
        }
        saveCourseIndex()
        updateCourseArchiveLabel()
    }

    func courseRecord(from item: [String: Any]) -> CourseRecord? {
        guard let courseDir = item["course_dir"] as? String, !courseDir.isEmpty else { return nil }
        return CourseRecord(
            courseName: item["course_name"] as? String ?? "",
            className: item["class_name"] as? String ?? "",
            term: item["term"] as? String ?? "",
            courseDir: courseDir,
            configPath: item["config_path"] as? String ?? "",
            xlsxPath: item["xlsx_path"] as? String ?? "",
            docxPath: item["docx_path"] as? String ?? "",
            updatedAt: item["updated_at"] as? String ?? ""
        )
    }

    func courseRecordDictionary(_ record: CourseRecord) -> [String: Any] {
        [
            "course_name": record.courseName,
            "class_name": record.className,
            "term": record.term,
            "course_dir": record.courseDir,
            "config_path": record.configPath,
            "xlsx_path": record.xlsxPath,
            "docx_path": record.docxPath,
            "updated_at": record.updatedAt
        ]
    }

    func updateCourseArchiveLabel() {
        if let record = currentCourseRecord, !record.courseDir.isEmpty {
            courseArchiveLabel.stringValue = """
当前课程：\(record.courseName.isEmpty ? courseField.stringValue : record.courseName)
课程文件夹：\(record.courseDir)
Excel：\(record.xlsxPath.isEmpty ? "尚未生成" : record.xlsxPath)
Word：\(record.docxPath.isEmpty ? "尚未生成" : record.docxPath)
"""
        } else {
            courseArchiveLabel.stringValue = "尚未生成课程流程文件。点击“生成 Excel 成绩统计报告”或“生成 Word 课程目标达成度分析报告”后，系统会为当前课程建立独立文件夹并记录在软件中。"
        }
    }

    @objc func openCurrentCourseFolder() {
        guard let record = currentCourseRecord, !record.courseDir.isEmpty else {
            showAlert("尚未生成课程文件夹", "请先生成 Excel 成绩统计报告或 Word 课程目标达成度分析报告。")
            return
        }
        NSWorkspace.shared.open(URL(fileURLWithPath: record.courseDir, isDirectory: true))
    }

    @objc func openRecentCourseConfig() {
        let panel = NSOpenPanel()
        panel.canChooseFiles = true
        panel.canChooseDirectories = false
        panel.allowsMultipleSelection = false
        panel.directoryURL = URL(fileURLWithPath: outputField.stringValue, isDirectory: true)
        if #available(macOS 11.0, *) {
            panel.allowedContentTypes = [UTType.json]
        } else {
            panel.allowedFileTypes = ["json"]
        }
        panel.message = "选择某门课文件夹中的“课程配置.json”，即可恢复这门课的设置和成绩。"
        if panel.runModal() != .OK { return }
        guard let url = panel.url else { return }
        do {
            try applyConfigFile(url)
            saveAutosavedDraft()
            showAlert("课程已打开", "已恢复课程配置：\n\(url.path)")
        } catch {
            showAlert("打开课程失败", "\(error)")
        }
    }

    func applyConfigFile(_ url: URL) throws {
        let data = try Data(contentsOf: url)
        guard let config = try JSONSerialization.jsonObject(with: data) as? [String: Any] else {
            throw generationError("课程配置文件格式不正确。")
        }
        applyConfigDictionary(config)
        let courseDir = url.deletingLastPathComponent().path
        currentCourseRecord = CourseRecord(
            courseName: courseField.stringValue,
            className: classField.stringValue,
            term: termField.stringValue,
            courseDir: courseDir,
            configPath: url.path,
            xlsxPath: (config["last_xlsx_path"] as? String) ?? "",
            docxPath: (config["last_docx_path"] as? String) ?? "",
            updatedAt: ISO8601DateFormatter().string(from: Date())
        )
        updateCourseArchiveLabel()
    }

    func applyConfigDictionary(_ config: [String: Any], autosaveAfterApply: Bool = true) {
        if let value = config["course_name"] as? String { courseField.stringValue = value }
        if let value = config["class_name"] as? String { classField.stringValue = value }
        if let value = config["term"] as? String { termField.stringValue = value }
        if let value = config["student_count"] as? Int { studentCountField.stringValue = "\(value)" }
        else if let value = config["student_count"] as? Double { studentCountField.stringValue = "\(Int(value))" }
        if let value = config["usual_weight"] as? Double { usualWeightField.stringValue = String(format: "%.2f", value) }
        if let value = config["final_weight"] as? Double { finalWeightField.stringValue = String(format: "%.2f", value) }
        if let value = config["output_dir"] as? String { outputField.stringValue = value }
        if let rawScale = config["score_entry_scale"] as? String, let savedScale = ScoreEntryScale(rawValue: rawScale) {
            scoreEntryScale = savedScale
            scoreEntryScaleControl.selectedSegment = savedScale == .compact ? 0 : savedScale == .enlarged ? 2 : 1
            studentTableHeightConstraint?.constant = savedScale.tableHeight
        }
        if let rawSections = config["statistics_sections"] as? [String] {
            let restored = Set(rawSections.compactMap(StatisticsReportSection.init(rawValue:)))
            selectedStatisticsSections = restored.isEmpty ? Set(StatisticsReportSection.allCases) : restored
            syncStatisticsSectionCheckboxes()
        }

        if let items = config["question_types"] as? [[String: Any]], !items.isEmpty {
            questionTypes = items.compactMap { item in
                guard let name = item["name"] as? String, !name.isEmpty else { return nil }
                let count = item["count"] as? Int ?? Int(item["count"] as? Double ?? 0)
                let points = item["points"] as? String ?? "0"
                return count > 0 ? QuestionType(name: name, count: count, points: points) : nil
            }
        }
        rebuildQuestionsAndStudents(resetStudents: true)

        if let items = config["knowledge_points"] as? [[String: Any]] {
            knowledgeItems = items.compactMap { item in
                guard let name = item["name"] as? String, !name.isEmpty else { return nil }
                return GroupItem(name: name, questionIds: item["question_ids"] as? String ?? "")
            }
        }
        if let items = config["target_points"] as? [[String: Any]] {
            targetItems = items.compactMap { item in
                guard let name = item["name"] as? String, !name.isEmpty else { return nil }
                return GroupItem(name: name, questionIds: item["question_ids"] as? String ?? "")
            }
        }
        if let items = config["students"] as? [[String: Any]] {
            students = items.map { item in
                let rawScores = item["scores"] as? [String] ?? []
                var scores = Array(repeating: "", count: questionScores.count)
                for index in 0..<min(scores.count, rawScores.count) { scores[index] = rawScores[index] }
                return StudentRow(
                    studentId: item["student_id"] as? String ?? "",
                    name: item["name"] as? String ?? "",
                    gender: item["gender"] as? String ?? "",
                    usual: item["usual"] as? String ?? "",
                    scores: scores
                )
            }
            studentCountField.stringValue = "\(students.count)"
        }
        repairPastedBlockStudentRowsIfNeeded()
        configureStudentTable()
        questionTypeTable.reloadData()
        knowledgeTable.reloadData()
        targetTable.reloadData()
        studentTable.reloadData()
        recalculateAndReload()
        if autosaveAfterApply { scheduleAutosave() }
    }

    func repairPastedBlockStudentRowsIfNeeded() {
        var repaired: [StudentRow] = []
        var changed = false
        for student in students {
            if student.studentId.contains("\t") || student.studentId.contains("\n") || student.studentId.contains("\r") {
                let rows = parseClipboardRows(student.studentId)
                let parsed = parsedClipboardStudents(from: rows)
                if !parsed.isEmpty {
                    repaired.append(contentsOf: parsed)
                    changed = true
                } else {
                    repaired.append(student)
                }
            } else {
                repaired.append(student)
            }
        }
        if changed {
            students = repaired
            studentCountField.stringValue = "\(students.count)"
        }
    }

    @objc func recalculateAndReload() {
        studentTable.reloadData()
        updateQuestionTotalLabel()
        let valid = validStudents()
        let finals = valid.map(finalScore)
        let paperTotal = paperTotalScore()
        gradeSummaryText.string = gradeStatisticsSummary(valid: valid, finals: finals, paperTotal: paperTotal)
        attainmentSummaryText.string = attainmentSummary(valid: valid, paperTotal: paperTotal)
        updateChartPreview(valid: valid, finals: finals)
    }

    func updateChartPreview(valid: [StudentRow], finals: [Double]) {
        chartPreviewView.series = []
        if finals.isEmpty {
            chartPreviewView.normalDistribution = nil
            return
        }
        chartPreviewView.normalDistribution = NormalDistributionPreview(
            scores: finals,
            mean: average(finals),
            standardDeviation: standardDeviation(finals),
            paperTotal: max(paperTotalScore(), finals.max() ?? 100, 100)
        )
    }

    func gradeStatisticsSummary(valid: [StudentRow], finals: [Double], paperTotal: Double) -> String {
        let avg = average(finals)
        let maxScore = finals.max() ?? 0
        let minScore = finals.min() ?? 0
        let passCount = finals.filter { $0 >= 60 }.count
        return """
课程：\(courseField.stringValue)
班级：\(classField.stringValue)    学期：\(termField.stringValue)
题目数量：\(questionScores.count)    试卷满分：\(paperTotal.clean)    已录入学生：\(valid.count)
期末平均分：\(avg.clean)    最高分：\(maxScore.clean)    最低分：\(minScore.clean)
及格人数：\(passCount)    及格率：\(percentage(passCount, valid.count))

成绩分布：
\(distributionSummary(finals))

男女生成绩统计：
\(genderSummary(valid))

题型统计：
\(typeSummary(valid))
"""
    }

    func attainmentSummary(valid: [StudentRow], paperTotal: Double) -> String {
        let usualAvg = average(valid.map { scoreValue($0.usual) })
        let targetLines = targetItems.isEmpty ? "尚未设置课程目标。" : targetItems.map { item -> String in
            let maxScore = groupMaxScore(item.questionIds)
            let avgScore = average(valid.map { groupScore($0, questionIds: item.questionIds) })
            let rate = maxScore > 0 ? "\(String(format: "%.1f", avgScore / maxScore * 100))%" : "0%"
            return "\(item.name)：\(item.questionIds)；题组满分 \(maxScore.clean)，平均得分 \(avgScore.clean)，得分率 \(rate)"
        }.joined(separator: "\n")
        let knowledgeLines = knowledgeItems.isEmpty ? "尚未设置知识点。" : knowledgeItems.map { item -> String in
            let maxScore = groupMaxScore(item.questionIds)
            let avgScore = average(valid.map { groupScore($0, questionIds: item.questionIds) })
            let rate = maxScore > 0 ? "\(String(format: "%.1f", avgScore / maxScore * 100))%" : "0%"
            return "\(item.name)：\(item.questionIds)；得分率 \(rate)"
        }.joined(separator: "\n")
        return """
课程：\(courseField.stringValue)
班级：\(classField.stringValue)    学期：\(termField.stringValue)
已录入学生：\(valid.count)    试卷满分：\(paperTotal.clean)
平时分权重：\(usualWeightField.stringValue)    期末权重：\(finalWeightField.stringValue)    平时分均值：\(usualAvg.clean)

课程目标达成统计：
\(targetLines)

知识点达成统计：
\(knowledgeLines)
"""
    }

    func distributionSummary(_ finals: [Double]) -> String {
        distributionBands(finals).map { "\($0.label)：\($0.count)人（\(percentage($0.count, finals.count))）" }.joined(separator: "    ")
    }

    func distributionBands(_ finals: [Double]) -> [(label: String, count: Int)] {
        [
            ("0-59", finals.filter { $0 < 60 }.count),
            ("60-69", finals.filter { $0 >= 60 && $0 < 70 }.count),
            ("70-79", finals.filter { $0 >= 70 && $0 < 80 }.count),
            ("80-89", finals.filter { $0 >= 80 && $0 < 90 }.count),
            ("90及以上", finals.filter { $0 >= 90 }.count)
        ]
    }

    func genderSummary(_ valid: [StudentRow]) -> String {
        let male = valid.filter { $0.gender.contains("男") }
        let female = valid.filter { $0.gender.contains("女") }
        let maleAvg = average(male.map(finalScore))
        let femaleAvg = average(female.map(finalScore))
        let totalAvg = average(valid.map(finalScore))
        return "总体：\(totalAvg.clean)    男生：\(maleAvg.clean)（\(male.count)人）    女生：\(femaleAvg.clean)（\(female.count)人）"
    }

    func typeSummary(_ valid: [StudentRow]) -> String {
        if questionTypes.isEmpty { return "尚未设置题型。" }
        return questionTypes.map { type -> String in
            let maxScore = questionScores.filter { $0.typeName == type.name }.map { $0.maxScore }.reduce(0, +)
            let avgScore = average(valid.map { typeScore($0, typeName: type.name) })
            let rate = maxScore > 0 ? "\(String(format: "%.1f", avgScore / maxScore * 100))%" : "0%"
            return "\(type.name)：满分 \(maxScore.clean)，平均得分 \(avgScore.clean)，得分率 \(rate)"
        }.joined(separator: "\n")
    }

    func average(_ values: [Double]) -> Double {
        return values.isEmpty ? 0 : values.reduce(0, +) / Double(values.count)
    }

    func standardDeviation(_ values: [Double]) -> Double {
        if values.count < 2 { return 0 }
        let mean = average(values)
        let variance = values.map { pow($0 - mean, 2) }.reduce(0, +) / Double(values.count - 1)
        return sqrt(variance)
    }

    func percentage(_ numerator: Int, _ denominator: Int) -> String {
        return denominator == 0 ? "0%" : String(format: "%.1f%%", Double(numerator) / Double(denominator) * 100)
    }

    func expandedQuestionIds(from text: String) -> [String] {
        let separators = CharacterSet(charactersIn: ",，、;； ")
        let tokens = text.components(separatedBy: separators).map { $0.trimmingCharacters(in: .whitespacesAndNewlines) }.filter { !$0.isEmpty }
        var ids: [String] = []
        for token in tokens {
            let rangeToken = token.replacingOccurrences(of: "－", with: "-").replacingOccurrences(of: "—", with: "-").replacingOccurrences(of: "~", with: "-")
            let parts = rangeToken.split(separator: "-", omittingEmptySubsequences: true).map(String.init)
            if parts.count == 2, let start = questionNumber(parts[0]), let end = questionNumber(parts[1]), start <= end {
                ids.append(contentsOf: (start...end).map { "Q\($0)" })
            } else if let number = questionNumber(token) {
                ids.append("Q\(number)")
            }
        }
        var seen = Set<String>()
        return ids.filter { seen.insert($0).inserted }
    }

    func questionNumber(_ token: String) -> Int? {
        let upper = token.uppercased()
        let cleaned = upper.replacingOccurrences(of: "Q", with: "").replacingOccurrences(of: "第", with: "").replacingOccurrences(of: "题", with: "")
        return Int(cleaned.trimmingCharacters(in: .whitespacesAndNewlines))
    }

    func groupMaxScore(_ questionIds: String) -> Double {
        let ids = Set(expandedQuestionIds(from: questionIds))
        return questionScores.filter { ids.contains($0.qid) }.map { $0.maxScore }.reduce(0, +)
    }

    func groupScore(_ student: StudentRow, questionIds: String) -> Double {
        let ids = Set(expandedQuestionIds(from: questionIds))
        var total = 0.0
        for (idx, question) in questionScores.enumerated() where ids.contains(question.qid) {
            if idx < student.scores.count { total += scoreValue(student.scores[idx]) }
        }
        return total
    }

    @objc func generateGradeStatisticsReport() {
        generateReportProducts(focus: "xlsx")
    }

    @objc func exportScoresToExcel() {
        generateReportProducts(focus: "score_xlsx")
    }

    @objc func generateAttainmentReport() {
        generateReportProducts(focus: "docx")
    }

    @objc func previewStatisticsPDF() {
        generateAndPresentFormalStatisticsReport()
    }

    @objc func previewAttainmentWordReport() {
        do {
            flushAndSaveCurrentSubject(reason: "预览完整 Word 报告前")
            recalculateAndReload()
            let result = try runBackendGeneration()
            rememberCourseRecord(from: result)
            presentWordReportPreview(at: try wordReportURL(from: result))
        } catch {
            showAlert("Word 报告预览生成失败", "\(error.localizedDescription)")
        }
    }

    func generateAndPresentFormalStatisticsReport() {
        do {
            flushAndSaveCurrentSubject(reason: "生成正式统计报告前")
            recalculateAndReload()
            guard !selectedStatisticsSections.isEmpty else {
                throw generationError("请至少选择一个统计项目。")
            }
            let pages = statisticsReportPages(for: selectedStatisticsSections)
            guard !pages.isEmpty else {
                throw generationError("请先录入至少一名学生的题目成绩，再生成正式统计报告。")
            }
            let result = try runBackendGeneration()
            rememberCourseRecord(from: result)
            guard let courseDir = result["course_dir"] as? String, !courseDir.isEmpty else {
                throw generationError("未能创建当前课程的输出文件夹。")
            }
            let baseName = safePreviewFilename(courseField.stringValue)
            let destination = URL(fileURLWithPath: courseDir, isDirectory: true).appendingPathComponent("\(baseName)_正式成绩统计报告.pdf")
            try renderFormalStatisticsReport(pages: pages, destination: destination)
            presentPDFPreview(at: destination, title: "正式成绩统计报告")
        } catch {
            showAlert("正式统计报告生成失败", "\(error.localizedDescription)")
        }
    }

    func safePreviewFilename(_ text: String) -> String {
        let cleaned = text.trimmingCharacters(in: .whitespacesAndNewlines)
            .replacingOccurrences(of: "/", with: "_")
            .replacingOccurrences(of: ":", with: "_")
        return cleaned.isEmpty ? "未命名课程" : cleaned
    }

    func statisticsReportPages(for selected: Set<StatisticsReportSection>) -> [StatisticsReportPage] {
        let valid = validStudents()
        guard !valid.isEmpty else { return [] }
        let finals = valid.map(finalScore)
        let paperTotal = paperTotalScore()
        let ordered = StatisticsReportSection.allCases.filter { selected.contains($0) }
        var pages: [StatisticsReportPage] = []

        for (sectionIndex, section) in ordered.enumerated() {
            let prefix = chineseSectionTitle(sectionIndex + 1, title: section.label)
            switch section {
            case .overview:
                let averageScore = average(finals)
                let passCount = finals.filter { $0 >= 60 }.count
                pages.append(StatisticsReportPage(
                    section: section,
                    sectionTitle: prefix,
                    rows: [
                        StatisticsReportRow(label: "有效学生人数", value: "\(valid.count) 人"),
                        StatisticsReportRow(label: "试卷满分", value: "\(paperTotal.clean) 分"),
                        StatisticsReportRow(label: "期末平均分", value: "\(averageScore.clean) 分"),
                        StatisticsReportRow(label: "最高分", value: "\((finals.max() ?? 0).clean) 分"),
                        StatisticsReportRow(label: "最低分", value: "\((finals.min() ?? 0).clean) 分"),
                        StatisticsReportRow(label: "中位数", value: "\(median(finals).clean) 分"),
                        StatisticsReportRow(label: "样本方差", value: "\(sampleVariance(finals).clean)"),
                        StatisticsReportRow(label: "标准差", value: "\(standardDeviation(finals).clean)"),
                        StatisticsReportRow(label: "及格人数", value: "\(passCount) 人"),
                        StatisticsReportRow(label: "及格率", value: percentage(passCount, valid.count))
                    ],
                    chartSeries: [scoreSeries(title: "总体成绩关键指标", values: [
                        ("平均分", averageScore),
                        ("最高分", finals.max() ?? 0),
                        ("最低分", finals.min() ?? 0),
                        ("中位数", median(finals))
                    ], maxValue: max(paperTotal, finals.max() ?? 0, 1), unit: "分")],
                    normalDistribution: nil
                ))

            case .distribution:
                let bands = distributionBands(finals)
                pages.append(StatisticsReportPage(
                    section: section,
                    sectionTitle: prefix,
                    rows: bands.map { StatisticsReportRow(label: "\($0.label) 分", value: "\($0.count) 人（\(percentage($0.count, valid.count))）") },
                    chartSeries: [],
                    normalDistribution: NormalDistributionPreview(
                        scores: finals,
                        mean: average(finals),
                        standardDeviation: standardDeviation(finals),
                        paperTotal: max(paperTotal, finals.max() ?? 100, 100)
                    )
                ))

            case .gender:
                let male = valid.filter { $0.gender.contains("男") }
                let female = valid.filter { $0.gender.contains("女") }
                let values = [("总体", average(finals)), ("男生", average(male.map(finalScore))), ("女生", average(female.map(finalScore)))]
                pages.append(StatisticsReportPage(
                    section: section,
                    sectionTitle: prefix,
                    rows: [
                        StatisticsReportRow(label: "总体", value: "\(valid.count) 人，平均 \(average(finals).clean) 分"),
                        StatisticsReportRow(label: "男生", value: "\(male.count) 人，平均 \(average(male.map(finalScore)).clean) 分"),
                        StatisticsReportRow(label: "女生", value: "\(female.count) 人，平均 \(average(female.map(finalScore)).clean) 分")
                    ],
                    chartSeries: [scoreSeries(title: "性别平均分对比", values: values, maxValue: max(paperTotal, finals.max() ?? 0, 1), unit: "分")],
                    normalDistribution: nil
                ))

            case .questionType:
                let typeValues = questionTypes.map { type -> (String, Double) in
                    let maxScore = questionScores.filter { $0.typeName == type.name }.map(\.maxScore).reduce(0, +)
                    let rate = maxScore > 0 ? average(valid.map { typeScore($0, typeName: type.name) }) / maxScore * 100 : 0
                    return (type.name, rate)
                }
                pages.append(StatisticsReportPage(
                    section: section,
                    sectionTitle: prefix,
                    rows: questionTypes.enumerated().map { index, type in
                        let maxScore = questionScores.filter { $0.typeName == type.name }.map(\.maxScore).reduce(0, +)
                        let averageScore = average(valid.map { typeScore($0, typeName: type.name) })
                        return StatisticsReportRow(label: type.name, value: "满分 \(maxScore.clean)，均分 \(averageScore.clean)，得分率 \(String(format: "%.1f%%", typeValues[index].1))")
                    },
                    chartSeries: [scoreSeries(title: "题型平均得分率", values: typeValues, maxValue: 100, unit: "%")],
                    normalDistribution: nil
                ))

            case .question:
                let items = questionScores.enumerated().map { index, question -> (String, Double, StatisticsReportRow) in
                    let averageScore = average(valid.map { index < $0.scores.count ? scoreValue($0.scores[index]) : 0 })
                    let rate = question.maxScore > 0 ? averageScore / question.maxScore * 100 : 0
                    return (question.qid, rate, StatisticsReportRow(label: question.qid, value: "满分 \(question.maxScore.clean)，均分 \(averageScore.clean)，得分率 \(String(format: "%.1f%%", rate))"))
                }
                for start in stride(from: 0, to: items.count, by: 12) {
                    let chunk = Array(items[start..<min(start + 12, items.count)])
                    let suffix = items.count > 12 ? "（\(start / 12 + 1)）" : ""
                    pages.append(StatisticsReportPage(
                        section: section,
                        sectionTitle: "\(prefix)\(suffix)",
                        rows: chunk.map(\.2),
                        chartSeries: [scoreSeries(title: "单题平均得分率", values: chunk.map { ($0.0, $0.1) }, maxValue: 100, unit: "%")],
                        normalDistribution: nil
                    ))
                }

            case .knowledge:
                pages.append(contentsOf: groupedStatisticsReportPages(
                    section: section,
                    sectionTitle: prefix,
                    groups: knowledgeItems,
                    valid: valid
                ))

            case .target:
                pages.append(contentsOf: groupedStatisticsReportPages(
                    section: section,
                    sectionTitle: prefix,
                    groups: targetItems,
                    valid: valid
                ))
            }
        }
        return pages
    }

    func groupedStatisticsReportPages(
        section: StatisticsReportSection,
        sectionTitle: String,
        groups: [GroupItem],
        valid: [StudentRow]
    ) -> [StatisticsReportPage] {
        guard !groups.isEmpty else {
            return [StatisticsReportPage(
                section: section,
                sectionTitle: sectionTitle,
                rows: [StatisticsReportRow(label: "统计状态", value: "尚未设置对应题组")],
                chartSeries: [],
                normalDistribution: nil
            )]
        }
        let items = groups.map { group -> (String, Double, StatisticsReportRow) in
            let maxScore = groupMaxScore(group.questionIds)
            let averageScore = average(valid.map { groupScore($0, questionIds: group.questionIds) })
            let rate = maxScore > 0 ? averageScore / maxScore * 100 : 0
            return (
                group.name,
                rate,
                StatisticsReportRow(label: group.name, value: "题目 \(group.questionIds)，得分率 \(String(format: "%.1f%%", rate))")
            )
        }
        var pages: [StatisticsReportPage] = []
        for start in stride(from: 0, to: items.count, by: 12) {
            let chunk = Array(items[start..<min(start + 12, items.count)])
            let suffix = items.count > 12 ? "（\(start / 12 + 1)）" : ""
            pages.append(StatisticsReportPage(
                section: section,
                sectionTitle: "\(sectionTitle)\(suffix)",
                rows: chunk.map(\.2),
                chartSeries: [scoreSeries(title: "平均得分率", values: chunk.map { ($0.0, $0.1) }, maxValue: 100, unit: "%")],
                normalDistribution: nil
            ))
        }
        return pages
    }

    func scoreSeries(title: String, values: [(String, Double)], maxValue: Double, unit: String) -> GradeChartSeries {
        let colors: [NSColor] = [.systemBlue, .systemTeal, .systemIndigo, .systemOrange, .systemPink, .systemGreen]
        return GradeChartSeries(
            title: title,
            bars: values.enumerated().map { index, item in
                GradeChartBar(label: item.0, value: item.1, caption: "\(item.1.clean)\(unit)", color: colors[index % colors.count].withAlphaComponent(0.72))
            },
            maxValue: maxValue,
            unit: unit
        )
    }

    func chineseSectionTitle(_ number: Int, title: String) -> String {
        let numerals = ["一", "二", "三", "四", "五", "六", "七"]
        let prefix = number > 0 && number <= numerals.count ? numerals[number - 1] : "\(number)"
        return "\(prefix)、\(title)"
    }

    func median(_ values: [Double]) -> Double {
        guard !values.isEmpty else { return 0 }
        let sorted = values.sorted()
        let middle = sorted.count / 2
        return sorted.count.isMultiple(of: 2) ? (sorted[middle - 1] + sorted[middle]) / 2 : sorted[middle]
    }

    func sampleVariance(_ values: [Double]) -> Double {
        guard values.count > 1 else { return 0 }
        let mean = average(values)
        return values.map { pow($0 - mean, 2) }.reduce(0, +) / Double(values.count - 1)
    }

    func renderFormalStatisticsReport(pages: [StatisticsReportPage], destination: URL) throws {
        let document = PDFDocument()
        let courseLine = "课程：\(courseField.stringValue)    班级：\(classField.stringValue)    学期：\(termField.stringValue)"
        for (index, page) in pages.enumerated() {
            let reportPage = StatisticsReportPageView(page: page, courseLine: courseLine, pageNumber: index + 1)
            let pageData = reportPage.dataWithPDF(inside: reportPage.bounds)
            guard let renderedPage = PDFDocument(data: pageData)?.page(at: 0) else {
                throw generationError("正式统计报告第 \(index + 1) 页绘制失败。")
            }
            document.insert(renderedPage, at: document.pageCount)
        }
        guard document.pageCount == pages.count, document.write(to: destination) else {
            throw generationError("正式统计报告写入失败。")
        }
    }

    func presentPDFPreview(at url: URL, title: String) {
        guard let document = PDFDocument(url: url) else {
            showAlert("PDF 预览失败", "无法打开生成的 PDF：\n\(url.path)")
            return
        }
        pdfPreviewWindow?.close()
        let pdfView = PDFView(frame: NSRect(x: 0, y: 0, width: 900, height: 680))
        pdfView.document = document
        pdfView.autoScales = true
        let previewWindow = NSWindow(
            contentRect: pdfView.bounds,
            styleMask: [.titled, .closable, .miniaturizable, .resizable],
            backing: .buffered,
            defer: false
        )
        previewWindow.title = title
        previewWindow.minSize = NSSize(width: 640, height: 480)
        previewWindow.contentView = pdfView
        previewWindow.isReleasedWhenClosed = false
        previewWindow.center()
        pdfPreviewWindow = previewWindow
        previewWindow.makeKeyAndOrderFront(nil)
        NSApp.activate(ignoringOtherApps: true)
    }

    func wordReportURL(from result: [String: Any]) throws -> URL {
        guard let path = result["docx_path"] as? String, !path.isEmpty else {
            throw generationError("未能定位完整 Word 达成度报告。")
        }
        let url = URL(fileURLWithPath: path)
        guard url.pathExtension.lowercased() == "docx",
              FileManager.default.fileExists(atPath: url.path) else {
            throw generationError("完整 Word 达成度报告不存在或格式无效。")
        }
        return url
    }

    func presentWordReportPreview(at url: URL) {
        documentPreviewWindow?.close()
        guard let previewView = QLPreviewView(
            frame: NSRect(x: 0, y: 0, width: 1000, height: 720),
            style: .normal
        ) else {
            showAlert("Word 报告预览失败", "系统无法创建 Word 文档预览窗口。")
            return
        }
        previewView.previewItem = url as NSURL
        previewView.autoresizingMask = [.width, .height]

        let previewWindow = NSWindow(
            contentRect: NSRect(x: 0, y: 0, width: 1000, height: 720),
            styleMask: [.titled, .closable, .miniaturizable, .resizable],
            backing: .buffered,
            defer: false
        )
        previewWindow.title = "完整 Word 课程目标达成度分析报告"
        previewWindow.minSize = NSSize(width: 720, height: 520)
        previewWindow.contentView = previewView
        previewWindow.isReleasedWhenClosed = false
        previewWindow.center()
        documentPreviewWindow = previewWindow
        previewWindow.makeKeyAndOrderFront(nil)
        NSApp.activate(ignoringOtherApps: true)
    }

    func generateReportProducts(focus: String) {
        do {
            flushAndSaveCurrentSubject(reason: "生成报告前")
            recalculateAndReload()
            let result = try runBackendGeneration()
            rememberCourseRecord(from: result)
            let xlsx = result["xlsx_path"] as? String ?? ""
            let docx = result["docx_path"] as? String ?? ""
            if focus == "score_xlsx" {
                showAlert("学生成绩 Excel 已导出", "Excel 文件已保存到指定输出文件夹：\n\(xlsx)\n\n后续可在 Excel 中修改成绩，保存后点击“从 Excel 同步成绩”读回系统。")
                NSWorkspace.shared.activateFileViewerSelecting([URL(fileURLWithPath: xlsx)])
            } else if focus == "xlsx" {
                showAlert("Excel 成绩统计报告生成成功", "Excel 文件：\n\(xlsx)\n\n已同步生成 Word 达成度报告：\n\(docx)")
                NSWorkspace.shared.activateFileViewerSelecting([URL(fileURLWithPath: xlsx)])
            } else {
                showAlert("Word 课程目标达成度分析报告生成成功", "Word 报告：\n\(docx)\n\n已同步生成 Excel 成绩工作簿：\n\(xlsx)")
                NSWorkspace.shared.activateFileViewerSelecting([URL(fileURLWithPath: docx)])
            }
        } catch {
            showAlert("生成失败", "\(error)")
        }
    }

    func runBackendGeneration() throws -> [String: Any] {
        let config = buildConfig()
        let tempDir = URL(fileURLWithPath: NSTemporaryDirectory())
        let configURL = tempDir.appendingPathComponent("grade_config_\(UUID().uuidString).json")
        let data = try JSONSerialization.data(withJSONObject: config, options: [.prettyPrinted])
        try data.write(to: configURL)
        if let backendExecutable = findBackendExecutable() {
            return try runBackendExecutable(backendExecutable, arguments: ["generate", configURL.path], currentDirectory: backendExecutable.deletingLastPathComponent())
        }
        guard let backendURL = findProjectFile("backend_generate.py") else {
            throw generationError("找不到 backend_generate.py。请把应用放在完整项目文件夹内运行。")
        }
        let python = pythonPath(near: backendURL)
        let process = Process()
        process.executableURL = URL(fileURLWithPath: python)
        process.arguments = [backendURL.path, configURL.path]
        process.currentDirectoryURL = backendURL.deletingLastPathComponent()
        let pipe = Pipe()
        process.standardOutput = pipe
        process.standardError = pipe
        try process.run()
        process.waitUntilExit()
        let output = String(data: pipe.fileHandleForReading.readDataToEndOfFile(), encoding: .utf8) ?? ""
        guard process.terminationStatus == 0,
              let jsonData = output.data(using: .utf8),
              let result = try JSONSerialization.jsonObject(with: jsonData) as? [String: Any],
              result["ok"] as? Bool == true else {
            throw generationError(output.isEmpty ? "后端生成失败，但没有返回错误信息。" : output)
        }
        return result
    }

    func runBackendExecutable(_ executableURL: URL, arguments: [String], currentDirectory: URL) throws -> [String: Any] {
        let process = Process()
        process.executableURL = executableURL
        process.arguments = arguments
        process.currentDirectoryURL = currentDirectory
        let pipe = Pipe()
        process.standardOutput = pipe
        process.standardError = pipe
        try process.run()
        process.waitUntilExit()
        let output = String(data: pipe.fileHandleForReading.readDataToEndOfFile(), encoding: .utf8) ?? ""
        guard process.terminationStatus == 0,
              let jsonData = output.data(using: .utf8),
              let result = try JSONSerialization.jsonObject(with: jsonData) as? [String: Any],
              result["ok"] as? Bool == true else {
            throw generationError(output.isEmpty ? "后端执行失败，但没有返回错误信息。" : output)
        }
        return result
    }

    func validateImportedWorkbookPayload(_ data: [String: Any]) throws {
        guard let importedTypes = data["question_types"] as? [[String: Any]], !importedTypes.isEmpty else {
            throw generationError("Excel 同步已停止：未能识别题型设置。为保护当前成绩数据，App 不会覆盖现有内容。")
        }
        var questionCount = 0
        for item in importedTypes {
            guard let name = item["name"] as? String, !name.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty else {
                throw generationError("Excel 同步已停止：题型名称为空。为保护当前成绩数据，App 不会覆盖现有内容。")
            }
            let count = item["count"] as? Int ?? Int(item["count"] as? Double ?? 0)
            if count <= 0 {
                throw generationError("Excel 同步已停止：题型“\(name)”的题目数量无效。为保护当前成绩数据，App 不会覆盖现有内容。")
            }
            questionCount += count
        }
        guard questionCount > 0 else {
            throw generationError("Excel 同步已停止：未能识别任何题目。为保护当前成绩数据，App 不会覆盖现有内容。")
        }

        if let importedStudents = data["students"] as? [[String: Any]] {
            var seenIds = Set<String>()
            var duplicateIds: [String] = []
            for (index, item) in importedStudents.enumerated() {
                let studentId = (item["student_id"] as? String ?? "").trimmingCharacters(in: .whitespacesAndNewlines)
                let name = (item["name"] as? String ?? "").trimmingCharacters(in: .whitespacesAndNewlines)
                let scores = item["scores"] as? [String] ?? []
                if studentId.isEmpty && name.isEmpty && scores.contains(where: { !$0.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty }) {
                    throw generationError("Excel 同步已停止：第 \(index + 1) 条学生记录有成绩但缺少学号和姓名。为保护当前成绩数据，App 不会覆盖现有内容。")
                }
                if !studentId.isEmpty && !seenIds.insert(studentId).inserted {
                    duplicateIds.append(studentId)
                }
                if scores.count != questionCount {
                    throw generationError("Excel 同步已停止：学生“\(name.isEmpty ? studentId : name)”的题目成绩数量与题目设置不一致。为保护当前成绩数据，App 不会覆盖现有内容。")
                }
            }
            if !duplicateIds.isEmpty {
                throw generationError("Excel 同步已停止：发现重复学号 \(duplicateIds.joined(separator: "、"))。请先在 Excel 中确认学生行，再重新同步。")
            }
        }
    }

    func findBackendExecutable() -> URL? {
        var candidates: [URL] = []
        if let resourceURL = Bundle.main.resourceURL {
            candidates.append(resourceURL.appendingPathComponent("backend_runtime/backend_cli/backend_cli"))
            candidates.append(resourceURL.appendingPathComponent("backend_cli"))
        }
        if let direct = findProjectFile("backend_cli") {
            candidates.append(direct)
        }
        for candidate in candidates {
            var isDirectory: ObjCBool = false
            if FileManager.default.fileExists(atPath: candidate.path, isDirectory: &isDirectory),
               !isDirectory.boolValue,
               FileManager.default.isExecutableFile(atPath: candidate.path) {
                return candidate
            }
        }
        return nil
    }

    func findProjectFile(_ filename: String) -> URL? {
        var starts: [URL] = [
            URL(fileURLWithPath: FileManager.default.currentDirectoryPath),
            Bundle.main.bundleURL
        ]
        if let resourceURL = Bundle.main.resourceURL { starts.append(resourceURL) }
        if let executableURL = Bundle.main.executableURL { starts.append(executableURL.deletingLastPathComponent()) }
        for start in starts {
            var current = start
            for _ in 0..<10 {
                let candidate = current.appendingPathComponent(filename)
                if FileManager.default.fileExists(atPath: candidate.path) { return candidate }
                let parent = current.deletingLastPathComponent()
                if parent.path == current.path { break }
                current = parent
            }
        }
        return nil
    }

    func pythonPath(near backendURL: URL) -> String {
        var current = backendURL.deletingLastPathComponent()
        for _ in 0..<10 {
            let venv = current.appendingPathComponent(".venv/bin/python").path
            if FileManager.default.isExecutableFile(atPath: venv) { return venv }
            let parent = current.deletingLastPathComponent()
            if parent.path == current.path { break }
            current = parent
        }
        return "/usr/bin/python3"
    }

    func generationError(_ message: String) -> NSError {
        return NSError(domain: "GradeAppGeneration", code: 1, userInfo: [NSLocalizedDescriptionKey: message])
    }

    func buildConfig(includeBlankStudents: Bool = false) -> [String: Any] {
        let savedStudents = includeBlankStudents ? students : validStudents()
        return [
            "course_name": courseField.stringValue,
            "class_name": classField.stringValue,
            "term": termField.stringValue,
            "student_count": Int(studentCountField.stringValue) ?? students.count,
            "usual_weight": Double(usualWeightField.stringValue) ?? 0.3,
            "final_weight": Double(finalWeightField.stringValue) ?? 0.7,
            "output_dir": outputField.stringValue,
            "score_entry_scale": scoreEntryScale.rawValue,
            "statistics_sections": StatisticsReportSection.allCases.filter { selectedStatisticsSections.contains($0) }.map(\.rawValue),
            "question_types": questionTypes.map { ["name": $0.name, "count": $0.count, "points": $0.points] },
            "knowledge_points": knowledgeItems.map { ["name": $0.name, "question_ids": $0.questionIds] },
            "target_points": targetItems.map { ["name": $0.name, "question_ids": $0.questionIds] },
            "students": savedStudents.map { ["student_id": $0.studentId, "name": $0.name, "gender": $0.gender, "usual": $0.usual, "scores": $0.scores] }
        ]
    }

    func saveBeforeClosing() {
        window?.makeFirstResponder(nil)
        saveAutosavedDraft()
    }

    func showAlert(_ title: String, _ message: String) {
        let alert = NSAlert()
        alert.messageText = title
        alert.informativeText = message
        alert.addButton(withTitle: "确定")
        alert.runModal()
    }
}

extension MainWindowController: NSTextFieldDelegate {}

extension Double {
    var clean: String {
        if !isFinite { return "" }
        if abs(self - rounded()) < 0.000001 { return "\(Int(rounded()))" }
        return String(format: "%.2f", self)
    }
}

final class AppDelegate: NSObject, NSApplicationDelegate {
    private var controller: MainWindowController?

    func applicationWillFinishLaunching(_ notification: Notification) {
        NSApp.setActivationPolicy(.regular)
    }

    func applicationDidFinishLaunching(_ notification: Notification) {
        showMainWindow()
    }

    func applicationShouldHandleReopen(_ sender: NSApplication, hasVisibleWindows flag: Bool) -> Bool {
        showMainWindow()
        return true
    }

    func applicationSupportsSecureRestorableState(_ app: NSApplication) -> Bool {
        true
    }

    func showMainWindow() {
        NSApp.setActivationPolicy(.regular)
        if controller == nil {
            controller = MainWindowController()
        }
        controller?.showWindow(nil)
        controller?.window?.makeKeyAndOrderFront(nil)
        controller?.window?.orderFrontRegardless()
        NSApp.activate(ignoringOtherApps: true)
    }

    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool {
        controller?.saveBeforeClosing()
        return true
    }

    func applicationShouldTerminate(_ sender: NSApplication) -> NSApplication.TerminateReply {
        controller?.saveBeforeClosing()
        return .terminateNow
    }
}

#if TEST_NAVIGATION
func runNavigationSelfTest() -> Int {
    let controller = MainWindowController()
    guard ScoreEntryScale.enlarged.rowHeight > ScoreEntryScale.standard.rowHeight,
          ScoreEntryScale.enlarged.questionColumnWidth > ScoreEntryScale.standard.questionColumnWidth,
          ScoreEntryScale.enlarged.tableHeight >= 820 else {
        print("navigation-test: score entry scale configuration is invalid")
        return 1
    }
    guard PDFPreviewKind.statistics.fileSuffix == "成绩统计报告预览" else {
        print("navigation-test: PDF preview kind is invalid")
        return 1
    }
    controller.questionScores = [
        (qid: "Q1", typeName: "选择题", maxScore: 5),
        (qid: "Q2", typeName: "计算题", maxScore: 10)
    ]
    controller.questionTypes = [
        QuestionType(name: "选择题", count: 1, points: "5"),
        QuestionType(name: "计算题", count: 1, points: "10")
    ]
    controller.students = [
        StudentRow(studentId: "T001", name: "甲", gender: "女", usual: "90", scores: ["4", "8"]),
        StudentRow(studentId: "T002", name: "乙", gender: "男", usual: "80", scores: ["3", "6"])
    ]
    let statisticsPages = controller.statisticsReportPages(for: [.overview, .distribution, .gender])
    guard statisticsPages.count == 3,
          statisticsPages.map(\.section) == [.overview, .distribution, .gender] else {
        print("navigation-test: selected statistics report pages are invalid")
        return 1
    }
    let temporaryStatisticsPDF = URL(fileURLWithPath: NSTemporaryDirectory()).appendingPathComponent("statistics-report-\(UUID().uuidString).pdf")
    defer { try? FileManager.default.removeItem(at: temporaryStatisticsPDF) }
    do {
        try controller.renderFormalStatisticsReport(pages: statisticsPages, destination: temporaryStatisticsPDF)
    } catch {
        print("navigation-test: formal statistics report rendering failed: \(error)")
        return 1
    }
    guard PDFDocument(url: temporaryStatisticsPDF)?.pageCount == 3 else {
        print("navigation-test: formal statistics report page count is invalid")
        return 1
    }
    let temporaryDocx = URL(fileURLWithPath: NSTemporaryDirectory()).appendingPathComponent("grade-preview-\(UUID().uuidString).docx")
    FileManager.default.createFile(atPath: temporaryDocx.path, contents: Data("test".utf8))
    defer { try? FileManager.default.removeItem(at: temporaryDocx) }
    guard (try? controller.wordReportURL(from: ["docx_path": temporaryDocx.path])) == temporaryDocx else {
        print("navigation-test: generated Word report path is invalid")
        return 1
    }
    controller.window?.makeKeyAndOrderFront(nil)
    controller.configureStudentTable()
    guard let indexColumn = controller.studentTable.tableColumns.firstIndex(where: { $0.identifier.rawValue == "index" }),
          let studentIdColumn = controller.studentTable.tableColumns.firstIndex(where: { $0.identifier.rawValue == "studentId" }),
          let usualColumn = controller.studentTable.tableColumns.firstIndex(where: { $0.identifier.rawValue == "usual" }),
          let q1Column = controller.studentTable.tableColumns.firstIndex(where: { $0.identifier.rawValue == "q:Q1" }) else {
        print("navigation-test: missing expected columns")
        return 1
    }

    guard let firstEditable = controller.nextEditableCell(in: controller.studentTable, row: 0, column: indexColumn, direction: .right),
          firstEditable.row == 0,
          firstEditable.column == studentIdColumn else {
        print("navigation-test: moveRight from index did not reach studentId")
        return 1
    }

    guard let next = controller.nextEditableCell(in: controller.studentTable, row: 0, column: usualColumn, direction: .right),
          next.row == 0,
          next.column == q1Column else {
        print("navigation-test: moveRight from usual did not skip calculated columns")
        return 1
    }

    let field = NavigableTableTextField()
    field.identifier = NSUserInterfaceItemIdentifier("\(ObjectIdentifier(controller.studentTable).hashValue)|0|usual")
    let editor = NSTextView()
    editor.string = "87"
    let handled = controller.control(field, textView: editor, doCommandBy: #selector(NSResponder.moveRight(_:)))
    guard handled, controller.students[0].usual == "87" else {
        print("navigation-test: doCommandBy did not save current text")
        return 1
    }

    RunLoop.current.run(until: Date().addingTimeInterval(0.2))
    guard !controller.isNavigatingTableCell else {
        print("navigation-test: navigation flag was not released")
        return 1
    }

    let formEditor = NSTextView()
    formEditor.string = "测试课程"
    let formHandled = controller.control(controller.courseField, textView: formEditor, doCommandBy: #selector(NSResponder.moveDown(_:)))
    guard formHandled, controller.courseField.stringValue == "测试课程" else {
        print("navigation-test: basic settings navigation did not save current text")
        return 1
    }

    controller.questionScores = [
        (qid: "Q1", typeName: "选择题", maxScore: 2),
        (qid: "Q2", typeName: "选择题", maxScore: 2)
    ]
    let indexedMapping = controller.inferredClipboardMapping(firstRow: ["1", "2026001", "张三", "男", "90", "2", "1.5"], questionCount: controller.questionScores.count)
    let indexedStudent = controller.parseClipboardStudentRow(["1", "2026001", "张三", "男", "90", "2", "1.5"], mapping: indexedMapping)
    guard indexedStudent.studentId == "2026001",
          indexedStudent.name == "张三",
          indexedStudent.gender == "男",
          indexedStudent.usual == "90",
          indexedStudent.scores == ["2", "1.5"] else {
        print("navigation-test: clipboard leading index mismatch")
        return 1
    }

    let nameFirstMapping = controller.inferredClipboardMapping(firstRow: ["1", "李四", "女", "88", "2", "2"], questionCount: controller.questionScores.count)
    let nameFirstStudent = controller.parseClipboardStudentRow(["1", "李四", "女", "88", "2", "2"], mapping: nameFirstMapping)
    guard nameFirstStudent.studentId.isEmpty,
          nameFirstStudent.name == "李四",
          nameFirstStudent.gender == "女",
          nameFirstStudent.usual == "88",
          nameFirstStudent.scores == ["2", "2"] else {
        print("navigation-test: clipboard name-first leading index mismatch")
        return 1
    }

    print("navigation-test: ok")
    return 0
}
#endif

let app = NSApplication.shared
#if TEST_NAVIGATION
exit(Int32(runNavigationSelfTest()))
#else
let delegate = AppDelegate()
app.delegate = delegate
delegate.showMainWindow()
DispatchQueue.main.async {
    delegate.showMainWindow()
}
app.run()
#endif
