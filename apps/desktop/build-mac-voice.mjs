import { execFileSync } from "node:child_process";
import { mkdirSync, mkdtempSync, renameSync, rmSync, statSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
if (process.platform === "darwin") {
  const source = fileURLToPath(
    new URL("../../macos/SpeechInput.swift", import.meta.url),
  );
  const destination = fileURLToPath(
    new URL("./src-tauri/generated/mac-voice", import.meta.url),
  );
  const prior = statSync(destination, { throwIfNoEntry: false });
  if (
    !prior ||
    prior.mtimeMs <
      Math.max(
        statSync(source).mtimeMs,
        statSync(fileURLToPath(import.meta.url)).mtimeMs,
      )
  ) {
    mkdirSync(dirname(destination), { recursive: true });
    const tmp = mkdtempSync(join(dirname(destination), "swift-"));
    try {
      const slices = ["arm64", "x86_64"].map((arch) => {
        const out = join(tmp, arch);
        execFileSync(
          "xcrun",
          [
            "swiftc",
            "-O",
            "-target",
            arch + "-apple-macosx11.0",
            source,
            "-o",
            out,
          ],
          { stdio: "inherit" },
        );
        return out;
      });
      const result = join(tmp, "voice");
      execFileSync("xcrun", ["lipo", "-create", ...slices, "-output", result]);
      execFileSync("codesign", ["--force", "--sign", "-", result]);
      renameSync(result, destination);
    } finally {
      rmSync(tmp, { recursive: true, force: true });
    }
  }
}
