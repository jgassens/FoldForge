import Foundation

struct CommandResult: Equatable {
    var exitCode: Int32
    var stdout: String
    var stderr: String

    var succeeded: Bool {
        exitCode == 0
    }

    var combinedOutput: String {
        let trimmedStdout = stdout.trimmingCharacters(in: .whitespacesAndNewlines)
        let trimmedStderr = stderr.trimmingCharacters(in: .whitespacesAndNewlines)
        switch (trimmedStdout.isEmpty, trimmedStderr.isEmpty) {
        case (true, true):
            return "No output."
        case (false, true):
            return trimmedStdout
        case (true, false):
            return trimmedStderr
        case (false, false):
            return "\(trimmedStdout)\n\n\(trimmedStderr)"
        }
    }
}

final class FoldForgeCLI: @unchecked Sendable {
    let repoRoot: URL
    private let fileManager: FileManager
    private let pipeQueue = DispatchQueue(label: "foldforge.cli.pipe", qos: .utility, attributes: .concurrent)

    init(repoRoot: URL = FoldForgeCLI.resolveRepoRoot(), fileManager: FileManager = .default) {
        self.repoRoot = repoRoot
        self.fileManager = fileManager
    }

    func run(arguments: [String]) async -> CommandResult {
        await withCheckedContinuation { continuation in
            DispatchQueue.global(qos: .userInitiated).async {
                continuation.resume(returning: self.runSynchronously(arguments: arguments))
            }
        }
    }

    func openInteractiveTerminal(arguments: [String]) async -> CommandResult {
        await withCheckedContinuation { continuation in
            DispatchQueue.global(qos: .userInitiated).async {
                continuation.resume(returning: self.openTerminalSynchronously(arguments: arguments))
            }
        }
    }

    private func runSynchronously(arguments: [String]) -> CommandResult {
        let process = Process()
        let stdout = Pipe()
        let stderr = Pipe()

        let python = repoRoot.appendingPathComponent(".venv/bin/python3")
        let launcher = repoRoot.appendingPathComponent("run-app")
        if fileManager.isExecutableFile(atPath: python.path) {
            process.executableURL = python
            process.arguments = ["-m", "foldfoundry.cli"] + arguments
            process.currentDirectoryURL = repoRoot
            var environment = ProcessInfo.processInfo.environment
            environment["PYTHONPATH"] = repoRoot.appendingPathComponent("src").path
            process.environment = environment
        } else if fileManager.isExecutableFile(atPath: launcher.path) {
            process.executableURL = launcher
            process.arguments = arguments
            process.currentDirectoryURL = repoRoot
        } else {
            process.executableURL = URL(fileURLWithPath: "/usr/bin/env")
            process.arguments = ["foldfoundry"] + arguments
        }
        process.standardOutput = stdout
        process.standardError = stderr

        do {
            try process.run()
            let pipeGroup = DispatchGroup()
            let stdoutCapture = PipeCapture(pipe: stdout)
            let stderrCapture = PipeCapture(pipe: stderr)
            stdoutCapture.start(on: pipeQueue, group: pipeGroup)
            stderrCapture.start(on: pipeQueue, group: pipeGroup)
            let timeout = Self.timeoutInterval(for: arguments)
            let deadline = Date().addingTimeInterval(timeout)
            while process.isRunning && Date() < deadline {
                Thread.sleep(forTimeInterval: 0.1)
            }
            if process.isRunning {
                process.terminate()
                process.waitUntilExit()
                pipeGroup.wait()
                let timeoutMessage = Self.timeoutMessage(
                    seconds: Int(timeout),
                    repoRoot: repoRoot,
                    stdout: stdoutCapture.string,
                    stderr: stderrCapture.string
                )
                return CommandResult(
                    exitCode: 124,
                    stdout: stdoutCapture.string,
                    stderr: _joinStderr(
                        stderrCapture.string,
                        timeoutMessage
                    )
                )
            }
            process.waitUntilExit()
            pipeGroup.wait()
            return CommandResult(
                exitCode: process.terminationStatus,
                stdout: stdoutCapture.string,
                stderr: stderrCapture.string
            )
        } catch {
            return CommandResult(exitCode: 127, stdout: "", stderr: "Could not run FoldForge CLI: \(error)")
        }
    }

