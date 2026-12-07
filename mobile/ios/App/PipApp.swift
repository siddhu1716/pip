import SwiftUI
import FamilyControls
import AppIntents

@main struct PipApp: App {
    @StateObject private var focus = PhoneFocus.shared
    @Environment(\.scenePhase) private var phase
    @State private var tab = "chat"
    @State private var opened: String?
    @State private var settings = false
    var body: some Scene {
        WindowGroup {
            TabView(selection: $tab) {
                PipChat(settings: $settings).tabItem { Label("Pip", systemImage: "bubble.left.and.bubble.right") }.tag("chat")
                #if PIP_SIDELOAD
                SideloadFocus().tabItem { Label("Focus", systemImage: "moon.fill") }.tag("focus")
                #else
                DockView().tabItem { Label("Focus", systemImage: "moon.fill") }.tag("focus")
                #endif
            }
            .tint(Color("PipAccent"))
            .environmentObject(focus)
            .sheet(isPresented: $settings) {
                MyPip(incoming: $opened).environmentObject(focus).tint(Color("PipAccent"))
            }
            // Scanning Pip Desk's pairing code with the Camera opens its pip://pair link in Settings.
            .onOpenURL { url in
                opened = url.absoluteString
                tab = "chat"
                settings = true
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
            // Leaving Pip mid-delivery still leaves a refresh scheduled for what waits.
            .onChange(of: phase) { _, now in
                if now == .background { CaptureDelivery.shared.schedule() }
            }
            #if DEBUG
            // CI's simulator screenshots open Settings at launch with `-PipOpenSettings YES`.
            .onAppear { if UserDefaults.standard.bool(forKey: "PipOpenSettings") { settings = true } }
            #endif
        }
        .backgroundTask(.appRefresh(Bridge.deliveryTask)) {
            await CaptureDelivery.background()
        }
    }
}

#if PIP_SIDELOAD
/// A build sideloaded with a free Apple ID can't have the NFC and Screen Time entitlements that dock focus needs.
struct SideloadFocus: View {
    var body: some View {
        NavigationStack {
            Form {
                Text("Focus with the Pip dock needs the App Store version of Pip.").listRowBackground(Color("PipCard"))
            }
            .pipSurface()
            .navigationTitle("Phone focus")
        }
    }
}
#else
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
#endif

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
        if focus.laptop == nil { return "Phone focus works offline. To sync, pair your laptop in Settings on the Pip tab." }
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

extension View {
    /// The paper background shared with the Desk and Android. Rows use PipCard.
    func pipSurface() -> some View {
        scrollContentBackground(.hidden).background(Color("PipPaper"))
    }
}
