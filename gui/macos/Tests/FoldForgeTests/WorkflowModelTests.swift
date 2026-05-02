import XCTest
@testable import FoldForge

final class WorkflowModelTests: XCTestCase {
    @MainActor
    func testBuiltInModulesExposeStableSidebarOrder() {
        let model = WorkbenchModel(cli: FoldForgeCLI(repoRoot: URL(fileURLWithPath: "/tmp/foldforge-unused")))

        XCTAssertEqual(model.modules.map(\.id), [
            .plainEnglishFoldSpec,
            .localAF3,
            .alphaFoldServer,
            .g2Hpc,
        ])
        XCTAssertEqual(model.modules.map(\.title), [
            "Build from Plain English",
            "Submit to AF3",
            "Submit to AlphaFold Server",
            "Submit to G2",
        ])
    }

    @MainActor
    func testEachModuleOwnsOrderedSteps() {
        let model = WorkbenchModel(cli: FoldForgeCLI(repoRoot: URL(fileURLWithPath: "/tmp/foldforge-unused")))

        XCTAssertEqual(model.visibleSteps(for: .g2Hpc).map(\.title), [
            "Choose FoldSpec",
            "Validate",
            "Prepare Bundle",
            "Connect to Ganymede2",
            "Doctor",
            "Review Bundle",
            "Submit",
            "Status",
            "Fetch",
            "Summarize Results",
        ])
        XCTAssertEqual(model.visibleSteps(for: .localAF3).map(\.title), [
            "Choose FoldSpec",
            "Validate",
            "Export AF3 JSON",
            "Prepare Dry Run",
            "Summarize Results",
        ])
        XCTAssertEqual(model.visibleSteps(for: .alphaFoldServer).map(\.title), [
            "Choose FoldSpec",
            "Validate",
            "Export Upload JSON",
            "Prepare Upload",
            "Submit Manually",
        ])
        XCTAssertEqual(model.visibleSteps(for: .plainEnglishFoldSpec).map(\.title), [
            "Describe",
            "Search Sequences",
            "Pick Proteins",
            "Configure FoldSpec",
            "Build FoldSpec",
            "Next Steps",
        ])
    }

    @MainActor
    func testRunnableModuleStepsMapToCLICommandsAndManualStepsAreExplicit() throws {
        let model = configuredCommandModel()

        for controller in model.moduleCatalog.controllers {
            for step in controller.descriptor.steps {
                if step.showsCommand {
                    let command = try controller.command(for: step.id, context: model)
                    XCTAssertFalse(command.arguments.isEmpty, "\(controller.descriptor.title) \(step.title)")
                    XCTAssertTrue(command.displayText.hasPrefix("foldforge "))
                    XCTAssertTrue(step.execution == .runnable || step.execution == .interactiveTerminal)
                } else {
                    XCTAssertTrue(
                        step.execution == .manual || step.execution == .instruction,
                        "\(controller.descriptor.title) \(step.title) should mark non-command behavior"
                    )
                    XCTAssertThrowsError(try controller.command(for: step.id, context: model))
                }
            }
        }
    }

    @MainActor
    func testEveryModuleOwnsAvailabilityPrerequisiteAndCompletionBehavior() {
        let model = WorkbenchModel(cli: FoldForgeCLI(repoRoot: URL(fileURLWithPath: "/tmp/foldforge-unused")))

        for controller in model.moduleCatalog.controllers {
            for step in controller.descriptor.steps {
                _ = controller.isStepAvailable(step.id, context: model)
                _ = controller.prerequisiteStep(for: step.id, context: model)
                XCTAssertFalse(controller.prerequisiteMessage(for: step.id, context: model).isEmpty)
                _ = controller.isStepComplete(step.id, context: model)
            }
        }
    }

    @MainActor
    func testSelectionUsesModuleCatalogInsteadOfWorkflowEnums() {
        let model = WorkbenchModel(cli: FoldForgeCLI(repoRoot: URL(fileURLWithPath: "/tmp/foldforge-unused")))

        model.selectModule(.g2Hpc)

        XCTAssertEqual(model.selectedModuleID, .g2Hpc)
        XCTAssertEqual(model.selectedModule?.title, "Submit to G2")
        XCTAssertEqual(model.selectedStepID, .g2ChooseFoldSpec)
        XCTAssertEqual(model.selectedStep?.title, "Choose FoldSpec")
    }

