import SwiftUI

struct LaptopOverview: Decodable {
    let companion, project, next, mood: String
    let saved: Int
    let focus, docked: Bool
}

struct MyPip: View {
    @EnvironmentObject var focus: PhoneFocus
    @State private var address = Bridge.defaults.string(forKey: "pair") ?? ""
    @State private var laptop: LaptopOverview?
    @State private var status = ""
    @State private var busy = false
    @AppStorage("macCheckpoint") private var macCheckpoint = ""
    @State private var pasteError = ""

    var body: some View {
        NavigationStack {
            List {
                Section {
                    HStack(spacing: 14) {
                        Image("PipPortrait").resizable().scaledToFit().padding(6).frame(width: 76, height: 76)
                            .background(Circle().fill(Color("PipPear"))).accessibilityHidden(true)
                        VStack(alignment: .leading, spacing: 4) {
                            Text(laptop == nil ? "Your desktop companion" : "Connected to Pip").font(.headline)
                                .foregroundStyle(Color("PipOnPine"))
                            Text(laptop.map { "On your laptop · " + $0.mood.capitalized } ?? "Pair on the same private Wi-Fi.")
                                .font(.subheadline).foregroundStyle(Color("PipPear"))
                        }
                    }
                }
                .listRowBackground(Color("PipPine"))
                if let laptop {
                    Section {
                        LabeledContent("Project", value: laptop.project.isEmpty ? "No project yet" : laptop.project)
                        if !laptop.next.isEmpty { LabeledContent("Next step", value: laptop.next) }
                        LabeledContent("Saved items", value: String(laptop.saved))
                        LabeledContent("Desk focus", value: laptop.focus ? "On" : "Off")
                        LabeledContent("Desktop pet", value: laptop.docked ? "Top edge" : "Floating")
                    }
                    .listRowBackground(Color("PipCard"))
                    Section("Desktop companion") {
                        Button("Wave at me") { control("wave") }
                        Button(laptop.docked ? "Float desktop Pip" : "Dock desktop Pip") { control(laptop.docked ? "undock" : "dock") }
                        Button("Refresh status") { check() }
                    }
                    .disabled(busy)
                    .listRowBackground(Color("PipCard"))
                }
                Section {
                    if let checkpoint = CopiedCheckpoint.read(macCheckpoint) {
                        LabeledContent("Project", value: checkpoint.project)
                        LabeledContent("Next step", value: checkpoint.step)
                        Button("Remove from this iPhone", role: .destructive) {
                            macCheckpoint = ""
                            pasteError = ""
                        }
                    }
                    PasteButton(payloadType: String.self) { strings in
                        if let checkpoint = strings.compactMap(CopiedCheckpoint.read).first {
                            macCheckpoint = checkpoint.text
                            pasteError = ""
                        } else {
                            pasteError = "Copy a saved checkpoint from Sprout on your Mac."
                        }
                    }
                    if !pasteError.isEmpty { Text(pasteError).foregroundStyle(.secondary) }
                } header: { Text("Mac checkpoint") } footer: {
                    Text("Choose Copy checkpoint in Sprout on your Mac. With Universal Clipboard, paste it here to keep a copy on this iPhone.")
                }
                .listRowBackground(Color("PipCard"))
                Section {
                    SecureField("Laptop save URL", text: $address)
                        .keyboardType(.URL).textInputAutocapitalization(.never).autocorrectionDisabled()
                        .onChange(of: address) { _, _ in laptop = nil }
                    Button("Connect to Pip") { check() }.disabled(busy || address.isEmpty)
                } header: { Text("Pair your laptop") } footer: {
                    Text("On the laptop, open Pip’s desk, choose iPhone, enable the Wi-Fi link and copy the save URL.")
                }
                .listRowBackground(Color("PipCard"))
                if busy { ProgressView().listRowBackground(Color("PipCard")) }
                if !status.isEmpty { Text(status).accessibilityLabel(status).listRowBackground(Color("PipCard")) }
            }
            .pipSurface()
            .navigationTitle("My Pip")
            .task { if !address.isEmpty { await refresh(address) } }
        }
    }
    @MainActor func refresh(_ target: String) async {
        do {
            let raw = try await Bridge.send("overview", data: Data(), pairing: target)
            let info = try JSONDecoder().decode(LaptopOverview.self, from: Data(raw.utf8))
            guard info.companion == "Pip", address == target else { return }
            let previous = Bridge.destination()
            Bridge.defaults.set(target, forKey: "pair")
            laptop = info; status = ""
            await focus.paired(previous: previous)
            await CaptureDelivery.shared.refresh()
        } catch {
            if address == target { laptop = nil; status = "Couldn’t reach Pip. Check the private URL, Wi-Fi and laptop receiver." }
        }
    }
    func check() {
        busy = true
        Task { defer { busy = false }; await refresh(address) }
    }
    func control(_ command: String) {
        busy = true
        Task {
            defer { busy = false }
            do {
                let ack = try await Bridge.send("control", data: Data(command.utf8))
                try await Task.sleep(for: .milliseconds(300))
                await refresh(address)
                if laptop != nil { status = ack }
            } catch { laptop = nil; status = error.localizedDescription }
        }
    }
}
