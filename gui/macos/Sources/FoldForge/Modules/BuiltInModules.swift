import Foundation

struct PlainEnglishFoldSpecModule: ModuleController {
    let descriptor = ModuleDescriptor(
        id: .plainEnglishFoldSpec,
        title: "Build from Plain English",
        subtitle: "Describe the construct you want",
        systemImage: "text.quote",
        steps: [
            step(
                .buildDescribe,
                title: "Describe",
                subtitle: "Plain-English request",
                systemImage: "text.quote",
                explanation: "Say what you want FoldForge to build. The next step searches sequence sources for the molecules inferred from this description.",
                checklist: [
                    "Describe the structure or complex in one or two sentences.",
                    "Say whether parts should be separate chains or fused when you know.",
                    "Continue to Search Sequences before building.",
                ],
                outputPlaceholder: "No command runs here. Write the request in plain English, then continue.",
                execution: .instruction
            ),
            step(
                .buildSearchSequences,
                title: "Search Sequences",
                subtitle: "Resolve inferred molecules",
                systemImage: "magnifyingglass",
                explanation: "Search local and public sequence sources for the inferred molecule names. Review the candidates before building; resolver rankings are hints, not biological truth.",
                checklist: [
                    "Run search to resolve the inferred molecule names separately.",
                    "Check candidate names, organisms, lengths, accessions, and source links.",
                    "If the results are wrong, refine the English description or paste a known sequence in the build step.",
                ],
                outputPlaceholder: "Search results for inferred molecules will appear here.",
                runButtonTitle: "Search Sequences"
            ),
            step(
                .buildChooseSequences,
                title: "Pick Proteins",
                subtitle: "Select one per molecule",
                systemImage: "checklist",
                explanation: "Pick the sequence record that matches each molecule you intend to model. FoldForge treats candidates as suggestions until you explicitly select them.",
                checklist: [
                    "Choose one candidate for each searched molecule.",
                    "Use source links, accession, organism, and length to decide.",
                    "Continue only after every molecule has an explicit selection.",
                ],
                outputPlaceholder: "Selected sequence candidates will appear here.",
                execution: .instruction
            ),
            step(
                .buildConfigureFoldSpec,
                title: "Configure FoldSpec",
                subtitle: "Name, assembly, and linker",
                systemImage: "slider.horizontal.3",
                explanation: "Name the FoldSpec and choose the assembly layout and linker construction before writing files.",
                checklist: [
                    "Enter a FoldSpec file name before the suffix.",
                    "Choose Auto, Separate, or Fusion assembly layout.",
                    "Choose the linker only when the selected sequences are fused.",
                ],
                outputPlaceholder: "FoldSpec name, assembly, and linker choices are configured here.",
                execution: .instruction
            ),
            step(
                .buildFoldSpec,
                title: "Build FoldSpec",
                subtitle: "Write job FoldSpec",
                systemImage: "hammer",
                explanation: "Compile the request, selected sequences, assembly, and linker choices into a FoldSpec JSON file.",
                checklist: [
                    "Review the request, selected sequences, name, assembly, and linker.",
                    "Run Build FoldSpec.",
                    "Use the generated FoldSpec in the AF3 or AlphaFold Server workflow.",
                ],
                outputPlaceholder: "The generated FoldSpec path will appear here.",
                runButtonTitle: "Build FoldSpec",
                supportsOverwrite: true
            ),
            step(
                .buildNextActions,
                title: "Next Steps",
                subtitle: "Open or continue",
                systemImage: "arrow.triangle.branch",
                explanation: "Choose where this built FoldSpec goes next. You can continue in another module or prepare a manual AlphaFold Server handoff without leaving FoldForge.",
                checklist: [
                    "Continue with one of the left-sidebar modules using this FoldSpec.",
                    "Or prepare AlphaFold Server upload instructions and open the website.",
                    "FoldForge never uploads or submits the job for you.",
                ],
                outputPlaceholder: "Choose the next module or prepare the AlphaFold Server manual handoff.",
                execution: .instruction
            ),
        ]
    )

    func isStepAvailable(_ step: ModuleStepID, context: WorkbenchModel) -> Bool {
        switch step {
        case .buildDescribe:
            return true
        case .buildSearchSequences:
            return context.hasBuildRequest || !context.sequenceSearchGroups.isEmpty
        case .buildChooseSequences:
            return !context.sequenceSearchGroups.isEmpty || context.hasInlineSequence
        case .buildConfigureFoldSpec:
            return context.hasCompleteSequenceSelection || context.hasInlineSequence
        case .buildFoldSpec:
            return context.hasRequiredFoldSpecName
                && (context.hasCompleteSequenceSelection || context.hasInlineSequence)
        case .buildNextActions:
            return isStepComplete(.buildFoldSpec, context: context)
        default:
            return false
        }
    }

