import AppKit
import SwiftUI

struct WorkflowView: View {
    @ObservedObject var model: WorkbenchModel
    let module: ModuleDescriptor
    let step: ModuleStepDescriptor

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 20) {
                if model.isStepContentAvailable(step.id, in: module.id) {
                    if module.id == .plainEnglishFoldSpec {
                        buildWorkflowBody
                    } else {
                        defaultWorkflowBody
                    }
                } else {
                    unavailableWorkflowBody
                }
            }
            .padding(28)
            .frame(maxWidth: .infinity, alignment: .leading)
        }
    }

    @ViewBuilder
    private var defaultWorkflowBody: some View {
        header
        InstructionCard(step: step)
        inputSection

        if step.showsCommand {
            OutputView(
                command: model.commandPreview,
                output: model.visibleOutput
            )
        } else if step.id == .serverManualSubmit {
            manualSubmitPanel
        } else if step.id == .g2ReviewBundle {
            g2ReviewPanel
        }
    }

    @ViewBuilder
    private var unavailableWorkflowBody: some View {
        header
        StepPrerequisiteCard(
            step: step,
            module: module,
            message: model.prerequisiteMessage(for: step.id, in: module.id),
            prerequisiteStep: model.prerequisiteStep(for: step.id, in: module.id)
        ) { prerequisite in
            model.selectedStepID = prerequisite
        }
    }

    @ViewBuilder
    private var buildWorkflowBody: some View {
        header
        InstructionCard(step: step)
        PromptEditor(title: "Plain-English request", text: $model.buildRequest)

        if !model.buildRequest.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty {
            SearchSequenceSection(model: model)
        }

        if !model.sequenceSearchGroups.isEmpty {
            CandidateSelectionPanel(model: model, step: step)
        }

        if model.hasCompleteSequenceSelection
            || !model.inlineSequence.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
        {
            BuildConfigurationSection(model: model)
        }

        if model.canBuildFoldSpec {
            BuildActionSection(model: model)
        }

        if model.isStepContentAvailable(.buildNextActions, in: .plainEnglishFoldSpec) {
            BuildNextActionsSection(model: model)
        }

        if step.showsCommand, step.id == .buildSearchSequences || step.id == .buildFoldSpec {
            OutputView(
                command: model.commandPreview,
                output: model.visibleOutput
            )
        }
    }

    private var header: some View {
        HStack(alignment: .top, spacing: 16) {
            Image(systemName: step.systemImage)
                .font(.system(size: 28, weight: .semibold))
                .foregroundStyle(.tint)
                .frame(width: 38)

            VStack(alignment: .leading, spacing: 6) {
                Text(step.title)
                    .font(.title.weight(.semibold))
                Text(module.title)
                    .font(.headline)
                    .foregroundStyle(.secondary)
            }

            Spacer()

            StatusBadge(status: model.status)
        }
    }

    private var inputSection: some View {
        VStack(alignment: .leading, spacing: 14) {
            switch step.id {
            case .buildDescribe:
                PromptEditor(title: "Plain-English request", text: $model.buildRequest)
            case .buildSearchSequences:
                PromptEditor(title: "Plain-English request", text: $model.buildRequest)
            case .buildFoldSpec:
                PromptEditor(title: "Plain-English request", text: $model.buildRequest)
                if model.sequenceSearchGroups.isEmpty {
                    PromptEditor(title: "Protein sequence (optional)", text: $model.inlineSequence)
                }
                if buildConfigurationIsAvailable {
                    FoldSpecNameRow(model: model)
                    BuildAssemblyOptions(model: model)
                }
            case .serverManualSubmit:
                EmptyView()
            case .g2PrepareBundle:
                PathPickerRow(
                    title: "FoldSpec",
                    path: $model.foldSpecPath,
                    buttonTitle: "Choose...",
                    action: model.chooseFoldSpec
                )
                PathTextRow(title: "G2 profile", path: $model.hpcProfileName)
                PathTextRow(title: "Local bundle directory", path: $model.hpcBundlePath)
            case .g2Doctor:
                PathTextRow(title: "G2 profile", path: $model.hpcProfileName)
            case .g2Connect:
                PathTextRow(title: "G2 profile", path: $model.hpcProfileName)
                PathTextRow(title: "SSH username", path: $model.hpcSshUser)
                PathTextRow(title: "SSH host", path: $model.hpcSshHost)
            case .g2ReviewBundle:
                PathTextRow(title: "slurm_plan.json", path: $model.hpcPlanPath)
                PathTextRow(title: "slurm_submission.json", path: $model.hpcSubmissionPath)
            case .g2Submit:
                PathTextRow(title: "slurm_plan.json", path: $model.hpcPlanPath)
            case .g2Status:
                PathTextRow(title: "slurm_submission.json", path: $model.hpcSubmissionPath)
            case .g2Fetch:
                PathTextRow(title: "slurm_submission.json", path: $model.hpcSubmissionPath)
                PathTextRow(title: "Local results directory", path: $model.hpcFetchPath)
            default:
                if step.id == .af3Summarize || step.id == .g2Summarize {
                    PathPickerRow(
                        title: "AF3 output directory",
                        path: $model.runDirectoryPath,
                        buttonTitle: "Choose...",
                        action: model.chooseRunDirectory
                    )
                } else {
                    PathPickerRow(
                        title: "FoldSpec",
                        path: $model.foldSpecPath,
                        buttonTitle: "Choose...",
                        action: model.chooseFoldSpec
                    )
                }
            }

            if step.supportsOverwrite && (step.id != .buildFoldSpec || buildConfigurationIsAvailable) {
                Toggle("Overwrite generated files", isOn: $model.overwriteGeneratedFiles)
                    .toggleStyle(.checkbox)
            }

            if buildNeedsCandidateSelection {
                BuildPrerequisiteCallout {
                    model.selectedStepID = .buildSearchSequences
                }
            }

            if step.id != .buildFoldSpec || buildConfigurationIsAvailable {
                actionSection
            }
        }
    }

    private var actionSection: some View {
        HStack(spacing: 12) {
            if let buttonTitle = step.runButtonTitle {
                Button {
                    Task {
                        await model.runSelectedStep()
                    }
                } label: {
                    Label(buttonTitle, systemImage: "play.fill")
                        .frame(minWidth: 160)
                }
                .buttonStyle(.borderedProminent)
                .controlSize(.large)
                .disabled(
                    model.isRunning
                        || (step.id == .buildFoldSpec && !model.canBuildFoldSpec)
                        || (step.id == .g2Submit && !model.canSubmitG2)
                )
            }

            if step.id == .buildDescribe {
                Button {
                    model.selectedStepID = .buildSearchSequences
                } label: {
                    Label("Continue to Search", systemImage: "arrow.right")
                }
                .controlSize(.large)
                    .disabled(model.buildRequest.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)
            }

            if step.id == .buildSearchSequences {
                Button {
                    model.selectedStepID = .buildChooseSequences
                } label: {
                    Label("Continue to Pick Proteins", systemImage: "arrow.right")
                }
                .controlSize(.large)
                    .disabled(model.buildRequest.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)
            }

            if step.id == .af3ChooseFoldSpec
                || step.id == .serverChooseFoldSpec
                || step.id == .g2ChooseFoldSpec
            {
                Button {
                    model.selectedStepID = model.selectedController?
                        .preferredStepAfterFoldSpecSelection(context: model)
                } label: {
                    Label("Continue to Validate", systemImage: "arrow.right")
                }
                .controlSize(.large)
                    .disabled(model.foldSpecPath.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)
            }

            if step.id == .g2ReviewBundle {
                Button {
                    model.selectedStepID = .g2Submit
                } label: {
                    Label("Continue to Submit", systemImage: "arrow.right")
                }
                .controlSize(.large)
                    .disabled(!model.canSubmitG2)
            }

            if step.id == .serverExportUploadJson
                || step.id == .serverPrepareUpload
                || step.id == .serverManualSubmit
            {
                Button {
                    model.openAlphaFoldServer()
                } label: {
                    Label("Open in Default Browser", systemImage: "safari")
                }
                .controlSize(.large)
            }

            if model.isRunning {
                ProgressView()
                    .controlSize(.small)
            }

            Spacer()
        }
    }

    private var buildNeedsCandidateSelection: Bool {
        step.id == .buildFoldSpec
            && model.inlineSequence.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
            && !model.hasCompleteSequenceSelection
    }

    private var buildConfigurationIsAvailable: Bool {
        step.id != .buildFoldSpec
            || model.hasCompleteSequenceSelection
            || !model.inlineSequence.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
    }

    private var manualSubmitPanel: some View {
        GroupBox {
            VStack(alignment: .leading, spacing: 12) {
                Text("FoldForge will not upload or submit for you.")
                    .font(.headline)
                if !model.alphaFoldServerUploadPath.isEmpty {
                    VStack(alignment: .leading, spacing: 4) {
                        Text("Upload JSON")
                            .font(.caption.weight(.semibold))
                            .foregroundStyle(.secondary)
                        Text(model.alphaFoldServerUploadPath)
                            .font(.system(.body, design: .monospaced))
                            .textSelection(.enabled)
                    }
                }
                Text("Use the .afserver.json Upload JSON prepared by FoldForge. AlphaFold Server is remote and account-based, so the final review and submit click stays with you.")
                    .foregroundStyle(.secondary)
                Button {
                    model.openAlphaFoldServer()
                } label: {
                    Label("Open in Default Browser", systemImage: "safari")
                }
                .controlSize(.large)
            }
            .frame(maxWidth: .infinity, alignment: .leading)
            .padding(.vertical, 4)
        }
    }

    private var g2ReviewPanel: some View {
        GroupBox {
            VStack(alignment: .leading, spacing: 12) {
                ReviewRow(title: "Resource summary", value: "\(model.hpcProfileName) | AF3 | 1 GPU | 8 CPU threads | 64G default")
                ReviewRow(title: "Remote target", value: "Profile SSH target from \(model.hpcProfileName)")
                ReviewRow(title: "Files transferred", value: "input.json, job.sbatch, slurm_plan.json, manifest.sha256, README.md, profile_snapshot.redacted.yaml")
                ReviewRow(title: "Plan", value: model.currentG2PlanPath)
                ReviewRow(title: "Bundle", value: model.currentG2BundlePath)
                ReviewRow(title: "Submission state", value: model.currentG2SubmissionPath)
                ReviewRow(title: "Equivalent CLI", value: "foldforge hpc submit \(shellQuoted(model.currentG2PlanPath))")

                if model.hpcProfileName.contains("preempt") {
                    HStack(alignment: .top, spacing: 10) {
                        Image(systemName: "exclamationmark.triangle.fill")
                            .foregroundStyle(.orange)
                        Text("Preempt partitions can terminate AF3 work when owner jobs arrive. Submit only after confirming the profile acknowledges that policy.")
                            .foregroundStyle(.secondary)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                    .padding(10)
                    .background(Color.orange.opacity(0.12), in: RoundedRectangle(cornerRadius: 8))
                }

                Text(model.canSubmitG2 ? "Manifest files are present and Doctor has passed." : "Prepare a bundle and run Doctor successfully before submitting.")
                    .font(.caption)
                    .foregroundStyle(model.canSubmitG2 ? Color.secondary : Color.orange)
            }
            .frame(maxWidth: .infinity, alignment: .leading)
            .padding(.vertical, 4)
        } label: {
            Label("G2 submission review", systemImage: "doc.text.magnifyingglass")
                .font(.headline)
        }
    }
}