    private func openTerminalSynchronously(arguments: [String]) -> CommandResult {
        let command = terminalShellCommand(arguments: arguments)
        let appleScript = """
        tell application "Terminal"
            activate
            do script "\(appleScriptEscaped(command))"
        end tell
        """
        let process = Process()
        let stdout = Pipe()
        let stderr = Pipe()
        process.executableURL = URL(fileURLWithPath: "/usr/bin/osascript")
        process.arguments = ["-e", appleScript]
        process.standardOutput = stdout
        process.standardError = stderr
        do {
            try process.run()
            process.waitUntilExit()
            let stdoutText = String(data: stdout.fileHandleForReading.readDataToEndOfFile(), encoding: .utf8) ?? ""
            let stderrText = String(data: stderr.fileHandleForReading.readDataToEndOfFile(), encoding: .utf8) ?? ""
            let message = "Opened Terminal for interactive SSH. Password prompts stay inside SSH."
            return CommandResult(
                exitCode: process.terminationStatus,
                stdout: _joinStdout(stdoutText, message),
                stderr: stderrText
            )
        } catch {
            return CommandResult(exitCode: 127, stdout: "", stderr: "Could not open Terminal: \(error)")
        }
    }

    private func terminalShellCommand(arguments: [String]) -> String {
        let python = repoRoot.appendingPathComponent(".venv/bin/python3")
        let launcher = repoRoot.appendingPathComponent("run-app")
        if fileManager.isExecutableFile(atPath: python.path) {
            let invocation = ([python.path, "-m", "foldfoundry.cli"] + arguments)
                .map(shellQuoted)
                .joined(separator: " ")
            return "cd \(shellQuoted(repoRoot.path)) && PYTHONPATH=\(shellQuoted(repoRoot.appendingPathComponent("src").path)) \(invocation)"
        } else if fileManager.isExecutableFile(atPath: launcher.path) {
            let invocation = ([launcher.path] + arguments)
                .map(shellQuoted)
                .joined(separator: " ")
            return "cd \(shellQuoted(repoRoot.path)) && \(invocation)"
        }
        return (["foldforge"] + arguments).map(shellQuoted).joined(separator: " ")
    }

    static func resolveRepoRoot() -> URL {
        if let resource = Bundle.main.url(forResource: "repo-root", withExtension: "txt"),
           let contents = try? String(contentsOf: resource, encoding: .utf8) {
            let path = contents.trimmingCharacters(in: .whitespacesAndNewlines)
            if !path.isEmpty {
                return URL(fileURLWithPath: path)
            }
        }
        if let envPath = ProcessInfo.processInfo.environment["FOLDFORGE_REPO_ROOT"], !envPath.isEmpty {
            return URL(fileURLWithPath: envPath)
        }
        return URL(fileURLWithPath: FileManager.default.currentDirectoryPath)
    }

    static func timeoutInterval(for arguments: [String]) -> TimeInterval {
        guard arguments.first == "resolve" else {
            return 90
        }
        return 300
    }

    static func timeoutMessage(
        seconds: Int,
        repoRoot: URL,
        stdout: String,
        stderr: String
    ) -> String {
        var message = "FoldForge CLI timed out after \(seconds) seconds while running this workflow step."
        if stdout.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty,
           stderr.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty,
           repoRoot.path.contains("/Documents/") {
            message += "\n\nThis development build runs the Python CLI from a checkout under Documents. If macOS denied FoldForge access to Documents, allow it in System Settings > Privacy & Security > Files and Folders, then relaunch FoldForge."
        }
        return message
    }
}

private final class PipeCapture: @unchecked Sendable {
    private let fileHandle: FileHandle
    private let lock = NSLock()
    private var data = Data()

    init(pipe: Pipe) {
        self.fileHandle = pipe.fileHandleForReading
    }

    func start(on queue: DispatchQueue, group: DispatchGroup) {
        group.enter()
        queue.async {
            let captured = self.fileHandle.readDataToEndOfFile()
            self.lock.lock()
            self.data = captured
            self.lock.unlock()
            group.leave()
        }
    }

    var string: String {
        lock.lock()
        let captured = data
        lock.unlock()
        return String(data: captured, encoding: .utf8) ?? ""
    }
}

private func _joinStderr(_ stderr: String, _ message: String) -> String {
    let trimmed = stderr.trimmingCharacters(in: .whitespacesAndNewlines)
    return trimmed.isEmpty ? message : "\(trimmed)\n\(message)"
}

private func _joinStdout(_ stdout: String, _ message: String) -> String {
    let trimmed = stdout.trimmingCharacters(in: .whitespacesAndNewlines)
    return trimmed.isEmpty ? message : "\(trimmed)\n\(message)"
}

private func appleScriptEscaped(_ value: String) -> String {
    value
        .replacingOccurrences(of: "\\", with: "\\\\")
        .replacingOccurrences(of: "\"", with: "\\\"")
}