    func prerequisiteStep(for step: ModuleStepID, context: WorkbenchModel) -> ModuleStepID? {
        guard !isStepAvailable(step, context: context) else {
            return nil
        }
        switch step {
        case .buildSearchSequences:
            return .buildDescribe
        case .buildChooseSequences:
            if !context.hasBuildRequest && context.sequenceSearchGroups.isEmpty && !context.hasInlineSequence {
                return .buildDescribe
            }
            return .buildSearchSequences
        case .buildConfigureFoldSpec:
            if !context.hasBuildRequest && context.sequenceSearchGroups.isEmpty && !context.hasInlineSequence {
                return .buildDescribe
            }
            if context.sequenceSearchGroups.isEmpty && !context.hasInlineSequence {
                return .buildSearchSequences
            }
            return .buildChooseSequences
        case .buildFoldSpec:
            if !context.hasBuildRequest && context.sequenceSearchGroups.isEmpty && !context.hasInlineSequence {
                return .buildDescribe
            }
            if context.sequenceSearchGroups.isEmpty && !context.hasInlineSequence {
                return .buildSearchSequences
            }
            if !context.hasCompleteSequenceSelection && !context.hasInlineSequence {
                return .buildChooseSequences
            }
            return .buildConfigureFoldSpec
        case .buildNextActions:
            return .buildFoldSpec
        default:
            return nil
        }
    }

    func prerequisiteMessage(for step: ModuleStepID, context: WorkbenchModel) -> String {
        switch step {
        case .buildSearchSequences:
            return "Start by describing the construct. Search controls appear after there is a request to search."
        case .buildChooseSequences:
            return "Run sequence search first. Candidate selection appears after FoldForge has records for each inferred molecule."
        case .buildConfigureFoldSpec:
            return "Pick one sequence candidate for each molecule before naming the FoldSpec or choosing assembly and linker options."
        case .buildFoldSpec:
            return "Configure the FoldSpec name, assembly, and linker before writing the job file."
        case .buildNextActions:
            return "Build the FoldSpec first. Next-step choices appear after the local job file has been written."
        default:
            return "Start the prior build step before using this section."
        }
    }

    func isStepComplete(_ step: ModuleStepID, context: WorkbenchModel) -> Bool {
        switch step {
        case .buildDescribe:
            return context.hasBuildRequest || !context.sequenceSearchGroups.isEmpty || context.hasInlineSequence
        case .buildSearchSequences:
            return !context.sequenceSearchGroups.isEmpty || context.hasInlineSequence
        case .buildChooseSequences:
            return context.hasCompleteSequenceSelection || context.hasInlineSequence
        case .buildConfigureFoldSpec:
            return context.hasRequiredFoldSpecName
                && (context.hasCompleteSequenceSelection || context.hasInlineSequence)
        case .buildFoldSpec:
            return context.lastResultStepID == .buildFoldSpec && context.status == "Completed"
        default:
            return false
        }
    }

    func prepareToRun(_ step: ModuleStepID, context: WorkbenchModel) throws {
        if step == .buildFoldSpec {
            try context.chooseBuildOutputPath()
            _ = try context.resolvedCandidateSelectionPath()
        }
    }

    func command(for step: ModuleStepID, context: WorkbenchModel) throws -> CLICommand {
        switch step {
        case .buildSearchSequences:
            let request = context.buildRequest.trimmingCharacters(in: .whitespacesAndNewlines)
            if request.isEmpty {
                throw WorkflowInputError.missingBuildRequest
            }
            return CLICommand(arguments: [
                "resolve",
                request,
                "--infer-terms",
                "--json",
                "--sources",
                defaultSequenceSearchSources,
            ])
        case .buildFoldSpec:
            return try buildFoldSpecCommand(context: context)
        default:
            throw WorkflowInputError.noCommandForStep
        }
    }

    func handleResult(
        _ runResult: ModuleRunResult,
        step: ModuleStepID,
        context: WorkbenchModel
    ) async throws {
        switch step {
        case .buildSearchSequences:
            try context.updateSequenceSearch(from: runResult.result.stdout)
            context.selectedStepID = .buildChooseSequences
        case .buildFoldSpec:
            await context.handleSuccessfulBuild(resultOutput: context.output)
        default:
            break
        }
    }
}

