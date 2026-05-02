import AppKit
import Foundation
import UniformTypeIdentifiers

typealias SaveFoldSpecPathProvider = @MainActor (String, URL) -> String?
typealias BrowserURLOpener = @MainActor (URL) -> Bool

@MainActor
final class WorkbenchModel: ObservableObject {
    @Published var foldSpecPath = ""
    @Published var runDirectoryPath = ""
    @Published var buildRequest = ""
    @Published var inlineSequence = ""
    @Published var buildOutputPath = foldSpecFilenameSuffix
    @Published var assemblyChoice: AssemblyLayoutChoice = .auto
    @Published var linkerChoice: LinkerConstructionChoice = .defaultGGGGSx3
    @Published var customLinker = "GGGGSx3"
    @Published var sequenceSearchGroups: [SequenceSearchGroup] = []
    @Published var selectedCandidateKeysByTerm: [String: String] = [:]
    @Published var resolvedCandidatesPath = ""
    @Published var alphaFoldServerUploadPath = ""
    @Published var hpcProfileName = "ganymede2"
    @Published var hpcSshUser = ""
    @Published var hpcSshHost = "ganymede2.utdallas.edu"
    @Published var hpcBundlePath = ""
    @Published var hpcPlanPath = ""
    @Published var hpcSubmissionPath = ""
    @Published var hpcFetchPath = ""
    @Published var selectedModuleID: ModuleID? {
        didSet {
            if let selectedModuleID {
                let steps = visibleSteps(for: selectedModuleID)
                if oldValue != selectedModuleID {
                    selectedStepID = steps.first?.id
                } else if let selectedStepID, steps.contains(where: { $0.id == selectedStepID }) {
                    return
                } else {
                    selectedStepID = steps.first?.id
                }
            } else {
                selectedStepID = nil
            }
        }
    }
    @Published var selectedStepID: ModuleStepID?
    @Published var overwriteGeneratedFiles = false
    @Published var output = "Run a workflow step to see command output here."
    @Published var lastResultStepID: ModuleStepID?
    @Published var status = "Ready"
    @Published var isRunning = false

    let moduleCatalog: ModuleCatalog

    private let cli: FoldForgeCLI
    private let saveFoldSpecPath: SaveFoldSpecPathProvider
    private let browserOpener: BrowserURLOpener

    init(
        cli: FoldForgeCLI,
        moduleCatalog: ModuleCatalog = .builtIn,
        saveFoldSpecPath: @escaping SaveFoldSpecPathProvider = WorkbenchModel.promptForFoldSpecSavePath,
        browserOpener: @escaping BrowserURLOpener = WorkbenchModel.openURLInDefaultBrowser
    ) {
        self.cli = cli
        self.moduleCatalog = moduleCatalog
        self.saveFoldSpecPath = saveFoldSpecPath
        self.browserOpener = browserOpener
    }

    var repoRoot: URL {
        cli.repoRoot
    }

    var modules: [ModuleDescriptor] {
        moduleCatalog.modules
    }

    var selectedModule: ModuleDescriptor? {
        guard let selectedModuleID else {
            return nil
        }
        return moduleCatalog.descriptor(for: selectedModuleID)
    }

    var selectedStep: ModuleStepDescriptor? {
        guard let selectedModuleID, let selectedStepID else {
            return nil
        }
        return moduleCatalog.stepDescriptor(for: selectedStepID, in: selectedModuleID)
    }

    var selectedController: (any ModuleController)? {
        guard let selectedModuleID else {
            return nil
        }
        return moduleCatalog.controller(for: selectedModuleID)
    }

    var commandPreview: String {
        guard let selectedStepID,
              let controller = selectedController,
              selectedStep?.showsCommand == true
        else {
            return ""
        }
        do {
            return try controller.command(for: selectedStepID, context: self).displayText
        } catch {
            return error.localizedDescription
        }
    }

    var visibleOutput: String {
        guard let selectedStep else {
            return "Choose a module from the left menu to begin."
        }
        if lastResultStepID == selectedStep.id {
            return output
        }
        return selectedStep.outputPlaceholder
    }

    var hasBuildRequest: Bool {
        !buildRequest.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
    }

    var hasInlineSequence: Bool {
        !inlineSequence.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
    }

    var hasFoldSpecSelection: Bool {
        !foldSpecPath.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
    }

    var hasRunDirectorySelection: Bool {
        !runDirectoryPath.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
    }

