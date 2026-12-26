{ pkgs }:
let
  version = "0.1.2";
  release =
    {
      aarch64-darwin = {
        platform = "macos-arm64";
        hash = "sha256-8ORD4UXifDP//Sgq8ufMp2kHnP/x4Q2Umff6zfvWLX4=";
      };
      x86_64-linux = {
        platform = "linux-x64";
        hash = "sha256-mwalFsHIxUxrWqPru9SeFPUmdA9MsUT+Qz9FbnZwDpA=";
      };
      aarch64-linux = {
        platform = "linux-arm64";
        hash = "sha256-2n1kE9mlD66nH2QhevFLHnnoXJHIDa/LouNjgfAUeok=";
      };
    }
    .${pkgs.stdenv.hostPlatform.system};
in
pkgs.stdenvNoCC.mkDerivation {
  pname = "blood-browser";
  inherit version;
  src = pkgs.fetchurl {
    url = "https://github.com/context-dot-dev/blood-browser/releases/download/v${version}/blood-browser-${release.platform}.gz";
    inherit (release) hash;
  };
  nativeBuildInputs = pkgs.lib.optionals pkgs.stdenv.hostPlatform.isLinux [ pkgs.autoPatchelfHook ];
  dontUnpack = true;
  dontStrip = true;
  installPhase = ''
    mkdir -p "$out/bin"
    gzip -dc "$src" > "$out/bin/blood-browser"
    chmod +x "$out/bin/blood-browser"
  '';
  doInstallCheck = true;
  installCheckPhase = ''
    "$out/bin/blood-browser" markdown --html '<h1>Ready</h1>' | grep -Fx '# Ready'
  '';
  meta = {
    description = "Headless browser written in Blood that speaks the Chrome DevTools Protocol";
    homepage = "https://github.com/context-dot-dev/blood-browser";
    license = pkgs.lib.licenses.mit;
    mainProgram = "blood-browser";
    platforms = [
      "aarch64-darwin"
      "x86_64-linux"
      "aarch64-linux"
    ];
  };
}