struct LocalAF3Module: ModuleController {
    let descriptor = ModuleDescriptor(
        id: .localAF3,
        title: "Submit to AF3",
        subtitle: "Local JSON and dry-run command",
        systemImage: "cube.transparent",
        steps: [
            foldSpecStep(.af3ChooseFoldSpec),
            validateStep(.af3ValidateFoldSpec),
            step(
                .af3ExportJson,
                title: "Export AF3 JSON",
                subtitle: "Write backend input JSON",
                systemImage: "doc.badge.gearshape",
                explanation: "Write an AlphaFold 3 input JSON beside your FoldSpec. This prepares a local file only.",
                checklist: [
                    "Export AlphaFold 3 JSON from the validated FoldSpec.",
                    "Use the generated .af3.json as the local backend input.",
                ],
                outputPlaceholder: "The export result and file path will appear here.",
                runButtonTitle: "Export AF3 JSON",
                supportsOverwrite: true
            ),
            step(
                .af3PrepareDryRun,
                title: "Prepare Dry Run",
                subtitle: "Render the Docker command",
                systemImage: "terminal",
                explanation: "Prepare the AF3 run directory and render the Docker command. This does not invoke Docker or use a GPU.",
                checklist: [
                    "Prepare the local run artifacts.",
                    "Review the rendered Docker command.",
                    "Copy or adapt that command when you are ready to run AF3 yourself.",
                ],
                outputPlaceholder: "The prepared run directory and AF3 Docker command will appear here.",
                runButtonTitle: "Prepare Dry Run",
                supportsOverwrite: true
            ),
            summarizeStep(.af3Summarize),
        ]
    )

    func isStepAvailable(_ step: ModuleStepID, context: WorkbenchModel) -> Bool {
        switch step {
        case .af3ChooseFoldSpec:
            return true
        case .af3Summarize:
            return context.hasFoldSpecSelection || context.hasRunDirectorySelection
        default:
            return context.hasFoldSpecSelection
        }
    }

    func prerequisiteStep(for step: ModuleStepID, context: WorkbenchModel) -> ModuleStepID? {
        isStepAvailable(step, context: context) ? nil : .af3ChooseFoldSpec
    }

    func prerequisiteMessage(for step: ModuleStepID, context: WorkbenchModel) -> String {
        "Choose a FoldSpec first. AF3 validation, export, dry-run, and summary controls appear after a local job file is selected."
    }

    func isStepComplete(_ step: ModuleStepID, context: WorkbenchModel) -> Bool {
        switch step {
        case .af3ChooseFoldSpec:
            return context.hasFoldSpecSelection
        case .af3ValidateFoldSpec, .af3ExportJson, .af3PrepareDryRun, .af3Summarize:
            return context.lastResultStepID == step && context.status == "Completed"
        default:
            return false
        }
    }

    func command(for step: ModuleStepID, context: WorkbenchModel) throws -> CLICommand {
        switch step {
        case .af3ValidateFoldSpec:
            return try validateCommand(context: context)
        case .af3ExportJson:
            let source = try requiredFoldSpec(context.foldSpecPath)
            var arguments = [
                "export",
                source,
                "--backend",
                "alphafold3",
                "--out",
                defaultAlphaFold3OutputPath(for: source),
            ]
            if context.overwriteGeneratedFiles {
                arguments.append("--force")
            }
            return CLICommand(arguments: arguments)
        case .af3PrepareDryRun:
            var arguments = [
                "run",
                try requiredFoldSpec(context.foldSpecPath),
                "--backend",
                "alphafold3-local",
                "--dry-run",
            ]
            if context.overwriteGeneratedFiles {
                arguments.append("--force")
            }
            return CLICommand(arguments: arguments)
        case .af3Summarize:
            return try summarizeCommand(context: context)
        default:
            throw WorkflowInputError.noCommandForStep
        }
    }

    func preferredStepAfterFoldSpecSelection(context: WorkbenchModel) -> ModuleStepID? {
        .af3ValidateFoldSpec
    }

    func preferredStepAfterRunDirectorySelection(context: WorkbenchModel) -> ModuleStepID? {
        .af3Summarize
    }
}