    var hasAlphaFoldServerUpload: Bool {
        !alphaFoldServerUploadPath.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
            || lastResultStepID == .serverExportUploadJson
            || lastResultStepID == .serverPrepareUpload
    }

    var hasG2PlanSelection: Bool {
        !hpcPlanPath.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
            || lastResultStepID == .g2PrepareBundle
            || canSubmitG2
    }

    var hasG2SubmissionSelection: Bool {
        !hpcSubmissionPath.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
            || lastResultStepID == .g2Submit
    }

    var hasG2FetchSelection: Bool {
        !hpcFetchPath.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
            || lastResultStepID == .g2Fetch
    }

    var hasCompleteSequenceSelection: Bool {
        !sequenceSearchGroups.isEmpty
            && sequenceSearchGroups.allSatisfy { group in
                !group.candidates.isEmpty && selectedCandidateKeysByTerm[group.term] != nil
            }
    }

    var selectedCandidateCount: Int {
        selectedCandidateSelections().count
    }

    var buildOutputStem: String {
        get {
            foldSpecNameStem(from: buildOutputPath)
        }
        set {
            buildOutputPath = foldSpecPathReplacingStem(newValue, in: buildOutputPath)
        }
    }

    var hasRequiredFoldSpecName: Bool {
        foldSpecPathHasRequiredStem(buildOutputPath)
    }

    var canBuildFoldSpec: Bool {
        hasBuildRequest
            && hasRequiredFoldSpecName
            && (hasInlineSequence || hasCompleteSequenceSelection)
    }

    var canBuildFoldSpecFromCandidates: Bool {
        hasBuildRequest
            && hasRequiredFoldSpecName
            && hasCompleteSequenceSelection
    }

    var currentG2BundlePath: String {
        let trimmed = hpcBundlePath.trimmingCharacters(in: .whitespacesAndNewlines)
        if !trimmed.isEmpty {
            return trimmed
        }
        guard hasFoldSpecSelection else {
            return ""
        }
        return defaultG2BundlePath(for: foldSpecPath, relativeTo: cli.repoRoot)
    }

    var currentG2PlanPath: String {
        let trimmed = hpcPlanPath.trimmingCharacters(in: .whitespacesAndNewlines)
        if !trimmed.isEmpty {
            return trimmed
        }
        guard hasFoldSpecSelection else {
            return ""
        }
        return defaultG2PlanPath(for: foldSpecPath, relativeTo: cli.repoRoot)
    }

    var currentG2SubmissionPath: String {
        let trimmed = hpcSubmissionPath.trimmingCharacters(in: .whitespacesAndNewlines)
        if !trimmed.isEmpty {
            return trimmed
        }
        guard hasFoldSpecSelection else {
            return ""
        }
        return defaultG2SubmissionPath(for: foldSpecPath, relativeTo: cli.repoRoot)
    }

    var canSubmitG2: Bool {
        let plan = currentG2PlanPath
        guard !plan.isEmpty, FileManager.default.fileExists(atPath: plan) else {
            return false
        }
        let manifest = URL(fileURLWithPath: plan).deletingLastPathComponent()
            .appendingPathComponent("manifest.sha256")
            .path
        return FileManager.default.fileExists(atPath: manifest)
            && lastResultStepID == .g2Doctor
            && status == "Completed"
    }

    var resolvedCandidateSelectionPathForPreview: String {
        guard hasCompleteSequenceSelection, !hasInlineSequence else {
            return ""
        }
        return defaultResolvedCandidatesScratchPath(for: buildOutputPath)
    }

    func selectModule(_ moduleID: ModuleID) {
        selectedModuleID = moduleID
    }

    func visibleSteps(for moduleID: ModuleID) -> [ModuleStepDescriptor] {
        guard let controller = moduleCatalog.controller(for: moduleID) else {
            return []
        }
        return controller.visibleSteps(context: self)
    }

    func isStepContentAvailable(_ stepID: ModuleStepID, in moduleID: ModuleID) -> Bool {
        guard let controller = moduleCatalog.controller(for: moduleID),
              controller.descriptor.steps.contains(where: { $0.id == stepID })
        else {
            return false
        }
        return controller.isStepAvailable(stepID, context: self)
    }