    @MainActor
    func testPlainEnglishBuildProgressionAndPrerequisitesAreModuleOwned() {
        let candidate = makeSequenceCandidate()
        let model = WorkbenchModel(cli: FoldForgeCLI(repoRoot: URL(fileURLWithPath: "/tmp/foldforge-unused")))

        XCTAssertTrue(model.isStepContentAvailable(.buildDescribe, in: .plainEnglishFoldSpec))
        XCTAssertFalse(model.isStepContentAvailable(.buildSearchSequences, in: .plainEnglishFoldSpec))
        XCTAssertEqual(
            model.prerequisiteStep(for: .buildFoldSpec, in: .plainEnglishFoldSpec),
            .buildDescribe
        )

        model.buildRequest = "Esat-6 fusion to QB coat protein"
        XCTAssertTrue(model.isStepContentAvailable(.buildSearchSequences, in: .plainEnglishFoldSpec))
        XCTAssertEqual(
            model.prerequisiteStep(for: .buildFoldSpec, in: .plainEnglishFoldSpec),
            .buildSearchSequences
        )

        model.sequenceSearchGroups = [
            SequenceSearchGroup(term: "esat 6", warnings: [], candidates: [candidate])
        ]
        XCTAssertTrue(model.isStepContentAvailable(.buildChooseSequences, in: .plainEnglishFoldSpec))
        XCTAssertEqual(
            model.prerequisiteStep(for: .buildFoldSpec, in: .plainEnglishFoldSpec),
            .buildChooseSequences
        )

        model.selectCandidate(term: "esat 6", index: 0, candidate: candidate)
        XCTAssertTrue(model.isStepContentAvailable(.buildConfigureFoldSpec, in: .plainEnglishFoldSpec))
        XCTAssertEqual(
            model.prerequisiteStep(for: .buildFoldSpec, in: .plainEnglishFoldSpec),
            .buildConfigureFoldSpec
        )

        model.buildOutputPath = "esat6_qb.foldspec.json"
        XCTAssertTrue(model.isStepContentAvailable(.buildFoldSpec, in: .plainEnglishFoldSpec))
    }

    @MainActor
    func testAlphaFoldServerManualSubmitWaitsForUploadJsonPath() {
        let model = WorkbenchModel(cli: FoldForgeCLI(repoRoot: URL(fileURLWithPath: "/tmp/foldforge-unused")))

        XCTAssertTrue(model.isStepContentAvailable(.serverChooseFoldSpec, in: .alphaFoldServer))
        XCTAssertFalse(model.isStepContentAvailable(.serverValidateFoldSpec, in: .alphaFoldServer))
        XCTAssertFalse(model.isStepContentAvailable(.serverManualSubmit, in: .alphaFoldServer))

        model.foldSpecPath = "/tmp/example.foldspec.json"
        XCTAssertTrue(model.isStepContentAvailable(.serverValidateFoldSpec, in: .alphaFoldServer))
        XCTAssertTrue(model.isStepContentAvailable(.serverExportUploadJson, in: .alphaFoldServer))
        XCTAssertFalse(model.isStepContentAvailable(.serverManualSubmit, in: .alphaFoldServer))

        model.alphaFoldServerUploadPath = "/tmp/example.afserver.json"
        XCTAssertTrue(model.isStepContentAvailable(.serverManualSubmit, in: .alphaFoldServer))
    }

    @MainActor
    func testG2SubmitDisabledUntilPlanAndManifestExist() throws {
        let repoRoot = try makeFakeRepoRoot()
        defer {
            try? FileManager.default.removeItem(at: repoRoot)
        }
        let bundle = repoRoot.appendingPathComponent("runs/example/g2")
        try FileManager.default.createDirectory(at: bundle, withIntermediateDirectories: true)
        let plan = bundle.appendingPathComponent("slurm_plan.json")
        let manifest = bundle.appendingPathComponent("manifest.sha256")
        let model = WorkbenchModel(cli: FoldForgeCLI(repoRoot: repoRoot))
        model.foldSpecPath = repoRoot.appendingPathComponent("example.foldspec.json").path

        XCTAssertFalse(model.canSubmitG2)

        try "{}".write(to: plan, atomically: true, encoding: .utf8)
        XCTAssertFalse(model.canSubmitG2)

        try "abc  input.json\n".write(to: manifest, atomically: true, encoding: .utf8)
        XCTAssertFalse(model.canSubmitG2)

        model.lastResultStepID = .g2Doctor
        model.status = "Completed"
        XCTAssertTrue(model.canSubmitG2)
        XCTAssertTrue(model.isStepContentAvailable(.g2Submit, in: .g2Hpc))
    }

