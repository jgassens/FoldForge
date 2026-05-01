import Foundation

let defaultSequenceSearchSources = "local,uniprot,ncbi,rcsb"
let foldSpecFilenameSuffix = ".foldspec.json"

enum AssemblyLayoutChoice: String, CaseIterable, Identifiable {
    case auto
    case separateChains
    case fusion

    var id: String { rawValue }

    var title: String {
        switch self {
        case .auto:
            "Auto"
        case .separateChains:
            "Separate"
        case .fusion:
            "Fusion"
        }
    }

    var cliValue: String {
        switch self {
        case .auto:
            "auto"
        case .separateChains:
            "separate_chains"
        case .fusion:
            "fusion"
        }
    }
}

enum LinkerConstructionChoice: String, CaseIterable, Identifiable {
    case defaultGGGGSx3
    case custom
    case none

    var id: String { rawValue }

    var title: String {
        switch self {
        case .defaultGGGGSx3:
            "GGGGSx3"
        case .custom:
            "Custom"
        case .none:
            "No linker"
        }
    }

    func cliValue(customLinker: String) throws -> String {
        switch self {
        case .defaultGGGGSx3:
            "GGGGSx3"
        case .custom:
            try requiredCustomLinker(customLinker)
        case .none:
            "none"
        }
    }

    private func requiredCustomLinker(_ value: String) throws -> String {
        let trimmed = value.trimmingCharacters(in: .whitespacesAndNewlines)
        if trimmed.isEmpty {
            throw WorkflowInputError.missingLinker
        }
        return trimmed
    }
}

enum WorkflowInputError: LocalizedError, Equatable {
    case missingWorkflow
    case missingFoldSpec
    case missingRunDirectory
    case missingBuildRequest
    case missingSequence
    case missingResolvedCandidates
    case missingBuildOutputPath
    case missingFoldSpecNameStem
    case missingLinker
    case noCommandForStep

    var errorDescription: String? {
        switch self {
        case .missingWorkflow:
            "Choose a module first."
        case .missingFoldSpec:
            "Choose a FoldSpec YAML or JSON file first."
        case .missingRunDirectory:
            "Choose an AlphaFold 3 output directory first."
        case .missingBuildRequest:
            "Describe what you want to build first."
        case .missingSequence:
            "Paste an amino-acid sequence first."
        case .missingResolvedCandidates:
            "Search sequences and select one candidate for each molecule before building."
        case .missingBuildOutputPath:
            "Choose where to save the FoldSpec before building."
        case .missingFoldSpecNameStem:
            "Enter the first sequence name before .foldspec.json, for example qbeta.foldspec.json."
        case .missingLinker:
            "Enter a linker pattern or choose GGGGSx3 or No linker."
        case .noCommandForStep:
            "This module step is an instruction step, not a CLI action."
        }
    }
}

struct SequenceSearchPayload: Decodable, Equatable {
    var query: String
    var inferTerms: Bool
    var sources: [String]
    var searches: [SequenceSearchGroup]

    enum CodingKeys: String, CodingKey {
        case query
        case inferTerms = "infer_terms"
        case sources
        case searches
    }
}

struct SequenceSearchGroup: Decodable, Equatable, Identifiable {
    var term: String
    var warnings: [String]
    var candidates: [SequenceCandidate]

    var id: String { term }
}

struct SequenceCandidate: Codable, Equatable, Identifiable {
    var id: String
    var name: String
    var sequence: String
    var source: String
    var sourceURL: String
    var url: String?
    var label: String?
    var length: Int
    var score: Double?
    var accession: String?
    var candidateID: String?
    var sourceRank: Int?
    var aliases: [String]?
    var organism: String?
    var taxID: String?
    var reviewed: Bool?
    var sequenceHash: String?
    var query: String?
    var rrfScore: Double?
    var finalScore: Double?
    var rankExplanation: [String]?
    var retrievedAt: String?