struct AlphaFoldServerModule: ModuleController {
    let descriptor = ModuleDescriptor(
        id: .alphaFoldServer,
        title: "Submit to AlphaFold Server",
        subtitle: "Upload JSON for manual web submit",
        systemImage: "globe",
        steps: [
            foldSpecStep(.serverChooseFoldSpec),
            validateStep(.serverValidateFoldSpec),
            step(
                .serverExportUploadJson,
                title: "Export Upload JSON",
                subtitle: "Write Downloads JSON",
                systemImage: "arrow.down.doc",
                explanation: "Write the official AlphaFold Server Upload JSON to your Downloads folder. You will upload it yourself in the browser.",
                checklist: [
                    "Export the official AlphaFold Server Upload JSON.",
                    "By default it goes to Downloads with a .afserver.json name.",
                ],
                outputPlaceholder: "The generated Upload JSON path will appear here.",
                runButtonTitle: "Export Upload JSON",
                supportsOverwrite: true
            ),
            step(
                .serverPrepareUpload,
                title: "Prepare Upload",
                subtitle: "Copy JSON and print handoff",
                systemImage: "square.and.arrow.up",
                explanation: "Prepare the final upload file and event log, then show exact manual AlphaFold Server steps. FoldForge stops before browser automation.",
                checklist: [
                    "Prepare the final upload file and handoff log.",
                    "Use the printed path in AlphaFold Server's Upload JSON flow.",
                ],
                outputPlaceholder: "The manual AlphaFold Server handoff instructions will appear here.",
                runButtonTitle: "Prepare Upload",
                supportsOverwrite: true
            ),
            step(
                .serverManualSubmit,
                title: "Submit Manually",
                subtitle: "Review and submit in browser",
                systemImage: "safari",
                explanation: "Open AlphaFold Server in your normal browser, sign in if needed, choose Upload JSON, select the file from Downloads, review the draft, and submit manually.",
                checklist: [
                    "Open AlphaFold Server in your normal browser.",
                    "Sign in with Google if needed.",
                    "Choose Upload JSON and select the file in Downloads.",
                    "Review the draft carefully and submit manually.",
                ],
                outputPlaceholder: "No command runs here. Use the Upload JSON prepared in Downloads, then submit manually in AlphaFold Server.",
                execution: .manual
            ),
        ]
    )

    func isStepAvailable(_ step: ModuleStepID, context: WorkbenchModel) -> Bool {
        switch step {
        case .serverChooseFoldSpec:
            return true
        case .serverManualSubmit:
            return context.hasAlphaFoldServerUpload
        default:
            return context.hasFoldSpecSelection
        }
    }

    func prerequisiteStep(for step: ModuleStepID, context: WorkbenchModel) -> ModuleStepID? {
        isStepAvailable(step, context: context) ? nil : .serverChooseFoldSpec
    }

    func prerequisiteMessage(for step: ModuleStepID, context: WorkbenchModel) -> String {
        if step == .serverManualSubmit {
            return "Export or prepare the AlphaFold Server Upload JSON first. The manual submit controls appear after FoldForge knows the .afserver.json path."
        }
        return "Choose a FoldSpec first. Validation, export, and upload handoff controls appear after a local job file is selected."
    }

    func isStepComplete(_ step: ModuleStepID, context: WorkbenchModel) -> Bool {
        switch step {
        case .serverChooseFoldSpec:
            return context.hasFoldSpecSelection
        case .serverValidateFoldSpec, .serverExportUploadJson, .serverPrepareUpload:
            return context.lastResultStepID == step && context.status == "Completed"
        default:
            return false
        }
    }

    func command(for step: ModuleStepID, context: WorkbenchModel) throws -> CLICommand {
        switch step {
        case .serverValidateFoldSpec:
            return try validateCommand(context: context)
        case .serverExportUploadJson:
            var arguments = ["server", try requiredFoldSpec(context.foldSpecPath)]
            if context.overwriteGeneratedFiles {
                arguments.append("--force")
            }
            return CLICommand(arguments: arguments)
        case .serverPrepareUpload:
            var arguments = ["submit", try requiredFoldSpec(context.foldSpecPath)]
            if context.overwriteGeneratedFiles {
                arguments.append("--force")
            }
            return CLICommand(arguments: arguments)
        default:
            throw WorkflowInputError.noCommandForStep
        }
    }

    func handleResult(
        _ runResult: ModuleRunResult,
        step: ModuleStepID,
        context: WorkbenchModel
    ) async throws {
        if step == .serverExportUploadJson {
            context.alphaFoldServerUploadPath = defaultAlphaFoldServerOutputPath(for: context.foldSpecPath)
            context.selectedStepID = .serverPrepareUpload
        } else if step == .serverPrepareUpload {
            context.alphaFoldServerUploadPath = defaultAlphaFoldServerOutputPath(for: context.foldSpecPath)
            context.selectedStepID = .serverManualSubmit
        }
    }

