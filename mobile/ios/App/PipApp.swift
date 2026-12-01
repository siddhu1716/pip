import SwiftUI
import FamilyControls
import ManagedSettings
import ActivityKit
import AppIntents

@main struct PipApp: App { var body: some Scene { WindowGroup { Companion() } } }

@MainActor enum FocusSession {
    static let store = ManagedSettingsStore(named: .init("PipFocus"))
    static func set(_ on: Bool) async throws {
        if on {
            _ = try await Bridge.send("focus:on", data: Data())
            if AuthorizationCenter.shared.authorizationStatus == .approved,
               let data = Bridge.defaults.data(forKey:"selection"), let choice = try? JSONDecoder().decode(FamilyActivitySelection.self, from:data) {
                store.shield.applications = choice.applicationTokens
                store.shield.applicationCategories = .specific(choice.categoryTokens)
                store.shield.webDomains = choice.webDomainTokens
            }
            if ActivityAuthorizationInfo().areActivitiesEnabled && Activity<PipFocus>.activities.isEmpty {
                _ = try? Activity.request(attributes:PipFocus(title:"Desk focus"), content:.init(state:.init(start:Date()), staleDate:nil))
            }
        } else {
            store.clearAllSettings()
            for activity in Activity<PipFocus>.activities { await activity.end(nil,dismissalPolicy:.immediate) }
            _ = try await Bridge.send("focus:off", data:Data())
        }
    }
}

struct PipFocusIntent: AppIntent {
    static var title: LocalizedStringResource = "Set Pip Focus"
    @Parameter(title:"Focus on") var enabled: Bool
    func perform() async throws -> some IntentResult {
        try await FocusSession.set(enabled)
        return .result()
    }
}
struct PipShortcuts: AppShortcutsProvider {
    static var appShortcuts: [AppShortcut] {
        AppShortcut(intent:PipFocusIntent(), phrases:["Set focus with \(.applicationName)"], shortTitle:"Set Pip focus",systemImageName:"moon.fill")
    }
}

struct Companion: View {
    @State private var pair = Bridge.defaults.string(forKey:"pair") ?? ""
    @State private var text = ""
    @State private var response = ""
    @State private var busy = false
    @State private var picker = false
    @State private var selection = (try? JSONDecoder().decode(FamilyActivitySelection.self, from:Bridge.defaults.data(forKey:"selection") ?? Data())) ?? FamilyActivitySelection()
    var body: some View {
        NavigationStack {
            Form {
                Section("My laptop") {
                    SecureField("Private save URL",text:$pair).textInputAutocapitalization(.never).autocorrectionDisabled()
                    Button("Pair laptop") { do { _ = try Bridge.endpoint(pair,"capture"); Bridge.defaults.set(pair,forKey:"pair"); response="Address saved." } catch { response=error.localizedDescription } }
                }
                Section("Talk to Pip") {
                    TextField("A question, link, or thought",text:$text,axis:.vertical).lineLimit(2...5)
                    Group {
                    Button("Ask my laptop") { send("ask") }
                    Button("Save to memory") { send("capture") }
                    Button("Find a save") { send("search") }
                    }.disabled(busy || text.trimmingCharacters(in:.whitespacesAndNewlines).isEmpty)
                }
                Section("Focus") {
                    Button("Choose apps to shield") { Task { do { try await AuthorizationCenter.shared.requestAuthorization(for:.individual); picker=true } catch {response=error.localizedDescription} } }
                    Button("Start focus") { focus(true) }; Button("Finish focus") { focus(false) }
                }.disabled(busy)
                if busy { ProgressView() }
                if !response.isEmpty { Section { Text(response).textSelection(.enabled) } }
            }.navigationTitle("Pip").familyActivityPicker(isPresented:$picker,selection:$selection)
             .onChange(of:selection) { _, choice in if let data=try? JSONEncoder().encode(choice) { Bridge.defaults.set(data,forKey:"selection") } }
        }
    }
    func send(_ action:String) { busy=true; Task { defer { busy=false }; do { let answer=try await Bridge.send(action,data:Data(text.utf8)); response=answer.isEmpty ? "Saved on your laptop." : answer } catch { response=error.localizedDescription } } }
    func focus(_ on:Bool) { busy=true; Task { defer { busy=false }; do { try await FocusSession.set(on); response=on ? "Focus started." : "Focus finished." } catch {response=error.localizedDescription} } }
}