private struct ReviewRow: View {
    let title: String
    let value: String

    var body: some View {
        VStack(alignment: .leading, spacing: 4) {
            Text(title)
                .font(.caption.weight(.semibold))
                .foregroundStyle(.secondary)
            Text(value.isEmpty ? "Not selected" : value)
                .font(.system(.body, design: .monospaced))
                .textSelection(.enabled)
                .fixedSize(horizontal: false, vertical: true)
        }
    }
}

private struct SearchSequenceSection: View {
    @ObservedObject var model: WorkbenchModel

    var body: some View {
        GroupBox {
            HStack(spacing: 12) {
                VStack(alignment: .leading, spacing: 4) {
                    Text("Search sequence sources")
                        .font(.body.weight(.semibold))
                    Text("Run search before choosing proteins, naming the FoldSpec, or deciding assembly.")
                        .font(.caption)
                        .foregroundStyle(.secondary)
                }

                Spacer()

                Button {
                    model.selectedStepID = .buildSearchSequences
                    Task {
                        await model.runSelectedStep()
                    }
                } label: {
                    Label("Search Sequences", systemImage: "play.fill")
                        .frame(minWidth: 160)
                }
                .buttonStyle(.borderedProminent)
                .controlSize(.large)
                .disabled(model.isRunning)
            }
            .frame(maxWidth: .infinity, alignment: .leading)
            .padding(.vertical, 4)
        } label: {
            Label("Step 2: Search", systemImage: "magnifyingglass")
                .font(.headline)
        }
    }
}

