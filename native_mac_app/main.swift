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
}

struct QuestionType {
    var name: String
    var count: Int
    var points: String
}

// The saved format stays compatible with old drafts: one number, or a list in paper order.
enum QuestionPoints {
    static func normalized(_ text: String) -> String {
        text.precomposedStringWithCompatibilityMapping.trimmingCharacters(in: .whitespacesAndNewlines)
    }

    static func error(_ text: String) -> NSError {
        NSError(domain: "QuestionPoints", code: 1, userInfo: [NSLocalizedDescriptionKey: text])
    }

    static func positive(_ text: String) -> Double? {
        guard let value = Double(normalized(text)), value.isFinite, value > 0 else { return nil }
        return value
    }

    static func label(_ value: Double) -> String {
        let text = String(value)
        return text.hasSuffix(".0") ? String(text.dropLast(2)) : text
    }

    static func tokens(_ text: String) -> [String] {
        normalized(text).split { $0.isWhitespace || ",、;".contains($0) }.map(String.init)
    }

    static func parse(_ text: String, count: Int) throws -> [Double] {
        guard count > 0, count <= 16384 else { throw error("请填写有效的正整数题数。") }
        let source = normalized(text).replacingOccurrences(of: "×", with: "*")
        if source.contains("*") {
            let parts = source.components(separatedBy: "*")
            guard parts.count == 2, Int(normalized(parts[1])) == count,
                  let value = positive(parts[0]) else {
                throw error("统一分值可直接填一个正数。使用乘号时，后面的题数应为 \(count)。")
            }
            return Array(repeating: value, count: count)
        }
        if source.range(of: #"^[,、;]|[,、;]$|[,、;]\s*[,、;]"#, options: .regularExpression) != nil {
            throw error("分值列表有空项，请按题号补全。")
        }
        let parts = tokens(source)
        guard parts.count == 1 || parts.count == count else {
            throw error("共 \(count) 题，已填 \(parts.count) 个分值。请填一个统一分值，或按顺序填满 \(count) 个。")
        }
        let values = try parts.enumerated().map { index, token -> Double in
            guard let number = positive(token) else { throw error("第 \(index + 1) 个分值无效，每题满分需大于 0。") }
            return number
        }
        return values.count == 1 ? Array(repeating: values[0], count: count) : values
    }

    static func stored(_ values: [Double]) -> String {
        if let first = values.first, values.allSatisfy({ $0 == first }) { return label(first) }
        return values.map(label).joined(separator: ",")
    }
}

final class QuestionPointsEditor: NSObject, NSTextFieldDelegate {
    let panel = NSAlert()
    let status = NSTextField(labelWithString: "")
    let scroll = NSScrollView()
    let start: Int
    var fields: [NSTextField] = []

