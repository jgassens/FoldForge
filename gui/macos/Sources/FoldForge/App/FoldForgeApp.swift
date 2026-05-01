import AppKit
import SwiftUI

@main
struct FoldForgeApp: App {
    @NSApplicationDelegateAdaptor(AppDelegate.self) private var appDelegate
    @StateObject private var model = WorkbenchModel(cli: FoldForgeCLI())

    var body: some Scene {
        WindowGroup {
            ContentView(model: model)
                .frame(minWidth: 1260, minHeight: 720)
        }
        .commands {
            CommandGroup(after: .newItem) {
                Button("Choose FoldSpec...") {
                    model.chooseFoldSpec()
                }
                .keyboardShortcut("o", modifiers: [.command])

                Button("Choose AF3 Output Directory...") {
                    model.chooseRunDirectory()
                }
                .keyboardShortcut("o", modifiers: [.command, .shift])
            }
            CommandMenu("Workflow") {
                Button("Run Selected Step") {
                    Task {
                        await model.runSelectedStep()
                    }
                }
                .keyboardShortcut(.return, modifiers: [.command])
                .disabled(model.isRunning || model.selectedStep?.runButtonTitle == nil)

                Button("Open AlphaFold Server in Default Browser") {
                    model.openAlphaFoldServer()
                }
                .keyboardShortcut("u", modifiers: [.command])
            }
        }
    }
}

final class AppDelegate: NSObject, NSApplicationDelegate {
    func applicationDidFinishLaunching(_ notification: Notification) {
        NSApp.setActivationPolicy(.regular)
        NSApp.activate(ignoringOtherApps: true)
    }
}