    enum CodingKeys: String, CodingKey {
        case id
        case name
        case sequence
        case source
        case sourceURL = "source_url"
        case url
        case label
        case length
        case score
        case accession
        case candidateID = "candidate_id"
        case sourceRank = "source_rank"
        case aliases
        case organism
        case taxID = "tax_id"
        case reviewed
        case sequenceHash = "sequence_hash"
        case query
        case rrfScore = "rrf_score"
        case finalScore = "final_score"
        case rankExplanation = "rank_explanation"
        case retrievedAt = "retrieved_at"
    }

    var displayURL: String {
        url ?? sourceURL
    }

    var displayName: String {
        organism.map { "\(name) | \($0)" } ?? name
    }
}

struct SequenceCandidateSelectionPayload: Encodable {
    var candidates: [SequenceCandidateSelection]
}

struct SequenceCandidateSelection: Encodable, Equatable {
    var query: String
    var candidate: SequenceCandidate
}

struct CLICommand: Equatable {
    var arguments: [String]

    var displayText: String {
        (["foldforge"] + arguments).map(shellQuoted).joined(separator: " ")
    }
}

func defaultAlphaFold3OutputPath(for source: String) -> String {
    let sourceURL = URL(fileURLWithPath: source)
    let directory = sourceURL.deletingLastPathComponent()
    var stem = sourceURL.deletingPathExtension().lastPathComponent
    if stem.hasSuffix(".foldspec") {
        stem.removeLast(".foldspec".count)
    }
    return directory.appendingPathComponent("\(stem).af3.json").path
}

func defaultAlphaFoldServerOutputPath(for source: String) -> String {
    defaultAlphaFoldServerDownloadPath(for: source)
}

func defaultAlphaFoldServerDownloadPath(
    for source: String,
    downloadsDirectory: URL = defaultDownloadsDirectory()
) -> String {
    let sourceURL = URL(fileURLWithPath: source)
    var stem = sourceURL.deletingPathExtension().lastPathComponent
    if stem.hasSuffix(".foldspec") {
        stem.removeLast(".foldspec".count)
    }
    if stem.isEmpty {
        stem = "foldforge_job"
    }
    return downloadsDirectory.appendingPathComponent("\(stem).afserver.json").path
}

func defaultDownloadsDirectory() -> URL {
    FileManager.default.urls(for: .downloadsDirectory, in: .userDomainMask).first
        ?? URL(fileURLWithPath: NSHomeDirectory()).appendingPathComponent("Downloads")
}

func defaultG2BundlePath(for source: String, relativeTo baseDirectory: URL? = nil) -> String {
    let stem = foldSpecNameStem(from: source).isEmpty ? "foldforge_job" : foldSpecNameStem(from: source)
    let base = baseDirectory ?? URL(fileURLWithPath: FileManager.default.currentDirectoryPath)
    return base.appendingPathComponent("runs")
        .appendingPathComponent(stem)
        .appendingPathComponent("g2")
        .standardizedFileURL
        .path
}

func defaultG2PlanPath(for source: String, relativeTo baseDirectory: URL? = nil) -> String {
    URL(fileURLWithPath: defaultG2BundlePath(for: source, relativeTo: baseDirectory))
        .appendingPathComponent("slurm_plan.json")
        .path
}

func defaultG2SubmissionPath(for source: String, relativeTo baseDirectory: URL? = nil) -> String {
    URL(fileURLWithPath: defaultG2BundlePath(for: source, relativeTo: baseDirectory))
        .appendingPathComponent("slurm_submission.json")
        .path
}

func defaultG2FetchPath(for source: String, relativeTo baseDirectory: URL? = nil) -> String {
    URL(fileURLWithPath: defaultG2BundlePath(for: source, relativeTo: baseDirectory))
        .appendingPathComponent("results")
        .path
}