private struct BuildConfigurationSection: View {
    @ObservedObject var model: WorkbenchModel

    var body: some View {
        GroupBox {
            VStack(alignment: .leading, spacing: 14) {
                FoldSpecNameRow(model: model)

                if model.hasRequiredFoldSpecName {
                    BuildAssemblyOptions(model: model)
                    Toggle("Overwrite generated files", isOn: $model.overwriteGeneratedFiles)
                        .toggleStyle(.checkbox)
                }
            }
            .frame(maxWidth: .infinity, alignment: .leading)
            .padding(.vertical, 4)
        } label: {
            Label("Step 4: Configure FoldSpec", systemImage: "slider.horizontal.3")
                .font(.headline)
        }
    }
}

private struct BuildActionSection: View {
    @ObservedObject var model: WorkbenchModel

    var body: some View {
        GroupBox {
            HStack(spacing: 12) {
                Button {
                    model.selectedStepID = .buildFoldSpec
                    Task {
                        await model.runSelectedStep()
                    }
                } label: {
                    Label("Build FoldSpec", systemImage: "play.fill")
                        .frame(minWidth: 160)
                }
                .buttonStyle(.borderedProminent)
                .controlSize(.large)
                .disabled(model.isRunning || !model.canBuildFoldSpec)

                if model.isRunning {
                    ProgressView()
                        .controlSize(.small)
                }

                Spacer()
            }
            .frame(maxWidth: .infinity, alignment: .leading)
            .padding(.vertical, 4)
        } label: {
            Label("Step 5: Build FoldSpec", systemImage: "hammer")
                .font(.headline)
        }
    }
}