    @MainActor
    func testPlainEnglishBuildCanHandoffFoldSpecPathToPredictionModules() async throws {
        let repoRoot = try makeFakeRepoRoot()
        defer {
            try? FileManager.default.removeItem(at: repoRoot)
        }
        let savedPath = repoRoot.appendingPathComponent("saved.foldspec.json").path
        let model = WorkbenchModel(
            cli: FoldForgeCLI(repoRoot: repoRoot),
            saveFoldSpecPath: { _, _ in savedPath }
        )
        model.selectedModuleID = .plainEnglishFoldSpec
        model.selectedStepID = .buildFoldSpec
        model.buildRequest = "build a simple monomer"
        model.inlineSequence = "MKT"
        model.buildOutputPath = "saved.foldspec.json"

        await model.runSelectedStep()

        XCTAssertEqual(model.status, "Completed")
        XCTAssertEqual(model.foldSpecPath, savedPath)
        XCTAssertEqual(model.selectedModuleID, .plainEnglishFoldSpec)
        XCTAssertEqual(model.selectedStepID, .buildNextActions)

        model.continueBuildInModule(.localAF3)
        XCTAssertEqual(model.selectedModuleID, .localAF3)
        XCTAssertEqual(model.selectedStepID, .af3ValidateFoldSpec)

        model.continueBuildInModule(.alphaFoldServer)
        XCTAssertEqual(model.selectedModuleID, .alphaFoldServer)
        XCTAssertEqual(model.selectedStepID, .serverValidateFoldSpec)

        model.continueBuildInModule(.g2Hpc)
        XCTAssertEqual(model.selectedModuleID, .g2Hpc)
        XCTAssertEqual(model.selectedStepID, .g2ValidateFoldSpec)
    }

    @MainActor
    func testSearchResultsRequireExplicitCandidateSelection() async throws {
        let payload = """
        {
          "query": "Esat-6 fusion to QB coat protein",
          "infer_terms": true,
          "sources": ["local", "uniprot"],
          "searches": [
            {
              "term": "esat 6",
              "warnings": [],
              "candidates": [
                {
                  "id": "P9WNK7",
                  "name": "6 kDa early secretory antigenic target",
                  "sequence": "MTEQQWNFAGIEAAASAIQGNVTSIHSLLDEGKQSLTKLAAAW",
                  "source": "uniprot",
                  "source_url": "https://www.uniprot.org/uniprotkb/P9WNK7/entry",
                  "length": 45
                }
              ]
            }
          ]
        }
        """
        let repoRoot = try makeFakeRepoRoot(
            script: """
            #!/usr/bin/env bash
            printf '%s\\n' "$*" >> invocations.log
            cat <<'JSON'
            \(payload)
            JSON
            """
        )
        defer {
            try? FileManager.default.removeItem(at: repoRoot)
        }
        let model = WorkbenchModel(cli: FoldForgeCLI(repoRoot: repoRoot))
        model.selectedModuleID = .plainEnglishFoldSpec
        model.selectedStepID = .buildSearchSequences
        model.buildRequest = "Esat-6 fusion to QB coat protein"

        await model.runSelectedStep()

        XCTAssertEqual(model.sequenceSearchGroups.map(\.term), ["esat 6"])
        XCTAssertEqual(model.selectedCandidateCount, 0)
        XCTAssertFalse(model.hasCompleteSequenceSelection)
        XCTAssertEqual(model.selectedStepID, .buildChooseSequences)
        XCTAssertTrue(model.output.contains("Select one candidate under each search term"))
    }

