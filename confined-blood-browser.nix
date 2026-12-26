{ pkgs, homeDir }:
let
  browser = "${import ./blood-browser-package.nix { inherit pkgs; }}/bin/blood-browser";
  macosProfile = pkgs.writeText "blood-browser.sb" ''
    (version 1)
    (allow default)
    (deny file-read-data file-write* (subpath "${homeDir}"))
    (deny network-outbound (remote unix-socket))
    (deny process-exec)
    (allow process-exec (literal "${browser}"))
  '';
  confinement =
    if pkgs.stdenv.hostPlatform.isDarwin then
      "/usr/bin/sandbox-exec -f ${macosProfile}"
    else
      "${pkgs.bubblewrap}/bin/bwrap --die-with-parent --bind / / --dev-bind /dev /dev --proc /proc --tmpfs ${homeDir} --tmpfs /run/user --chdir /";
in
pkgs.writeShellScriptBin "blood-browser" ''
  exec ${confinement} ${browser} "$@"
''