private struct BuildNextActionsSection: View {
    @ObservedObject var model: WorkbenchModel

    var body: some View {
        GroupBox {
            VStack(alignment: .leading, spacing: 14) {
                ReviewRow(title: "Built FoldSpec", value: model.foldSpecPath)

                VStack(alignment: .leading, spacing: 8) {
                    Text("Continue in another module")
                        .font(.body.weight(.semibold))
                    HStack(spacing: 10) {
                        Button {
                            model.continueBuildInModule(.alphaFoldServer)
                        } label: {
                            Label("AlphaFold Server", systemImage: model.moduleDescriptor(.alphaFoldServer)?.systemImage ?? "globe")
                        }
                        .controlSize(.large)

                        Button {
                            model.continueBuildInModule(.localAF3)
                        } label: {
                            Label("AF3", systemImage: model.moduleDescriptor(.localAF3)?.systemImage ?? "cube.transparent")
                        }
                        .controlSize(.large)

                        Button {
                            model.continueBuildInModule(.g2Hpc)
                        } label: {
                            Label("G2", systemImage: model.moduleDescriptor(.g2Hpc)?.systemImage ?? "server.rack")
                        }
                        .controlSize(.large)
                    }
                }

                Divider()

                VStack(alignment: .leading, spacing: 8) {
                    Text("Manual AlphaFold Server handoff")
                        .font(.body.weight(.semibold))
                    Text("FoldForge will write the Upload JSON, open AlphaFold Server in your macOS default browser, and stop. You choose Upload JSON, review the draft, and submit manually.")
                        .foregroundStyle(.secondary)
                        .fixedSize(horizontal: false, vertical: true)

                    if !model.alphaFoldServerUploadPath.isEmpty {
                        ReviewRow(title: "Upload JSON", value: model.alphaFoldServerUploadPath)
                    }

                    HStack(spacing: 12) {
                        Button {
                            Task {
                                await model.prepareAlphaFoldServerHandoffFromBuild()
                            }
                        } label: {
                            Label("Prepare Upload JSON and Open Website", systemImage: "square.and.arrow.up")
                                .frame(minWidth: 240)
                        }
                        .buttonStyle(.borderedProminent)
                        .controlSize(.large)
                        .disabled(model.isRunning)

                        if model.isRunning {
                            ProgressView()
                                .controlSize(.small)
                        }

                        Spacer()
                    }
                }
            }
            .frame(maxWidth: .infinity, alignment: .leading)
            .padding(.vertical, 4)
        } label: {
            Label("Step 6: Next Steps", systemImage: "arrow.triangle.branch")
                .font(.headline)
        }
    }
}

