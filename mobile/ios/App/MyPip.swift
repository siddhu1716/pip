import SwiftUI

struct LaptopOverview: Decodable {
    let companion, project, next, mood: String
    let saved: Int
    let focus, docked: Bool
}

struct MyPip: View {
    @EnvironmentObject var focus: PhoneFocus
    /// A pairing link the Camera opened from Pip Desk's QR code.
    @Binding var incoming: String?
    @State private var link = ""
    @State private var confirming = false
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
                            Text(subtitle).font(.subheadline).foregroundStyle(Color("PipPear"))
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
                    if let paired = focus.laptop {
                        LabeledContent("Laptop", value: paired.name.isEmpty ? "Paired" : paired.name)
                        Button("Forget this laptop", role: .destructive) { forget(paired) }.disabled(busy)
                    }
                    SecureField("Pairing link", text: $link)
                        .keyboardType(.URL).textInputAutocapitalization(.never).autocorrectionDisabled()
                    Button("Pair with this link") { pair() }.disabled(busy || link.isEmpty)
                } header: { Text("Pair your laptop") } footer: {
                    Text("On your laptop open Pip Desk → Phone inbox → Pair a phone, then scan the code with your iPhone camera. You can also paste the pairing link here.")
                }
                .listRowBackground(Color("PipCard"))
                if busy { ProgressView().listRowBackground(Color("PipCard")) }
                if !status.isEmpty { Text(status).accessibilityLabel(status).listRowBackground(Color("PipCard")) }
            }
            .pipSurface()
            .navigationTitle("My Pip")
            .task { await refresh() }
            .onAppear { receive() }
            .onChange(of: incoming) { _, _ in receive() }
            // An opened link could come from anywhere, so the owner confirms before this iPhone sends to a new laptop.
            .confirmationDialog("Pair with \(offered)?", isPresented: $confirming, titleVisibility: .visible) {
                Button("Pair") { pair() }
                Button("Cancel", role: .cancel) { link = "" }
            } message: {
                Text("Your shares from this iPhone will go to this laptop.")
            }
        }
    }
    private var subtitle: String {
        if let laptop { return "On your laptop · " + laptop.mood.capitalized }
        if let paired = focus.laptop { return "Paired with " + (paired.name.isEmpty ? "your laptop" : paired.name) }
        return "Pair on the same private Wi-Fi."
    }
    private var offered: String {
        let name = (try? PairingLink.read(link))?.name ?? ""
        return name.isEmpty ? "this laptop" : name
    }
    func receive() {
        guard let opened = incoming else { return }
        incoming = nil
        link = opened
        confirming = true
    }
    @MainActor func refresh() async {
        guard let paired = focus.laptop, paired.offers("state") else { laptop = nil; return }
        do {
            let reply = try await Bridge.send("state", pairing: paired, timeout: 10)
            let info = try JSONDecoder().decode(LaptopOverview.self, from: reply)
            guard info.companion == "Pip", focus.laptop == paired else { return }
            laptop = info; status = ""
        } catch {
            guard focus.laptop == paired else { return }
            laptop = nil
            status = error is PairingRemoved ? error.localizedDescription : "Couldn’t reach your laptop. Check that it’s on the same private Wi-Fi."
        }
    }
    func check() {
        busy = true
        Task { defer { busy = false }; await refresh() }
    }
    func pair() {
        busy = true
        let text = link
        Task {
            defer { busy = false }
            do {
                let paired = try await Bridge.pair(text)
                link = ""; laptop = nil
                status = "Paired with " + (paired.name.isEmpty ? "your laptop" : paired.name) + "."
                await focus.paired()
                await CaptureDelivery.shared.refresh()
                await refresh()
            } catch {
                status = error is PhoneError ? error.localizedDescription
                    : "Couldn’t reach your laptop securely. Join the same private Wi-Fi, then scan a new code."
            }
        }
    }
    func forget(_ paired: Pairing) {
        busy = true
        Task {
            defer { busy = false }
            // Also remove this phone on the laptop when it is reachable.
            let removed = (try? await Bridge.send("unpair", pairing: paired, timeout: 8)) != nil
            do { try Bridge.store.remove() } catch { status = error.localizedDescription; return }
            laptop = nil
            status = removed ? "This iPhone no longer sends to your laptop." : "Removed from this iPhone. Also remove it in Pip Desk on your laptop."
            await focus.paired()
            await CaptureDelivery.shared.refresh()
        }
    }
}