    @MainActor
    func testRunSelectedStepShowsInputErrorsInCurrentOutput() async {
        let model = WorkbenchModel(
            cli: FoldForgeCLI(repoRoot: URL(fileURLWithPath: "/tmp/foldforge-unused")),
            saveFoldSpecPath: { suggested, repoRoot in
                repoRoot.appendingPathComponent(suggested).path
            }
        )
        model.selectedModuleID = .plainEnglishFoldSpec
        model.selectedStepID = .buildFoldSpec
        model.buildRequest = "qbeta coat protein fused to an anti-her2 affibody"
        model.buildOutputPath = "qbeta.foldspec.json"

        await model.runSelectedStep()

        XCTAssertEqual(model.status, "Needs input")
        XCTAssertEqual(model.lastResultStepID, .buildFoldSpec)
        XCTAssertEqual(
            model.visibleOutput,
            WorkflowInputError.missingResolvedCandidates.localizedDescription
        )
    }

    @MainActor
    func testBuildRequiresUserEditedFoldSpecNameBeforeSavePanel() async {
        var savePanelOpened = false
        let model = WorkbenchModel(
            cli: FoldForgeCLI(repoRoot: URL(fileURLWithPath: "/tmp/foldforge-unused")),
            saveFoldSpecPath: { _, _ in
                savePanelOpened = true
                return "job.foldspec.json"
            }
        )
        model.selectedModuleID = .plainEnglishFoldSpec
        model.selectedStepID = .buildFoldSpec
        model.buildRequest = "build a simple monomer"
        model.inlineSequence = "MKT"

        await model.runSelectedStep()

        XCTAssertFalse(savePanelOpened)
        XCTAssertEqual(model.status, "Needs input")
        XCTAssertEqual(model.visibleOutput, WorkflowInputError.missingFoldSpecNameStem.localizedDescription)
    }

    @MainActor
    func testBuildCanPassCustomLinkerChoice() throws {
        let model = configuredCommandModel()
        model.assemblyChoice = .fusion
        model.linkerChoice = .custom
        model.customLinker = "EAAAKx2"

        let command = try model.moduleCatalog.controller(for: .plainEnglishFoldSpec)!
            .command(for: .buildFoldSpec, context: model)

        XCTAssertTrue(command.arguments.contains("--assembly"))
        XCTAssertTrue(command.arguments.contains("fusion"))
        XCTAssertEqual(
            command.arguments[
                command.arguments.firstIndex(of: "--linker")!.advanced(by: 1)
            ],
            "EAAAKx2"
        )
    }

    @MainActor
    func testSeparateChainBuildOmitsLinkerFlag() throws {
        let model = configuredCommandModel()
        model.assemblyChoice = .separateChains
        model.linkerChoice = .none

        let command = try model.moduleCatalog.controller(for: .plainEnglishFoldSpec)!
            .command(for: .buildFoldSpec, context: model)

        XCTAssertTrue(command.arguments.contains("--assembly"))
        XCTAssertTrue(command.arguments.contains("separate_chains"))
        XCTAssertFalse(command.arguments.contains("--linker"))
    }

    @MainActor
    func testServerAndAf3CommandsStayManualAndDryRunFirst() throws {
        let model = configuredCommandModel()

        let serverExport = try model.moduleCatalog.controller(for: .alphaFoldServer)!
            .command(for: .serverExportUploadJson, context: model)
        XCTAssertEqual(serverExport.arguments, ["server", "/tmp/example.foldspec.json"])

        let serverUpload = try model.moduleCatalog.controller(for: .alphaFoldServer)!
            .command(for: .serverPrepareUpload, context: model)
        XCTAssertEqual(serverUpload.arguments, ["submit", "/tmp/example.foldspec.json"])
        XCTAssertFalse(serverUpload.arguments.contains("--browser"))
        XCTAssertFalse(serverUpload.arguments.contains("--chrome"))

        let af3DryRun = try model.moduleCatalog.controller(for: .localAF3)!
            .command(for: .af3PrepareDryRun, context: model)
        XCTAssertEqual(af3DryRun.arguments, [
            "run",
            "/tmp/example.foldspec.json",
            "--backend",
            "alphafold3-local",
            "--dry-run",
        ])
    }