    func preferredStepAfterFoldSpecSelection(context: WorkbenchModel) -> ModuleStepID? {
        .serverValidateFoldSpec
    }
}

struct G2HpcModule: ModuleController {
    let descriptor = ModuleDescriptor(
        id: .g2Hpc,
        title: "Submit to G2",
        subtitle: "Prepare, review, and submit an HPC bundle",
        systemImage: "server.rack",
        steps: [
            foldSpecStep(.g2ChooseFoldSpec),
            validateStep(.g2ValidateFoldSpec),
            step(
                .g2PrepareBundle,
                title: "Prepare Bundle",
                subtitle: "Write hashed local artifacts",
                systemImage: "shippingbox",
                explanation: "Create a local G2 review bundle with input.json, job.sbatch, manifest.sha256, and slurm_plan.json. This step is local only.",
                checklist: [
                    "Choose the profile and local bundle directory.",
                    "Run Prepare Bundle to write reviewable artifacts.",
                    "Continue to Doctor before submitting anything.",
                ],
                outputPlaceholder: "The local bundle path, plan path, and manifest path will appear here.",
                runButtonTitle: "Prepare Bundle",
                supportsOverwrite: true
            ),
            step(
                .g2Connect,
                title: "Connect to Ganymede2",
                subtitle: "Open SSH in Terminal",
                systemImage: "terminal",
                explanation: "Open a real Terminal session so SSH can ask for your password and establish a reusable control connection. FoldForge does not read, store, pass, or log passwords.",
                checklist: [
                    "Enter the Ganymede2 username and host.",
                    "Let SSH ask for the password in Terminal.",
                    "Leave the control connection available for Doctor and Submit.",
                ],
                outputPlaceholder: "Terminal launch status will appear here. Any SSH password prompt stays in Terminal.",
                runButtonTitle: "Open SSH Terminal",
                execution: .interactiveTerminal
            ),
            step(
                .g2Doctor,
                title: "Doctor",
                subtitle: "Check G2 readiness",
                systemImage: "stethoscope",
                explanation: "Check the selected G2 profile over SSH before submission. Doctor verifies scheduler tools, paths, quotas, and partition details.",
                checklist: [
                    "Run Doctor while connected to the UTD network or VPN.",
                    "Review warnings about partition time, GPU type, quota, and preempt mode.",
                    "Fix profile paths or scheduler settings before submission.",
                ],
                outputPlaceholder: "G2 readiness checks and warnings will appear here.",
                runButtonTitle: "Run Doctor"
            ),
            step(
                .g2ReviewBundle,
                title: "Review Bundle",
                subtitle: "Inspect plan, script, and hashes",
                systemImage: "doc.text.magnifyingglass",
                explanation: "Review the generated plan, transfer target, manifest hashes, preempt warning, and rendered job.sbatch before allowing submit.",
                checklist: [
                    "Open the plan and rendered job.sbatch paths shown below.",
                    "Confirm resource settings, transfer target, logs, and manifest hashes.",
                    "Continue only when the bundle matches what you intend to submit.",
                ],
                outputPlaceholder: "No command runs here. Review the selected slurm_plan.json and job.sbatch before submitting.",
                execution: .manual
            ),
            step(
                .g2Submit,
                title: "Submit",
                subtitle: "Transfer and sbatch exact bundle",
                systemImage: "paperplane",
                explanation: "Verify the manifest again, transfer the reviewed bundle to G2, then run sbatch --parsable on that exact job.sbatch.",
                checklist: [
                    "Submit uses only slurm_plan.json and never regenerates input files.",
                    "If this bundle already has a job id, use the CLI --resubmit intentionally.",
                    "Save slurm_submission.json for status, fetch, and cancel.",
                ],
                outputPlaceholder: "The submitted SLURM job id and slurm_submission.json path will appear here.",
                runButtonTitle: "Submit to G2"
            ),
            step(
                .g2Status,
                title: "Status",
                subtitle: "Read queue/accounting state",
                systemImage: "waveform.path.ecg",
                explanation: "Check the submitted job with squeue, then fall back to sacct when the job has left the live queue.",
                checklist: [
                    "Choose slurm_submission.json from the submitted bundle.",
                    "Run Status to check squeue and sacct.",
                ],
                outputPlaceholder: "Live queue or accounting status will appear here.",
                runButtonTitle: "Check Status"
            ),
            step(
                .g2Fetch,
                title: "Fetch",
                subtitle: "Sync available outputs",
                systemImage: "tray.and.arrow.down",
                explanation: "Incrementally sync available G2 outputs into a local results directory without deleting existing local files.",
                checklist: [
                    "Choose slurm_submission.json and an output directory.",
                    "Run Fetch during or after the job to sync available results.",
                    "Run a final fetch after completion to capture the last writes.",
                ],
                outputPlaceholder: "Fetched result paths and rsync output will appear here.",
                runButtonTitle: "Fetch Results"
            ),
            summarizeStep(.g2Summarize),
        ]
    )

