import SwiftUI

struct ContentView: View {
    @ObservedObject var model: WorkbenchModel

    var body: some View {
        HStack(spacing: 0) {
            ModuleSidebarView(model: model)
                .frame(width: 300)

            if let module = model.selectedModule {
                Divider()
                StepSidebarView(
                    module: module,
                    model: model
                )
                .frame(width: 280)
                .transition(.asymmetric(
                    insertion: .move(edge: .leading).combined(with: .opacity),
                    removal: .move(edge: .leading).combined(with: .opacity)
                ))
            }

            Divider()

            Group {
                if let module = model.selectedModule, let step = model.selectedStep {
                    WorkflowView(model: model, module: module, step: step)
                } else {
                    WelcomeView(model: model)
                }
            }
            .frame(maxWidth: .infinity, maxHeight: .infinity)
        }
        .animation(.snappy(duration: 0.34, extraBounce: 0.04), value: model.selectedModuleID)
    }
}