    @MainActor
    func testG2CommandsUseReviewedPlanPaths() throws {
        let model = configuredCommandModel()
        model.hpcProfileName = "coskunuzer-h100"
        model.hpcSshUser = "jjg130230"
        model.hpcSshHost = "ganymede2.utdallas.edu"
        model.hpcPlanPath = "/tmp/review/slurm_plan.json"
        model.hpcSubmissionPath = "/tmp/review/slurm_submission.json"
        let controller = model.moduleCatalog.controller(for: .g2Hpc)!

        let prepare = try controller.command(for: .g2PrepareBundle, context: model)
        XCTAssertEqual(prepare.arguments, [
            "hpc",
            "prepare",
            "/tmp/example.foldspec.json",
            "--backend",
            "alphafold3",
            "--profile",
            "coskunuzer-h100",
            "--out-dir",
            "/tmp/foldforge-gui/runs/example/g2",
        ])

        let connect = try controller.command(for: .g2Connect, context: model)
        XCTAssertEqual(connect.arguments, [
            "hpc",
            "connect",
            "--profile",
            "coskunuzer-h100",
            "--user",
            "jjg130230",
            "--host",
            "ganymede2.utdallas.edu",
        ])
        XCTAssertEqual(
            controller.descriptor(for: .g2Connect)?.execution,
            .interactiveTerminal
        )

        let submit = try controller.command(for: .g2Submit, context: model)
        XCTAssertEqual(submit.arguments, ["hpc", "submit", "/tmp/review/slurm_plan.json"])

        let status = try controller.command(for: .g2Status, context: model)
        XCTAssertEqual(status.arguments, ["hpc", "status", "/tmp/review/slurm_submission.json"])
    }

    func testPathHelpersStripFoldSpecSuffixes() {
        XCTAssertEqual(
            defaultAlphaFold3OutputPath(for: "/tmp/qbeta_zher2.foldspec.json"),
            "/tmp/qbeta_zher2.af3.json"
        )
        XCTAssertEqual(
            defaultResolvedCandidatesPath(for: "/tmp/qbeta_zher2.foldspec.json"),
            "/tmp/qbeta_zher2.resolved-candidates.json"
        )
    }

    func testShellQuotingPreservesReadableCLICommands() {
        XCTAssertEqual(shellQuoted("/tmp/example.foldspec.json"), "/tmp/example.foldspec.json")
        XCTAssertEqual(
            shellQuoted("/tmp/Fold Jobs/example one.foldspec.json"),
            "'/tmp/Fold Jobs/example one.foldspec.json'"
        )
    }
}

@MainActor
private func configuredCommandModel() -> WorkbenchModel {
    let model = WorkbenchModel(
        cli: FoldForgeCLI(repoRoot: URL(fileURLWithPath: "/tmp/foldforge-gui")),
        saveFoldSpecPath: { _, _ in "/tmp/example.foldspec.json" }
    )
    model.foldSpecPath = "/tmp/example.foldspec.json"
    model.runDirectoryPath = "/tmp/af3-output"
    model.buildRequest = "model my protein"
    model.inlineSequence = "MKT"
    model.buildOutputPath = "/tmp/example.foldspec.json"
    model.resolvedCandidatesPath = "/tmp/example.resolved-candidates.json"
    return model
}

private func makeFakeRepoRoot(script: String? = nil) throws -> URL {
    let repoRoot = FileManager.default.temporaryDirectory
        .appendingPathComponent("foldforge-gui-test-\(UUID().uuidString)")
    try FileManager.default.createDirectory(at: repoRoot, withIntermediateDirectories: true)
    let runApp = repoRoot.appendingPathComponent("run-app")
    try (script ?? """
    #!/usr/bin/env bash
    printf '%s\\n' "$*" >> invocations.log
    exit 0
    """).write(to: runApp, atomically: true, encoding: .utf8)
    try FileManager.default.setAttributes(
        [.posixPermissions: 0o755],
        ofItemAtPath: runApp.path
    )
    return repoRoot
}

private func makeSequenceCandidate() -> SequenceCandidate {
    SequenceCandidate(
        id: "P03615",
        name: "Capsid protein",
        sequence: "MKT",
        source: "uniprot",
        sourceURL: "https://www.uniprot.org/uniprotkb/P03615/entry",
        url: nil,
        label: nil,
        length: 3,
        score: nil,
        accession: nil,
        candidateID: nil,
        sourceRank: nil,
        aliases: nil,
        organism: nil,
        taxID: nil,
        reviewed: nil,
        sequenceHash: nil,
        query: nil,
        rrfScore: nil,
        finalScore: nil,
        rankExplanation: nil,
        retrievedAt: nil
    )
}
