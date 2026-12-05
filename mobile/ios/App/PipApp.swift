import SwiftUI
import FamilyControls
import AppIntents

@main struct PipApp: App {
    @StateObject private var focus = PhoneFocus.shared
    @Environment(\.scenePhase) private var phase
    @State private var tab = "focus"
    @State private var opened: String?
    var body: some Scene {
        WindowGroup {
            TabView(selection: $tab) {
                DockView().tabItem { Label("Phone focus", systemImage: "moon.fill") }.tag("focus")
                MyPip(incoming: $opened).tabItem { Label("My Pip", systemImage: "eyes") }.tag("pip")
                Companion().tabItem { Label("Capture & chat", systemImage: "bubble.left.and.bubble.right") }.tag("chat")
            }
            .tint(Color("PipAccent"))
            .environmentObject(focus)
            // Scanning Pip Desk's pairing code with the Camera opens its pip://pair link here.
            .onOpenURL { url in
                opened = url.absoluteString
                tab = "pip"
            }
            .task(id: phase) {
                guard phase == .active else { return }
                focus.reconcile()
                while !Task.isCancelled {
                    await focus.sync()
                    await CaptureDelivery.shared.refresh()
                    do { try await Task.sleep(for: .seconds(20)) } catch { return }
                }
            }
        }
    }
}

struct ScanDockIntent: AppIntent {
    static var title: LocalizedStringResource = "Scan Pip Dock"
    static var openAppWhenRun = true
    @MainActor func perform() async throws -> some IntentResult {
        PhoneFocus.shared.scan(selection: DockView.savedSelection)
        return .result()
    }
}
struct PipShortcuts: AppShortcutsProvider {
    static var appShortcuts: [AppShortcut] {
        AppShortcut(intent: ScanDockIntent(), phrases: ["Scan my \(.applicationName) dock"], shortTitle: "Scan Pip dock", systemImageName: "wave.3.right")
    }
}

struct DockView: View {
    @EnvironmentObject var focus: PhoneFocus
    @ObservedObject private var authorization = AuthorizationCenter.shared
    @State private var picker = false
    @State private var confirmRecovery = false
    @State private var selection = savedSelection
    static var savedSelection: FamilyActivitySelection {
        (try? JSONDecoder().decode(FamilyActivitySelection.self, from: Bridge.defaults.data(forKey: "selection") ?? Data())) ?? FamilyActivitySelection()
    }
    var active: Bool { focus.record.session != nil }
    var approved: Bool { authorization.authorizationStatus == .approved }
    var count: Int { selection.applicationTokens.count + selection.categoryTokens.count + selection.webDomainTokens.count }
    var syncStatus: String {
        if focus.laptop == nil { return "Phone focus works offline. Pair your laptop in My Pip to sync." }
        if focus.syncDestination == nil { return "This laptop doesn’t sync phone focus yet." }
        return focus.record.pending != nil ? "Waiting to reach your paired laptop." : "No pending focus update."
    }
    var body: some View {
        NavigationStack {
            Form {
                Section("On this iPhone") {
                    LabeledContent("Phone focus", value: focus.storageFailed ? "Unavailable" : active ? "Active" : "Off")
                    if active {
                        if focus.selectionUnavailable { Text("Your previous selection cannot be restored. Use lost-dock recovery, then choose your apps again.") }
                        else { Text(approved ? "Your selected apps stay blocked after the laptop timer ends. Scan the same dock to finish." :
                                "Screen Time permission is needed to enforce this session. Restore access or recover your dock.") }
                    }
                    if !approved {
                        Button("Allow Screen Time access") {
                            Task {
                                do { try await authorization.requestAuthorization(for: .individual); focus.reconcile() }
                                catch { focus.message = "Screen Time access was not granted. You can try again here or check Settings." }
                            }
                        }
                    }
                    Button("Choose apps, categories and websites") { picker = true }
                        .disabled(active || !approved || focus.storageFailed)
                    LabeledContent("Selected items", value: String(count))
                    Button(active ? "Scan same dock to finish" : "Scan dock to start focus") { focus.scan(selection: selection) }
                        .disabled(focus.storageFailed || focus.scanning || (!active && (!approved || count == 0)))
                    if focus.scanning { ProgressView("Waiting for dock") }
                }
                .listRowBackground(Color("PipCard"))
                Section("Laptop sync") {
                    Text(syncStatus)
                    if focus.syncDestination != nil && focus.record.pending != nil {
                        Button("Retry laptop sync") { Task { await focus.sync() } }
                    }
                }
                .listRowBackground(Color("PipCard"))
                if active || focus.storageFailed || focus.record.dock != nil {
                    Section {
                        Button(active || focus.storageFailed ? "Lost dock recovery" : "Replace dock", role: .destructive) { confirmRecovery = true }
                    }
                    .listRowBackground(Color("PipCard"))
                }
                if !focus.message.isEmpty { Text(focus.message).listRowBackground(Color("PipCard")) }
            }
            .pipSurface()
            .navigationTitle("Phone focus")
            .familyActivityPicker(isPresented: $picker, selection: $selection)
            .onChange(of: selection) { _, value in
                if !active, let data = try? JSONEncoder().encode(value) { Bridge.defaults.set(data, forKey: "selection") }
            }
            .onChange(of: authorization.authorizationStatus) { _, _ in focus.reconcile() }
            .confirmationDialog("Remove this dock from your iPhone?", isPresented: $confirmRecovery, titleVisibility: .visible) {
                Button("Verify owner and remove dock", role: .destructive) { Task { await focus.recover() } }
                Button("Cancel", role: .cancel) {}
            } message: { Text("Verify with Face ID, Touch ID or your device passcode. This ends phone focus on this iPhone.") }
        }
    }
}