private struct CandidateSelectionPanel: View {
    @ObservedObject var model: WorkbenchModel
    let step: ModuleStepDescriptor

    var body: some View {
        if !model.sequenceSearchGroups.isEmpty {
            GroupBox {
                VStack(alignment: .leading, spacing: 14) {
                    ForEach(model.sequenceSearchGroups) { group in
                        CandidateGroupSection(model: model, group: group)
                    }

                    if step.id == .buildSearchSequences
                        || step.id == .buildChooseSequences
                        || step.id == .buildConfigureFoldSpec
                        || step.id == .buildFoldSpec
                    {
                        Divider()
                        CandidateSelectionFooter(model: model, step: step)
                    }
                }
                .frame(maxWidth: .infinity, alignment: .leading)
                .padding(.vertical, 4)
            } label: {
                Label("Step 3: Pick Proteins", systemImage: "checklist")
                    .font(.headline)
            }
        }
    }
}

private struct CandidateGroupSection: View {
    @ObservedObject var model: WorkbenchModel
    let group: SequenceSearchGroup

    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            HStack {
                Text(group.term)
                    .font(.headline)
                Spacer()
                Text("\(group.candidates.count) candidates")
                    .font(.caption.weight(.semibold))
                    .foregroundStyle(.secondary)
            }

            CandidateScrollBox(model: model, group: group)
        }
    }
}

private struct CandidateScrollBox: View {
    @ObservedObject var model: WorkbenchModel
    let group: SequenceSearchGroup

    var body: some View {
        ScrollView {
            VStack(spacing: 6) {
                if group.candidates.isEmpty {
                    Text("No candidates found. Refine the description or paste a known sequence in the build step.")
                        .foregroundStyle(.secondary)
                        .frame(maxWidth: .infinity, alignment: .leading)
                        .fixedSize(horizontal: false, vertical: true)
                        .padding(10)
                } else {
                    ForEach(Array(group.candidates.enumerated()), id: \.offset) { index, candidate in
                        CandidateRow(
                            candidate: candidate,
                            isSelected: model.isCandidateSelected(
                                term: group.term,
                                index: index,
                                candidate: candidate
                            )
                        ) {
                            model.selectCandidate(
                                term: group.term,
                                index: index,
                                candidate: candidate
                            )
                        }
                    }
                }
            }
            .padding(10)
        }
        .frame(height: 260)
        .background(Color.secondary.opacity(0.06), in: RoundedRectangle(cornerRadius: 8))
        .overlay(
            RoundedRectangle(cornerRadius: 8)
                .stroke(Color.secondary.opacity(0.12), lineWidth: 1)
        )
    }
}