    func isStepAvailable(_ step: ModuleStepID, context: WorkbenchModel) -> Bool {
        switch step {
        case .g2ChooseFoldSpec:
            return true
        case .g2ValidateFoldSpec, .g2PrepareBundle, .g2Connect:
            return context.hasFoldSpecSelection
        case .g2Doctor:
            return context.hasFoldSpecSelection
                && context.lastResultStepID == .g2Connect
                && context.status == "Completed"
        case .g2ReviewBundle, .g2Submit:
            return context.hasG2PlanSelection
        case .g2Status, .g2Fetch:
            return context.hasG2SubmissionSelection
        case .g2Summarize:
            return context.hasRunDirectorySelection || context.hasG2FetchSelection
        default:
            return false
        }
    }

    func prerequisiteStep(for step: ModuleStepID, context: WorkbenchModel) -> ModuleStepID? {
        guard !isStepAvailable(step, context: context) else {
            return nil
        }
        switch step {
        case .g2Doctor:
            return .g2Connect
        case .g2ReviewBundle, .g2Submit:
            return .g2PrepareBundle
        case .g2Status, .g2Fetch:
            return .g2Submit
        case .g2Summarize:
            return .g2Fetch
        default:
            return .g2ChooseFoldSpec
        }
    }

    func prerequisiteMessage(for step: ModuleStepID, context: WorkbenchModel) -> String {
        switch step {
        case .g2Doctor:
            return "Open the Ganymede2 SSH terminal step first, then run Doctor with the established SSH session."
        case .g2ReviewBundle, .g2Submit:
            return "Prepare the G2 bundle first. Review and submit controls appear after there is a slurm_plan.json to inspect."
        case .g2Status, .g2Fetch:
            return "Submit or choose a slurm_submission.json first. Status and fetch controls appear after FoldForge knows the submission file."
        case .g2Summarize:
            return "Fetch or choose an output directory first. Summary controls appear after there are local results to read."
        default:
            return "Choose a FoldSpec first. G2 preparation controls appear after a local job file is selected."
        }
    }

    func isStepComplete(_ step: ModuleStepID, context: WorkbenchModel) -> Bool {
        switch step {
        case .g2ChooseFoldSpec:
            return context.hasFoldSpecSelection
        case .g2PrepareBundle:
            return context.hasG2PlanSelection
        case .g2Connect:
            return context.lastResultStepID == step && context.status == "Completed"
        case .g2ReviewBundle:
            return context.canSubmitG2
        case .g2Submit:
            return context.hasG2SubmissionSelection
        case .g2Fetch:
            return context.hasG2FetchSelection
        case .g2ValidateFoldSpec, .g2Doctor, .g2Status, .g2Summarize:
            return context.lastResultStepID == step && context.status == "Completed"
        default:
            return false
        }
    }

