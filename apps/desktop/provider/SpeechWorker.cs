using System;
using System.IO;
using System.Text;
using System.Speech.Recognition;
using System.Speech.Synthesis;

// Runs only for an explicit command or spoken reply. Audio stays in memory.
internal static class SpeechWorker {
    static MemoryStream Synthesize(SpeechSynthesizer speaker, string text) {
        if (text.Length == 0 || text.Length > 1200) throw new InvalidDataException();
        var wav = new MemoryStream();
        try {
            speaker.SetOutputToWaveStream(wav);
            speaker.Speak(text);
            speaker.SetOutputToNull();
            wav.Position = 0;
            return wav;
        } catch {
            wav.Dispose();
            throw;
        }
    }

    static void ServeReplies(Stream input, Stream output) {
        using (var reader = new BinaryReader(input))
        using (var writer = new BinaryWriter(output))
        using (var speaker = new SpeechSynthesizer())
        using (var idle = new System.Threading.Timer(_ => Environment.Exit(0), null, -1, -1)) {
            while (true) {
                idle.Change(30000, -1);
                int count;
                try { count = reader.ReadInt32(); }
                catch (EndOfStreamException) { return; }
                idle.Change(-1, -1);
                if (count < 1 || count > 4800) throw new InvalidDataException();
                var bytes = reader.ReadBytes(count);
                if (bytes.Length != count) throw new EndOfStreamException();
                using (var wav = Synthesize(speaker, Encoding.UTF8.GetString(bytes))) {
                    writer.Write(checked((int)wav.Length));
                    wav.CopyTo(output);
                    writer.Flush();
                }
            }
        }
    }
    static SpeechRecognitionEngine TryEngine(RecognizerInfo info) {
        SpeechRecognitionEngine engine = null;
        try {
            engine = new SpeechRecognitionEngine(info);
            if (info.Culture.TwoLetterISOLanguageName == "en") {
                var commands = new GrammarBuilder { Culture = info.Culture };
                commands.Append(new Choices("open VS Code", "open V S Code", "open Visual Studio Code",
                    "open downloads", "open documents", "open pictures", "open desktop", "check my sessions",
                    "show my sessions", "which of my coding sessions need me",
                    "open that Copilot session", "is Claude done with Pip"));
                engine.LoadGrammar(new Grammar(commands) { Name = "commands" });
            }
            engine.LoadGrammar(new DictationGrammar());
            return engine;
        } catch (ArgumentException) {
        } catch (InvalidOperationException) {
        } catch (System.Runtime.InteropServices.COMException) {
        }
        // A Windows language pack can be listed before its SAPI files are usable.
        if (engine != null) engine.Dispose();
        return null;
    }

    static SpeechRecognitionEngine Engine(string locale) {
        foreach (var info in SpeechRecognitionEngine.InstalledRecognizers()) {
            bool matches = locale == "auto"
                ? info.Culture.TwoLetterISOLanguageName == "en"
                : String.Equals(info.Culture.Name, locale, StringComparison.OrdinalIgnoreCase);
            if (!matches) continue;
            var engine = TryEngine(info);
            if (engine != null) return engine;
        }
        throw new InvalidOperationException("A matching local recognizer is required.");
    }

    [STAThread]
    static int Main(string[] args) {
        try {
            if(args.Length < 1 || args.Length > 2)return 2;
            using(var input = Console.OpenStandardInput())
            using(var output = Console.OpenStandardOutput()) {
                if(args[0]=="languages") {
                    var found = new System.Collections.Generic.HashSet<string>(StringComparer.OrdinalIgnoreCase);
                    foreach (var info in SpeechRecognitionEngine.InstalledRecognizers()) {
                        if (found.Contains(info.Culture.Name)) continue;
                        using (var engine = TryEngine(info)) {
                            if (engine != null && found.Add(info.Culture.Name)) Console.WriteLine(info.Culture.Name);
                        }
                    }
                } else if(args[0]=="recognize") {
                    using(var wav=new MemoryStream())
                    using(var engine=Engine(args.Length==2 ? args[1] : "auto")) {
                        input.CopyTo(wav);
                        if(wav.Length<44 || wav.Length>1000044)return 2;
                        wav.Position=0;
                        engine.SetInputToWaveStream(wav);
                        var result=engine.Recognize();
                        if(result!=null && result.Confidence >= (result.Grammar.Name=="commands" ? .72f : .60f)) {
                            var text=Encoding.UTF8.GetBytes(result.Text);
                            output.Write(text,0,text.Length);
                        }
                    }
                } else if(args[0]=="synthesize") {
                    var text=new StreamReader(input,Encoding.UTF8).ReadToEnd();
                    using(var speaker=new SpeechSynthesizer())
                    using(var wav=Synthesize(speaker,text)) {
                        wav.CopyTo(output);
                    }
                } else if(args[0]=="serve-replies") {
                    ServeReplies(input, output);
                } else return 2;
            }
            return 0;
        } catch(Exception error) {
            Console.Error.WriteLine(error.GetType().Name+" "+error.HResult.ToString("x8"));
            return 1;
        }
    }
}