private struct CandidateSelectionFooter: View {
    @ObservedObject var model: WorkbenchModel
    let step: ModuleStepDescriptor

    var body: some View {
        HStack(alignment: .center, spacing: 12) {
            VStack(alignment: .leading, spacing: 4) {
                Text("\(model.selectedCandidateCount) selected")
                    .font(.body.weight(.semibold))
                Text(footerText)
                    .font(.caption)
                    .foregroundStyle(.secondary)
            }

            Spacer()

            if step.id == .buildSearchSequences || step.id == .buildChooseSequences {
                Button {
                    model.selectedStepID = .buildConfigureFoldSpec
                } label: {
                    Label("Continue to Configure", systemImage: "arrow.right")
                        .frame(minWidth: 160)
                }
                .buttonStyle(.borderedProminent)
                .controlSize(.large)
                .disabled(model.isRunning || !model.hasCompleteSequenceSelection)
            }
        }
        .padding(.top, 4)
    }

    private var footerText: String {
        if step.id == .buildSearchSequences || step.id == .buildChooseSequences {
            return "Select one candidate for each searched term before choosing file name, assembly, and linker options."
        }
        if model.hasCompleteSequenceSelection {
            return "These selected candidates will be used for the FoldSpec."
        }
        return "Select one candidate for each searched term before configuring the FoldSpec."
    }
}

private struct CandidateRow: View {
    let candidate: SequenceCandidate
    let isSelected: Bool
    let action: () -> Void

    var body: some View {
        HStack(alignment: .top, spacing: 12) {
            Image(systemName: isSelected ? "checkmark.circle.fill" : "circle")
                .foregroundStyle(isSelected ? Color.accentColor : Color.secondary)
                .font(.title3)
                .frame(width: 22)

            VStack(alignment: .leading, spacing: 4) {
                Text(candidate.displayName)
                    .font(.body.weight(.semibold))
                    .lineLimit(2)
                Text(candidate.id)
                    .font(.caption)
                    .foregroundStyle(.secondary)
                CandidateLink(urlString: candidate.displayURL)
            }

            Spacer(minLength: 12)

            VStack(alignment: .trailing, spacing: 4) {
                Text(candidate.source)
                    .font(.caption.weight(.semibold))
                    .padding(.horizontal, 8)
                    .padding(.vertical, 3)
                    .background(.quaternary, in: Capsule())
                Text("\(candidate.length) aa")
                    .font(.caption)
                    .foregroundStyle(.secondary)
                if candidate.reviewed == true {
                    Label("Reviewed", systemImage: "checkmark.seal")
                        .font(.caption2)
                        .foregroundStyle(.green)
                }
            }
        }
        .padding(10)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(
            RoundedRectangle(cornerRadius: 8)
                .fill(isSelected ? Color.accentColor.opacity(0.14) : Color.secondary.opacity(0.07))
        )
        .overlay(
            RoundedRectangle(cornerRadius: 8)
                .stroke(isSelected ? Color.accentColor.opacity(0.55) : Color.clear, lineWidth: 1)
        )
        .contentShape(RoundedRectangle(cornerRadius: 8))
        .onTapGesture(perform: action)
    }
}

private struct CandidateLink: View {
    let urlString: String

    var body: some View {
        HStack(spacing: 5) {
            Text(urlString)
                .font(.caption2)
                .foregroundStyle(.tertiary)
                .lineLimit(1)
                .overlay(alignment: .bottom) {
                    DottedUnderline()
                        .stroke(Color.secondary.opacity(0.45), style: StrokeStyle(lineWidth: 1, dash: [1, 3]))
                        .frame(height: 1)
                        .offset(y: 2)
                }

            Button {
                openURL()
            } label: {
                Image(systemName: "arrow.up.right.square")
                    .font(.caption)
                    .foregroundStyle(.secondary)
            }
            .buttonStyle(.plain)
            .help("Open source record in browser")
        }
    }

    private func openURL() {
        guard let url = URL(string: urlString) else {
            return
        }
        NSWorkspace.shared.open(url)
    }
}

private struct BuildPrerequisiteCallout: View {
    let goToSearch: () -> Void