    func command(for step: ModuleStepID, context: WorkbenchModel) throws -> CLICommand {
        switch step {
        case .g2ValidateFoldSpec:
            return try validateCommand(context: context)
        case .g2PrepareBundle:
            let source = try requiredFoldSpec(context.foldSpecPath)
            let profile = context.hpcProfileName.trimmingCharacters(in: .whitespacesAndNewlines)
            var arguments = [
                "hpc",
                "prepare",
                source,
                "--backend",
                "alphafold3",
                "--profile",
                profile.isEmpty ? "ganymede2" : profile,
                "--out-dir",
                requiredOrDefault(
                    context.hpcBundlePath,
                    defaultValue: defaultG2BundlePath(for: source, relativeTo: context.repoRoot)
                ),
            ]
            if context.overwriteGeneratedFiles {
                arguments.append("--force")
            }
            return CLICommand(arguments: arguments)
        case .g2Doctor:
            let profile = context.hpcProfileName.trimmingCharacters(in: .whitespacesAndNewlines)
            return CLICommand(arguments: [
                "hpc",
                "doctor",
                "--profile",
                profile.isEmpty ? "ganymede2" : profile,
            ])
        case .g2Connect:
            let profile = context.hpcProfileName.trimmingCharacters(in: .whitespacesAndNewlines)
            var arguments = [
                "hpc",
                "connect",
                "--profile",
                profile.isEmpty ? "ganymede2" : profile,
            ]
            let user = context.hpcSshUser.trimmingCharacters(in: .whitespacesAndNewlines)
            let host = context.hpcSshHost.trimmingCharacters(in: .whitespacesAndNewlines)
            if !user.isEmpty && !host.isEmpty {
                arguments.append(contentsOf: ["--user", user, "--host", host])
            }
            return CLICommand(arguments: arguments)
        case .g2Submit:
            return CLICommand(arguments: [
                "hpc",
                "submit",
                try requiredOrDefaultPlan(
                    context.hpcPlanPath,
                    foldSpecPath: context.foldSpecPath,
                    repoRoot: context.repoRoot
                ),
            ])
        case .g2Status:
            return CLICommand(arguments: [
                "hpc",
                "status",
                try requiredOrDefaultSubmission(
                    context.hpcSubmissionPath,
                    foldSpecPath: context.foldSpecPath,
                    repoRoot: context.repoRoot
                ),
            ])
        case .g2Fetch:
            let submissionPath = try requiredOrDefaultSubmission(
                context.hpcSubmissionPath,
                foldSpecPath: context.foldSpecPath,
                repoRoot: context.repoRoot
            )
            return CLICommand(arguments: [
                "hpc",
                "fetch",
                submissionPath,
                "--out-dir",
                requiredOrDefault(
                    context.hpcFetchPath,
                    defaultValue: defaultG2FetchPath(for: context.foldSpecPath, relativeTo: context.repoRoot)
                ),
            ])
        case .g2Summarize:
            return try summarizeCommand(context: context)
        default:
            throw WorkflowInputError.noCommandForStep
        }
    }

    func handleResult(
        _ runResult: ModuleRunResult,
        step: ModuleStepID,
        context: WorkbenchModel
    ) async throws {
        if step == .g2PrepareBundle {
            context.fillDefaultG2Paths()
            context.selectedStepID = .g2Connect
        } else if step == .g2Connect {
            context.selectedStepID = .g2Doctor
        } else if step == .g2Submit {
            context.fillDefaultG2Paths()
        }
    }

    func preferredStepAfterFoldSpecSelection(context: WorkbenchModel) -> ModuleStepID? {
        .g2ValidateFoldSpec
    }
}

private func step(
    _ id: ModuleStepID,
    title: String,
    subtitle: String,
    systemImage: String,
    explanation: String,
    checklist: [String],
    outputPlaceholder: String,
    runButtonTitle: String? = nil,
    supportsOverwrite: Bool = false,
    execution: ModuleStepExecution? = nil
) -> ModuleStepDescriptor {
    ModuleStepDescriptor(
        id: id,
        title: title,
        subtitle: subtitle,
        systemImage: systemImage,
        explanation: explanation,
        checklist: checklist,
        outputPlaceholder: outputPlaceholder,
        runButtonTitle: runButtonTitle,
        supportsOverwrite: supportsOverwrite,
        execution: execution ?? (runButtonTitle == nil ? .instruction : .runnable)
    )
}

private func foldSpecStep(_ id: ModuleStepID) -> ModuleStepDescriptor {
    step(
        id,
        title: "Choose FoldSpec",
        subtitle: "Start with a validated local job",
        systemImage: "doc",
        explanation: "Choose the FoldSpec you want to send through this module. The file remains local; FoldForge will not contact a backend from this step.",
        checklist: [
            "Click Choose and select a .yaml or .json FoldSpec.",
            "Confirm the path in the field.",
            "Move to Validate before exporting anything.",
        ],
        outputPlaceholder: "No command runs here. Pick a local FoldSpec, then move to Validate.",
        execution: .instruction
    )
}

private func validateStep(_ id: ModuleStepID) -> ModuleStepDescriptor {
    step(
        id,
        title: "Validate",
        subtitle: "Catch schema and intent issues",
        systemImage: "checkmark.seal",
        explanation: "Run the same validation agents use before export. Fix validation errors before preparing backend JSON.",
        checklist: [
            "Run validation on the selected FoldSpec.",
            "Fix any reported validation errors.",
            "Continue only after this step completes cleanly.",
        ],
        outputPlaceholder: "Validation output will appear here after you run this step.",
        runButtonTitle: "Validate"
    )
}