    init(name: String, start: Int, count: Int, text: String) {
        self.start = start
        super.init()
        panel.messageText = "\(name) · 逐题设分"
        panel.informativeText = "每格填写该题满分，可填小数。也可从 Excel 复制一行或一列分值。"
        let confirm = panel.addButton(withTitle: "应用分值")
        panel.addButton(withTitle: "取消")
        let parsed = try? QuestionPoints.parse(text, count: count)
        let raw = QuestionPoints.tokens(text)
        let columns = 3
        let rowCount = (count + columns - 1) / columns
        let height = CGFloat(min(rowCount, 7)) * 38 + 8
        let content = NSView(frame: NSRect(x: 0, y: 0, width: 415, height: height + 75))
        let grid = FlippedDocumentView(frame: NSRect(x: 0, y: 0, width: 394, height: CGFloat(rowCount) * 38 + 8))
        scroll.frame = NSRect(x: 0, y: 69, width: 415, height: height)
        scroll.borderType = .bezelBorder
        scroll.hasVerticalScroller = rowCount > 7
        scroll.documentView = grid
        content.addSubview(scroll)
        for i in 0..<count {
            let x = 6 + CGFloat(i % columns) * 130
            let y = 8 + CGFloat(i / columns) * 38
            let label = NSTextField(labelWithString: "Q\(start+i)")
            label.font = .monospacedDigitSystemFont(ofSize: 12, weight: .medium)
            label.frame = NSRect(x: x, y: y+4, width: 49, height: 21)
            let field = NSTextField(frame: NSRect(x: x+48, y: y, width: 71, height: 25))
            field.stringValue = parsed.map { QuestionPoints.label($0[i]) } ?? (i < raw.count ? raw[i] : "")
            field.placeholderString = "满分"
            field.identifier = NSUserInterfaceItemIdentifier("points.Q\(start+i)")
            field.delegate = self
            field.alignment = .center
            fields.last?.nextKeyView = field
            fields.append(field)
            grid.addSubview(label)
            grid.addSubview(field)
        }
        fields.last?.nextKeyView = confirm
        let paste = NSButton(title: "粘贴分值", target: self, action: #selector(pastePoints))
        let fill = NSButton(title: "用首题分值填满", target: self, action: #selector(fillFirst))
        for (button,x) in [(paste,0),(fill,108)] {
            button.bezelStyle = .rounded
            button.frame = NSRect(x:x, y:34, width:button === paste ? 105 : 144, height:29)
            content.addSubview(button)
        }
        status.frame = NSRect(x: 4, y: 5, width: 408, height: 24)
        status.font = .systemFont(ofSize: 12, weight: .medium)
        content.addSubview(status)
        panel.accessoryView = content
        panel.window.initialFirstResponder = fields.first
        refresh()
    }

    private func current(_ field: NSTextField) -> String {
        field.currentEditor()?.string ?? field.stringValue
    }

    private func showError(_ message: String) {
        status.textColor = .systemRed
        status.stringValue = message
    }

    private func refresh() {
        var sum = 0.0
        for (index, field) in fields.enumerated() {
            guard let value = QuestionPoints.positive(current(field)) else {
                panel.buttons[0].isEnabled = false
                showError("请为 Q\(start + index) 填写大于 0 的满分。")
                return
            }
            sum += value
        }
        panel.buttons[0].isEnabled = sum.isFinite
        status.textColor = .labelColor
        status.stringValue = "共 \(fields.count) 题　合计 \(sum.clean) 分"
    }

    func controlTextDidChange(_ obj: Notification) { refresh() }

    func replaceWithList(_ raw: String) {
        do {
            let values = try QuestionPoints.parse(raw, count: fields.count)
            panel.window.makeFirstResponder(nil)
            for (field, value) in zip(fields, values) { field.stringValue = QuestionPoints.label(value) }
            refresh()
        } catch {
            panel.buttons[0].isEnabled = false
            showError(error.localizedDescription)
        }
    }

    @objc private func pastePoints() {
        replaceWithList(NSPasteboard.general.string(forType: .string) ?? "")
    }
    @objc private func fillFirst() {
        guard let first = fields.first, let value = QuestionPoints.positive(current(first)) else {
            showError("请先填写首题分值。")
            return
        }
        replaceWithList(QuestionPoints.label(value))
    }
    func run() -> String? {
        guard panel.runModal() == .alertFirstButtonReturn else { return nil }
        let values = fields.compactMap { QuestionPoints.positive(current($0)) }
        return values.count == fields.count ? QuestionPoints.stored(values) : nil
    }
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
    var enrollment: String = "正常"
    var hasEnteredData: Bool {
        enrollment == "重修" || !studentId.isEmpty || !name.isEmpty || !gender.isEmpty ||
            !usual.isEmpty || scores.contains { !$0.isEmpty }
    }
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
        case .knowledge: return "知识点期末得分率"
        case .target: return "课程目标题组期末得分率"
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
        let tableRows = (page.rows.count + tableColumns - 1) / tableColumns
        let chartTop = max(278, 175 + CGFloat(tableRows) * 23)
        chartView.frame = NSRect(x: 52, y: chartTop, width: 491, height: max(100, 765 - chartTop))
        chartView.isHidden = page.chartSeries.isEmpty && page.normalDistribution == nil
        chartView.printStyle = true
        chartView.appearance = NSAppearance(named: .aqua)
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

    private var tableColumns: Int {
        page.section == .overview || page.section == .distribution ? 2 : 1
    }

    private func drawStatisticsTable(with attributes: [NSAttributedString.Key: Any]) {
        let columns = tableColumns
        let rowsPerColumn = max(1, Int(ceil(Double(page.rows.count) / Double(columns))))
        let cellWidth: CGFloat = 491 / CGFloat(columns)
        let rowHeight: CGFloat = 23
        for (index, item) in page.rows.enumerated() {
            let column = index / rowsPerColumn
            let row = index % rowsPerColumn
            let rect = NSRect(x: 52 + CGFloat(column) * cellWidth, y: 150 + CGFloat(row) * rowHeight, width: cellWidth, height: rowHeight)
            NSColor(calibratedWhite: 0.9, alpha: 1).setStroke()
            NSBezierPath(rect: rect).stroke()
            let split: CGFloat = columns == 2 ? 120 : 178
            func drawCell(_ text: String, offset: CGFloat, width: CGFloat) {
                var style = attributes
                var size: CGFloat = 10.5
                while text.size(withAttributes: style).width > width && size > 8 {
                    size -= 0.5
                    style[.font] = NSFont.systemFont(ofSize: size)
                }
                text.draw(in: NSRect(x: rect.minX + offset, y: rect.minY + (size < 9 ? 1 : 4), width: width, height: 22), withAttributes: style)
            }
            drawCell(item.label, offset: 6, width: split - 10)
            drawCell(item.value, offset: split, width: cellWidth - split - 6)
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

// Keep the page legible when the window changes size, without resetting manual scrolling.
final class StatisticsPDFView: PDFView {
    var fitPage = false

    override func setFrameSize(_ newSize: NSSize) {
        super.setFrameSize(newSize)
        fitToViewport()
    }

    func fitToViewport() {
        guard let page = document?.page(at: 0), bounds.width > 40, bounds.height > 40 else { return }
        let sheet = page.bounds(for: .mediaBox)
        let width = (bounds.width - 32) / sheet.width
        let height = (bounds.height - 20) / sheet.height
        let factor = fitPage ? min(width, height) : width
        if abs(scaleFactor - factor) > 0.001 { scaleFactor = factor }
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
    var printStyle = false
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
        let labelWidth: CGFloat = printStyle ? min(201, max(76, CGFloat(chart.bars.map { $0.label.count }.max() ?? 0) * 12 + 12)) : 86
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
                (printStyle ? NSColor.black : bar.color).setFill()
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
        let title = "期末分数分布（等宽分组）与正态参考曲线"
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
        let binWidth = chart.paperTotal / Double(bands.count)
        let densityScale = Double(chart.scores.count) * binWidth
        let peakCount = chart.standardDeviation > 0 ? densityScale * normalDensity(chart.mean, mean: chart.mean, sd: chart.standardDeviation) : 0
        let maxCount = max(Double(bands.map(\.count).max() ?? 1), peakCount, 1)
        let axisColor = NSColor.separatorColor.withAlphaComponent(0.65)
        axisColor.setStroke()
        let axis = NSBezierPath()
        axis.move(to: NSPoint(x: plot.minX, y: plot.maxY))
        axis.line(to: NSPoint(x: plot.maxX, y: plot.maxY))
        axis.move(to: NSPoint(x: plot.minX, y: plot.minY))
        axis.line(to: NSPoint(x: plot.minX, y: plot.maxY))
        axis.lineWidth = 1
        axis.stroke()

        let barGap: CGFloat = 0
        let barWidth = max(12, (plot.width - barGap * CGFloat(max(bands.count - 1, 0))) / CGFloat(max(bands.count, 1)))
        for (index, band) in bands.enumerated() {
            let x = plot.minX + CGFloat(index) * (barWidth + barGap)
            let height = plot.height * CGFloat(Double(band.count) / Double(maxCount)) * 0.78
            let rect = NSRect(x: x, y: plot.maxY - height, width: barWidth, height: height)
            (printStyle ? NSColor(white: 0.77, alpha: 1) : NSColor.systemBlue.withAlphaComponent(0.42)).setFill()
            NSBezierPath(rect: rect.insetBy(dx: 1, dy: 0)).fill()

            let labelAttributes: [NSAttributedString.Key: Any] = [
                .font: NSFont.systemFont(ofSize: 10),
                .foregroundColor: NSColor.secondaryLabelColor
            ]
            let center = NSMutableParagraphStyle()
            center.alignment = .center
            var centered = labelAttributes
            centered[.paragraphStyle] = center
            band.label.draw(in: NSRect(x: x, y: plot.maxY + 6, width: barWidth, height: 16), withAttributes: centered)
            "\(band.count) 人".draw(in: NSRect(x: x, y: rect.minY - 18, width: barWidth, height: 16), withAttributes: centered)
        }

        if chart.scores.count >= 2, chart.standardDeviation > 0 {
            let curve = NSBezierPath()
            let startX = max(0, chart.mean - 3 * chart.standardDeviation)
            let endX = min(chart.paperTotal, chart.mean + 3 * chart.standardDeviation)
            // Scale the reference density to the same count units as the histogram.
            let steps = 96
            for step in 0...steps {
                let score = startX + (endX - startX) * Double(step) / Double(steps)
                let density = normalDensity(score, mean: chart.mean, sd: chart.standardDeviation)
                let x = plot.minX + CGFloat(score / chart.paperTotal) * plot.width
                let y = plot.maxY - CGFloat(density * densityScale / maxCount) * plot.height * 0.78
                if step == 0 { curve.move(to: NSPoint(x: x, y: y)) } else { curve.line(to: NSPoint(x: x, y: y)) }
            }
            (printStyle ? NSColor.black : NSColor.systemRed.withAlphaComponent(0.82)).setStroke()
            curve.lineWidth = 2
            curve.stroke()
        }
    }

    private func histogramBands(scores: [Double], paperTotal: Double) -> [(label: String, count: Int)] {
        return (0..<5).map { index in
            let start = Double(index) * paperTotal / 5
            let end = Double(index + 1) * paperTotal / 5
            let count = scores.filter { $0 >= start && (index == 4 ? $0 <= end : $0 < end) }.count
            return ("[\(start.clean), \(end.clean)" + (index == 4 ? "]" : ")"), count)
        }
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

#if REVIEW_BUILD
// This sheet has no reference to a course, a roster or a report. Only its own fields are exported.
final class ReviewFeedback: NSObject {
    static let version = "2.3.4"
    let panel = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 584, height: 548), styleMask: [.titled], backing: .buffered, defer: false)
    let stage = NSPopUpButton()
    let category = NSPopUpButton()
    let problem = NSTextView()
    let steps = NSTextView()
    let expected = NSTextView()
    let notice = NSTextField(labelWithString: "")
    let details = NSTextField(labelWithString: "")
    lazy var copyButton = NSButton(title: "复制反馈", target: self, action: #selector(copyFeedback))
    lazy var saveButton = NSButton(title: "保存为 TXT…", target: self, action: #selector(saveFeedback))
    lazy var closeButton = NSButton(title: "关闭", target: self, action: #selector(dismiss))
    let systemVersion: String = {
        let v = ProcessInfo.processInfo.operatingSystemVersion
        return "macOS \(v.majorVersion).\(v.minorVersion).\(v.patchVersion)"
    }()
    var clipboard = NSPasteboard.general

    override init() {
        super.init()
        panel.title = "将使用反馈发给作者 · 同事审核版 v\(Self.version)"
        panel.isReleasedWhenClosed = false
        panel.isRestorable = false
        let stack = NSStackView()
        stack.orientation = .vertical
        stack.alignment = .width
        stack.spacing = 8
        stack.edgeInsets = NSEdgeInsets(top: 16, left: 22, bottom: 18, right: 22)
        stack.widthAnchor.constraint(equalToConstant: 584).isActive = true
        let title = NSTextField(labelWithString: "将使用反馈发给作者")
        title.font = .boldSystemFont(ofSize: 18)
        details.font = .systemFont(ofSize: 12)
        details.textColor = .secondaryLabelColor
        stack.addArrangedSubview(title)
        stack.addArrangedSubview(details)
        stage.addItems(withTitles: ["安装与启动","基本设置","题型与目标","成绩录入","成绩统计报告","课程目标达成度分析","其他"])
        category.addItems(withTitles: ["使用问题","改进建议","结果有误","其他"])
        let choices = NSStackView(views: [NSTextField(labelWithString:"使用环节"),stage,NSView(),NSTextField(labelWithString:"反馈类型"),category])
        choices.alignment = .centerY
        stage.widthAnchor.constraint(equalToConstant: 190).isActive = true
        category.widthAnchor.constraint(equalToConstant: 140).isActive = true
        stack.addArrangedSubview(choices)
        for (label, editor, height) in [("问题或建议（必填）",problem,88),("操作步骤（选填）",steps,58),("期望结果（选填）",expected,58)] {
            let caption = NSTextField(labelWithString: label)
            caption.font = .systemFont(ofSize: 13, weight: .medium)
            stack.addArrangedSubview(caption)
            let scroll = NSScrollView()
            scroll.hasVerticalScroller = true
            scroll.autohidesScrollers = true
            scroll.borderType = .bezelBorder
            scroll.heightAnchor.constraint(equalToConstant: CGFloat(height)).isActive = true
            editor.frame = NSRect(x: 0, y: 0, width: 520, height: height)
            editor.isRichText = false
            editor.font = .systemFont(ofSize: 13)
            editor.isVerticallyResizable = true
            editor.isHorizontallyResizable = false
            editor.textContainer?.widthTracksTextView = true
            editor.autoresizingMask = [.width]
            editor.textContainerInset = NSSize(width: 5, height: 5)
            editor.allowsUndo = true
            editor.isAutomaticTextReplacementEnabled = false
            editor.setAccessibilityLabel(label)
            scroll.documentView = editor
            stack.addArrangedSubview(scroll)
        }
        let hint = NSTextField(labelWithString:"请勿填写真实学生信息。反馈只含上述内容，不附带成绩或日志，也不会自动发送。")
        hint.font = .systemFont(ofSize: 12)
        hint.textColor = .secondaryLabelColor
        stack.addArrangedSubview(hint)
        notice.font = .systemFont(ofSize: 12, weight: .medium)
        stack.addArrangedSubview(notice)
        closeButton.keyEquivalent = "\u{1b}"
        copyButton.bezelColor = NSColor.controlAccentColor
        let buttons = NSStackView(views:[closeButton, NSView(), saveButton, copyButton])
        buttons.alignment = .centerY
        stack.addArrangedSubview(buttons)
        panel.contentView = stack
        panel.setContentSize(stack.fittingSize)
        panel.initialFirstResponder = problem
    }
    func stamp(_ date: Date, filename: Bool = false) -> String {
        let fmt = DateFormatter()
        fmt.locale = Locale(identifier: "en_US_POSIX")
        fmt.dateFormat = filename ? "yyyyMMdd_HHmmss" : "yyyy-MM-dd HH:mm:ss"
        return fmt.string(from: date)
    }
    func updateMetadata(_ date: Date) {
        details.stringValue = "同事审核版 v\(Self.version)      \(systemVersion)      本地时间 \(stamp(date))"
    }
    func present(on parent: NSWindow, page: Int) {
        guard panel.sheetParent == nil else { return }
        if problem.string.isEmpty && steps.string.isEmpty && expected.string.isEmpty {
            stage.selectItem(at: (0..<5).contains(page) ? page + 1 : 6)
        }
        updateMetadata(Date())
        notice.textColor = .labelColor
        notice.stringValue = "请通过微信将使用反馈发给作者，可粘贴文字或发送 TXT 文件。"
        parent.beginSheet(panel)
        panel.makeFirstResponder(problem)
    }
    @objc func dismiss() { panel.sheetParent?.endSheet(panel) }
    func content(at date: Date) -> String? {
        let message = problem.string.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !message.isEmpty else {
            notice.stringValue = "请填写“问题或建议”后再复制或保存。"
            notice.textColor = .systemRed
            panel.makeFirstResponder(problem)
            return nil
        }
        func answer(_ text: String) -> String {
            let trimmed = text.trimmingCharacters(in: .whitespacesAndNewlines)
            return trimmed.isEmpty ? "未填写" : trimmed
        }
        updateMetadata(date)
        return ["学生一体化成绩系统 · 同事审核版使用反馈",
                "版本　v\(Self.version)", "系统　\(systemVersion)", "本地时间　\(stamp(date))",
                "使用环节　\(stage.titleOfSelectedItem ?? "其他")", "反馈类型　\(category.titleOfSelectedItem ?? "其他")",
                "", "问题或建议", message, "", "操作步骤", answer(steps.string), "", "期望结果", answer(expected.string), ""].joined(separator:"\n")
    }
    @objc func copyFeedback() {
        guard let text = content(at: Date()) else { return }
        clipboard.clearContents()
        let ok = clipboard.setString(text, forType: .string)
        notice.textColor = ok ? .systemGreen : .systemRed
        notice.stringValue = ok ? "已复制。请在微信中粘贴，将使用反馈发给作者。" : "复制失败，请改用“保存为 TXT”。"
    }
    func write(_ text: String, to url: URL) {
        do {
            try Data(("\u{FEFF}" + text).utf8).write(to: url, options: .atomic)
            notice.textColor = .systemGreen
            notice.stringValue = "已保存使用反馈。请用微信把 TXT 文件发给作者。"
        } catch {
            notice.textColor = .systemRed
            notice.stringValue = "保存失败，请检查保存位置或使用“复制反馈”。"
        }
    }
    @objc func saveFeedback() {
        let date = Date()
        guard let text = content(at: date) else { return }
        let save = NSSavePanel()
        save.allowedFileTypes = ["txt"]
        save.nameFieldStringValue = "学生成绩系统_使用反馈_v\(Self.version)_\(stamp(date, filename:true)).txt"
        save.beginSheetModal(for: panel) { [weak self] result in
            if result == .OK, let url = save.url { self?.write(text, to: url) }
        }
    }
}
#endif

final class MainWindowController: NSWindowController, NSTableViewDataSource, NSTableViewDelegate, TableKeyboardNavigationDelegate, FormKeyboardNavigationDelegate, NSTabViewDelegate {
    let contentWidth: CGFloat = 1080
    let sectionInset: CGFloat = 12
    var sectionBodyWidth: CGFloat { contentWidth - sectionInset * 2 }
    #if REVIEW_BUILD
    let courseField = NavigableFormTextField(string: "")
    let classField = NavigableFormTextField(string: "")
    let termField = NavigableFormTextField(string: "")
    #else
    let courseField = NavigableFormTextField(string: "")
    let classField = NavigableFormTextField(string: "")
    let termField = NavigableFormTextField(string: "")
    #endif
    let studentCountField = NavigableFormTextField(string: "60")
    let usualWeightField = NavigableFormTextField(string: "0.30")
    let finalWeightField = NavigableFormTextField(string: "0.70")
    let outputField = NavigableFormTextField(string: "\(NSHomeDirectory())/Documents/学生课业成绩分析输出")
    let tabs = NSTabView()
    let statisticsRoot = NSView()
    let statisticsPDF = StatisticsPDFView(frame: NSRect(x: 0, y: 0, width: 840, height: 620))
    let statisticsZoom = NSSegmentedControl(labels: ["适合宽度", "整页"], trackingMode: .selectOne, target: nil, action: nil)
    let statisticsPageMenu = NSPopUpButton()
    let statisticsCount = NSTextField(wrappingLabelWithString: "")
    let statisticsMeans = NSTextField(wrappingLabelWithString: "")
    let statisticsStatus = NSTextField(wrappingLabelWithString: "")
    let statisticsEmptyMessage = NSTextField(wrappingLabelWithString: "")
    var statisticsData: Data?
    lazy var previousPageButton = actionButton("上一页", action: #selector(previousStatisticsPage))
    lazy var nextPageButton = actionButton("下一页", action: #selector(nextStatisticsPage))
    lazy var saveStatisticsButton = actionButton("导出预览 PDF…", action: #selector(savePDFPreview), primary: true)
    lazy var exportWorkbookButton = actionButton("导出完整 Excel 工作簿", action: #selector(generateGradeStatisticsReport))
    let attainmentSummaryText = NSTextView()
    let questionTotalLabel = NSTextField(wrappingLabelWithString: "")
    let courseArchiveLabel = NSTextField(wrappingLabelWithString: "尚未生成课程流程文件。")
    let entryOnlyButton = NSButton(checkboxWithTitle: "仅看录入列", target: nil, action: nil)
    let entryPosition = NSTextField(labelWithString: "")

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
    var documentPreviewWindow: NSWindow?
    var reportTemporaryURLs: [URL] = []
    var unreadableDraftID: String?
    var lastDraftSaveSucceeded = true
    var selectedStatisticsSections = Set(StatisticsReportSection.allCases)
    var statisticsSectionCheckboxes: [StatisticsReportSection: NSButton] = [:]

    let assessmentDateField = NSTextField(string: "")
    let attainmentThresholdField = NSTextField(string: "0.650")
    let reportTeacherField = NSTextField(string: "")
    let signatureDateField = NSTextField(string: "")
    let lossAnalysisText = NSTextView()
    let reflectionText = NSTextView()
    let improvementText = NSTextView()
    let followUpText = NSTextView()
    let teacherReviewText = NSTextView()

    var reportFields: [String: NSTextField] {
        ["assessment_date": assessmentDateField, "threshold": attainmentThresholdField,
         "teacher": reportTeacherField, "signature_date": signatureDateField]
    }
    var reportEditors: [String: NSTextView] {
        ["loss_analysis": lossAnalysisText, "reflection": reflectionText,
         "improvement": improvementText, "follow_up": followUpText, "review": teacherReviewText]
    }
    func reportInfo() -> [String: String] {
        var result = reportFields.mapValues { currentText(in: $0) }
        for (key, editor) in reportEditors { result[key] = editor.string }
        return result
    }
    func restoreReportInfo(_ info: [String: Any]) {
        for (key, field) in reportFields {
            field.stringValue = info[key] as? String ?? (key == "threshold" ? "0.650" : "")
        }
        for (key, editor) in reportEditors { editor.string = info[key] as? String ?? "" }
    }
    func textDidChange(_ notification: Notification) {
        guard let editor = notification.object as? NSTextView,
              reportEditors.values.contains(where: { $0 === editor }) else { return }
        scheduleAutosave()
    }
    func controlTextDidChange(_ notification: Notification) {
        guard let field = notification.object as? NSTextField else { return }
        if let id = field.identifier?.rawValue, id.hasPrefix("\(ObjectIdentifier(studentTable).hashValue)|") {
            // Save a single cell even before Tab or Return. A pasted grid still needs its import review.
            if let editor = field.currentEditor() as? NSTextView, editor.hasMarkedText() { return }
            if currentText(in: field).rangeOfCharacter(from: CharacterSet(charactersIn: "\t\r\n")) == nil {
                updateModelFromField(field, identifier: id, reloadTables: false, refresh: false)
            }
        } else if let id = field.identifier?.rawValue, let location = tableLocation(from: id), location.table === questionTypeTable {
            if let editor = field.currentEditor() as? NSTextView, editor.hasMarkedText() { return }
            let key = questionTypeTable.tableColumns[location.column].identifier.rawValue
            stageTypeValue(currentText(in: field), row: location.row, key: key)
            scheduleAutosave()
        } else if field === classField {
            if let editor = field.currentEditor() as? NSTextView, editor.hasMarkedText() { return }
            guard isValidClassName(teachingClassName) else { return }
            syncClassControls()
            scheduleAutosave()
        } else if reportFields.values.contains(where: { $0 === field }) {
            scheduleAutosave()
        }
    }
    func reportEditor(_ editor: NSTextView, label: String, hint: String) -> NSView {
        let panel = NSStackView()
        panel.orientation = .vertical
        panel.alignment = .width
        panel.spacing = 5
        let scroll = reportPreview(editor, height: 90)
        editor.isEditable = true
        editor.isRichText = false
        editor.font = NSFont.systemFont(ofSize: 13)
        editor.delegate = self
        editor.allowsUndo = true
        scroll.borderType = .bezelBorder
        panel.addArrangedSubview(helperText(hint, width: sectionBodyWidth))
        panel.addArrangedSubview(scroll)
        return sectionBox(label, panel)
    }

    let subjectPopup = NSPopUpButton()
    var typeEdits: [String: [String: String]] = [:]
    let typeHints = NSTextField(labelWithString: "同分只填一个数。不同分按顺序填 5、7.5、12.5，也可点“逐题设分”从 Excel 粘贴。减少题数后请点“应用题型设置”。")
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
        #if REVIEW_BUILD
        window.title = "学生一体化成绩系统 · 同事审核版 v\(ReviewFeedback.version)"
        #else
        window.title = "学生一体化成绩系统 · v2.3.2"
        #endif
        window.minSize = NSSize(width: 1200, height: 780)
        window.backgroundColor = AppTheme.pageBackground
        window.isRestorable = false
        window.center()
        self.init(window: window)
        #if REVIEW_BUILD
        outputField.stringValue = NSHomeDirectory() + "/Documents/学生成绩审核输出"
        #endif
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

        tabs.translatesAutoresizingMaskIntoConstraints = false
        rootStack.addArrangedSubview(tabs)
        #if REVIEW_BUILD
        let reviewLabel = NSTextField(labelWithString:"同事审核版 v\(ReviewFeedback.version)")
        reviewLabel.textColor = .secondaryLabelColor
        reviewLabel.font = .systemFont(ofSize: 11)
        let bar = NSStackView(views:[reviewLabel, NSView(), feedbackButton])
        bar.alignment = .centerY
        bar.heightAnchor.constraint(equalToConstant: 26).isActive = true
        rootStack.setCustomSpacing(3, after: tabs)
        rootStack.addArrangedSubview(bar)
        #endif
        NSLayoutConstraint.activate([
            tabs.widthAnchor.constraint(equalTo: rootStack.widthAnchor),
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
        tabs.delegate = self
    }
    #if REVIEW_BUILD
    lazy var feedback = ReviewFeedback()
    lazy var feedbackButton = actionButton("使用反馈",action:#selector(showFeedback),primary:true)
    @objc func showFeedback() {
        guard let window, let item = tabs.selectedTabViewItem else { return }
        feedback.present(on: window, page: tabs.indexOfTabViewItem(item))
    }
    #endif

    // The editing table always holds one roster. All other rosters use the same question definitions.
    struct TeachingClass {
        var id: String
        var name: String
        var rows: [StudentRow]
        var notes: [String: String] = [:]
        var hasData: Bool {
            rows.contains(where: { $0.hasEnteredData }) || notes.values.contains { !$0.isEmpty }
        }
    }
    var classRosters: [TeachingClass] = []
    var activeClassID = UUID().uuidString
    var combinedNotes: [String: String] = [:]
    var combined = false
    let classPopup = NSPopUpButton()
    let scopeControl = NSSegmentedControl(labels: ["当前班", "全部合并"], trackingMode: .selectOne, target: nil, action: nil)
    var teachingClassName: String { currentText(in: classField).trimmingCharacters(in: .whitespacesAndNewlines) }
    func isValidClassName(_ name: String) -> Bool {
        classRosters.count <= 1 || (!name.isEmpty && !classRosters.contains { $0.id != activeClassID && $0.name == name })
    }
    var visibleNotes: [String: String] { reportEditors.mapValues { $0.string } }
    var liveClasses: [TeachingClass] {
        var copy = classRosters
        if let index = copy.firstIndex(where: { $0.id == activeClassID }) {
            copy[index].rows = students
            if isValidClassName(teachingClassName) { copy[index].name = teachingClassName }
            if !combined { copy[index].notes = visibleNotes }
        } else {
            copy.append(TeachingClass(id: activeClassID, name: teachingClassName, rows: students, notes: visibleNotes))
        }
        return copy
    }
    var outputClassName: String {
        guard combined else { return teachingClassName }
        let names = liveClasses.map(\.name)
        let title = names.joined(separator: "、")
        return title.count <= 38 ? "合并（\(title)）" : "合并（\(names.count) 个教学班）"
    }
    var outputBaseName: String {
        let scope = classRosters.count > 1 ? "_\(outputClassName)" : ""
        return safePreviewFilename(courseField.stringValue + scope)
    }
    func snapshotClasses() {
        classRosters = liveClasses
        if combined { combinedNotes = visibleNotes }
    }
    func classControls() -> NSView {
        classPopup.controlSize = .small
        classPopup.target = self
        classPopup.action = #selector(selectTeachingClass)
        classPopup.widthAnchor.constraint(equalToConstant: 165).isActive = true
        classPopup.toolTip = "切换录入班级。班级名称可在基本设置中修改。"
        scopeControl.controlSize = .small
        scopeControl.target = self
        scopeControl.action = #selector(selectReportScope)
        scopeControl.toolTip = "统计与输出范围独立于录入方式。成绩单保留重修生，达成度排除重修生。"
        let row = NSStackView(views: [NSTextField(labelWithString: "当前班级"), classPopup,
                                    NSTextField(labelWithString: "统计与输出"), scopeControl])
        row.alignment = .centerY
        row.spacing = 7
        row.setCustomSpacing(16, after: classPopup)
        syncClassControls()
        return row
    }
    func syncClassControls() {
        let all = liveClasses
        classPopup.removeAllItems()
        for (i,group) in all.enumerated() {
            let label = group.name.isEmpty ? "请填写班级" : group.name
            classPopup.menu?.addItem(NSMenuItem(title: label, action: nil, keyEquivalent: ""))
            classPopup.lastItem?.representedObject = group.id
            if group.id == activeClassID { classPopup.selectItem(at: i) }
        }
        refreshEntryMode()
        refreshClassTable(all)
        scopeControl.selectedSegment = combined ? 1 : 0
        scopeControl.setEnabled(all.count > 1, forSegment: 1)
    }
    func setClassView(_ group: TeachingClass, merge: Bool, preserveEntry: Bool = false) {
        if !preserveEntry {resetToCurrentEntry()}
        isRestoringAutosave = true
        activeClassID = group.id
        combined = merge && classRosters.count > 1
        classField.stringValue = group.name
        students = group.rows
        studentCountField.stringValue = String(students.count)
        let notes = combined ? combinedNotes : group.notes
        for (key,editor) in reportEditors {
            editor.string = notes[key] ?? ""
            editor.undoManager?.removeAllActions(withTarget: editor)
        }
        documentPreviewWindow?.close()
        documentPreviewWindow = nil
        currentCourseRecord = nil
        updateCourseArchiveLabel()
        syncClassControls()
        studentTable.deselectAll(nil)
        studentTable.reloadData()
        if !students.isEmpty { studentTable.scrollRowToVisible(0) }
        if studentTable.numberOfColumns > 0 { studentTable.scrollColumnToVisible(0) }
        isRestoringAutosave = false
        recalculateAndReload()
        saveAutosavedDraft()
    }
    func prepareClassChange() -> Bool {
        guard window?.makeFirstResponder(nil) != false else { return false }
        snapshotClasses()
        saveAutosavedDraft()
        guard lastDraftSaveSucceeded else {
            syncClassControls()
            showAlert("当前科目未保存", saveStatusLabel.stringValue)
            return false
        }
        return true
    }
    @objc func selectTeachingClass() {
        guard let id = classPopup.selectedItem?.representedObject as? String, id != activeClassID || mergedEntry else { syncClassControls(); return }
        guard prepareClassChange(), let group = classRosters.first(where: { $0.id == id }) else { return }
        setClassView(group, merge: false)
    }
    @objc func selectReportScope() {
        let merge = scopeControl.selectedSegment == 1
        guard prepareClassChange(), let group = classRosters.first(where: { $0.id == activeClassID }) else { return }
        setClassView(group, merge: merge, preserveEntry:true)
    }
    @objc func addTeachingClass() {
        guard prepareClassChange() else { return }
        if teachingClassName.isEmpty && classRosters.count == 1 { classField.stringValue = "教学班 1" }
        var number = classRosters.count + 1
        while classRosters.contains(where: { $0.name == "教学班 \(number)" }) { number += 1 }
        do {
            try createTeachingClass("教学班 \(number)", size: 0)
            window?.makeFirstResponder(classField)
            classField.selectText(nil)
        }
        catch { showAlert("教学班未新增",error.localizedDescription) }
    }
    func createTeachingClass(_ raw: String, size: Int) throws {
        snapshotClasses()
        let name = raw.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !teachingClassName.isEmpty, !name.isEmpty, !classRosters.contains(where: { $0.name == name }) else {
            throw generationError("请给每个教学班填写不同的名称。")
        }
        guard (0...10000).contains(size) else { throw generationError("请填写有效人数，或留空后导入名单。") }
        let blank = StudentRow(studentId: "", name: "", gender: "", usual: "", scores: Array(repeating: "", count: questionScores.count))
        let next = TeachingClass(id: UUID().uuidString, name: name, rows: Array(repeating: blank, count: size))
        let prior = classRosters.first { $0.id == activeClassID }
        let wasCombined = combined
        classRosters.append(next)
        setClassView(next, merge: false)
        if !lastDraftSaveSucceeded {
            classRosters.removeLast()
            if let prior { setClassView(prior, merge: wasCombined) }
            throw generationError("无法保存新班，请检查草稿目录或磁盘空间。")
        }
    }
    func deletionLock(_ groups: [TeachingClass]) -> String? {
        guard let group = groups.first(where: { $0.id == activeClassID }) else { return "请先选择教学班。" }
        if group.hasData { return "所选班已有学生信息、成绩或分析意见，已保护，不能删除。" }
        return groups.count <= 1 ? "每门课程至少保留一个教学班。" : nil
    }
    var classBackupDirectory: URL {
        subjectDraftDirectory().appendingPathComponent("班级和科目删除前备份", isDirectory: true)
    }
    func backupBeforeRemoval(_ label: String) throws {
        try FileManager.default.createDirectory(at: classBackupDirectory, withIntermediateDirectories: true)
        let stamp = ISO8601DateFormatter().string(from: Date()).replacingOccurrences(of: ":", with: "-")
        let path = classBackupDirectory.appendingPathComponent("\(label)_\(stamp)_\(UUID().uuidString).json")
        try FileManager.default.copyItem(at: autosaveDraftURL(), to: path)
    }
    @objc func showClassBackups() {
        guard FileManager.default.fileExists(atPath: classBackupDirectory.path) else {
            showAlert("暂无删除备份", "删除空班或科目前，会在这里保存整门课的草稿。")
            return
        }
        NSWorkspace.shared.open(classBackupDirectory)
    }
    @objc func removeTeachingClass() {
        guard prepareClassChange() else { return }
        guard deletionLock(classRosters) == nil,
              let index = classRosters.firstIndex(where: { $0.id == activeClassID }) else { syncClassControls(); return }
        let candidate = classRosters[index]
        let alert = NSAlert()
        alert.alertStyle = .warning
        alert.messageText = "删除空班“\(candidate.name)”？"
        alert.informativeText = "本班有 \(candidate.rows.count) 行预留空位，尚未录入数据。系统将先备份整门课，再删除这个班。其他教学班保持不变。"
        alert.addButton(withTitle: "取消")
        alert.addButton(withTitle: "备份并删除")
        guard alert.runModal() == .alertSecondButtonReturn else { return }
        guard candidate.id == activeClassID, teachingClassName == candidate.name,
              prepareClassChange(), deletionLock(classRosters) == nil,
              classRosters.indices.contains(index), classRosters[index].id == candidate.id else { syncClassControls(); return }
        do {
            try backupBeforeRemoval("教学班变更前")
            classRosters.remove(at: index)
            setClassView(classRosters[min(index, classRosters.count - 1)], merge: false)
            if !lastDraftSaveSucceeded {
                classRosters.insert(candidate, at: index)
                setClassView(candidate, merge: false)
                throw generationError("保存变更失败，已保留原班级。")
            }
        } catch { showAlert("未删除教学班",error.localizedDescription) }
    }
    func groupRows(_ rows: [StudentRow], label: String? = nil) -> [[String: Any]] {
        rows.map { s in
            var value: [String: Any] = ["student_id":s.studentId,"name":s.name,"gender":s.gender,"usual":s.usual,"scores":s.scores]
            if s.enrollment=="重修" {value["enrollment"]="重修"}
            if let label { value["class_name"] = label }
            return value
        }
    }
    func draftConfig() -> [String: Any] {
        var config = buildConfig(includeBlankStudents: true)
        let all = liveClasses
        if let current = all.first(where: { $0.id == activeClassID }) { config["class_name"] = current.name }
        if combinedNotes.values.contains(where: { !$0.isEmpty }) { config["combined_notes"] = combinedNotes }
        guard all.count > 1 else { return config }
        config["class_rosters"] = all.map { group -> [String: Any] in
            ["id":group.id,"class_name":group.name,"students":groupRows(group.rows),"report_notes":group.notes]
        }
        config["entry_scope"] = mergedEntry ? "all" : "current"
        config["active_class_id"] = activeClassID
        if combined, let current = all.first(where: { $0.id == activeClassID }) {
            var info = reportInfo()
            for key in reportEditors.keys { info[key] = current.notes[key] ?? "" }
            config["report_info"] = info
        }
        config["report_scope"] = combined ? "all" : "current"
        config["combined_notes"] = combined ? visibleNotes : combinedNotes
        return config
    }
    func hasValidRosters(_ config: [String:Any]) -> Bool {
        guard let raw = config["class_rosters"] else { return true }
        guard let groups = raw as? [[String:Any]], !groups.isEmpty,
              let active = config["active_class_id"] as? String,
              let types = config["question_types"] as? [[String:Any]] else { return false }
        var questionCount = 0
        for item in types {
            guard let count = item["count"] as? Int, count > 0,
                  let label = item["name"] as? String, !label.isEmpty,
                  count <= Int.max - questionCount else {return false}
            questionCount += count
        }
        var ids = Set<String>()
        for group in groups {
            guard let id = group["id"] as? String, !id.isEmpty, ids.insert(id).inserted,
                  group["class_name"] is String, let members = group["students"] as? [[String:Any]],
                  group["report_notes"] == nil || group["report_notes"] is [String:String] else { return false }
            for member in members {
                guard let scores = member["scores"] as? [String], scores.count == questionCount,
                      ["name","student_id","gender","usual"].allSatisfy({member[$0] == nil || member[$0] is String}) else { return false }
            }
        }
        return ids.contains(active) && (config["combined_notes"] == nil || config["combined_notes"] is [String:String])
    }
    func restoreClasses(_ config: [String: Any]) {
        combined = false
        entryCombined = config["entry_scope"] as? String == "all"
        let savedScope = config["enrollment_scope"] as? String ?? "regular"
        enrollmentScope = ["regular","all","retake"].contains(savedScope) ? savedScope : "regular"
        classRosters = []
        activeClassID = UUID().uuidString
        combinedNotes = config["combined_notes"] as? [String:String] ?? [:]
        if let saved = config["class_rosters"] as? [[String: Any]], !saved.isEmpty {
            classRosters = saved.map { t in
                TeachingClass(id:t["id"] as? String ?? UUID().uuidString, name:t["class_name"] as? String ?? "",
                     rows:decodeStudents(t["students"] as? [[String:Any]] ?? []),notes:t["report_notes"] as? [String:String] ?? [:])
            }
            let group = classRosters.first(where: { $0.id == config["active_class_id"] as? String }) ?? classRosters[0]
            activeClassID = group.id
            students = group.rows
            classField.stringValue = group.name
            studentCountField.stringValue = String(students.count)
            combined = classRosters.count > 1 && config["report_scope"] as? String == "all"
            let notes = combined ? combinedNotes : group.notes
            for (key,editor) in reportEditors { editor.string = notes[key] ?? "" }
        }
        syncClassControls()
    }
    var entryCombined = false
    let entryMode = NSSegmentedControl(labels:["分班录入","合班录入"], trackingMode:.selectOne,target:nil,action:nil)
    let enrollmentFilter = NSPopUpButton()
    var enrollmentScope = "regular"
    var mergedEntry: Bool {entryCombined && classRosters.count > 1}
    var entryRowCount: Int {
        if !mergedEntry {return students.count}
        return classRosters.reduce(0){$0+($1.id == activeClassID ? students.count : $1.rows.count)}
    }
    // The table only changes the order in which rows are displayed. Each mark is written to its original class.
    func entryLocation(_ row:Int) -> (group:Int?,index:Int)? {
        guard row>=0 else {return nil}
        guard mergedEntry else {return students.indices.contains(row) ? (nil,row) : nil}
        var offset = row
        for i in classRosters.indices {
            let current = classRosters[i].id == activeClassID
            let count = current ? students.count : classRosters[i].rows.count
            if offset<count {return (current ? nil : i,offset)}
            offset -= count
        }
        return nil
    }
    func entryStudent(_ row:Int) -> StudentRow? {
        guard let loc = entryLocation(row) else {return nil}
        if let i=loc.group {return classRosters[i].rows[loc.index]}
        return students[loc.index]
    }
    func entryClass(_ row:Int) -> String {
        if let i=entryLocation(row)?.group {return classRosters[i].name}
        return teachingClassName
    }
    @discardableResult func setEntryValue(_ value:String,row:Int,column:String) -> Bool {
        guard let loc = entryLocation(row), var s = entryStudent(row) else {return false}
        switch column {
        case "studentId": s.studentId=value
        case "name": s.name=value
        case "gender": s.gender=value
        case "usual": s.usual=value
        case "enrollment": s.enrollment=value
        default:
            guard column.hasPrefix("q:"),let j = questionScores.firstIndex(where: { $0.qid == String(column.dropFirst(2)) }),
                  s.scores.indices.contains(j) else {return false}
            s.scores[j]=value
        }
        if let i=loc.group {classRosters[i].rows[loc.index]=s}
        else {students[loc.index]=s}
        return true
    }
    func refreshEntryMode() {
        entryMode.isHidden = classRosters.count<2
        entryMode.selectedSegment = mergedEntry ? 1 : 0
        enrollmentFilter.selectItem(at:["regular","all","retake"].firstIndex(of:enrollmentScope) ?? 0)
    }
    @objc func chooseEntryMode() {
        let request = entryMode.selectedSegment==1 && classRosters.count>1
        guard prepareClassChange() else {refreshEntryMode();return}
        entryCombined=request
        configureStudentTable()
        recalculateAndReload()
        if entryRowCount>0 {studentTable.scrollRowToVisible(0)}
        studentTable.scrollColumnToVisible(0)
        saveAutosavedDraft()
    }
    @objc func chooseEnrollment(_ sender:NSPopUpButton) {
        let value = sender.indexOfSelectedItem==1 ? "重修" : "正常"
        let row=sender.tag
        guard window?.makeFirstResponder(nil) != false,
              setEntryValue(value,row:row,column:"enrollment") else {return}
        recalculateAndReload()
        saveAutosavedDraft()
    }
    @objc func chooseEnrollmentFilter() {
        let i = enrollmentFilter.indexOfSelectedItem
        guard (0..<3).contains(i) else {return}
        enrollmentScope = ["regular","all","retake"][i]
        recalculateAndReload()
        saveAutosavedDraft()
    }
    func resetToCurrentEntry() {
        guard entryCombined else {return}
        entryCombined=false
        configureStudentTable()
        refreshEntryMode()
    }
    func allReportStudents() -> [StudentRow] {
        if !combined {return validStudents()}
        return liveClasses.flatMap(\.rows).filter { !$0.studentId.trimmingCharacters(in:.whitespacesAndNewlines).isEmpty || !$0.name.trimmingCharacters(in:.whitespacesAndNewlines).isEmpty }
    }
    func statisticsStudents() -> [StudentRow] {
        allReportStudents().filter { enrollmentScope=="all" || ($0.enrollment=="重修") == (enrollmentScope=="retake") }
    }
    func reportStudents() -> [StudentRow] {
        allReportStudents().filter {$0.enrollment != "重修"}
    }
    func applyCombinedPlan(_ plan:[String:Any]) throws {
        guard mergedEntry, let incoming = plan["rosters"] as? [[String:Any]],
              incoming.count==classRosters.count else {throw generationError("教学班范围已变动，请重新预览。")}
        var updated=liveClasses
        for i in updated.indices {
            guard incoming[i]["id"] as? String==updated[i].id, let rows=incoming[i]["students"] as? [[String:Any]],
                rows.allSatisfy({ ($0["scores"] as? [String])?.count==questionScores.count }) else {
                throw generationError("导入数据与本课程的教学班或试题不匹配。")
            }
            updated[i].rows=decodeStudents(rows)
        }
        guard let current=updated.first(where:{$0.id==activeClassID}),prepareClassChange() else {return}
        let directory=subjectDraftDirectory().appendingPathComponent("导入前备份",isDirectory:true)
        try FileManager.default.createDirectory(at:directory,withIntermediateDirectories:true)
        try FileManager.default.copyItem(at:autosaveDraftURL(),to:directory.appendingPathComponent("合班导入前_\(UUID().uuidString).json"))
        classRosters=updated
        students=current.rows
        studentCountField.stringValue=String(students.count)
        recalculateAndReload()
        saveAutosavedDraft()
    }

    func outputConfig(includeBlankStudents: Bool) -> [String:Any] {
        var config = buildConfig(includeBlankStudents: includeBlankStudents)
        guard combined else { return config }
        let groups = liveClasses
        let rows = groups.flatMap { groupRows($0.rows, label: $0.name) }
        config["class_name"] = outputClassName
        config["class_scope"] = "all"
        config["class_names"] = groups.map(\.name)
        config["student_count"] = rows.count
        config["students"] = rows
        return config
    }
    func classIssue() -> String? {
        guard combined else { return nil }
        var ids = Set<String>()
        var names = Set<String>()
        for group in liveClasses {
            guard !group.name.isEmpty, names.insert(group.name).inserted else { return "请填写不重复的班级名称。" }
            var count = 0
            for row in group.rows {
                let id = row.studentId.trimmingCharacters(in: .whitespacesAndNewlines)
                if id.isEmpty && row.name.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty {
                    if ([row.usual,row.gender]+row.scores).contains(where: { !$0.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty }) {
                        return "“\(group.name)”存在缺少姓名和学号的成绩行，请核对。"
                    }
                    continue
                }
                if !id.isEmpty && !ids.insert(id).inserted { return "学号 \(id) 重复，请先核对各班名单。" }
                count += 1
            }
            if count == 0 { return "“\(group.name)”尚无学生，请先录入或选择当前班统计。" }
        }
        return nil
    }

    func subjectSwitcherView() -> NSView {
        let stack = NSStackView()
        stack.orientation = .horizontal
        stack.alignment = .centerY
        stack.spacing = 6
        stack.edgeInsets = NSEdgeInsets(top: 4, left: 9, bottom: 4, right: 9)
        stack.wantsLayer = true
        stack.layer?.backgroundColor = AppTheme.panelBackground.cgColor
        stack.layer?.cornerRadius = 9
        stack.layer?.borderColor = AppTheme.subtleBorder.cgColor
        stack.layer?.borderWidth = 1
        subjectPopup.target = self
        subjectPopup.action = #selector(subjectSelectionChanged)
        subjectPopup.controlSize = .small
        subjectPopup.font = NSFont.systemFont(ofSize: 12)
        subjectPopup.widthAnchor.constraint(equalToConstant: 214).isActive = true
        stack.heightAnchor.constraint(equalToConstant: 44).isActive = true
        saveStatusLabel.font = .systemFont(ofSize: 11)
        saveStatusLabel.textColor = .secondaryLabelColor
        saveStatusLabel.lineBreakMode = .byTruncatingTail
        saveStatusLabel.setContentCompressionResistancePriority(.defaultLow, for: .horizontal)
        let remove = actionButton("删除当前科目", action: #selector(deleteCurrentSubject), tooltip: "删除本机整门课程及其所有教学班的草稿。单独移除教学班请使用录入班级菜单。")
        for view in [NSTextField(labelWithString: "科目"),subjectPopup,
            actionButton("新建科目", action: #selector(createNewSubject)),
            actionButton("保存", action: #selector(saveCurrentSubjectNow), tooltip: "保存当前科目和全部教学班"),
            remove, NSView(), classControls(), NSView(), saveStatusLabel] {
            stack.addArrangedSubview(view)
        }
        return stack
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
            button.bezelColor = NSColor(calibratedRed: 0.08, green: 0.32, blue: 0.64, alpha: 1)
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

    let settingsClassTable = NSTableView()
    var settingsClassRows: [[String:String]] = []
    var refreshingClassTable = false
    let classProgress = NSTextField(labelWithString: "")
    lazy var classProtection = helperText("", width:570)
    lazy var removeClassButton = actionButton("删除所选班",action:#selector(removeTeachingClass))
    lazy var addClassButton = actionButton("新增教学班",action:#selector(addTeachingClass),primary:true)
    lazy var goQuestionsButton = actionButton("下一步  题型与目标 →", action:#selector(goQuestions),primary:true)
    lazy var goEntryButton = actionButton("录入当前班 →", action:#selector(goClassEntry))

    func refreshClassTable(_ groups:[TeachingClass]) {
        guard settingsClassTable.dataSource != nil else { return }
        refreshingClassTable = true
        defer { refreshingClassTable = false }
        var enrolled = 0
        var complete = 0
        settingsClassRows = groups.map { group in
            let roster = group.rows.filter { !$0.studentId.trimmingCharacters(in:.whitespacesAndNewlines).isEmpty ||
                                              !$0.name.trimmingCharacters(in:.whitespacesAndNewlines).isEmpty }
            let ready = roster.filter(hasCompleteExam).count
            let usual = roster.filter { row in
                if let score = Double(row.usual.trimmingCharacters(in:.whitespacesAndNewlines)) {return (0...100).contains(score)}
                return false
            }.count
            enrolled += roster.count
            complete += ready
            return ["id":group.id,"label":group.name.isEmpty ? "待填写班名" : group.name,
                    "reserved":String(group.rows.count),"roster":String(roster.count),
                    "usual":"\(usual) / \(roster.count)","exam":"\(ready) / \(roster.count)"]
        }
        classProgress.stringValue = "共 \(groups.count) 个教学班    名单 \(enrolled) 人    期末录全 \(complete) 人"
        let reason = deletionLock(groups)
        classProtection.stringValue = reason ?? "所选班为空班。删除前需确认班名，系统会先备份整门课。"
        removeClassButton.isEnabled = reason == nil
        removeClassButton.toolTip = classProtection.stringValue
        settingsClassTable.reloadData()
        if let row = groups.firstIndex(where: {$0.id == activeClassID}) {
            settingsClassTable.selectRowIndexes(IndexSet(integer:row),byExtendingSelection:false)
            settingsClassTable.scrollRowToVisible(row)
        }
    }
    func tableViewSelectionDidChange(_ notification: Notification) {
        guard notification.object as? NSTableView === settingsClassTable, !refreshingClassTable else { return }
        selectSettingsClass()
    }
    func selectSettingsClass() {
        let row = settingsClassTable.selectedRow
        guard settingsClassRows.indices.contains(row), let id = settingsClassRows[row]["id"] else {return}
        guard id != activeClassID || mergedEntry else { syncClassControls(); return }
        guard prepareClassChange(), let group = classRosters.first(where: {$0.id == id}) else {return}
        setClassView(group, merge:false)
    }
    @objc func goQuestions() {
        guard prepareClassChange() else { return }
        tabs.selectTabViewItem(at:1)
    }
    @objc func goClassEntry() {
        guard window?.makeFirstResponder(nil) != false else { return }
        if !typeEdits.isEmpty && !commitQuestionEdits(allowRemoval:true) {
            tabs.selectTabViewItem(at:1)
            return
        }
        guard prepareClassChange() else { return }
        if tabs.selectedTabViewItem === tabs.tabViewItems.first {resetToCurrentEntry()}
        tabs.selectTabViewItem(at:2)
    }
    func setupCard(_ title:String, width:CGFloat) -> NSStackView {
        let panel = NSStackView()
        panel.orientation = .vertical
        panel.alignment = .width
        panel.spacing = 9
        panel.edgeInsets = NSEdgeInsets(top:14,left:16,bottom:14,right:16)
        panel.wantsLayer = true
        panel.layer?.cornerRadius = 10
        panel.layer?.backgroundColor = AppTheme.panelBackground.cgColor
        panel.layer?.borderColor = AppTheme.subtleBorder.cgColor
        panel.layer?.borderWidth = 1
        panel.widthAnchor.constraint(equalToConstant:width).isActive = true
        panel.addArrangedSubview(headingLabel(title,size:14))
        return panel
    }
    func setupLine(_ title:String, _ field:NSTextField) -> NSStackView {
        let caption = NSTextField(labelWithString:title)
        caption.widthAnchor.constraint(equalToConstant:82).isActive = true
        caption.font = .systemFont(ofSize:12,weight:.medium)
        field.heightAnchor.constraint(equalToConstant:26).isActive = true
        field.font = .systemFont(ofSize:13)
        field.setContentCompressionResistancePriority(.defaultLow,for:.horizontal)
        field.setContentHuggingPriority(.defaultLow,for:.horizontal)
        field.cell?.isScrollable = true
        let row = NSStackView(views:[caption,field])
        row.alignment = .centerY
        row.spacing = 6
        return row
    }
    func basicSettingsView() -> NSView {
        let root = NSView()
        let stack = pageStack(in:root,title:"基本设置",subtitle:"先填写课程和第一个班。多个教学班共用题型、课程目标和考核权重，名单、成绩及分析意见分班保存。")
        stack.spacing = 10
        let left = setupCard("课程与考核",width:464)
        for field in reportFields.values { field.delegate = self }
        assessmentDateField.placeholderString = "例如 2026-06-25"
        reportTeacherField.placeholderString = "任课教师姓名"
        attainmentThresholdField.placeholderString = "0 至 1，例如 0.650"
        signatureDateField.placeholderString = "可选，按实际复核日期填写"
        courseField.placeholderString = "填写课程名称"
        termField.placeholderString = "填写学年和学期"
        classField.placeholderString = "例如  数学一班"
        for (caption,field) in [("课程名称",courseField),("学期",termField),("任课教师",reportTeacherField),
                                ("考评日期",assessmentDateField),("平时权重",usualWeightField),
                                ("期末权重",finalWeightField),("达成标准",attainmentThresholdField)] {
            left.addArrangedSubview(setupLine(caption,field))
        }
        left.addArrangedSubview(helperText("两项权重之和为 1。达成标准用于判定各目标及课程总体是否达标。",width:432))
        let folderLine = setupLine("输出目录",outputField)
        folderLine.addArrangedSubview(actionButton("选择…",action:#selector(chooseOutputDirectory)))
        left.addArrangedSubview(folderLine)
        left.addArrangedSubview(helperText("此目录用于完整工作簿和课程文件。成绩单、统计 PDF 和达成度报告可另选保存位置。",width:432))
        let right = setupCard("教学班设置",width:602)
        classProgress.font = .systemFont(ofSize:12,weight:.semibold)
        let controls = NSStackView(views:[classProgress,NSView(),addClassButton,removeClassButton])
        controls.alignment = .centerY
        right.addArrangedSubview(controls)
        right.addArrangedSubview(helperText("每点一次“新增教学班”就增加一行，可直接输入新班名。修改已有班级时，先选中对应行。",width:570))
        configureTable(settingsClassTable,columns:[("label","教学班",188),("reserved","预留行",70),("roster","名单人数",78),("usual","平时已录",95),("exam","期末录全",97)])
        settingsClassTable.rowHeight = 28
        settingsClassTable.allowsColumnResizing = false
        settingsClassTable.allowsColumnReordering = false
        settingsClassTable.columnAutoresizingStyle = .lastColumnOnlyAutoresizingStyle
        settingsClassTable.allowsEmptySelection = false
        settingsClassTable.allowsMultipleSelection = false
        let list = scroll(settingsClassTable,height:146,width:570)
        list.autohidesScrollers = true
        list.hasHorizontalScroller = false
        list.borderType = .lineBorder
        right.addArrangedSubview(list)
        right.addArrangedSubview(classProtection)
        right.addArrangedSubview(setupLine("所选班名称",classField))
        let sizeLine = setupLine("预留人数",studentCountField)
        sizeLine.addArrangedSubview(actionButton("应用人数",action:#selector(applyStudentCount)))
        right.addArrangedSubview(sizeLine)
        right.addArrangedSubview(helperText("预留人数可填 0，稍后再导入名单。成绩可分班或合班录入，合班导入请带班级、学号和姓名。",width:570))
        let columns = NSStackView(views:[left,right])
        columns.alignment = .top
        columns.spacing = 14
        columns.widthAnchor.constraint(equalToConstant:contentWidth).isActive = true
        stack.addArrangedSubview(columns)
        let nav = NSStackView(views:[
            actionButton("打开课程文件夹",action:#selector(openCurrentCourseFolder)),
            actionButton("打开最近课程",action:#selector(openRecentCourseConfig)),
            actionButton("查看删除前备份",action:#selector(showClassBackups)),NSView(),goEntryButton,goQuestionsButton])
        nav.widthAnchor.constraint(equalToConstant:contentWidth).isActive = true
        nav.heightAnchor.constraint(equalToConstant:30).isActive = true
        nav.alignment = .centerY
        stack.addArrangedSubview(nav)
        stack.addArrangedSubview(sectionBox("课程流程文件",courseArchivePanel()))
        syncClassControls()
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
            subtitle: "先设置各题型的小题数和满分，再按全卷题号填写课程目标与知识点。"
        )

        configureTable(questionTypeTable, columns: [
            ("name", "题型", 180),
            ("count", "小题数", 88),
            ("points", "小题满分（统一分值或按顺序填写）", 375),
            ("range", "题号与合计", 181),
            ("actions", "操作", 166)
        ])
        configureTable(knowledgeTable, columns: [
            ("name", "知识点", 320),
            ("questionIds", "对应题号", 580),
            ("actions", "操作", 90)
        ])
        configureTable(targetTable, columns: [
            ("name", "课程目标", 360),
            ("questionIds", "对应题号", 540),
            ("actions", "操作", 90)
        ])

        let questionTypePanel = NSStackView()
        questionTypePanel.orientation = .vertical
        questionTypePanel.spacing = 10
        questionTypePanel.alignment = .width
        questionTypePanel.setContentHuggingPriority(.required, for: .vertical)
        questionTypePanel.addArrangedSubview(infoStrip(questionTotalLabel))
        typeHints.font = NSFont.systemFont(ofSize: 12)
        typeHints.alignment = .left
        typeHints.widthAnchor.constraint(equalToConstant: sectionBodyWidth).isActive = true
        typeHints.textColor = .secondaryLabelColor
        typeHints.isHidden = UserDefaults.standard.bool(forKey: "hideQuestionTypeHints")
        questionTypePanel.addArrangedSubview(alignedButtonRow([
            actionButton("新增题型", action: #selector(addQuestionType)),
            actionButton("应用题型设置", action: #selector(applyQuestionTypes), primary: true, tooltip: "更新成绩表及对应的题号，已录成绩跟随原题。"),
            actionButton("撤回未应用修改", action: #selector(discardTypeEdits), tooltip: "恢复到当前成绩表所用的题型、题数和分值。"),
            actionButton("查看题型备份", action: #selector(showTypeBackups), tooltip: "删除题型或减少题数前保存的科目副本。"),
            actionButton("下一步  成绩录入 →",action:#selector(goClassEntry)),
            actionButton(typeHints.isHidden ? "显示填写提示" : "收起填写提示", action: #selector(toggleTypeHints(_:)))
        ], width: sectionBodyWidth))
        questionTypePanel.addArrangedSubview(typeHints)
        questionTypePanel.addArrangedSubview(scroll(questionTypeTable, height: 232, width: sectionBodyWidth))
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
        targetPanel.addArrangedSubview(alignedButtonRow([
            actionButton("新增课程目标", action: #selector(addTarget))
        ], width: sectionBodyWidth))
        targetPanel.addArrangedSubview(scroll(targetTable, height: 199, width: sectionBodyWidth))

        let knowledgePanel = NSStackView()
        knowledgePanel.orientation = .vertical
        knowledgePanel.spacing = 10
        knowledgePanel.alignment = .width
        knowledgePanel.setContentHuggingPriority(.required, for: .vertical)
        knowledgePanel.addArrangedSubview(alignedButtonRow([
            actionButton("新增知识点", action: #selector(addKnowledge))
        ], width: sectionBodyWidth))
        knowledgePanel.addArrangedSubview(scroll(knowledgeTable, height: 199, width: sectionBodyWidth))

        goals.addArrangedSubview(sectionBox("课程目标设置表（课程目标-题目对应）", targetPanel))
        goals.addArrangedSubview(sectionBox("知识点设置表（知识点-题目对应）", knowledgePanel))
        split.addArrangedSubview(goals)
        return root
    }

    func scoreEntryView() -> NSView {
        let root = NSView()
        let files = NSPopUpButton(frame: .zero, pullsDown: true)
        files.controlSize = .small
        files.addItem(withTitle: "Excel 与文件")
        for (title, action) in [
            ("从 Excel 同步成绩…", #selector(importFromExcelWorkbook)),
            ("导出完整 Excel 工作簿", #selector(exportScoresToExcel)),
            ("选择输出文件夹…", #selector(chooseOutputDirectory))
        ] {
            let item = NSMenuItem(title: title, action: action, keyEquivalent: "")
            item.target = self
            files.menu?.addItem(item)
        }
        files.toolTip = "从完整工作簿同步成绩、导出工作簿或设置保存位置。"
        scoreEntryScaleControl.selectedSegment = 1
        scoreEntryScaleControl.target = self
        scoreEntryScaleControl.action = #selector(scoreEntryScaleChanged)
        scoreEntryScaleControl.controlSize = .small
        entryOnlyButton.target = self
        entryOnlyButton.action = #selector(toggleEntryColumns)
        entryOnlyButton.toolTip = "收起期末、总评和题型总分列，保留序号、学生信息、平时成绩和每道题得分。"
        entryMode.controlSize = .small
        entryMode.target = self
        entryMode.action = #selector(chooseEntryMode)
        entryMode.toolTip = "合班录入可连续修改各班学生。带班级列和学号的名单自动分班，已有学生可按学号匹配。"
        let tools = NSStackView(views: [
            entryMode,actionButton("批量导入学生信息", action: #selector(importStudentsFromClipboard), primary: true, tooltip: "从 Excel 复制学号、姓名、性别后，先预览再导入。"),
            actionButton("新增学生", action: #selector(addStudent)),
            actionButton("删除学生", action: #selector(deleteStudent)),
            actionButton("重新计算", action: #selector(recalculateAndReload)),
            actionButton("另存学生成绩单", action: #selector(saveScoreSheet), tooltip: "独立保存平时、期末、总评及逐题成绩。"),
            files, NSView(), entryOnlyButton, scoreEntryScaleControl
        ])
        tools.spacing = 9
        tools.alignment = .centerY
        configureStudentTable()
        configureStudentTableScroll()
        studentTableScroll.borderType = .lineBorder
        entryPosition.font = .systemFont(ofSize: 12, weight: .medium)
        entryPosition.lineBreakMode = .byTruncatingTail
        entryPosition.setContentCompressionResistancePriority(.defaultLow, for: .horizontal)
        let hint = NSTextField(labelWithString: "↑ ↓ 换学生　　Tab 下一格　　⇧ Tab 上一格")
        hint.font = .systemFont(ofSize: 12)
        hint.textColor = .secondaryLabelColor
        let footer = NSStackView(views: [entryPosition, NSView(), hint])
        for view in [tools, studentTableScroll, footer] {
            view.translatesAutoresizingMaskIntoConstraints = false
            root.addSubview(view)
            view.leadingAnchor.constraint(equalTo: root.leadingAnchor, constant: 8).isActive = true
            view.trailingAnchor.constraint(equalTo: root.trailingAnchor, constant: -8).isActive = true
        }
        NSLayoutConstraint.activate([
            tools.topAnchor.constraint(equalTo: root.topAnchor, constant: 6),
            tools.heightAnchor.constraint(equalToConstant: 30),
            studentTableScroll.topAnchor.constraint(equalTo: tools.bottomAnchor, constant: 6),
            studentTableScroll.bottomAnchor.constraint(equalTo: footer.topAnchor, constant: -5),
            footer.heightAnchor.constraint(equalToConstant: 20),
            footer.bottomAnchor.constraint(equalTo: root.bottomAnchor, constant: -5)
        ])
        return root
    }

    @objc func toggleEntryColumns() {
        window?.makeFirstResponder(nil)
        applyEntryColumns()
        studentTableScroll.contentView.scroll(to: NSPoint(x: 0, y: studentTableScroll.contentView.bounds.minY))
        studentTableScroll.reflectScrolledClipView(studentTableScroll.contentView)
    }

    func applyEntryColumns() {
        for column in studentTable.tableColumns {
            let key = column.identifier.rawValue
            column.isHidden = entryOnlyButton.state == .on && !["index","className","enrollment"].contains(key) && !isEditableStudentColumn(key)
        }
    }

    func updateEntryPosition(row: Int, column: Int) {
        guard let student=entryStudent(row), studentTable.tableColumns.indices.contains(column) else { return }
        let col = studentTable.tableColumns[column]
        var label = col.title
        if let question = questionScores.first(where: { "q:\($0.qid)" == col.identifier.rawValue }) {
            label = "\(question.typeName)   \(question.qid)   满分 \(QuestionPoints.label(question.maxScore)) 分"
        }
        entryPosition.stringValue = [mergedEntry ? entryClass(row) : "", "第 \(row+1) 行", student.studentId, student.name, student.enrollment=="重修" ? "重修" : "", label]
            .filter { !$0.isEmpty }.joined(separator: "　·　")
    }

    func gradeStatisticsView() -> NSView {
        let root = statisticsRoot
        let side = NSStackView()
        side.orientation = .vertical
        side.alignment = .leading
        side.spacing = 12
        side.edgeInsets = NSEdgeInsets(top: 18, left: 16, bottom: 16, right: 16)
        side.wantsLayer = true
        side.layer?.backgroundColor = NSColor.controlBackgroundColor.cgColor
        side.layer?.cornerRadius = 9
        let title = NSTextField(labelWithString: "统计项目")
        title.font = .systemFont(ofSize: 16, weight: .semibold)
        side.addArrangedSubview(title)
        for section in StatisticsReportSection.allCases {
            let check = NSButton(checkboxWithTitle: section.label, target: self, action: #selector(statisticsSectionSelectionChanged(_:)))
            check.identifier = NSUserInterfaceItemIdentifier(section.rawValue)
            check.state = selectedStatisticsSections.contains(section) ? .on : .off
            statisticsSectionCheckboxes[section] = check
            side.addArrangedSubview(check)
        }
        side.addArrangedSubview(headingLabel("统计 PDF 范围",size:12))
        enrollmentFilter.controlSize = .small
        enrollmentFilter.addItems(withTitles:["不含重修","含重修","仅重修"])
        enrollmentFilter.target=self
        enrollmentFilter.action = #selector(chooseEnrollmentFilter)
        side.addArrangedSubview(enrollmentFilter)
        side.addArrangedSubview(NSView())
        for label in [statisticsCount, statisticsMeans, statisticsStatus] {
            label.font = .systemFont(ofSize: label === statisticsStatus ? 12 : 13, weight: label === statisticsCount ? .medium : .regular)
            label.textColor = .secondaryLabelColor
            label.preferredMaxLayoutWidth = 220
            label.widthAnchor.constraint(equalToConstant: 220).isActive = true
            side.addArrangedSubview(label)
        }
        for button in [saveStatisticsButton, exportWorkbookButton] {
            button.widthAnchor.constraint(equalToConstant: 220).isActive = true
            side.addArrangedSubview(button)
        }
        side.addArrangedSubview(helperText("PDF 按所选范围保存。Excel 只统计正常修读学生，重修成绩另表保留。", width: 220))

        statisticsPageMenu.target = self
        statisticsPageMenu.action = #selector(selectStatisticsPage)
        statisticsPageMenu.widthAnchor.constraint(equalToConstant: 300).isActive = true
        statisticsZoom.selectedSegment = 0
        statisticsZoom.target = self
        statisticsZoom.action = #selector(changeStatisticsZoom)
        let navigation = NSStackView(views: [
            statisticsPageMenu, previousPageButton, nextPageButton, NSView(), statisticsZoom,
            actionButton("刷新预览", action: #selector(refreshStatisticsPreview))
        ])
        navigation.alignment = .centerY
        navigation.spacing = 8
        statisticsPDF.displayMode = .singlePageContinuous
        statisticsPDF.displayDirection = .vertical
        statisticsPDF.backgroundColor = AppTheme.groupedBackground
        statisticsPDF.autoScales = false
        NotificationCenter.default.addObserver(self, selector: #selector(updateStatisticsPageControls),
                                               name: .PDFViewPageChanged, object: statisticsPDF)
        statisticsEmptyMessage.alignment = .center
        statisticsEmptyMessage.font = .systemFont(ofSize: 15, weight: .medium)
        statisticsEmptyMessage.textColor = .secondaryLabelColor
        for view in [side, navigation, statisticsPDF, statisticsEmptyMessage] {
            view.translatesAutoresizingMaskIntoConstraints = false
            root.addSubview(view)
        }
        NSLayoutConstraint.activate([
            side.leadingAnchor.constraint(equalTo: root.leadingAnchor, constant: 8),
            side.topAnchor.constraint(equalTo: root.topAnchor, constant: 8),
            side.bottomAnchor.constraint(equalTo: root.bottomAnchor, constant: -8),
            side.widthAnchor.constraint(equalToConstant: 252),
            navigation.leadingAnchor.constraint(equalTo: side.trailingAnchor, constant: 14),
            navigation.trailingAnchor.constraint(equalTo: root.trailingAnchor, constant: -10),
            navigation.topAnchor.constraint(equalTo: side.topAnchor),
            navigation.heightAnchor.constraint(equalToConstant: 30),
            statisticsPDF.topAnchor.constraint(equalTo: navigation.bottomAnchor, constant: 6),
            statisticsPDF.leadingAnchor.constraint(equalTo: navigation.leadingAnchor),
            statisticsPDF.trailingAnchor.constraint(equalTo: navigation.trailingAnchor),
            statisticsPDF.bottomAnchor.constraint(equalTo: side.bottomAnchor),
            statisticsEmptyMessage.centerXAnchor.constraint(equalTo: statisticsPDF.centerXAnchor),
            statisticsEmptyMessage.centerYAnchor.constraint(equalTo: statisticsPDF.centerYAnchor),
            statisticsEmptyMessage.widthAnchor.constraint(equalTo: statisticsPDF.widthAnchor, constant: -90)
        ])
        return root
    }

    func tabView(_ tabView: NSTabView, shouldSelect tabViewItem: NSTabViewItem?) -> Bool {
        window?.makeFirstResponder(nil) ?? true
    }

    func tabView(_ tabView: NSTabView, didSelect tabViewItem: NSTabViewItem?) {
        if tabViewItem === tabView.tabViewItems.first {syncClassControls()}
        if tabViewItem?.view === statisticsRoot {
            refreshStatisticsPreview()
        } else if statisticsPDF.document != nil {
            statisticsData = nil
            statisticsPDF.document = nil
            saveStatisticsButton.isEnabled = false
            exportWorkbookButton.isEnabled = false
        }
    }

    @objc func statisticsSectionSelectionChanged(_ sender: NSButton) {
        guard let rawValue = sender.identifier?.rawValue,
              let section = StatisticsReportSection(rawValue: rawValue) else { return }
        if sender.state == .on {
            selectedStatisticsSections.insert(section)
        } else {
            selectedStatisticsSections.remove(section)
        }
        refreshStatisticsPreview()
        scheduleAutosave()
    }

    @objc func changeStatisticsZoom() {
        statisticsPDF.fitPage = statisticsZoom.selectedSegment == 1
        statisticsPDF.fitToViewport()
    }

    @objc func selectStatisticsPage() {
        goToStatisticsPage(statisticsPageMenu.indexOfSelectedItem)
    }

    @objc func previousStatisticsPage() { goToStatisticsPage(statisticsPageMenu.indexOfSelectedItem - 1) }
    @objc func nextStatisticsPage() { goToStatisticsPage(statisticsPageMenu.indexOfSelectedItem + 1) }

    func goToStatisticsPage(_ index: Int) {
        guard let document = statisticsPDF.document, (0..<document.pageCount).contains(index),
              let page = document.page(at: index) else { return }
        let bounds = page.bounds(for: .mediaBox)
        statisticsPDF.go(to: PDFDestination(page: page, at: NSPoint(x: bounds.minX, y: bounds.maxY)))
        updateStatisticsPageControls()
    }

    @objc func updateStatisticsPageControls() {
        let count = statisticsPageMenu.numberOfItems
        var index = 0
        if let document = statisticsPDF.document, let page = statisticsPDF.currentPage {
            index = document.index(for: page)
            if index < count { statisticsPageMenu.selectItem(at: index) }
        }
        previousPageButton.isEnabled = index > 0 && index < count
        nextPageButton.isEnabled = index < count - 1
        statisticsPageMenu.isEnabled = count > 0
        statisticsZoom.isEnabled = count > 0
    }

    @objc func refreshStatisticsPreview() {
        // A different course, selection or score must never leave an old PDF available to save.
        statisticsData = nil
        saveStatisticsButton.isEnabled = false
        exportWorkbookButton.isEnabled = false
        statisticsPageMenu.removeAllItems()
        statisticsPDF.document = nil
        statisticsEmptyMessage.isHidden = false
        defer { updateStatisticsPageControls() }

        let roster = statisticsStudents()
        let all = allReportStudents()
        let retakes = all.filter { $0.enrollment=="重修" }.count
        let countLabel = retakes>0 ? "原名单 \(all.count) 人，含重修 \(retakes) 人\n统计 \(roster.count) 人" : "名单 \(roster.count) 人"
        let complete = roster.filter(hasCompleteExam)
        #if !REVIEW_BUILD && !MULTICLASS
        let missing = roster.count - complete.count
        #endif
        statisticsCount.stringValue = "\(countLabel)　期末录全 \(complete.count) 人"
        statisticsStatus.stringValue = ""
        statisticsMeans.stringValue = ""
        statisticsStatus.textColor = .secondaryLabelColor
        do {
            guard !roster.isEmpty else {
                statisticsEmptyMessage.stringValue = allReportStudents().isEmpty ? "请先到“成绩录入”填写学号或姓名，再录入各题得分。" : "当前统计范围没有符合条件的学生，请核对修读性质和统计范围。"
                return
            }
            try validateReportInfo(requireThreshold: false)
            #if REVIEW_BUILD || MULTICLASS
            guard let backend = findBackendExecutable() else { throw generationError("统计组件缺失，请重新安装完整应用。") }
            let url = FileManager.default.temporaryDirectory.appendingPathComponent("grade-stats-\(UUID().uuidString).json")
            defer { try? FileManager.default.removeItem(at: url) }
            let payload = try JSONSerialization.data(withJSONObject: outputConfig(includeBlankStudents: true))
            guard FileManager.default.createFile(atPath: url.path, contents: payload, attributes: [.posixPermissions: 0o600]) else {
                throw generationError("无法暂存统计设置，请检查磁盘可用空间。")
            }
            let result = try runBackendExecutable(backend, arguments: ["statistics", url.path], currentDirectory: backend.deletingLastPathComponent())
            let note = result["message"] as? String ?? ""
            let count = result["complete"] as? Int ?? 0
            statisticsCount.stringValue = "\(countLabel)　期末录全 \(count) 人"
            if count > 0, let usual = result["usual"] as? String, let exam = result["exam"] as? String, let total = result["total"] as? String {
                statisticsMeans.stringValue = "平时均分　\(usual)\n期末均分　\(exam)\n总评均分　\(total)"
            }
            guard let titles = result["titles"] as? [String], !titles.isEmpty,
                  let encoded = result["pdf"] as? String, let data = Data(base64Encoded: encoded),
                  let document = PDFDocument(data: data), document.pageCount == titles.count else {
                statisticsEmptyMessage.stringValue = note.isEmpty ? "请核对成绩和统计项目。" : note
                return
            }
            statisticsEmptyMessage.isHidden = true
            statisticsStatus.stringValue = note
            if count < roster.count { statisticsStatus.textColor = .systemOrange }
            for (index, title) in titles.enumerated() {
                statisticsPageMenu.addItem(withTitle: "\(index + 1) / \(titles.count)　\(title)")
            }
            statisticsPDF.document = document
            statisticsPDF.fitToViewport()
            goToStatisticsPage(0)
            if result["exportable"] as? Bool == true {
                statisticsData = data
                saveStatisticsButton.isEnabled = true
                exportWorkbookButton.isEnabled = true
            }
            #else
            guard !complete.isEmpty else {
                statisticsEmptyMessage.stringValue = "尚无完整的期末成绩。请核对空白、非数字或超出满分的题目。"
                return
            }
            let means = courseMeans(complete)
            let exam = String(format: "%.2f 分", average(complete.map(finalScore)))
            statisticsMeans.stringValue = "平时均分　\(means.usual)\n期末均分　\(exam)\n总评均分　\(means.total)"
            if missing > 0 {
                statisticsStatus.stringValue = "仅预览已录全的学生。另有 \(missing) 人缺分或分数无效，请核对后再导出。"
                statisticsStatus.textColor = .systemOrange
            }
            guard !selectedStatisticsSections.isEmpty else {
                statisticsEmptyMessage.stringValue = "在左侧勾选统计项目，即可查看相应表格和图表。"
                return
            }
            let pages = statisticsReportPages(for: selectedStatisticsSections, students: complete)
            guard !pages.isEmpty else {
                statisticsEmptyMessage.stringValue = "所选项目尚未设置对应题组，请在“题型与目标”中补充题组。"
                return
            }
            let data = try renderFormalStatisticsReport(pages: pages, partialCount: missing)
            guard let document = PDFDocument(data: data), document.pageCount == pages.count else {
                throw generationError("统计报告无法显示，请刷新预览。")
            }
            statisticsEmptyMessage.isHidden = true
            for (index, page) in pages.enumerated() {
                statisticsPageMenu.addItem(withTitle: "\(index + 1) / \(pages.count)　\(page.sectionTitle)")
            }
            statisticsPDF.document = document
            statisticsPDF.fitToViewport()
            goToStatisticsPage(0)
            if missing == 0 {
                statisticsData = data
                saveStatisticsButton.isEnabled = true
                exportWorkbookButton.isEnabled = true
                if selectedStatisticsSections.count > Set(pages.map(\.section)).count {
                    statisticsStatus.stringValue = "未设置的题组已略过。"
                }
            }
            #endif
        } catch {
            statisticsEmptyMessage.stringValue = error.localizedDescription
        }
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
            subtitle: "本报告只计算正常修读学生。重修生不进入达成度正文或成绩附录，其成绩保留在成绩单和完整 Excel 中。"
        )

        stack.addArrangedSubview(sectionBox("课程目标达成预览", reportPreview(attainmentSummaryText, height: 340)))
        let note = NSTextField(wrappingLabelWithString: "考评日期、任课教师和达成标准在“基本设置”填写。知识点在“题型与目标”设置。下方意见随当前科目自动保存，留空时报告标记待填写。手写签名位置保留。")
        note.font = NSFont.systemFont(ofSize: 12)
        note.textColor = .secondaryLabelColor
        note.alignment = .left
        note.widthAnchor.constraint(equalToConstant: contentWidth).isActive = true
        stack.addArrangedSubview(note)
        stack.addArrangedSubview(reportEditor(lossAnalysisText, label: "失分原因", hint: "结合学生答卷、作业或评分记录，写明题号和具体表现。"))
        stack.addArrangedSubview(reportEditor(reflectionText, label: "教学反思", hint: "说明需要调整的概念讲解、推理步骤或练习安排。"))
        stack.addArrangedSubview(reportEditor(improvementText, label: "改进措施", hint: "写明下一轮教学安排及实施时间。"))
        stack.addArrangedSubview(reportEditor(followUpText, label: "后续检验", hint: "说明检验改进效果的任务、评分依据及时间。"))
        stack.addArrangedSubview(reportEditor(teacherReviewText, label: "教师复核意见", hint: "确认目标对应、计算口径和分析意见，记录需要保留的说明。"))
        stack.addArrangedSubview(formRow("复核签字日期", signatureDateField))
        stack.addArrangedSubview(alignedButtonRow([
            actionButton("刷新达成度预览", action: #selector(recalculateAndReload)),
            actionButton("预览完整 Word 达成度报告", action: #selector(previewAttainmentWordReport)),
            actionButton("另存 Word 达成度报告", action: #selector(generateAttainmentReport), primary: true)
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
        var fixed: [(String, String, CGFloat)] = [
            ("index", "序号", 54),
            ("studentId", "学号", 110),
            ("name", "姓名", 110),
            ("gender", "性别", 70),
            ("usual", "平时成绩", 100),
            ("final", "期末成绩", 100),
            ("total", "总评成绩", 100)
        ]
        fixed.insert(("enrollment","修读性质",90),at:4)
        if mergedEntry {fixed.insert(("className","教学班",138),at:1)}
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
            col.title = "\(question.qid)(\(QuestionPoints.label(question.maxScore)))"
            col.width = scoreEntryScale.questionColumnWidth
            studentTable.addTableColumn(col)
        }
        applyEntryColumns()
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
        table.selectionHighlightStyle = table === studentTable ? .none : .regular
        table.allowsEmptySelection = true
        table.allowsMultipleSelection = false
        table.allowsColumnReordering = false
        table.allowsColumnResizing = true
        table.columnAutoresizingStyle = .noColumnAutoresizing
        if #available(macOS 11.0, *) {
            table.style = table === studentTable ? .plain : .inset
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
        }
    }

    @objc func scoreEntryScaleChanged() {
        window?.makeFirstResponder(nil)
        let row = studentTable.selectedRow
        switch scoreEntryScaleControl.selectedSegment {
        case 0: scoreEntryScale = .compact
        case 2: scoreEntryScale = .enlarged
        default: scoreEntryScale = .standard
        }
        configureStudentTable()
        studentTable.reloadData()
        if entryLocation(row) != nil {
            studentTable.selectRowIndexes(IndexSet(integer: row), byExtendingSelection: false)
            studentTable.scrollRowToVisible(row)
        }
        scheduleAutosave()
    }

    func rebuildQuestionDefinitions() {
        questionScores = []
        for type in questionTypes {
            let count = (1...16384).contains(type.count) ? type.count : 0
            // Legacy drafts can contain invalid settings. Keep their columns for correction.
            let points = (try? QuestionPoints.parse(type.points, count: count)) ?? Array(repeating: 0, count: count)
            for score in points {
                questionScores.append((qid: "Q\(questionScores.count + 1)", typeName: type.name, maxScore: score))
            }
        }
    }

    func rebuildQuestionsAndStudents(resetStudents: Bool) {
        if resetStudents { typeEdits.removeAll() }
        rebuildQuestionDefinitions()
        let desiredCount = max(Int(studentCountField.stringValue) ?? 60, 0)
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

    func numberOfRows(in tableView: NSTableView) -> Int {
        if tableView === questionTypeTable { return questionTypes.count }
        if tableView === knowledgeTable { return knowledgeItems.count }
        if tableView === targetTable { return targetItems.count }
        if tableView === studentTable { return entryRowCount }
        if tableView === settingsClassTable {return settingsClassRows.count}
        return 0
    }

    func tableView(_ tableView: NSTableView, viewFor tableColumn: NSTableColumn?, row: Int) -> NSView? {
        guard let tableColumn else { return nil }
        let id = tableColumn.identifier.rawValue
        if tableView === settingsClassTable && settingsClassRows.indices.contains(row) {
            let text = settingsClassRows[row][id] ?? ""
            let label = NSTextField(labelWithString:text)
            label.lineBreakMode = .byTruncatingTail
            label.toolTip = text
            label.font = .systemFont(ofSize:12,weight:id=="label" ? .medium : .regular)
            label.alignment = id=="label" ? .left : .center
            let cell = NSTableCellView()
            label.translatesAutoresizingMaskIntoConstraints = false
            cell.addSubview(label)
            cell.textField = label
            NSLayoutConstraint.activate([label.leadingAnchor.constraint(equalTo:cell.leadingAnchor,constant:5),
                label.trailingAnchor.constraint(equalTo:cell.trailingAnchor,constant:-5),
                label.centerYAnchor.constraint(equalTo:cell.centerYAnchor)])
            return cell
        }
        if id == "actions" { return typeActionCell(tableView, row: row) }
        if tableView === questionTypeTable, id == "range", questionTypes.indices.contains(row) {
            let start = typeStart(row)
            let type = questionTypes[row]
            let sum = questionScores.dropFirst(start).prefix(type.count).map(\.maxScore).reduce(0,+)
            let range = type.count == 1 ? "Q\(start+1)" : "Q\(start+1)–Q\(start+type.count)"
            let label = NSTextField(labelWithString: type.count > 0 ? "\(range)   \(sum.clean) 分" : "待设置")
            label.font = .monospacedDigitSystemFont(ofSize: 12, weight: .medium)
            label.alignment = .center
            return label
        }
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
            styleTableInputCell(cell, editable: true)
            cell.stringValue = typeValue(row, id)
            if id == "points" { cell.placeholderString = "例如 5 或 5、7.5、12.5" }
            if id == "points" { cell.toolTip = cell.stringValue }
            return paddedCell(cell)
        }
        if tableView === knowledgeTable {
            guard knowledgeItems.indices.contains(row) else { return nil }
            let item = knowledgeItems[row]
            styleTableInputCell(cell, editable: true)
            cell.stringValue = id == "name" ? item.name : item.questionIds
            if id == "questionIds" { cell.placeholderString = "请重新指定题号，如 Q1,Q3" }
            return paddedCell(cell)
        }
        if tableView === targetTable {
            guard targetItems.indices.contains(row) else { return nil }
            let item = targetItems[row]
            styleTableInputCell(cell, editable: true)
            cell.stringValue = id == "name" ? item.name : item.questionIds
            if id == "questionIds" { cell.placeholderString = "请重新指定题号，如 Q1,Q3" }
            return paddedCell(cell)
        }
        if tableView === studentTable {
            guard let student=entryStudent(row) else {return nil}
            if id=="enrollment" {
                let popup=NSPopUpButton()
                popup.controlSize = .small
                popup.addItems(withTitles:["正常","重修"])
                popup.selectItem(at:student.enrollment=="重修" ? 1 : 0)
                popup.toolTip="录入保留重修成绩，统计默认不含重修，达成度只计正常修读学生。"
                popup.target=self
                popup.tag=row
                popup.action = #selector(chooseEnrollment(_:))
                let holder=NSView()
                popup.translatesAutoresizingMaskIntoConstraints=false
                holder.addSubview(popup)
                NSLayoutConstraint.activate([popup.centerYAnchor.constraint(equalTo:holder.centerYAnchor),
                    popup.leadingAnchor.constraint(equalTo:holder.leadingAnchor,constant:4),
                    popup.trailingAnchor.constraint(equalTo:holder.trailingAnchor,constant:-4)])
                return holder
            }
            let editable = isEditableStudentColumn(id)
            styleTableInputCell(cell, editable: editable)
            cell.font = editable
                ? NSFont.systemFont(ofSize: scoreEntryScale.inputFontSize)
                : NSFont.monospacedDigitSystemFont(ofSize: scoreEntryScale.inputFontSize, weight: .regular)
            cell.textColor = cell.isEditable ? .controlTextColor : .secondaryLabelColor
            cell.stringValue = id=="className" ? entryClass(row) : studentValue(student, column:id, row:row)
            if id=="className" {cell.toolTip=cell.stringValue;cell.textColor = .labelColor;cell.font = .systemFont(ofSize:12,weight:.semibold)}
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
        if id == "final" { return hasCompleteExam(student) ? finalScore(student).clean : "" }
        if id == "total" {
            if Double(usualWeightField.stringValue) != 0 {
                guard let u = Double(student.usual), (0...100).contains(u) else { return "" }
            }
            if Double(finalWeightField.stringValue) != 0 && !hasCompleteExam(student) { return "" }
            return totalScore(student).clean
        }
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

    func controlTextDidBeginEditing(_ notification: Notification) {
        guard let field = notification.object as? NSTextField, let id = field.identifier?.rawValue,
              let location = tableLocation(from: id), location.row < location.table.numberOfRows else { return }
        if location.table === studentTable {
            updateEntryPosition(row: location.row, column: location.column)
            return
        }
        location.table.selectRowIndexes(IndexSet(integer: location.row), byExtendingSelection: false)
    }

    func controlTextDidEndEditing(_ obj: Notification) {
        guard let field = obj.object as? NSTextField else { return }
        if field === studentCountField {applyStudentCount();return}
        if field === classField {
            let name = classField.stringValue.trimmingCharacters(in: .whitespacesAndNewlines)
            if !isValidClassName(name) {
                classField.stringValue = classRosters.first(where:{ $0.id == activeClassID })?.name ?? ""
                showAlert("班级名称未更改", "每个教学班都需使用不同的名称。")
            } else {
                classField.stringValue = name
                if let index = classRosters.firstIndex(where: { $0.id == activeClassID }) { classRosters[index].name = name }
            }
            syncClassControls()
        }
        guard let identifier = field.identifier?.rawValue else {
            if basicSettingFields.contains(where: { $0 === field }) || reportFields.values.contains(where: { $0 === field }) {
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

        if location.table === questionTypeTable {
            let key = questionTypeTable.tableColumns[location.column].identifier.rawValue
            if key == "points" {
                // One Excel column or row is a list for this type only.
                stageTypeValue(text, row: location.row, key: key)
            } else {
                applyClipboardGrid(rows, to: questionTypeTable, startRow: location.row, startColumn: location.column)
            }
            commitQuestionEdits(allowRemoval: false)
            questionTypeTable.reloadData()
            return true
        }
        if location.table === studentTable, mergedEntry || location.column <= firstQuestionColumnIndex() {
            let course=currentSubjectID, group=activeClassID, multi=mergedEntry
            DispatchQueue.main.async { [weak self] in
                guard let self else { return }
                self.studentTable.reloadData()
                guard self.currentSubjectID==course,self.activeClassID==group,self.mergedEntry==multi else {
                    self.showAlert("粘贴范围已变化","请回到需要录入的班级重新粘贴。"); return
                }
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
            stageTypeValue(value, row: row, key: col)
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
        if table === studentTable {return setEntryValue(value,row:row,column:col)}
        return false
    }

    @discardableResult
    func updateModelFromField(_ field: NSTextField, identifier: String, reloadTables: Bool, refresh: Bool) -> Bool {
        let parts = identifier.split(separator: "|", maxSplits: 2).map(String.init)
        guard parts.count == 3, let row = Int(parts[1]) else { return false }
        let col = parts[2]
        let value = currentText(in: field)
        var didUpdate = false
        if parts[0] == String(ObjectIdentifier(questionTypeTable).hashValue), questionTypes.indices.contains(row) {
            stageTypeValue(value, row: row, key: col)
            commitQuestionEdits(allowRemoval: false, reload: false)
            if let index = questionTypeTable.tableColumns.firstIndex(where: { $0.identifier.rawValue == "range" }) {
                questionTypeTable.reloadData(forRowIndexes: IndexSet(integersIn: 0..<questionTypes.count), columnIndexes: IndexSet(integer: index))
            }
            field.stringValue = typeValue(row, col)
            if col == "points" { field.toolTip = field.stringValue }
            scheduleAutosave()
            return true
        } else if identifier.contains("\(ObjectIdentifier(knowledgeTable).hashValue)") && row < knowledgeItems.count {
            if col == "name" { knowledgeItems[row].name = value }
            if col == "questionIds" { knowledgeItems[row].questionIds = value }
            didUpdate = true
        } else if identifier.contains("\(ObjectIdentifier(targetTable).hashValue)") && row < targetItems.count {
            if col == "name" { targetItems[row].name = value }
            if col == "questionIds" { targetItems[row].questionIds = value }
            didUpdate = true
        } else if identifier.contains("\(ObjectIdentifier(studentTable).hashValue)") {
            didUpdate=setEntryValue(value,row:row,column:col)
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

        if location.table !== questionTypeTable {
            updateModelFromField(field, identifier: identifier, reloadTables: false, refresh: false)
        }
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
            // Student cells already own their text field. Starting a second edit ends the first one.
            if table === self.studentTable {
                defer { self.isNavigatingTableCell = false }
                guard table.window != nil, !table.tableColumns[nextColumn].isHidden,
                      let cell = table.view(atColumn: nextColumn, row: nextRow, makeIfNecessary: true),
                      let field = self.firstTextField(in: cell), field.isEditable else { return }
                field.selectText(nil)
                self.updateEntryPosition(row: nextRow, column: nextColumn)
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
        return id != "actions" && id != "range" && (table === questionTypeTable || table === knowledgeTable || table === targetTable)
    }

    func scoreValue(_ text: String) -> Double {
        return Double(text.trimmingCharacters(in: .whitespacesAndNewlines)) ?? 0
    }

    func paperTotalScore() -> Double {
        questionScores.map { $0.maxScore }.reduce(0, +)
    }

    func updateQuestionTotalLabel() {
        questionTotalLabel.textColor = .secondaryLabelColor
        if let error = typeProblem() {
            questionTotalLabel.textColor = .systemRed
            questionTotalLabel.stringValue = "\(error)　已保留上次生效的成绩表。"
            return
        }
        if !typeEdits.isEmpty {
            questionTotalLabel.textColor = .systemOrange
            questionTotalLabel.stringValue = "题型设置尚未生效。请核对小题数和分值后点“应用题型设置”，原成绩暂时保留。"
            return
        }
        if questionTypes.isEmpty {
            questionTotalLabel.stringValue = "暂无题型，点击“新增题型”设置第一组试题。学生名单和平时成绩仍保留。"
            return
        }
        let paperTotal = paperTotalScore()
        let typeParts = questionTypes.map { type -> String in
            let maxScore = questionScores.filter { $0.typeName == type.name }.map { $0.maxScore }.reduce(0, +)
            return "\(type.name)：\(type.count)题/\(maxScore.clean)分"
        }.joined(separator: "    ")
        let unassigned = (targetItems + knowledgeItems).filter { $0.questionIds.isEmpty }.count
        let reminder = unassigned == 0 ? "" : "    \(unassigned) 项题号待补充"
        questionTotalLabel.stringValue = "题目总数  \(questionScores.count)    试卷总分  \(paperTotal.clean) 分    \(typeParts)\(reminder)"
    }

    func hasCompleteExam(_ student: StudentRow) -> Bool {
        guard !questionScores.isEmpty, student.scores.count == questionScores.count else { return false }
        return zip(student.scores, questionScores).allSatisfy { score, question in
            guard let value = Double(score.trimmingCharacters(in: .whitespacesAndNewlines)) else { return false }
            return value.isFinite && value >= 0 && value <= question.maxScore
        }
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
        let usualWeight = Double(usualWeightField.stringValue.trimmingCharacters(in: .whitespacesAndNewlines)) ?? 0.3
        let finalWeight = Double(finalWeightField.stringValue.trimmingCharacters(in: .whitespacesAndNewlines)) ?? 0.7
        return scoreValue(student.usual) * usualWeight + finalScore(student) * finalWeight
    }

    func validStudents() -> [StudentRow] {
        students.filter { !$0.studentId.trimmingCharacters(in: .whitespaces).isEmpty || !$0.name.trimmingCharacters(in: .whitespaces).isEmpty }
    }

    @objc func applyStudentCount() {
        let text = studentCountField.stringValue.trimmingCharacters(in:.whitespacesAndNewlines)
        guard let count = Int(text), (0...10000).contains(count) else {
            studentCountField.stringValue = String(students.count)
            showAlert("人数未调整","请填写 0 到 10000 之间的整数。"); return
        }
        studentCountField.stringValue = String(count)
        if count == students.count {return}
        if count < students.count && students.dropFirst(count).contains(where: { $0.hasEnteredData }) {
            studentCountField.stringValue = String(students.count)
            showAlert("已保留有成绩的学生行","减少人数会截掉已有记录。请先核对当前班级，按行处理要移除的学生。")
            return
        }
        rebuildQuestionsAndStudents(resetStudents: false)
        configureStudentTable()
        studentTable.reloadData()
        recalculateAndReload()
        scheduleAutosave()
        saveAutosavedDraft()
    }

    @objc func applyQuestionTypes() {
        window?.makeFirstResponder(nil)
        _ = commitQuestionEdits(allowRemoval: true)
        refreshQuestionTables()
        saveAutosavedDraft()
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

    // A partially typed list is kept separately so it cannot replace working scores with zeroes.
    func typeValue(_ row: Int, _ key: String) -> String {
        if let draft = typeEdits[String(row)]?[key] { return draft }
        let type = questionTypes[row]
        return key == "name" ? type.name : key == "count" ? String(type.count) : type.points
    }

    func stageTypeValue(_ value: String, row: Int, key: String) {
        guard questionTypes.indices.contains(row), ["name", "count", "points"].contains(key) else { return }
        let type = questionTypes[row]
        let current = key == "name" ? type.name : key == "count" ? String(type.count) : type.points
        let input = value.trimmingCharacters(in: .whitespacesAndNewlines)
        if input == current {
            typeEdits[String(row)]?[key] = nil
            if typeEdits[String(row)]?.isEmpty == true { typeEdits[String(row)] = nil }
        } else {
            typeEdits[String(row), default: [:]][key] = input
        }
    }

    func validatedType(row: Int) throws -> QuestionType {
        let name = typeValue(row, "name").trimmingCharacters(in: .whitespacesAndNewlines)
        guard !name.isEmpty else { throw generationError("第 \(row + 1) 行题型名称不能为空。") }
        guard let count = Int(QuestionPoints.normalized(typeValue(row, "count"))), count > 0, count <= 16384 else {
            throw generationError("“\(name)”题数应为正整数，不能超过 Excel 列数上限。")
        }
        let points = try QuestionPoints.parse(typeValue(row, "points"), count: count)
        return QuestionType(name: name, count: count, points: QuestionPoints.stored(points))
    }

    func typeProblem() -> String? {
        var names = Set<String>()
        for i in questionTypes.indices {
            do {
                let type = try validatedType(row: i)
                if !names.insert(type.name).inserted { return "“\(type.name)”重复，请为不同题型分别命名。" }
            } catch { return "第 \(i+1) 行　\(error.localizedDescription)" }
        }
        return nil
    }

    func refreshQuestionTables() {
        configureStudentTable()
        questionTypeTable.reloadData()
        targetTable.reloadData()
        knowledgeTable.reloadData()
        recalculateAndReload()
        scheduleAutosave()
    }

    func typeStart(_ row: Int) -> Int {
        questionTypes.prefix(row).reduce(0) { $0 + $1.count }
    }

    // Only the changed segment moves. Each retained column keeps its score and both group links.
    func applyStructure(_ replacement: [QuestionType], oldRows: [Int?], allowRemoval: Bool) -> Bool {
        guard oldRows.count == replacement.count else { return false }
        var newToOld: [Int?] = []
        for (index, old) in oldRows.enumerated() {
            let start = old.map(typeStart) ?? 0
            let previousCount = old.map { questionTypes[$0].count } ?? 0
            for local in 0..<replacement[index].count {
                newToOld.append(local < previousCount ? start + local : nil)
            }
        }
        let retained = Set(newToOld.compactMap { $0 })
        let removed = questionScores.indices.filter { !retained.contains($0) }
        if !removed.isEmpty {
            guard allowRemoval else { return false }
            let marked = liveClasses.flatMap(\.rows).reduce(0) { n, student in
                n + removed.filter { student.scores.indices.contains($0) && !student.scores[$0].trimmingCharacters(in: .whitespacesAndNewlines).isEmpty }.count
            }
            let removedIDs = Set(removed.map { "Q\($0+1)" })
            let links = (targetItems + knowledgeItems).filter {
                !removedIDs.isDisjoint(with: expandedQuestionIds(from: $0.questionIds))
            }.count
            if marked > 0 || links > 0 {
                let alert = NSAlert()
                let affected = questionTypes.indices.filter { !oldRows.contains($0) }.map { questionTypes[$0].name }
                alert.messageText = affected.isEmpty ? "确认减少 \(removed.count) 道题？" : "删除“\(affected.joined(separator: "、"))”？"
                let numbers = removed.prefix(8).map { "Q\($0+1)" }.joined(separator: "、") + (removed.count > 8 ? " 等" : "")
                alert.informativeText = "将移除 \(numbers)，涉及本课程全部教学班共 \(marked) 个已录分数、\(links) 个目标或知识点。系统会先备份科目，再为保留的成绩和对应关系更新题号。"
                alert.alertStyle = .warning
                alert.addButton(withTitle: "取消")
                alert.addButton(withTitle: "备份并删除")
                guard alert.runModal() == .alertSecondButtonReturn else { return false }
            }
            do {
                guard unreadableDraftID != currentSubjectID else { throw generationError("当前科目原草稿无法读取。") }
                let directory = typeBackupDirectory
                try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true)
                var backup = draftConfig()
                backup.removeValue(forKey: "question_type_edits")
                let timestamp = ISO8601DateFormatter().string(from: Date()).replacingOccurrences(of: ":", with: "-")
                let file = directory.appendingPathComponent("\(sanitizedSubjectID(currentSubjectID))_\(timestamp)_\(UUID().uuidString.prefix(6)).json")
                try JSONSerialization.data(withJSONObject: backup, options: [.prettyPrinted]).write(to: file, options: .atomic)
            } catch {
                showAlert("题型未删除，备份失败", error.localizedDescription)
                return false
            }
        }

        if !removed.isEmpty || newToOld.count != questionScores.count || newToOld.enumerated().contains(where: { $0.offset != $0.element }) {
            var lookup: [String: String] = [:]
            for (new, old) in newToOld.enumerated() {
                if let old { lookup["Q\(old+1)"] = "Q\(new+1)" }
            }
            func renumber(_ group: GroupItem) -> GroupItem {
                let tokens = group.questionIds.components(separatedBy: CharacterSet(charactersIn: ",，、;；").union(.whitespacesAndNewlines)).filter { !$0.isEmpty }
                var ids: [String] = []
                for token in tokens {
                    let expanded = expandedQuestionIds(from: token)
                    if expanded.isEmpty { ids.append(token) }
                    for id in expanded {
                        if let newID = lookup[id] { ids.append(newID) }
                        else if let n = questionNumber(id), n > questionScores.count || n <= 0 { ids.append(id) }
                    }
                }
                return GroupItem(name: group.name, questionIds: ids.joined(separator: ","))
            }
            targetItems = targetItems.map(renumber)
            knowledgeItems = knowledgeItems.map(renumber)
            func remap(_ rows: inout [StudentRow]) {
                for i in rows.indices {
                    let scores = rows[i].scores
                    rows[i].scores = newToOld.map { old in
                        guard let old, scores.indices.contains(old) else { return "" }
                        return scores[old]
                    }
                }
            }
            remap(&students)
            for i in classRosters.indices where classRosters[i].id != activeClassID {
                remap(&classRosters[i].rows)
            }
        }
        questionTypes = replacement
        rebuildQuestionDefinitions()
        return true
    }

    @discardableResult
    func commitQuestionEdits(allowRemoval: Bool, reload: Bool = true) -> Bool {
        guard !typeEdits.isEmpty else { updateQuestionTotalLabel(); return true }
        guard typeProblem() == nil, let candidate = try? questionTypes.indices.map({ try validatedType(row: $0) }) else {
            updateQuestionTotalLabel()
            scheduleAutosave()
            return false
        }
        guard applyStructure(candidate, oldRows: questionTypes.indices.map { Optional($0) }, allowRemoval: allowRemoval) else {
            // Cancelling a reduction keeps the proposed edits separate from the saved scores.
            if allowRemoval { questionTypeTable.reloadData() }
            updateQuestionTotalLabel()
            scheduleAutosave()
            return false
        }
        typeEdits.removeAll()
        configureStudentTable()
        if reload { questionTypeTable.reloadData() }
        targetTable.reloadData()
        knowledgeTable.reloadData()
        recalculateAndReload()
        scheduleAutosave()
        return true
    }

    @objc func discardTypeEdits() {
        window?.makeFirstResponder(nil)
        typeEdits.removeAll()
        questionTypeTable.reloadData()
        updateQuestionTotalLabel()
        saveAutosavedDraft()
    }

    var typeBackupDirectory: URL {
        subjectDraftDirectory().appendingPathComponent("题型变更前备份", isDirectory: true)
    }

    @objc func showTypeBackups() {
        guard FileManager.default.fileExists(atPath: typeBackupDirectory.path) else {
            showAlert("暂无题型备份", "删除题型或减少题数前，系统会自动保留一份含原成绩的科目配置。")
            return
        }
        NSWorkspace.shared.open(typeBackupDirectory)
    }

    @objc func toggleTypeHints(_ button: NSButton) {
        let hidden = !typeHints.isHidden
        typeHints.isHidden = hidden
        button.title = hidden ? "显示填写提示" : "收起填写提示"
        UserDefaults.standard.set(hidden, forKey: "hideQuestionTypeHints")
    }

    @objc func editPoints(_ sender: NSButton) {
        let row = sender.tag
        window?.makeFirstResponder(nil)
        guard questionTypes.indices.contains(row) else { return }
        guard let count = Int(QuestionPoints.normalized(typeValue(row, "count"))), (1...16384).contains(count) else {
            showAlert("请先填写题目数量", "第 \(row+1) 行需要填写有效的正整数题数。")
            return
        }
        questionTypeTable.selectRowIndexes(IndexSet(integer: row), byExtendingSelection: false)
        let editor = QuestionPointsEditor(name: typeValue(row, "name"), start: typeStart(row)+1,
                                          count: count, text: typeValue(row, "points"))
        guard let result = editor.run() else { return }
        stageTypeValue(result, row: row, key: "points")
        commitQuestionEdits(allowRemoval: true)
        questionTypeTable.reloadData()
        saveAutosavedDraft()
    }

    @objc func addQuestionType() {
        window?.makeFirstResponder(nil)
        var name = "新题型"
        var suffix = 2
        while questionTypes.contains(where: { $0.name == name }) {
            name = "新题型\(suffix)"
            suffix += 1
        }
        let new = QuestionType(name: name, count: 1, points: "10")
        guard applyStructure(questionTypes + [new], oldRows: questionTypes.indices.map { Optional($0) } + [nil], allowRemoval: false) else { return }
        refreshQuestionTables()
        selectAndEditRow(in: questionTypeTable, row: questionTypes.count-1)
    }

    @objc func removeTypeRow(_ sender: NSButton) {
        let row = sender.tag
        window?.makeFirstResponder(nil)
        guard questionTypes.indices.contains(row) else { return }
        let retained = questionTypes.indices.filter { $0 != row }
        guard applyStructure(retained.map { questionTypes[$0] }, oldRows: retained.map { Optional($0) }, allowRemoval: true) else { return }
        var shifted: [String: [String: String]] = [:]
        for (index, old) in retained.enumerated() { shifted[String(index)] = typeEdits[String(old)] }
        typeEdits = shifted
        refreshQuestionTables()
        selectNearbyRow(in: questionTypeTable, preferredRow: row, rowCount: questionTypes.count)
        saveAutosavedDraft()
    }

    @objc func removeGroupRow(_ sender: NSButton) {
        let row = sender.tag
        let table = sender.identifier?.rawValue == "deleteTarget" ? targetTable : knowledgeTable
        window?.makeFirstResponder(nil)
        guard row >= 0 && row < table.numberOfRows else { return }
        table.selectRowIndexes(IndexSet(integer: row), byExtendingSelection: false)
        if table === targetTable {
            targetItems.remove(at: row)
        } else {
            knowledgeItems.remove(at: row)
        }
        table.reloadData()
        selectNearbyRow(in: table, preferredRow: row, rowCount: table.numberOfRows)
        recalculateAndReload()
        saveAutosavedDraft()
    }

    func typeActionCell(_ table: NSTableView, row: Int) -> NSView {
        let view = NSStackView()
        view.orientation = .horizontal
        view.spacing = 4
        view.alignment = .centerY
        if table === questionTypeTable {
            let edit = actionButton("逐题设分", action: #selector(editPoints(_:)), tooltip: "每道小题单独填写满分，或粘贴一列 Excel 分值。")
            edit.tag = row
            edit.identifier = NSUserInterfaceItemIdentifier("editPoints")
            view.addArrangedSubview(edit)
        }
        let button = actionButton("删除", action: table === questionTypeTable ? #selector(removeTypeRow(_:)) : #selector(removeGroupRow(_:)))
        button.tag = row
        button.identifier = NSUserInterfaceItemIdentifier(table === questionTypeTable ? "deleteType" : table === targetTable ? "deleteTarget" : "deleteKnowledge")
        view.addArrangedSubview(button)
        view.addArrangedSubview(NSView())
        return view
    }

    @objc func addKnowledge() {
        knowledgeItems.append(GroupItem(name: "新知识点", questionIds: "Q1"))
        knowledgeTable.reloadData()
        selectAndEditRow(in: knowledgeTable, row: knowledgeItems.count - 1)
        scheduleAutosave()
    }

    @objc func addTarget() {
        targetItems.append(GroupItem(name: "新课程目标", questionIds: "Q1"))
        targetTable.reloadData()
        selectAndEditRow(in: targetTable, row: targetItems.count - 1)
        scheduleAutosave()
    }

    @objc func addStudent() {
        guard !mergedEntry else {showAlert("请先切换到分班录入","选定班级后再增删单个学生或同步 Excel。合班录入可用带班级和学号的表格批量导入。");return}
        window?.makeFirstResponder(nil)
        students.append(StudentRow(studentId: "", name: "", gender: "", usual: "", scores: Array(repeating: "", count: questionScores.count)))
        studentCountField.stringValue = String(students.count)
        studentTable.reloadData()
        scheduleAutosave()
        let column = studentTable.column(withIdentifier: NSUserInterfaceItemIdentifier("studentId"))
        focusEditableCell(in: studentTable, row: students.count - 1, column: column)
    }
    @objc func deleteStudent() {
        guard !mergedEntry else {showAlert("请先切换到分班录入","选定班级后再增删单个学生或同步 Excel。合班录入可用带班级和学号的表格批量导入。");return}
        let row = studentTable.selectedRow
        guard students.indices.contains(row) else { return }
        window?.makeFirstResponder(nil)
        students.remove(at: row)
        studentCountField.stringValue = String(students.count)
        recalculateAndReload()
        scheduleAutosave()
    }

    func selectAndEditRow(in tableView: NSTableView, row: Int) {
        guard row >= 0, row < tableView.numberOfRows else { return }
        tableView.selectRowIndexes(IndexSet(integer: row), byExtendingSelection: false)
        tableView.scrollRowToVisible(row)
        DispatchQueue.main.async {
            guard row < tableView.numberOfRows else { return }
            self.focusEditableCell(in: tableView, row: row, column: 0)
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
            if mergedEntry {
                let alert=NSAlert()
                alert.messageText="确认合班导入 · \(classRosters.count) 个教学班"
                let matches=summary["matched"] as? Int ?? 0
                let newCount=summary["new"] as? Int ?? 0
                let detail=(plan["preview"] as? [String] ?? []).joined(separator:"\n")
                alert.informativeText="按学号更新 \(matches) 人，新增 \(newCount) 人。空白分数保留原值，导入前备份全部教学班。\n\n"+detail
                alert.addButton(withTitle:"确认导入")
                alert.addButton(withTitle:"取消")
                if alert.runModal() == .alertFirstButtonReturn {try applyCombinedPlan(plan)}
                return
            }
            let preview = (plan["preview"] as? [[String: Any]] ?? []).prefix(8).map { row in
                let status = row["status"] as? String ?? ""
                let id = row["student_id"] as? String ?? ""
                let name = row["name"] as? String ?? ""
                return "\(status)  \(id)  \(name)"
            }.joined(separator: "\n")
            let alert = NSAlert()
            alert.messageText = teachingClassName.isEmpty ? "确认批量导入学生信息" : "导入“\(teachingClassName)”的学生信息"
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
        var payload: [String: Any] = [
            "text": text,
            "existing_students": students.map { ["student_id": $0.studentId, "name": $0.name, "gender": $0.gender, "usual": $0.usual, "scores": $0.scores, "enrollment": $0.enrollment] },
            "question_ids": questionScores.map(\.qid)
        ]
        if mergedEntry {
            payload["class_rosters"]=liveClasses.map { ["id":$0.id,"class_name":$0.name,"students":groupRows($0.rows)] as [String:Any] }
            payload.removeValue(forKey:"existing_students")
        }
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
        let output = String(data: pipe.fileHandleForReading.readDataToEndOfFile(), encoding: .utf8) ?? ""
        process.waitUntilExit()
        if process.terminationStatus != 0,
           let payload = try? JSONSerialization.jsonObject(with: Data(output.utf8)) as? [String: Any],
           let error = payload["error"] as? String, let message = error.split(separator: "\n").last {
            throw generationError(String(message).replacingOccurrences(of: "ValueError: ", with: ""))
        }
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
                scores: scores, enrollment: item["enrollment"] as? String == "重修" ? "重修" : "正常"
            )
        }
    }

    @objc func importFromExcelWorkbook() {
        guard !mergedEntry else {showAlert("请先切换到分班录入","选定班级后再增删单个学生或同步 Excel。合班录入可用带班级和学号的表格批量导入。");return}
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
            if classRosters.count > 1 {
                try applyClassWorkbook(imported)
            } else {
                applyImportedWorkbook(imported)
            }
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
        let output = String(data: pipe.fileHandleForReading.readDataToEndOfFile(), encoding: .utf8) ?? ""
        process.waitUntilExit()
        if process.terminationStatus != 0,
           let payload = try? JSONSerialization.jsonObject(with: Data(output.utf8)) as? [String: Any],
           let error = payload["error"] as? String, let message = error.split(separator: "\n").last {
            throw generationError(String(message).replacingOccurrences(of: "ValueError: ", with: ""))
        }
        guard process.terminationStatus == 0,
              let jsonData = output.data(using: .utf8),
              let result = try JSONSerialization.jsonObject(with: jsonData) as? [String: Any],
              result["ok"] as? Bool == true else {
            throw generationError(output.isEmpty ? "Excel 导入失败，但没有返回错误信息。" : output)
        }
        try validateImportedWorkbookPayload(result)
        return result
    }

    func applyClassWorkbook(_ data: [String:Any]) throws {
        guard !combined else { throw generationError("请先选择“当前班”，再同步该班的独立工作簿。") }
        let label = (data["class_name"] as? String ?? "").trimmingCharacters(in: .whitespacesAndNewlines)
        guard (label == teachingClassName || label == "\(teachingClassName)（\(termField.stringValue)）" || label == "\(teachingClassName)(\(termField.stringValue))"),
              data["course_name"] as? String == courseField.stringValue else {
            throw generationError("课程或班级与当前班不符。请选择当前班级的工作簿。")
        }
        guard let types = data["question_types"] as? [[String:Any]], types.count == questionTypes.count,
              let rows = data["students"] as? [[String:Any]], !rows.isEmpty else {
            throw generationError("请核对题型和学生名单，当前班成绩已保留。")
        }
        for (a,b) in zip(types,questionTypes) {
            guard a["name"] as? String == b.name, a["count"] as? Int == b.count,
                  let points = a["points"] as? String,
                  try QuestionPoints.parse(points,count:b.count) == QuestionPoints.parse(b.points,count:b.count) else {
                throw generationError("试卷结构或小题分值与本课程不符，请勿用单个班的工作簿修改共用试卷。")
            }
        }
        students = decodeStudents(rows)
        studentCountField.stringValue = String(students.count)
        recalculateAndReload()
        scheduleAutosave()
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
                    scores: scores, enrollment: item["enrollment"] as? String == "重修" ? "重修" : "正常"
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
        #if REVIEW_BUILD
        let directory = base.appendingPathComponent("学生一体化成绩系统审核版", isDirectory: true)
        #else
        let directory = base.appendingPathComponent("学生一体化成绩系统", isDirectory: true)
        #endif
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
        if unreadableDraftID == currentSubjectID {
            saveStatusLabel.stringValue = "原草稿无法读取，已保留原件。请打开其他科目或新建科目。"
            return
        }
        saveStatusLabel.stringValue = "正在自动保存..."
        autosaveWorkItem?.cancel()
        let item = DispatchWorkItem { [weak self] in
            guard let self else { return }
            self.saveAutosavedDraft()
            self.attainmentSummaryText.string = self.attainmentSummary(valid: self.reportStudents(), paperTotal: self.paperTotalScore())
        }
        autosaveWorkItem = item
        DispatchQueue.main.asyncAfter(deadline: .now() + 0.6, execute: item)
    }

    func saveAutosavedDraft() {
        autosaveWorkItem?.cancel()
        autosaveWorkItem = nil
        guard unreadableDraftID != currentSubjectID else {
            lastDraftSaveSucceeded = false
            saveStatusLabel.stringValue = "原草稿无法读取，未覆盖原件。"
            return
        }
        var config = draftConfig()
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
        lastDraftSaveSucceeded = saved
        if saved {
            upsertSubjectDraft(id: currentSubjectID, name: subjectDisplayName(from: config), updatedAt: config["autosaved_at"] as? String ?? "")
            saveSubjectIndex()
            updateSubjectPopup()
        }
        let time = DateFormatter.localizedString(from: Date(), dateStyle: .none, timeStyle: .medium)
        saveStatusLabel.stringValue = saved ? "已自动保存 \(time)" : "保存失败，请点击“保存”重试"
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
        #if !REVIEW_BUILD
        let args = CommandLine.arguments
        if let i = args.firstIndex(of: "--open-subject"), i+1 < args.count,
           subjectDrafts.contains(where: { $0.id == args[i+1] }) {
            currentSubjectID = args[i+1]
        }
        #endif
        let url = autosaveDraftURL()
        guard let data = try? Data(contentsOf: url),
              let config = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
              config["students"] is [[String: Any]], config["question_types"] is [[String: Any]], hasValidRosters(config) else {
            if FileManager.default.fileExists(atPath: url.path) || subjectDrafts.contains(where: { $0.id == currentSubjectID }) {
                unreadableDraftID = currentSubjectID
                saveStatusLabel.stringValue = "原草稿无法读取，已保留原件。请打开其他科目或新建科目。"
            }
            return
        }
        unreadableDraftID = nil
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
        let count = (config?["class_rosters"] as? [[String:Any]])?.count ?? (config == nil ? liveClasses.count : 1)
        let parts = [course, count > 1 ? "\(count) 个教学班" : klass, term].filter { !$0.isEmpty }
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
        guard lastDraftSaveSucceeded || unreadableDraftID == currentSubjectID else {
            updateSubjectPopup()
            showAlert("科目未切换", saveStatusLabel.stringValue)
            return
        }
        loadSubjectDraft(id: selectedID)
    }

    @objc func saveCurrentSubjectNow() {
        flushAndSaveCurrentSubject(reason: "手动保存")
        if lastDraftSaveSucceeded {
            showAlert("当前科目已保存", "已保存：\(subjectDisplayName())")
        } else {
            showAlert("科目未保存", saveStatusLabel.stringValue)
        }
    }

    @objc func createNewSubject() {
        flushAndSaveCurrentSubject(reason: "新建科目前")
        guard lastDraftSaveSucceeded || unreadableDraftID == currentSubjectID else {
            showAlert("无法新建科目", saveStatusLabel.stringValue)
            return
        }
        currentSubjectID = "subject-\(UUID().uuidString)"
        resetForNewSubject()
        saveAutosavedDraft()
        updateSubjectPopup()
    }

    @objc func deleteCurrentSubject() {
        guard prepareClassChange() else { return }
        let subject = currentSubjectID
        let alert = NSAlert()
        alert.alertStyle = .warning
        alert.messageText = classRosters.count > 1 ? "删除当前科目和全部 \(classRosters.count) 个教学班？" : "删除当前科目？"
        alert.informativeText = "将先备份“\(subjectDisplayName())”，再删除这门课全部教学班的本地草稿。若只想删除一个空班，请取消并使用“删除所选班”。\n\n已导出的文件会保留。"
        alert.addButton(withTitle: "取消")
        alert.addButton(withTitle: "备份并删除整门课")
        guard alert.runModal() == .alertSecondButtonReturn, currentSubjectID == subject, prepareClassChange() else { return }
        let draftURL = autosaveDraftURL()
        do {
            try backupBeforeRemoval("删除科目前")
            try FileManager.default.removeItem(at: draftURL)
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
        let url = autosaveDraftURL(subjectID: id)
        guard let data = try? Data(contentsOf: url),
              let config = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
              config["students"] is [[String: Any]], config["question_types"] is [[String: Any]], hasValidRosters(config) else {
            updateSubjectPopup()
            showAlert("科目未打开", "该科目的草稿无法读取，原文件已保留。请从课程备份恢复，或新建科目继续录入。")
            return
        }
        currentSubjectID = id
        unreadableDraftID = nil
        isRestoringAutosave = true
        applyConfigDictionary(config, autosaveAfterApply: false)
        isRestoringAutosave = false
        currentCourseRecord = nil
        updateCourseArchiveLabel()
        updateSubjectPopup()
    }

    func resetForNewSubject() {
        restoreClasses([:])
        unreadableDraftID = nil
        isRestoringAutosave = true
        restoreReportInfo([:])
        courseField.stringValue = "新科目"
        classField.stringValue = ""
        termField.stringValue = ""
        studentCountField.stringValue = "60"
        usualWeightField.stringValue = "0.30"
        finalWeightField.stringValue = "0.70"
        #if REVIEW_BUILD
        outputField.stringValue = NSHomeDirectory() + "/Documents/学生成绩审核输出"
        #else
        outputField.stringValue = "\(NSHomeDirectory())/Documents/学生课业成绩分析输出"
        #endif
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
            className: outputClassName,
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
Word：\(record.docxPath.isEmpty ? "在达成度分析中单独另存" : record.docxPath)
"""
        } else {
            courseArchiveLabel.stringValue = "生成 Excel 成绩统计报告时会建立课程文件夹。成绩单、统计 PDF 和 Word 达成度报告可分别选择保存位置。"
        }
    }

    @objc func openCurrentCourseFolder() {
        guard let record = currentCourseRecord, !record.courseDir.isEmpty else {
            showAlert("尚未生成课程文件夹", "请先生成 Excel 成绩统计报告。")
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
        guard let config = try JSONSerialization.jsonObject(with: data) as? [String: Any], hasValidRosters(config) else {
            throw generationError("课程配置文件格式不正确。")
        }
        if config["class_scope"] as? String == "all" {
            throw generationError("这是合并输出快照。请从科目列表打开原课程，按教学班分别录入。")
        }
        if classRosters.count > 1 {
            flushAndSaveCurrentSubject(reason: "打开其他课程")
            guard lastDraftSaveSucceeded else { throw generationError("当前课程尚未保存，已停止打开其他课程。") }
            currentSubjectID = "subject-" + UUID().uuidString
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
        restoreReportInfo(config["report_info"] as? [String: Any] ?? [:])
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
        }
        let rawSections = config["statistics_sections"] as? [String]
        selectedStatisticsSections = rawSections.map { Set($0.compactMap(StatisticsReportSection.init(rawValue:))) }
            ?? Set(StatisticsReportSection.allCases)
        syncStatisticsSectionCheckboxes()

        if let items = config["question_types"] as? [[String: Any]] {
            questionTypes = items.compactMap { item in
                guard let name = item["name"] as? String, !name.isEmpty else { return nil }
                let count = item["count"] as? Int ?? Int(item["count"] as? Double ?? 0)
                let points = item["points"] as? String ?? "0"
                return count > 0 ? QuestionType(name: name, count: count, points: points) : nil
            }
        }
        rebuildQuestionsAndStudents(resetStudents: true)
        if let edits = config["question_type_edits"] as? [String: [String: String]] {
            typeEdits = edits.filter { questionTypes.indices.contains(Int($0.key) ?? -1) }
        }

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
                    scores: scores, enrollment: item["enrollment"] as? String == "重修" ? "重修" : "正常"
                )
            }
            studentCountField.stringValue = "\(students.count)"
        }
        repairPastedBlockStudentRowsIfNeeded()
        restoreClasses(config)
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
        syncClassControls()
        let valid = validStudents()
        let paperTotal = paperTotalScore()
        let prefix = mergedEntry ? "合班录入 · \(classRosters.count) 个班　·　" : classRosters.count > 1 ? "\(teachingClassName)　·　" : ""
        let size = mergedEntry ? liveClasses.flatMap(\.rows).filter { !$0.studentId.isEmpty || !$0.name.isEmpty }.count : valid.count
        entryPosition.stringValue = "\(prefix)名单 \(size) 人　·　期末共 \(questionScores.count) 题　·　满分 \(paperTotal.clean) 分"
        attainmentSummaryText.string = attainmentSummary(valid: reportStudents(), paperTotal: paperTotal)
        if tabs.selectedTabViewItem?.view === statisticsRoot { refreshStatisticsPreview() }
    }

    func courseMeans(_ valid: [StudentRow]) -> (usual: String, total: String) {
        let ready = valid.allSatisfy { student in
            guard let value = Double(student.usual.trimmingCharacters(in: .whitespacesAndNewlines)) else { return false }
            return (0...100).contains(value)
        }
        let usual = ready ? String(format: "%.2f 分", average(valid.map { scoreValue($0.usual) })) : "待录全"
        let total = ready || Double(usualWeightField.stringValue) == 0 ? String(format: "%.2f 分", average(valid.map(totalScore))) : "待录全"
        return (usual, total)
    }

    func attainmentSummary(valid: [StudentRow], paperTotal: Double) -> String {
        let validIDs = Set(questionScores.map { $0.qid })
        let placeholders: Set<String> = ["", "新知识点", "未设置", "待填写"]
        let knowledge = knowledgeItems.filter { !placeholders.contains($0.name.trimmingCharacters(in: .whitespacesAndNewlines)) }
        let covered = Set(knowledge.flatMap { expandedQuestionIds(from: $0.questionIds) }).intersection(validIDs)
        if let issue = classIssue() { return issue }
        let intro = "课程 \(courseField.stringValue)    班级 \(outputClassName)\n正常修读 \(valid.count) 人    重修 \(allReportStudents().count-valid.count) 人不计入    试卷满分 \(paperTotal.clean) 分\n知识点已标注 \(covered.count) / \(questionScores.count) 题，可到“题型与目标”完善。\n"
        if valid.isEmpty && !allReportStudents().isEmpty { return intro + "\n当前范围内没有正常修读学生，不能计算达成度。" }
        guard !valid.isEmpty, !questionScores.isEmpty, paperTotal > 0 else {
            return intro + "\n请先设置试题并录入成绩。教师意见可先填写保存。"
        }
        guard let alpha = Double(usualWeightField.stringValue.trimmingCharacters(in: .whitespacesAndNewlines)), let beta = Double(finalWeightField.stringValue.trimmingCharacters(in: .whitespacesAndNewlines)),
              alpha.isFinite, beta.isFinite, alpha >= 0, beta >= 0, abs(alpha + beta - 1) < 0.000001,
              let threshold = Double(currentText(in: attainmentThresholdField)), threshold.isFinite,
              (0...1).contains(threshold) else { return intro + "\n请检查基本设置中的成绩权重和达成标准。" }
        let incomplete = valid.filter { student in
            if alpha > 0 {
                guard let value = Double(student.usual), value.isFinite, (0...100).contains(value) else { return true }
            }
            if student.scores.count != questionScores.count { return true }
            return zip(student.scores, questionScores).contains { score, question in
                guard let value = Double(score), value.isFinite else { return true }
                return value < 0 || value > question.maxScore
            }
        }
        guard incomplete.isEmpty else {
            return intro + "\n有 \(incomplete.count) 名学生存在漏录、非数字或超分。补全后显示达成度，空白成绩不按零分计算。"
        }
        var assigned: Set<String> = []
        for target in targetItems {
            let ids = expandedQuestionIds(from: target.questionIds)
            if target.name.trimmingCharacters(in: .whitespaces).isEmpty || ids.isEmpty ||
                !Set(ids).isSubset(of: validIDs) || !assigned.isDisjoint(with: ids) {
                return intro + "\n请在“题型与目标”检查目标名称、未知题号或重复分配的题目。"
            }
            assigned.formUnion(ids)
        }
        guard assigned == validIDs else { return intro + "\n部分试题尚未对应课程目标，请先完成目标设置。" }
        let usualRate = alpha > 0 ? average(valid.map { scoreValue($0.usual) }) / 100 : 0
        var total = 0.0
        var lines: [String] = []
        for target in targetItems {
            let maxScore = groupMaxScore(target.questionIds)
            guard maxScore > 0 else { return intro + "\n存在满分为零的目标题组，请检查分值。" }
            let rate = average(valid.map { groupScore($0, questionIds: target.questionIds) }) / maxScore
            let attainment = alpha * usualRate + beta * rate
            let weight = maxScore / paperTotal
            total += attainment * weight
            let ids = Set(expandedQuestionIds(from: target.questionIds))
            let qRates = questionScores.enumerated().filter { ids.contains($0.element.qid) && $0.element.maxScore > 0 }.map { index, question in
                (id: question.qid, rate: average(valid.map { scoreValue($0.scores[index]) }) / question.maxScore)
            }
            lines.append("\(target.name)\n  题组得分率 \(String(format: "%.2f%%", rate * 100))    权重 \(String(format: "%.1f%%", weight * 100))    达成度 \(String(format: "%.3f", attainment))（\(attainment >= threshold || abs(attainment - threshold) < 1e-12 ? "达标" : "未达标")）")
            if let minimum = qRates.map({ $0.rate }).min() {
                let lowest = qRates.filter { abs($0.rate - minimum) < 0.0000001 }.map { $0.id }.joined(separator: "、")
                lines.append("  组内最低题  \(lowest)，得分率 \(String(format: "%.2f%%", minimum * 100))")
            }
        }
        let empty = [("assessment_date", "考评日期"), ("teacher", "任课教师"), ("loss_analysis", "失分原因"), ("reflection", "教学反思"), ("improvement", "改进措施"), ("follow_up", "后续检验"), ("review", "教师复核意见")].filter {
            (reportInfo()[$0.0] ?? "").trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
        }.map { $0.1 }
        let usualMean = alpha > 0 ? String(format: "%.2f", usualRate * 100) : "不计入"
        let finalMean = average(valid.map(finalScore))
        let averages = "班级均分    平时 \(usualMean)    期末 \(String(format: "%.2f", finalMean))    总评 \(String(format: "%.2f", average(valid.map(totalScore))))"
        let weights = "成绩权重    平时 \((alpha * 100).clean)%    期末 \((beta * 100).clean)%"
        return intro + averages + "\n" + weights + "\n\n" + lines.joined(separator: "\n\n") +
            "\n\n综合达成度 \(String(format: "%.3f", total))    达成标准 \(String(format: "%.3f", threshold))\n" +
            (alpha > 0 ? "平时分按目标权重折算，各目标共用同一平时得分率。\n" : "平时权重为零，达成度仅采用期末题组得分率。\n") +
            (empty.isEmpty ? "报告信息已填写，可预览核对。" : "尚待填写  " + empty.joined(separator: "、") + "。可先预览草稿。")
    }

    func distributionBands(_ finals: [Double]) -> [(label: String, count: Int)] {
        let full = paperTotalScore()
        let scaled = finals.map { full > 0 ? 100 * $0 / full : 0 }
        return [
            ("不足60%", scaled.filter { $0 < 60 }.count),
            ("60%至不足70%", scaled.filter { $0 >= 60 && $0 < 70 }.count),
            ("70%至不足80%", scaled.filter { $0 >= 70 && $0 < 80 }.count),
            ("80%至不足90%", scaled.filter { $0 >= 80 && $0 < 90 }.count),
            ("90%及以上", scaled.filter { $0 >= 90 }.count)
        ]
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

    @objc func saveScoreSheet() {
        flushAndSaveCurrentSubject(reason: "另存学生成绩单")
        let panel = NSSavePanel()
        panel.title = "另存学生成绩单"
        if #available(macOS 11.0, *) {
            panel.allowedContentTypes = [.init(filenameExtension: "xlsx")!]
        } else {
            panel.allowedFileTypes = ["xlsx"]
        }
        panel.nameFieldStringValue = "\(outputBaseName)_学生成绩单.xlsx"
        panel.message = "独立成绩单用于查阅和归档。需要修改再同步时，请使用完整 Excel 工作簿。"
        if !outputField.stringValue.isEmpty { panel.directoryURL = URL(fileURLWithPath: outputField.stringValue, isDirectory: true) }
        guard panel.runModal() == .OK, let url = panel.url else { return }
        do {
            let result = try runBackendGeneration(overrides: ["score_output_path": url.path])
            guard let file = result["xlsx_path"] as? String, FileManager.default.fileExists(atPath: file) else {
                throw generationError("未找到生成的学生成绩单。")
            }
            NSWorkspace.shared.activateFileViewerSelecting([URL(fileURLWithPath: file)])
        } catch { showAlert("成绩单未保存", error.localizedDescription) }
    }

    @objc func exportScoresToExcel() {
        generateReportProducts(focus: "score_xlsx")
    }

    @objc func generateAttainmentReport() {
        flushAndSaveCurrentSubject(reason: "导出达成度报告")
        let panel = NSSavePanel()
        panel.title = "保存课程目标达成度报告"
        if #available(macOS 11.0, *) {
            panel.allowedContentTypes = [.init(filenameExtension: "docx")!]
        } else {
            panel.allowedFileTypes = ["docx"]
        }
        panel.nameFieldStringValue = "\(outputBaseName)_课程目标达成度报告.docx"
        if !outputField.stringValue.isEmpty { panel.directoryURL = URL(fileURLWithPath: outputField.stringValue, isDirectory: true) }
        guard panel.runModal() == .OK, let url = panel.url else { return }
        do {
            try validateReportInfo()
            let result = try runBackendGeneration(overrides: ["report_output_path": url.path])
            let savedURL = try wordReportURL(from: result)
            NSWorkspace.shared.activateFileViewerSelecting([savedURL])
        } catch { showAlert("报告未生成", error.localizedDescription) }
    }

    func validateReportInfo(requireThreshold: Bool = true) throws {
        if let issue = classIssue() { throw generationError(issue) }
        if let issue = typeProblem() { throw generationError(issue) }
        guard typeEdits.isEmpty else { throw generationError("请先在“题型与目标”中应用题型设置。") }
        guard unreadableDraftID != currentSubjectID else {
            throw generationError("当前科目的原草稿无法读取，已保留原件。请打开可用科目后再生成报告。")
        }
        guard let alpha = Double(currentText(in: usualWeightField).trimmingCharacters(in: .whitespacesAndNewlines)),
              let beta = Double(currentText(in: finalWeightField).trimmingCharacters(in: .whitespacesAndNewlines)),
              alpha.isFinite, beta.isFinite, alpha >= 0, beta >= 0, abs(alpha + beta - 1) < 0.000001 else {
            throw generationError("请在基本设置中填写有效成绩权重，两项均为 0 至 1 的数且和为 1。")
        }
        guard requireThreshold else { return }
        guard let threshold = Double(currentText(in: attainmentThresholdField).trimmingCharacters(in: .whitespacesAndNewlines)),
              threshold.isFinite, threshold >= 0, threshold <= 1 else {
            throw generationError("请在基本设置中填写 0 至 1 之间的达成标准，例如 0.650。")
        }
    }

    @objc func previewAttainmentWordReport() {
        do {
            flushAndSaveCurrentSubject(reason: "预览完整 Word 报告前")
            recalculateAndReload()
            try validateReportInfo()
            let url = URL(fileURLWithPath: NSTemporaryDirectory()).appendingPathComponent("达成度预览_\(UUID().uuidString).docx")
            reportTemporaryURLs.append(url)
            let result = try runBackendGeneration(overrides: ["report_output_path": url.path])
            presentWordReportPreview(at: try wordReportURL(from: result))
        } catch {
            showAlert("Word 报告预览生成失败", "\(error.localizedDescription)")
        }
    }

    func safePreviewFilename(_ text: String) -> String {
        let cleaned = text.trimmingCharacters(in: .whitespacesAndNewlines)
            .replacingOccurrences(of: "/", with: "_")
            .replacingOccurrences(of: ":", with: "_")
        return cleaned.isEmpty ? "未命名课程" : cleaned
    }

    func statisticsReportPages(for selected: Set<StatisticsReportSection>, students valid: [StudentRow]) -> [StatisticsReportPage] {
        guard !valid.isEmpty else { return [] }
        let finals = valid.map(finalScore)
        let paperTotal = paperTotalScore()
        let knowledge = knowledgeItems.filter { !["", "新知识点", "未设置", "待填写"].contains($0.name.trimmingCharacters(in: .whitespacesAndNewlines)) }
        let ordered = StatisticsReportSection.allCases.filter {
            selected.contains($0) && ($0 != .knowledge || !knowledge.isEmpty) && ($0 != .target || !targetItems.isEmpty)
        }
        var pages: [StatisticsReportPage] = []

        for (sectionIndex, section) in ordered.enumerated() {
            let prefix = chineseSectionTitle(sectionIndex + 1, title: section.label)
            switch section {
            case .overview:
                let means = courseMeans(valid)
                let averageScore = average(finals)
                let passCount = finals.filter { $0 >= paperTotal * 0.6 }.count
                pages.append(StatisticsReportPage(
                    section: section,
                    sectionTitle: prefix,
                    rows: [
                        StatisticsReportRow(label: "有效学生人数", value: "\(valid.count) 人"),
                        StatisticsReportRow(label: "试卷满分", value: "\(paperTotal.clean) 分"),
                        StatisticsReportRow(label: "平时平均分", value: means.usual),
                        StatisticsReportRow(label: "总评平均分", value: means.total),
                        StatisticsReportRow(label: "期末平均分", value: "\(averageScore.clean) 分"),
                        StatisticsReportRow(label: "最高分", value: "\((finals.max() ?? 0).clean) 分"),
                        StatisticsReportRow(label: "最低分", value: "\((finals.min() ?? 0).clean) 分"),
                        StatisticsReportRow(label: "中位数", value: "\(median(finals).clean) 分"),
                        StatisticsReportRow(label: "样本方差", value: valid.count > 1 ? sampleVariance(finals).clean : "—"),
                        StatisticsReportRow(label: "样本标准差", value: valid.count > 1 ? standardDeviation(finals).clean : "—"),
                        StatisticsReportRow(label: "期末达到满分 60%", value: "\(passCount) 人"),
                        StatisticsReportRow(label: "期末达线比例", value: percentage(passCount, valid.count)),
                        StatisticsReportRow(label: "已标注知识点", value: "\(Set(knowledge.flatMap { expandedQuestionIds(from: $0.questionIds) }).intersection(Set(questionScores.map { $0.qid })).count) / \(questionScores.count) 题"),
                        StatisticsReportRow(label: "平时与期末权重", value: "\((scoreValue(usualWeightField.stringValue) * 100).clean)% 与 \((scoreValue(finalWeightField.stringValue) * 100).clean)%")
                    ],
                    chartSeries: [scoreSeries(title: "期末成绩关键指标", values: [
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
                    rows: bands.map { StatisticsReportRow(label: $0.label, value: "\($0.count) 人（\(percentage($0.count, valid.count))）") },
                    chartSeries: [],
                    normalDistribution: NormalDistributionPreview(
                        scores: finals,
                        mean: average(finals),
                        standardDeviation: standardDeviation(finals),
                        paperTotal: max(paperTotal, finals.max() ?? 0, 1)
                    )
                ))

            case .gender:
                let male = valid.filter { $0.gender.contains("男") }
                let female = valid.filter { $0.gender.contains("女") }
                let cohorts = [("总体", valid), ("男生", male), ("女生", female), ("未分类", valid.filter { !$0.gender.contains("男") && !$0.gender.contains("女") })].filter { !$0.1.isEmpty }
                let values = cohorts.map { ($0.0, average($0.1.map(finalScore))) }
                pages.append(StatisticsReportPage(
                    section: section,
                    sectionTitle: prefix,
                    rows: cohorts.map { name, members in
                        StatisticsReportRow(label: name, value: "\(members.count) 人，期末平均 \(average(members.map(finalScore)).clean) 分")
                    },
                    chartSeries: [scoreSeries(title: "期末平均分对比", values: values, maxValue: max(paperTotal, finals.max() ?? 0, 1), unit: "分")],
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
                        return StatisticsReportRow(label: type.name, value: "满分 \(maxScore.clean)，均分 \(averageScore.clean)，得分率 \(String(format: "%.2f%%", typeValues[index].1))")
                    },
                    chartSeries: [scoreSeries(title: "题型平均得分率", values: typeValues, maxValue: 100, unit: "%")],
                    normalDistribution: nil
                ))

            case .question:
                let items = questionScores.enumerated().map { index, question -> (String, Double, StatisticsReportRow) in
                    let averageScore = average(valid.map { index < $0.scores.count ? scoreValue($0.scores[index]) : 0 })
                    let rate = question.maxScore > 0 ? averageScore / question.maxScore * 100 : 0
                    return (question.qid, rate, StatisticsReportRow(label: question.qid, value: "满分 \(question.maxScore.clean)，均分 \(averageScore.clean)，得分率 \(String(format: "%.2f%%", rate))"))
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
                    groups: knowledge,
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
                StatisticsReportRow(label: group.name, value: "\(group.questionIds)　得分率 \(String(format: "%.2f%%", rate))")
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

    func renderFormalStatisticsReport(pages: [StatisticsReportPage], partialCount: Int = 0) throws -> Data {
        let document = PDFDocument()
        let note = partialCount > 0 ? "预览（另有 \(partialCount) 人待核对）    " : ""
        let courseLine = note + "课程：\(courseField.stringValue)    班级：\(classField.stringValue)    学期：\(termField.stringValue)"
        for (index, page) in pages.enumerated() {
            let reportPage = StatisticsReportPageView(page: page, courseLine: courseLine, pageNumber: index + 1)
            let pageData = reportPage.dataWithPDF(inside: reportPage.bounds)
            guard let renderedPage = PDFDocument(data: pageData)?.page(at: 0) else {
                throw generationError("正式统计报告第 \(index + 1) 页绘制失败。")
            }
            document.insert(renderedPage, at: document.pageCount)
        }
        guard !pages.isEmpty, document.pageCount == pages.count, let data = document.dataRepresentation() else {
            throw generationError("统计报告生成失败。")
        }
        return data
    }

    func writeStatisticsPreview(to destination: URL) throws {
        guard tabs.selectedTabViewItem?.view === statisticsRoot, let data = statisticsData,
              statisticsPDF.document != nil else { throw generationError("请先核对当前科目的完整预览。") }
        try data.write(to: destination, options: .atomic)
    }

    @objc func savePDFPreview() {
        guard statisticsData != nil else { return }
        let panel = NSSavePanel()
        panel.title = "保存成绩统计报告"
        if #available(macOS 11.0, *) { panel.allowedContentTypes = [.pdf] }
        else { panel.allowedFileTypes = ["pdf"] }
        panel.nameFieldStringValue = "\(outputBaseName)_\(enrollmentFilter.titleOfSelectedItem ?? "不含重修")_成绩统计报告.pdf"
        if !outputField.stringValue.isEmpty { panel.directoryURL = URL(fileURLWithPath: outputField.stringValue, isDirectory: true) }
        guard panel.runModal() == .OK, let destination = panel.url else { return }
        do {
            try writeStatisticsPreview(to: destination)
            NSWorkspace.shared.activateFileViewerSelecting([destination])
        } catch { showAlert("PDF 未保存", error.localizedDescription) }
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
        let fields = [("assessment_date", "考评日期"), ("teacher", "任课教师"), ("loss_analysis", "失分原因"), ("reflection", "教学反思"), ("improvement", "改进措施"), ("follow_up", "后续检验"), ("review", "教师复核意见")]
        let missing = fields.filter { (reportInfo()[$0.0] ?? "").trimmingCharacters(in: .whitespacesAndNewlines).isEmpty }.map { $0.1 }
        let notice = NSTextField(wrappingLabelWithString: missing.isEmpty ? "报告信息已填写，请核对内容和分页。" : "待填写草稿  " + missing.joined(separator: "、") + "。请在 App 中补充后重新生成。")
        notice.font = NSFont.systemFont(ofSize: 12)
        let content = NSView(frame: previewView.frame)
        notice.translatesAutoresizingMaskIntoConstraints = false
        previewView.translatesAutoresizingMaskIntoConstraints = false
        content.addSubview(notice)
        content.addSubview(previewView)
        NSLayoutConstraint.activate([
            notice.topAnchor.constraint(equalTo: content.topAnchor, constant: 10),
            notice.leadingAnchor.constraint(equalTo: content.leadingAnchor, constant: 14),
            notice.trailingAnchor.constraint(equalTo: content.trailingAnchor, constant: -14),
            previewView.topAnchor.constraint(equalTo: notice.bottomAnchor, constant: 8),
            previewView.leadingAnchor.constraint(equalTo: content.leadingAnchor),
            previewView.trailingAnchor.constraint(equalTo: content.trailingAnchor),
            previewView.bottomAnchor.constraint(equalTo: content.bottomAnchor)
        ])
        previewWindow.contentView = content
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
                showAlert("Excel 成绩统计报告生成成功", "Excel 文件：\n\(xlsx)")
                NSWorkspace.shared.activateFileViewerSelecting([URL(fileURLWithPath: xlsx)])
            } else {
                showAlert("Word 课程目标达成度分析报告生成成功", "Word 报告：\n\(docx)")
                NSWorkspace.shared.activateFileViewerSelecting([URL(fileURLWithPath: docx)])
            }
        } catch {
            showAlert("生成失败", "\(error)")
        }
    }

    func runBackendGeneration(overrides: [String: Any] = [:]) throws -> [String: Any] {
        try validateReportInfo(requireThreshold: overrides["report_output_path"] != nil)
        var config = outputConfig(includeBlankStudents: overrides["report_output_path"] != nil || overrides["score_output_path"] != nil)
        if overrides["report_output_path"] != nil {config["enrollment_scope"]="regular"}
        config["skip_word_report"] = true
        config.merge(overrides) { _, new in new }
        let tempDir = URL(fileURLWithPath: NSTemporaryDirectory())
        let configURL = tempDir.appendingPathComponent("grade_config_\(UUID().uuidString).json")
        defer { try? FileManager.default.removeItem(at: configURL) }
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
        let output = String(data: pipe.fileHandleForReading.readDataToEndOfFile(), encoding: .utf8) ?? ""
        process.waitUntilExit()
        if process.terminationStatus != 0,
           let payload = try? JSONSerialization.jsonObject(with: Data(output.utf8)) as? [String: Any],
           let error = payload["error"] as? String, let message = error.split(separator: "\n").last {
            throw generationError(String(message).replacingOccurrences(of: "ValueError: ", with: ""))
        }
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
        let output = String(data: pipe.fileHandleForReading.readDataToEndOfFile(), encoding: .utf8) ?? ""
        process.waitUntilExit()
        if process.terminationStatus != 0,
           let payload = try? JSONSerialization.jsonObject(with: Data(output.utf8)) as? [String: Any],
           let error = payload["error"] as? String, let message = error.split(separator: "\n").last {
            throw generationError(String(message).replacingOccurrences(of: "ValueError: ", with: ""))
        }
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
            "report_info": reportInfo(),
            "class_name": classField.stringValue,
            "term": termField.stringValue,
            "student_count": Int(studentCountField.stringValue) ?? students.count,
            "usual_weight": Double(usualWeightField.stringValue.trimmingCharacters(in: .whitespacesAndNewlines)) ?? 0.3,
            "final_weight": Double(finalWeightField.stringValue.trimmingCharacters(in: .whitespacesAndNewlines)) ?? 0.7,
            "output_dir": outputField.stringValue,
            "enrollment_scope": enrollmentScope,
            "score_entry_scale": scoreEntryScale.rawValue,
            "statistics_sections": StatisticsReportSection.allCases.filter { selectedStatisticsSections.contains($0) }.map(\.rawValue),
            "question_type_edits": typeEdits,
            "question_types": questionTypes.map { ["name": $0.name, "count": $0.count, "points": $0.points] },
            "knowledge_points": knowledgeItems.map { ["name": $0.name, "question_ids": $0.questionIds] },
            "target_points": targetItems.map { ["name": $0.name, "question_ids": $0.questionIds] },
            "students": groupRows(savedStudents)
        ]
    }

    func saveBeforeClosing() {
        window?.makeFirstResponder(nil)
        saveAutosavedDraft()
        documentPreviewWindow?.close()
        for url in reportTemporaryURLs { try? FileManager.default.removeItem(at: url) }
        reportTemporaryURLs.removeAll()
    }

    func showAlert(_ title: String, _ message: String) {
        let alert = NSAlert()
        alert.messageText = title
        alert.informativeText = message
        alert.addButton(withTitle: "确定")
        alert.runModal()
    }
}

extension MainWindowController: NSTextFieldDelegate, NSTextViewDelegate {}

extension Double {
    var clean: String {
        if !isFinite { return "" }
        if abs(self - rounded()) < 0.000001, let integer = Int(exactly: rounded()) { return "\(integer)" }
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
          ScoreEntryScale.enlarged.inputFontSize > ScoreEntryScale.standard.inputFontSize else {
        print("navigation-test: score entry scale configuration is invalid")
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
    let statisticsPages = controller.statisticsReportPages(for: [.overview, .distribution, .gender], students: controller.students)
    guard statisticsPages.count == 3,
          statisticsPages.map(\.section) == [.overview, .distribution, .gender] else {
        print("navigation-test: selected statistics report pages are invalid")
        return 1
    }
    let temporaryStatisticsPDF = URL(fileURLWithPath: NSTemporaryDirectory()).appendingPathComponent("statistics-report-\(UUID().uuidString).pdf")
    defer { try? FileManager.default.removeItem(at: temporaryStatisticsPDF) }
    do {
        try controller.renderFormalStatisticsReport(pages: statisticsPages).write(to: temporaryStatisticsPDF)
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