    var body: some View {
        HStack(alignment: .top, spacing: 12) {
            Image(systemName: "exclamationmark.triangle.fill")
                .foregroundStyle(.orange)
                .font(.title3)
                .frame(width: 24)

            VStack(alignment: .leading, spacing: 8) {
                Text("Build needs sequences before it can write a FoldSpec.")
                    .font(.body.weight(.semibold))
                Text("Run sequence search and select one candidate for each molecule, or paste a known sequence in the optional sequence field.")
                    .foregroundStyle(.secondary)
                    .fixedSize(horizontal: false, vertical: true)

                Button {
                    goToSearch()
                } label: {
                    Label("Go to Search Sequences", systemImage: "magnifyingglass")
                }
                .controlSize(.regular)
            }
        }
        .padding(12)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(Color.orange.opacity(0.12), in: RoundedRectangle(cornerRadius: 8))
    }
}

private struct DottedUnderline: Shape {
    func path(in rect: CGRect) -> Path {
        var path = Path()
        path.move(to: CGPoint(x: rect.minX, y: rect.midY))
        path.addLine(to: CGPoint(x: rect.maxX, y: rect.midY))
        return path
    }
}

private struct InstructionCard: View {
    let step: ModuleStepDescriptor

    var body: some View {
        GroupBox {
            VStack(alignment: .leading, spacing: 12) {
                Text(step.explanation)
                    .font(.body)
                    .foregroundStyle(.primary)
                    .fixedSize(horizontal: false, vertical: true)

                VStack(alignment: .leading, spacing: 8) {
                    ForEach(Array(step.checklist.enumerated()), id: \.offset) { index, item in
                        HStack(alignment: .top, spacing: 10) {
                            Text("\(index + 1)")
                                .font(.caption.weight(.semibold))
                                .foregroundStyle(.secondary)
                                .frame(width: 18, height: 18)
                                .background(.quaternary, in: Circle())
                            Text(item)
                                .foregroundStyle(.secondary)
                                .fixedSize(horizontal: false, vertical: true)
                        }
                    }
                }
            }
            .frame(maxWidth: .infinity, alignment: .leading)
            .padding(.vertical, 4)
        } label: {
            Text("What to do now")
                .font(.headline)
        }
    }
}

private struct StepPrerequisiteCard: View {
    let step: ModuleStepDescriptor
    let module: ModuleDescriptor
    let message: String
    let prerequisiteStep: ModuleStepID?
    let goToPrerequisite: (ModuleStepID) -> Void

    var body: some View {
        GroupBox {
            HStack(alignment: .top, spacing: 12) {
                Image(systemName: "exclamationmark.triangle.fill")
                    .font(.title3)
                    .foregroundStyle(.orange)
                    .frame(width: 28)

                VStack(alignment: .leading, spacing: 10) {
                    Text("\(step.title) is not ready yet")
                        .font(.body.weight(.semibold))
                    Text(message)
                        .foregroundStyle(.secondary)
                        .fixedSize(horizontal: false, vertical: true)

                    if let prerequisiteStep {
                        let prerequisiteTitle = module.steps.first { $0.id == prerequisiteStep }?.title
                            ?? "prior step"
                        Button {
                            goToPrerequisite(prerequisiteStep)
                        } label: {
                            Label("Go to \(prerequisiteTitle)", systemImage: "arrow.uturn.left")
                        }
                        .controlSize(.regular)
                    }
                }
            }
            .frame(maxWidth: .infinity, alignment: .leading)
            .padding(.vertical, 4)
        } label: {
            Text("Finish the prior step")
                .font(.headline)
        }
    }
}

private struct StatusBadge: View {
    let status: String

    var body: some View {
        Text(status)
            .font(.caption.weight(.semibold))
            .padding(.horizontal, 10)
            .padding(.vertical, 5)
            .background(statusColor.opacity(0.16), in: Capsule())
            .foregroundStyle(statusColor)
    }

