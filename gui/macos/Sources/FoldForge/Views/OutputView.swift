import SwiftUI

struct OutputView: View {
    let command: String
    let output: String

    var body: some View {
        VStack(alignment: .leading, spacing: 14) {
            GroupBox {
                VStack(alignment: .leading, spacing: 8) {
                    Text(command.isEmpty ? "Run an action to see the exact command." : command)
                        .font(.system(.body, design: .monospaced))
                        .textSelection(.enabled)
                        .frame(maxWidth: .infinity, alignment: .leading)
                }
                .padding(.vertical, 3)
            } label: {
                Text("Equivalent CLI command")
                    .font(.headline)
            }

            GroupBox {
                ScrollView {
                    Text(output)
                        .font(.system(.body, design: .monospaced))
                        .textSelection(.enabled)
                        .frame(maxWidth: .infinity, alignment: .leading)
                        .padding(.vertical, 4)
                }
                .frame(minHeight: 300)
            } label: {
                Text("Output")
                    .font(.headline)
            }
        }
    }
}