    func isStepComplete(_ stepID: ModuleStepID, in moduleID: ModuleID) -> Bool {
        guard let controller = moduleCatalog.controller(for: moduleID),
              controller.descriptor.steps.contains(where: { $0.id == stepID })
        else {
            return false
        }
        return controller.isStepComplete(stepID, context: self)
    }

    func prerequisiteStep(for stepID: ModuleStepID, in moduleID: ModuleID) -> ModuleStepID? {
        guard let controller = moduleCatalog.controller(for: moduleID) else {
            return nil
        }
        return controller.prerequisiteStep(for: stepID, context: self)
    }

    func prerequisiteMessage(for stepID: ModuleStepID, in moduleID: ModuleID) -> String {
        guard let controller = moduleCatalog.controller(for: moduleID) else {
            return "Choose a module first."
        }
        return controller.prerequisiteMessage(for: stepID, context: self)
    }

    func stepDescriptor(_ stepID: ModuleStepID, in moduleID: ModuleID) -> ModuleStepDescriptor? {
        moduleCatalog.stepDescriptor(for: stepID, in: moduleID)
    }

    func moduleDescriptor(_ moduleID: ModuleID) -> ModuleDescriptor? {
        moduleCatalog.descriptor(for: moduleID)
    }

    func chooseFoldSpec() {
        let panel = NSOpenPanel()
        panel.title = "Choose FoldSpec"
        panel.canChooseDirectories = false
        panel.canChooseFiles = true
        panel.allowsMultipleSelection = false
        panel.allowedContentTypes = [.yaml, .json]
        if panel.runModal() == .OK, let url = panel.url {
            let moduleID = selectedModuleID ?? .localAF3
            selectedModuleID = moduleID
            foldSpecPath = url.path
            selectedStepID = moduleCatalog.controller(for: moduleID)?
                .preferredStepAfterFoldSpecSelection(context: self)
                ?? visibleSteps(for: moduleID).first?.id
        }
    }

    func chooseRunDirectory() {
        let panel = NSOpenPanel()
        panel.title = "Choose AlphaFold 3 Output Directory"
        panel.canChooseDirectories = true
        panel.canChooseFiles = false
        panel.allowsMultipleSelection = false
        if panel.runModal() == .OK, let url = panel.url {
            runDirectoryPath = url.path
            selectedModuleID = .localAF3
            selectedStepID = moduleCatalog.controller(for: .localAF3)?
                .preferredStepAfterRunDirectorySelection(context: self)
                ?? .af3Summarize
        }
    }

    func runSelectedStep() async {
        do {
            guard let selectedStepID, let selectedStep, let controller = selectedController else {
                throw WorkflowInputError.missingWorkflow
            }
            try controller.prepareToRun(selectedStepID, context: self)
            let command = try controller.command(for: selectedStepID, context: self)
            let action = ModuleAction(command: command)
            output = selectedStep.execution == .interactiveTerminal
                ? "Opening Terminal for \(command.displayText)..."
                : "Running \(command.displayText)..."
            lastResultStepID = selectedStepID
            status = "Running"
            isRunning = true
            let result: CommandResult
            if selectedStep.execution == .interactiveTerminal {
                result = await cli.openInteractiveTerminal(arguments: command.arguments)
            } else {
                result = await cli.run(arguments: command.arguments)
            }
            isRunning = false
            status = result.succeeded ? "Completed" : "Failed with exit code \(result.exitCode)"
            output = result.combinedOutput
            if result.succeeded {
                let runResult = ModuleRunResult(action: action, result: result)
                try await controller.handleResult(runResult, step: selectedStepID, context: self)
            }
        } catch {
            isRunning = false
            status = "Needs input"
            lastResultStepID = selectedStepID
            output = error.localizedDescription
        }
    }

    func selectCandidate(term: String, index: Int, candidate: SequenceCandidate) {
        selectedCandidateKeysByTerm[term] = candidateKey(term: term, index: index, candidate: candidate)
    }

    func isCandidateSelected(term: String, index: Int, candidate: SequenceCandidate) -> Bool {
        selectedCandidateKeysByTerm[term] == candidateKey(
            term: term,
            index: index,
            candidate: candidate
        )
    }

    func openAlphaFoldServer() {
        if let url = URL(string: "https://alphafoldserver.com/") {
            _ = browserOpener(url)
        }
    }