    private var statusColor: Color {
        if status == "Completed" {
            return .green
        }
        if status.hasPrefix("Failed") {
            return .red
        }
        if status == "Running" {
            return .blue
        }
        if status == "Needs input" {
            return .orange
        }
        return .secondary
    }
}

private struct PromptEditor: View {
    let title: String
    @Binding var text: String

    var body: some View {
        VStack(alignment: .leading, spacing: 6) {
            Text(title)
                .font(.subheadline.weight(.semibold))
            TextEditor(text: $text)
                .font(.system(.body, design: .monospaced))
                .frame(minHeight: 88)
                .scrollContentBackground(.hidden)
                .padding(6)
                .background(.quaternary.opacity(0.5), in: RoundedRectangle(cornerRadius: 8))
        }
    }
}

private struct FoldSpecNameRow: View {
    @ObservedObject var model: WorkbenchModel

    private var stem: Binding<String> {
        Binding(
            get: { model.buildOutputStem },
            set: { model.buildOutputStem = $0 }
        )
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 6) {
            Text("FoldSpec name")
                .font(.subheadline.weight(.semibold))

            HStack(spacing: 8) {
                TextField("first sequence name", text: stem)
                    .textFieldStyle(.roundedBorder)
                    .frame(maxWidth: 260)
                Text(foldSpecFilenameSuffix)
                    .font(.system(.body, design: .monospaced))
                    .foregroundStyle(.secondary)
            }

            Text("Use the first sequence or construct name before the suffix.")
                .font(.caption)
                .foregroundStyle(model.hasRequiredFoldSpecName ? Color.secondary : Color.orange)
        }
    }
}

private struct BuildAssemblyOptions: View {
    @ObservedObject var model: WorkbenchModel

    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            VStack(alignment: .leading, spacing: 6) {
                Text("Assembly layout")
                    .font(.subheadline.weight(.semibold))
                Picker("Assembly layout", selection: $model.assemblyChoice) {
                    ForEach(AssemblyLayoutChoice.allCases) { choice in
                        Text(choice.title).tag(choice)
                    }
                }
                .pickerStyle(.segmented)
                Text("Auto lets the validated builder infer layout; choose Fusion only when the selected sequences should become one chain.")
                    .font(.caption)
                    .foregroundStyle(.secondary)
                    .fixedSize(horizontal: false, vertical: true)
            }

            if model.assemblyChoice != .separateChains {
                VStack(alignment: .leading, spacing: 6) {
                    Text("Linker construction")
                        .font(.subheadline.weight(.semibold))
                    HStack(spacing: 10) {
                        Picker("Linker construction", selection: $model.linkerChoice) {
                            ForEach(LinkerConstructionChoice.allCases) { choice in
                                Text(choice.title).tag(choice)
                            }
                        }
                        .pickerStyle(.menu)

                        if model.linkerChoice == .custom {
                            TextField("GGGGSx3", text: $model.customLinker)
                                .textFieldStyle(.roundedBorder)
                                .frame(maxWidth: 180)
                        }
                    }
                    Text("GGGGSx3 is a flexible linker; custom accepts the same pattern syntax as the CLI; No linker directly joins neighbors.")
                        .font(.caption)
                        .foregroundStyle(.secondary)
                        .fixedSize(horizontal: false, vertical: true)
                }
            }
        }
    }
}

private struct PathTextRow: View {
    let title: String
    @Binding var path: String

    var body: some View {
        VStack(alignment: .leading, spacing: 6) {
            Text(title)
                .font(.subheadline.weight(.semibold))
            TextField(title, text: $path)
                .textFieldStyle(.roundedBorder)
        }
    }
}

private struct PathPickerRow: View {
    let title: String
    @Binding var path: String
    let buttonTitle: String
    let action: () -> Void

    var body: some View {
        VStack(alignment: .leading, spacing: 6) {
            Text(title)
                .font(.subheadline.weight(.semibold))
            HStack(spacing: 10) {
                TextField(title, text: $path)
                    .textFieldStyle(.roundedBorder)
                Button(buttonTitle, action: action)
                    .controlSize(.large)
            }
        }
    }
}