struct Companion: View {
    @EnvironmentObject var focus: PhoneFocus
    @ObservedObject var delivery = CaptureDelivery.shared
    @State private var text = ""
    @State private var response = ""
    @State private var busy = false
    var body: some View {
        NavigationStack {
            Form {
                Section("Send to Pip") {
                    TextField("A question, link, or thought",text:$text,axis:.vertical).lineLimit(2...5)
                    Group {
                    if offers("ask") { Button("Ask my laptop") { send("ask") } }
                    if offers("capture") { Button("Save to Pip") { send("capture") } }
                    if offers("search") { Button("Find a save") { send("search") } }
                    }.disabled(busy || text.trimmingCharacters(in:.whitespacesAndNewlines).isEmpty)
                    if !offers("ask") { Text("This laptop doesn’t answer questions yet.").foregroundStyle(.secondary) }
                }
                .listRowBackground(Color("PipCard"))
                Section("Capture delivery") {
                    LabeledContent("Pending for this laptop", value: String(delivery.pending))
                    if delivery.other > 0 { Text("Other captures are waiting for their original laptop.") }
                    if let last = delivery.last { LabeledContent("Last delivered", value: last.formatted()) }
                    if !delivery.message.isEmpty { Text(delivery.message) }
                    if delivery.refused > 0 {
                        Text(delivery.refused == 1 ? "Your laptop couldn’t save 1 capture." : "Your laptop couldn’t save \(delivery.refused) captures.")
                        Text("Share a PNG or JPEG photo, an MP4 or MOV video, or a link.").foregroundStyle(.secondary)
                        Button("Remove refused captures", role: .destructive) { Task { await delivery.discardRefused() } }
                    }
                    if delivery.pending > 0 { Button("Retry delivery") { Task { await delivery.refresh() } } }
                }
                .listRowBackground(Color("PipCard"))
                if busy { ProgressView().listRowBackground(Color("PipCard")) }
                if !response.isEmpty { Section { Text(response).textSelection(.enabled) }.listRowBackground(Color("PipCard")) }
            }
            .pipSurface()
            .navigationTitle("Capture & chat")
        }
    }
    /// Before pairing every action shows, and each one explains that pairing comes first.
    func offers(_ feature: String) -> Bool { focus.laptop?.offers(feature) ?? true }
    func send(_ action: String) {
        busy = true
        Task {
            defer { busy = false }
            do {
                if action == "capture" {
                    let queue = try CaptureQueue.shared()
                    let id = try queue.enqueue(Data(text.utf8), type: "text/plain", reason: "", destination: Bridge.pairing?.destination)
                    text = ""
                    response = "Capture queued on this iPhone."
                    await delivery.refresh()
                    if queue.refused(id) { response = "Your laptop couldn’t save this." }
                    else if !queue.contains(id) { response = "Saved on your laptop." }
                } else {
                    guard let pairing = Bridge.pairing else { throw PhoneError.message("Pair your laptop in My Pip first.") }
                    response = try await Bridge.answer(action, text, pairing: pairing)
                }
            } catch { response = error.localizedDescription }
        }
    }
}

extension View {
    /// The paper background shared with the Desk and Android. Rows use PipCard.
    func pipSurface() -> some View {
        scrollContentBackground(.hidden).background(Color("PipPaper"))
    }
}