    func continueBuildInModule(_ moduleID: ModuleID) {
        guard moduleID != .plainEnglishFoldSpec else {
            selectedModuleID = .plainEnglishFoldSpec
            selectedStepID = .buildNextActions
            return
        }
        selectedModuleID = moduleID
        if hasFoldSpecSelection,
           let preferred = moduleCatalog.controller(for: moduleID)?
            .preferredStepAfterFoldSpecSelection(context: self)
        {
            selectedStepID = preferred
        } else {
            selectedStepID = visibleSteps(for: moduleID).first?.id
        }
    }

    func prepareAlphaFoldServerHandoffFromBuild() async {
        do {
            let source = try requiredBuiltFoldSpec()
            let uploadPath = defaultAlphaFoldServerOutputPath(for: source)
            let exportCommand = CLICommand(arguments: [
                "server",
                source,
                "--out",
                uploadPath,
                "--force",
            ])
            output = "Preparing AlphaFold Server Upload JSON with \(exportCommand.displayText)..."
            selectedModuleID = .plainEnglishFoldSpec
            selectedStepID = .buildNextActions
            lastResultStepID = .buildNextActions
            status = "Running"
            isRunning = true

            let exportResult = await cli.run(arguments: exportCommand.arguments)
            isRunning = false
            if !exportResult.succeeded {
                status = "Failed with exit code \(exportResult.exitCode)"
                output = [
                    exportResult.combinedOutput,
                    "The FoldSpec is still saved at \(source), but AlphaFold Server Upload JSON export failed.",
                ].joined(separator: "\n\n")
                return
            }

            alphaFoldServerUploadPath = uploadPath
            status = "Completed"
            output = [
                exportResult.combinedOutput.trimmingCharacters(in: .whitespacesAndNewlines),
                "Upload JSON: \(uploadPath)",
                "AlphaFold Server opened in your default browser. Choose Upload JSON, select this .afserver.json file, review the draft, and submit manually.",
            ].filter { !$0.isEmpty }.joined(separator: "\n\n")
            openAlphaFoldServer()
        } catch {
            isRunning = false
            status = "Needs input"
            selectedModuleID = .plainEnglishFoldSpec
            selectedStepID = .buildNextActions
            lastResultStepID = .buildNextActions
            output = error.localizedDescription
        }
    }

    func buildFoldSpecFromCurrentSelection() async {
        selectedModuleID = .plainEnglishFoldSpec
        selectedStepID = .buildFoldSpec
        await runSelectedStep()
    }

    func fillDefaultG2Paths() {
        guard hasFoldSpecSelection else {
            return
        }
        if hpcBundlePath.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty {
            hpcBundlePath = defaultG2BundlePath(for: foldSpecPath, relativeTo: cli.repoRoot)
        }
        if hpcPlanPath.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty {
            hpcPlanPath = defaultG2PlanPath(for: foldSpecPath, relativeTo: cli.repoRoot)
        }
        if hpcSubmissionPath.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty {
            hpcSubmissionPath = defaultG2SubmissionPath(for: foldSpecPath, relativeTo: cli.repoRoot)
        }
        if hpcFetchPath.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty {
            hpcFetchPath = defaultG2FetchPath(for: foldSpecPath, relativeTo: cli.repoRoot)
        }
    }

    func resolvedCandidateSelectionPath() throws -> String {
        guard !hasInlineSequence else {
            return ""
        }
        guard hasCompleteSequenceSelection else {
            throw WorkflowInputError.missingResolvedCandidates
        }
        return try writeSelectedCandidatesFile()
    }

    func chooseBuildOutputPath() throws {
        let suggestedPath = buildOutputPath.trimmingCharacters(in: .whitespacesAndNewlines)
        let normalizedSuggestion = suggestedPath.isEmpty ? foldSpecFilenameSuffix : suggestedPath
        guard foldSpecPathHasRequiredStem(normalizedSuggestion) else {
            throw WorkflowInputError.missingFoldSpecNameStem
        }
        guard let selectedPath = saveFoldSpecPath(normalizedSuggestion, cli.repoRoot) else {
            throw WorkflowInputError.missingBuildOutputPath
        }
        let resolvedPath = resolvedWorkflowPath(for: selectedPath, relativeTo: cli.repoRoot)
        guard foldSpecPathHasRequiredStem(resolvedPath) else {
            throw WorkflowInputError.missingFoldSpecNameStem
        }
        buildOutputPath = resolvedPath
    }

