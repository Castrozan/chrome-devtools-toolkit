{
  pkgs,
  homeDir,
  nodejs,
  chromePackage,
  headlessChromePackage,
}:
let
  upstream = import ./chrome-devtools-mcp-package.nix { inherit pkgs nodejs; };
  chromeDevtoolsScripts =
    if pkgs ? liveCheckoutPath then
      pkgs.liveCheckoutPath ./scripts/chrome-devtools
    else
      pkgs.runCommandLocal "chrome-devtools-scripts" { } ''
        cp -r ${./scripts/chrome-devtools} "$out"
        chmod -R u+w "$out"
        ${pkgs.python312}/bin/python3 -m compileall -q "$out"
      '';
  profileDirectory = "${homeDir}/.config/chrome-global";
  chromeExecutable =
    if pkgs.stdenv.hostPlatform.isDarwin then
      "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
    else
      "${chromePackage}/bin/google-chrome-stable";
  hyprlandConsentConfiguration = pkgs.writeText "chrome-consent-configuration.json" (
    builtins.toJSON {
      inherit profileDirectory;
      hyprctl = "${pkgs.hyprland}/bin/hyprctl";
      grim = "${pkgs.grim}/bin/grim";
      tesseract = "${pkgs.tesseract.override { enableLanguages = [ "eng" ]; }}/bin/tesseract";
      ydotool = "${pkgs.ydotool}/bin/ydotool";
      ydotoold = "${pkgs.ydotool}/bin/ydotoold";
      wtype = "${pkgs.wtype}/bin/wtype";
      chromePackageDirectory = "${chromePackage}";
    }
  );
  macosConsentConfiguration = pkgs.writeText "chrome-consent-configuration.json" (
    builtins.toJSON { inherit profileDirectory chromeExecutable; }
  );
  nativePython = pkgs.python312.withPackages (pythonPackages: [ pythonPackages.pillow ]);
  configuration = {
    upstreamExecutable = "${upstream}/bin/chrome-devtools";
    homeDirectory = homeDir;
    ffmpegExecutable = "${pkgs.ffmpeg}/bin/ffmpeg";
    chromeExecutable = pkgs.lib.getExe headlessChromePackage;
    consentHelper =
      if pkgs.stdenv.hostPlatform.isDarwin then
        [
          "${pkgs.python312}/bin/python3"
          "${chromeDevtoolsScripts}/chrome_consent_macos_helper.py"
          "${macosConsentConfiguration}"
        ]
      else
        [
          "${nativePython}/bin/python3"
          "${chromeDevtoolsScripts}/chrome_consent_helper.py"
          "${hyprlandConsentConfiguration}"
        ];
  };
  configurationFile = pkgs.writeText "chrome-devtools-cli-configuration.json" (
    builtins.toJSON configuration
  );
  hiddenBrowser = pkgs.writeShellScriptBin "hidden-browser" ''
    export HIDDEN_BROWSER_EXECUTABLE=${configuration.chromeExecutable}
    exec ${pkgs.python312}/bin/python3 ${chromeDevtoolsScripts}/hidden_browser.py "$@"
  '';
  command = pkgs.writeShellScriptBin "chrome-devtools" ''
    exec ${pkgs.python312}/bin/python3 ${chromeDevtoolsScripts}/chrome_devtools_command.py ${configurationFile} "$@"
  '';
in
command.overrideAttrs (previous: {
  passthru = (previous.passthru or { }) // {
    inherit configuration hiddenBrowser;
  };
})