func foldSpecNameStem(from source: String) -> String {
    let trimmed = source.trimmingCharacters(in: .whitespacesAndNewlines)
    guard !trimmed.isEmpty else {
        return ""
    }
    let filename = URL(fileURLWithPath: trimmed).lastPathComponent
    if filename == foldSpecFilenameSuffix {
        return ""
    }
    if filename.hasSuffix(foldSpecFilenameSuffix) {
        return String(filename.dropLast(foldSpecFilenameSuffix.count))
    }
    return filename
}

func foldSpecPathReplacingStem(_ newStem: String, in source: String) -> String {
    let trimmedSource = source.trimmingCharacters(in: .whitespacesAndNewlines)
    let stem = newStem.trimmingCharacters(in: .whitespacesAndNewlines)
    let filename = stem.isEmpty ? foldSpecFilenameSuffix : "\(stem)\(foldSpecFilenameSuffix)"

    guard !trimmedSource.isEmpty else {
        return filename
    }

    let sourceURL = URL(fileURLWithPath: trimmedSource)
    let directory = sourceURL.deletingLastPathComponent()
    if trimmedSource.hasPrefix("/") {
        return directory.appendingPathComponent(filename).path
    }

    let directoryPath = directory.relativePath
    if directoryPath == "." || directoryPath.isEmpty {
        return filename
    }
    return directory.appendingPathComponent(filename).relativePath
}

func foldSpecPathHasRequiredStem(_ source: String) -> Bool {
    let stem = foldSpecNameStem(from: source)
        .trimmingCharacters(in: .whitespacesAndNewlines)
    return !stem.isEmpty && stem.lowercased() != "job"
}

func defaultResolvedCandidatesPath(for source: String, relativeTo baseDirectory: URL? = nil) -> String {
    let trimmed = source.trimmingCharacters(in: .whitespacesAndNewlines)
    let normalizedSource = trimmed.isEmpty ? "job.foldspec.json" : trimmed
    let sourceURL: URL
    if let baseDirectory, !normalizedSource.hasPrefix("/") {
        sourceURL = baseDirectory.appendingPathComponent(normalizedSource).standardizedFileURL
    } else {
        sourceURL = URL(fileURLWithPath: normalizedSource)
    }
    let directory = sourceURL.deletingLastPathComponent()
    var stem = sourceURL.deletingPathExtension().lastPathComponent
    if stem.isEmpty {
        stem = "job"
    }
    if stem.hasSuffix(".foldspec") {
        stem.removeLast(".foldspec".count)
    }
    return directory.appendingPathComponent("\(stem).resolved-candidates.json").path
}

func defaultResolvedCandidatesScratchPath(
    for source: String,
    temporaryDirectory: URL = FileManager.default.temporaryDirectory
) -> String {
    let defaultPath = defaultResolvedCandidatesPath(for: source)
    let stem = URL(fileURLWithPath: defaultPath)
        .deletingPathExtension()
        .lastPathComponent
    let scratchDirectory = temporaryDirectory
        .appendingPathComponent("foldforge-gui", isDirectory: true)
    return scratchDirectory.appendingPathComponent("\(stem).json").path
}

func resolvedWorkflowPath(for source: String, relativeTo baseDirectory: URL) -> String {
    let trimmed = source.trimmingCharacters(in: .whitespacesAndNewlines)
    let normalizedSource = trimmed.isEmpty ? "job.foldspec.json" : trimmed
    if normalizedSource.hasPrefix("/") {
        return URL(fileURLWithPath: normalizedSource).standardizedFileURL.path
    }
    return baseDirectory.appendingPathComponent(normalizedSource).standardizedFileURL.path
}

func shellQuoted(_ value: String) -> String {
    let safeCharacters = CharacterSet(charactersIn: "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_@%+=:,./-")
    if value.rangeOfCharacter(from: safeCharacters.inverted) == nil {
        return value
    }
    return "'" + value.replacingOccurrences(of: "'", with: "'\\''") + "'"
}
