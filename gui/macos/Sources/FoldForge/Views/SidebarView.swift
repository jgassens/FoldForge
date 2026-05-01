import SwiftUI

struct ModuleSidebarView: View {
    @ObservedObject var model: WorkbenchModel

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            Text("FoldForge")
                .font(.title2.weight(.semibold))
                .padding(.horizontal, 18)
                .padding(.top, 18)

            List(selection: $model.selectedModuleID) {
                Section("Modules") {
                    ForEach(model.modules) { module in
                        SidebarRow(
                            systemImage: module.systemImage,
                            title: module.title,
                            detail: module.subtitle
                        )
                        .tag(module.id)
                    }
                }
            }
            .listStyle(.sidebar)
        }
        .background(.regularMaterial)
    }
}

struct StepSidebarView: View {
    let module: ModuleDescriptor
    @ObservedObject var model: WorkbenchModel

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            Text(module.title)
                .font(.headline)
                .foregroundStyle(.secondary)
                .lineLimit(2)
                .padding(.horizontal, 18)
                .padding(.top, 20)

            List(selection: $model.selectedStepID) {
                ForEach(Array(model.visibleSteps(for: module.id).enumerated()), id: \.element.id) { index, step in
                    StepRow(
                        index: index + 1,
                        step: step,
                        isComplete: model.isStepComplete(step.id, in: module.id)
                    )
                        .tag(step.id)
                }
            }
            .listStyle(.sidebar)
        }
        .background(.thinMaterial)
    }
}

private struct StepRow: View {
    let index: Int
    let step: ModuleStepDescriptor
    let isComplete: Bool

    var body: some View {
        HStack(spacing: 10) {
            Text("\(index)")
                .font(.caption.weight(.semibold))
                .foregroundStyle(isComplete ? .tertiary : .secondary)
                .frame(width: 18, height: 18)
                .background(.quaternary, in: Circle())

            VStack(alignment: .leading, spacing: 2) {
                Text(step.title)
                    .foregroundStyle(isComplete ? .secondary : .primary)
                    .lineLimit(1)
                Text(step.subtitle)
                    .font(.caption)
                    .foregroundStyle(isComplete ? .tertiary : .secondary)
                    .lineLimit(1)
            }
        }
    }
}

private struct SidebarRow: View {
    let systemImage: String
    let title: String
    let detail: String

    var body: some View {
        HStack(spacing: 10) {
            Image(systemName: systemImage)
                .foregroundStyle(.secondary)
                .frame(width: 16)

            VStack(alignment: .leading, spacing: 2) {
                Text(title)
                    .lineLimit(1)
                Text(detail)
                    .font(.caption)
                    .foregroundStyle(.secondary)
                    .lineLimit(1)
            }
        }
    }
}
