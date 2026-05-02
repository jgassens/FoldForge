import Foundation

struct ModuleID: Hashable, Identifiable, RawRepresentable {
    let rawValue: String

    init(rawValue: String) {
        self.rawValue = rawValue
    }

    var id: String { rawValue }
}

extension ModuleID {
    static let plainEnglishFoldSpec = ModuleID(rawValue: "plain_english_foldspec")
    static let localAF3 = ModuleID(rawValue: "local_af3")
    static let alphaFoldServer = ModuleID(rawValue: "alphafold_server")
    static let g2Hpc = ModuleID(rawValue: "g2_hpc")
}

struct ModuleStepID: Hashable, Identifiable, RawRepresentable {
    let rawValue: String

    init(rawValue: String) {
        self.rawValue = rawValue
    }

    var id: String { rawValue }
}

extension ModuleStepID {
    static let buildDescribe = ModuleStepID(rawValue: "build-describe")
    static let buildSearchSequences = ModuleStepID(rawValue: "build-search")
    static let buildChooseSequences = ModuleStepID(rawValue: "build-choose-sequences")
    static let buildConfigureFoldSpec = ModuleStepID(rawValue: "build-configure")
    static let buildFoldSpec = ModuleStepID(rawValue: "build-foldspec")
    static let buildNextActions = ModuleStepID(rawValue: "build-next-actions")

    static let af3ChooseFoldSpec = ModuleStepID(rawValue: "af3-choose-foldspec")
    static let af3ValidateFoldSpec = ModuleStepID(rawValue: "af3-validate")
    static let af3ExportJson = ModuleStepID(rawValue: "af3-export")
    static let af3PrepareDryRun = ModuleStepID(rawValue: "af3-dry-run")
    static let af3Summarize = ModuleStepID(rawValue: "af3-summary")

    static let serverChooseFoldSpec = ModuleStepID(rawValue: "server-choose-foldspec")
    static let serverValidateFoldSpec = ModuleStepID(rawValue: "server-validate")
    static let serverExportUploadJson = ModuleStepID(rawValue: "server-export")
    static let serverPrepareUpload = ModuleStepID(rawValue: "server-upload")
    static let serverManualSubmit = ModuleStepID(rawValue: "server-manual-submit")

    static let g2ChooseFoldSpec = ModuleStepID(rawValue: "g2-choose-foldspec")
    static let g2ValidateFoldSpec = ModuleStepID(rawValue: "g2-validate")
    static let g2PrepareBundle = ModuleStepID(rawValue: "g2-prepare")
    static let g2Connect = ModuleStepID(rawValue: "g2-connect")
    static let g2Doctor = ModuleStepID(rawValue: "g2-doctor")
    static let g2ReviewBundle = ModuleStepID(rawValue: "g2-review")
    static let g2Submit = ModuleStepID(rawValue: "g2-submit")
    static let g2Status = ModuleStepID(rawValue: "g2-status")
    static let g2Fetch = ModuleStepID(rawValue: "g2-fetch")
    static let g2Summarize = ModuleStepID(rawValue: "g2-summary")
}

enum ModuleStepExecution: Equatable {
    case runnable
    case interactiveTerminal
    case manual
    case instruction
}

struct ModuleStepDescriptor: Identifiable, Hashable {
    var id: ModuleStepID
    var title: String
    var subtitle: String
    var systemImage: String
    var explanation: String
    var checklist: [String]
    var outputPlaceholder: String
    var runButtonTitle: String?
    var supportsOverwrite: Bool
    var execution: ModuleStepExecution

    var showsCommand: Bool {
        runButtonTitle != nil
    }
}

struct ModuleDescriptor: Identifiable, Hashable {
    var id: ModuleID
    var title: String
    var subtitle: String
    var systemImage: String
    var steps: [ModuleStepDescriptor]
}

struct ModuleAction: Equatable {
    var command: CLICommand
}

struct ModuleRunResult: Equatable {
    var action: ModuleAction
    var result: CommandResult
}

@MainActor
protocol ModuleController {
    var descriptor: ModuleDescriptor { get }

    func visibleSteps(context: WorkbenchModel) -> [ModuleStepDescriptor]
    func isStepAvailable(_ step: ModuleStepID, context: WorkbenchModel) -> Bool
    func prerequisiteStep(for step: ModuleStepID, context: WorkbenchModel) -> ModuleStepID?
    func prerequisiteMessage(for step: ModuleStepID, context: WorkbenchModel) -> String
    func isStepComplete(_ step: ModuleStepID, context: WorkbenchModel) -> Bool
    func command(for step: ModuleStepID, context: WorkbenchModel) throws -> CLICommand
    func prepareToRun(_ step: ModuleStepID, context: WorkbenchModel) throws
    func handleResult(_ runResult: ModuleRunResult, step: ModuleStepID, context: WorkbenchModel) async throws
    func preferredStepAfterFoldSpecSelection(context: WorkbenchModel) -> ModuleStepID?
    func preferredStepAfterRunDirectorySelection(context: WorkbenchModel) -> ModuleStepID?
}

extension ModuleController {
    func visibleSteps(context: WorkbenchModel) -> [ModuleStepDescriptor] {
        descriptor.steps
    }

    func prepareToRun(_ step: ModuleStepID, context: WorkbenchModel) throws {}

    func handleResult(
        _ runResult: ModuleRunResult,
        step: ModuleStepID,
        context: WorkbenchModel
    ) async throws {}

    func preferredStepAfterFoldSpecSelection(context: WorkbenchModel) -> ModuleStepID? {
        nil
    }

    func preferredStepAfterRunDirectorySelection(context: WorkbenchModel) -> ModuleStepID? {
        nil
    }

    func descriptor(for step: ModuleStepID) -> ModuleStepDescriptor? {
        descriptor.steps.first { $0.id == step }
    }
}

@MainActor
final class ModuleCatalog {
    static let builtIn = ModuleCatalog(controllers: [
        PlainEnglishFoldSpecModule(),
        LocalAF3Module(),
        AlphaFoldServerModule(),
        G2HpcModule(),
    ])

    let controllers: [any ModuleController]

    init(controllers: [any ModuleController]) {
        self.controllers = controllers
    }

    var modules: [ModuleDescriptor] {
        controllers.map(\.descriptor)
    }

    func controller(for moduleID: ModuleID) -> (any ModuleController)? {
        controllers.first { $0.descriptor.id == moduleID }
    }

    func descriptor(for moduleID: ModuleID) -> ModuleDescriptor? {
        controller(for: moduleID)?.descriptor
    }

    func stepDescriptor(for stepID: ModuleStepID, in moduleID: ModuleID) -> ModuleStepDescriptor? {
        controller(for: moduleID)?.descriptor.steps.first { $0.id == stepID }
    }
}
