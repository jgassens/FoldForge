import SwiftUI

struct WelcomeView: View {
    @ObservedObject var model: WorkbenchModel

    var body: some View {
        VStack(alignment: .leading, spacing: 22) {
            Image(systemName: "point.3.connected.trianglepath.dotted")
                .font(.system(size: 42, weight: .semibold))
                .foregroundStyle(.tint)

            VStack(alignment: .leading, spacing: 8) {
                Text("Start with a workflow")
                    .font(.largeTitle.weight(.semibold))
                Text("Use the module menu like the terminal guided flow: describe what you want, build a FoldSpec, then send that same FoldSpec toward AF3, AlphaFold Server, or G2.")
                    .font(.title3)
                    .foregroundStyle(.secondary)
                    .fixedSize(horizontal: false, vertical: true)
            }

            HStack(spacing: 12) {
                ForEach(model.modules) { module in
                    Button {
                        model.selectModule(module.id)
                    } label: {
                        Label(module.title, systemImage: module.systemImage)
                            .frame(minWidth: 190)
                    }
                    .controlSize(.large)
                }
            }

            Spacer()
        }
        .padding(36)
        .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
    }
}
