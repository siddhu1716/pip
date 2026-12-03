import ActivityKit
import FamilyControls
import LocalAuthentication
import ManagedSettings
import SwiftUI

@MainActor final class PhoneFocus: ObservableObject {
    static let shared = PhoneFocus()
    @Published private(set) var record = DockFocus()
    @Published var message = ""
    @Published private(set) var selectionUnavailable = false
    @Published private(set) var scanning = false
    @Published private(set) var storageFailed = false
    private var syncing = false
    private let reader = DockReader()
    private let store = ManagedSettingsStore(named: .init("PipFocus"))
    private let file = FocusFile(url: FileManager.default.urls(for: .applicationSupportDirectory, in: .userDomainMask)[0]
        .appendingPathComponent("DockFocus/state.json"))

    init() {
        do {
            record = try file.load()
            // An older Pip could leave shields without a matching dock record.
            if !FileManager.default.fileExists(atPath: file.url.path),
               store.shield.applications != nil || store.shield.applicationCategories != nil || store.shield.webDomains != nil {
                var legacy = record
                legacy.session = DockSession(id: UUID(), dock: nil, choice: Bridge.defaults.data(forKey: "selection") ?? Data(), start: Date())
                try commit(legacy)
            }
            reconcile()
        } catch { storageFailed = true; message = "Focus storage is unavailable. Unlock this iPhone and reopen Pip, or use lost-dock recovery." }
    }

    func commit(_ next: DockFocus) throws {
        try file.write(next)
        record = next
    }

    func scan(selection: FamilyActivitySelection) {
        guard !scanning, !storageFailed else { return }
        scanning = true
        reader.scan { result in
            self.scanning = false
            do {
                let tag = try result.get()
                let empty = selection.applicationTokens.isEmpty && selection.categoryTokens.isEmpty && selection.webDomainTokens.isEmpty
                let choice = empty ? nil : try JSONEncoder().encode(selection)
                var next = self.record
                try next.tap(tag, choice: choice, approved: AuthorizationCenter.shared.authorizationStatus == .approved,
                             destination: Bridge.destination())
                try self.commit(next)
                self.message = next.session == nil ? "Phone focus finished." : "Phone focus started."
                self.reconcile()
                Task { await self.sync() }
            } catch { self.message = error.localizedDescription }
        }
    }

    func reconcile() {
        guard !storageFailed else { return }
        selectionUnavailable = false
        switch record.shields(approved: AuthorizationCenter.shared.authorizationStatus == .approved) {
        case .clear:
            store.clearAllSettings()
            endActivities()
        case .needsPermission:
            endActivities()
        case .apply(let snapshot):
            guard let session = record.session, let selection = try? JSONDecoder().decode(FamilyActivitySelection.self, from: snapshot) else {
                selectionUnavailable = true
                endActivities()
                return
            }
            store.shield.applications = selection.applicationTokens
            store.shield.applicationCategories = .specific(selection.categoryTokens)
            store.shield.webDomains = selection.webDomainTokens
            store.shield.webDomainCategories = .specific(selection.categoryTokens)
            if ActivityAuthorizationInfo().areActivitiesEnabled && Activity<PipFocus>.activities.isEmpty {
                _ = try? Activity.request(attributes: PipFocus(title: "Phone focus"), content: .init(state: .init(start: session.start), staleDate: nil))
            }
        }
    }

    private func endActivities() {
        for activity in Activity<PipFocus>.activities {
            Task { await activity.end(nil, dismissalPolicy: .immediate) }
        }
    }

    func recover() async {
        let expected = record.session?.id
        do {
            let authenticated = try await LAContext().evaluatePolicy(.deviceOwnerAuthentication, localizedReason: "Reset your Pip dock on this iPhone.")
            var next = record
            try next.recover(expected: expected, authenticated: authenticated, destination: Bridge.destination())
            if storageFailed { next.queue(Bridge.destination()) }
            try commit(next)
            storageFailed = false
            reconcile()
            message = "Dock removed. Scan a dock to start a new session."
            await sync()
        } catch { message = error.localizedDescription }
    }

    func paired(previous: String?) async {
        let destination = Bridge.destination()
        if previous != destination {
            var next = record
            next.pending = nil
            if next.session != nil { next.queue(destination) }
            do { if !storageFailed { try commit(next) } } catch { message = error.localizedDescription }
        }
        await sync()
    }

    func sync() async {
        guard !syncing, !storageFailed else { return }
        syncing = true
        defer { syncing = false }
        await deliverFocus(current: { record.pending }, destination: { Bridge.destination() }, send: { update in
            guard let pairing = Bridge.defaults.string(forKey: "pair"), update.destination == Bridge.destination(pairing) else {
                throw PhoneError.message("The paired laptop changed.")
            }
            _ = try await Bridge.send(update.active ? "focus:on" : "focus:off", data: Data(), pairing: pairing, timeout: 5)
        }, acknowledge: { update in
            var next = record
            next.acknowledge(update)
            try commit(next)
        })
    }
}