private func summarizeStep(_ id: ModuleStepID) -> ModuleStepDescriptor {
    step(
        id,
        title: "Summarize Results",
        subtitle: "Read completed AF3 outputs",
        systemImage: "tablecells",
        explanation: "After AF3 has produced outputs, choose the output directory and parse the ranking and confidence files into a readable table.",
        checklist: [
            "Choose an AF3 output directory after a run has completed.",
            "Run the summary step to parse ranking and confidence files.",
        ],
        outputPlaceholder: "The AF3 summary table will appear here.",
        runButtonTitle: "Summarize Results"
    )
}

@MainActor
private func buildFoldSpecCommand(context: WorkbenchModel) throws -> CLICommand {
    let request = context.buildRequest.trimmingCharacters(in: .whitespacesAndNewlines)
    if request.isEmpty {
        throw WorkflowInputError.missingBuildRequest
    }
    let sequence = context.inlineSequence.trimmingCharacters(in: .whitespacesAndNewlines)
    let out = context.buildOutputPath.trimmingCharacters(in: .whitespacesAndNewlines)
    var arguments = ["build", request]
    if sequence.isEmpty {
        let candidatesPath = context.resolvedCandidatesPath
            .trimmingCharacters(in: .whitespacesAndNewlines)
        let previewCandidatesPath = context.resolvedCandidateSelectionPathForPreview
            .trimmingCharacters(in: .whitespacesAndNewlines)
        let chosenPath = candidatesPath.isEmpty ? previewCandidatesPath : candidatesPath
        if chosenPath.isEmpty {
            throw WorkflowInputError.missingResolvedCandidates
        }
        arguments.append(contentsOf: [
            "--resolved-candidates",
            chosenPath,
        ])
    } else {
        arguments.append(contentsOf: ["--sequence", sequence])
    }
    arguments.append(contentsOf: ["--assembly", context.assemblyChoice.cliValue])
    if context.assemblyChoice != .separateChains {
        arguments.append(contentsOf: [
            "--linker",
            try context.linkerChoice.cliValue(customLinker: context.customLinker),
        ])
    }
    arguments.append(contentsOf: ["--allow-defaults", "--out", out.isEmpty ? "job.foldspec.json" : out])
    if context.overwriteGeneratedFiles {
        arguments.append("--force")
    }
    return CLICommand(arguments: arguments)
}

@MainActor
private func validateCommand(context: WorkbenchModel) throws -> CLICommand {
    CLICommand(arguments: ["validate", try requiredFoldSpec(context.foldSpecPath)])
}

@MainActor
private func summarizeCommand(context: WorkbenchModel) throws -> CLICommand {
    let path = context.runDirectoryPath.trimmingCharacters(in: .whitespacesAndNewlines)
    if path.isEmpty {
        throw WorkflowInputError.missingRunDirectory
    }
    return CLICommand(arguments: ["summarize", path])
}

private func requiredFoldSpec(_ value: String) throws -> String {
    let path = value.trimmingCharacters(in: .whitespacesAndNewlines)
    if path.isEmpty {
        throw WorkflowInputError.missingFoldSpec
    }
    return path
}

private func requiredOrDefault(_ value: String, defaultValue: String) -> String {
    let trimmed = value.trimmingCharacters(in: .whitespacesAndNewlines)
    return trimmed.isEmpty ? defaultValue : trimmed
}

private func requiredOrDefaultPlan(
    _ value: String,
    foldSpecPath: String,
    repoRoot: URL?
) throws -> String {
    let trimmed = value.trimmingCharacters(in: .whitespacesAndNewlines)
    if !trimmed.isEmpty {
        return trimmed
    }
    let source = try requiredFoldSpec(foldSpecPath)
    return defaultG2PlanPath(for: source, relativeTo: repoRoot)
}

private func requiredOrDefaultSubmission(
    _ value: String,
    foldSpecPath: String,
    repoRoot: URL?
) throws -> String {
    let trimmed = value.trimmingCharacters(in: .whitespacesAndNewlines)
    if !trimmed.isEmpty {
        return trimmed
    }
    let source = try requiredFoldSpec(foldSpecPath)
    return defaultG2SubmissionPath(for: source, relativeTo: repoRoot)
}