    func updateSequenceSearch(from stdout: String) throws {
        guard let data = stdout.data(using: .utf8) else {
            throw WorkflowInputError.missingResolvedCandidates
        }
        let payload = try JSONDecoder().decode(SequenceSearchPayload.self, from: data)
        sequenceSearchGroups = payload.searches
        selectedCandidateKeysByTerm = [:]
        output = sequenceSearchSummary(for: payload)
        lastResultStepID = .buildSearchSequences
    }

    func handleSuccessfulBuild(resultOutput: String) async {
        let savedPath = buildOutputPath
        foldSpecPath = savedPath
        alphaFoldServerUploadPath = ""
        output = [
            resultOutput.trimmingCharacters(in: .whitespacesAndNewlines),
            "Saved FoldSpec: \(savedPath)",
            "Build complete. Choose a next action below.",
        ].filter { !$0.isEmpty }.joined(separator: "\n\n")
        status = "Completed"
        lastResultStepID = .buildFoldSpec
        selectedModuleID = .plainEnglishFoldSpec
        selectedStepID = .buildNextActions
    }

    private func sequenceSearchSummary(for payload: SequenceSearchPayload) -> String {
        var lines = ["Resolved search terms for: \(payload.query)"]
        for group in payload.searches {
            lines.append("\n\(group.term): \(group.candidates.count) candidate(s)")
            for warning in group.warnings {
                lines.append("warning: \(warning)")
            }
        }
        lines.append("\nSelect one candidate under each search term before configuring the FoldSpec.")
        return lines.joined(separator: "\n")
    }

    private func writeSelectedCandidatesFile() throws -> String {
        let selections = selectedCandidateSelections()
        guard hasCompleteSequenceSelection, !selections.isEmpty else {
            throw WorkflowInputError.missingResolvedCandidates
        }
        let path = defaultResolvedCandidatesScratchPath(for: buildOutputPath)
        let url = URL(fileURLWithPath: path)
        try FileManager.default.createDirectory(
            at: url.deletingLastPathComponent(),
            withIntermediateDirectories: true
        )
        let encoder = JSONEncoder()
        encoder.outputFormatting = [.prettyPrinted, .sortedKeys]
        let data = try encoder.encode(SequenceCandidateSelectionPayload(candidates: selections))
        try data.write(to: url)
        self.resolvedCandidatesPath = path
        return path
    }

    private func requiredBuiltFoldSpec() throws -> String {
        let source = foldSpecPath.trimmingCharacters(in: .whitespacesAndNewlines)
        if source.isEmpty {
            throw WorkflowInputError.missingFoldSpec
        }
        return source
    }

    private func selectedCandidateSelections() -> [SequenceCandidateSelection] {
        sequenceSearchGroups.compactMap { group in
            guard let candidate = selectedCandidate(for: group) else {
                return nil
            }
            return SequenceCandidateSelection(query: group.term, candidate: candidate)
        }
    }

    private func selectedCandidate(for group: SequenceSearchGroup) -> SequenceCandidate? {
        guard let selectedKey = selectedCandidateKeysByTerm[group.term] else {
            return nil
        }
        for (index, candidate) in group.candidates.enumerated() {
            if selectedKey == candidateKey(term: group.term, index: index, candidate: candidate) {
                return candidate
            }
        }
        return nil
    }

    private func candidateKey(
        term: String,
        index: Int,
        candidate: SequenceCandidate
    ) -> String {
        "\(term)::\(index)::\(candidate.source)::\(candidate.id)"
    }

    private static func promptForFoldSpecSavePath(suggestedPath: String, repoRoot: URL) -> String? {
        let panel = NSSavePanel()
        panel.title = "Save FoldSpec"
        panel.prompt = "Build"
        panel.allowedContentTypes = [.json]
        panel.canCreateDirectories = true
        panel.isExtensionHidden = false

        let suggestedURL = URL(fileURLWithPath: suggestedPath)
        panel.nameFieldStringValue = suggestedURL.lastPathComponent.isEmpty
            ? foldSpecFilenameSuffix
            : suggestedURL.lastPathComponent
        if suggestedPath.hasPrefix("/") {
            panel.directoryURL = suggestedURL.deletingLastPathComponent()
        } else {
            panel.directoryURL = defaultDownloadsDirectory()
        }

        guard panel.runModal() == .OK, let url = panel.url else {
            return nil
        }
        return url.path
    }

    private static func openURLInDefaultBrowser(_ url: URL) -> Bool {
        NSWorkspace.shared.open(url)
    }
}
