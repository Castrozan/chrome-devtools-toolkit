{ pkgs }:
let
  inherit (pkgs.lib) fileset;
in
fileset.toSource {
  root = ./watchdog;
  fileset = fileset.unions [
    ./watchdog/chrome_devtools_mcp_watchdog.py
    ./watchdog/kill_runaway_chrome_devtools_mcp_instances.py
    ./watchdog/reap_orphaned_chrome_devtools_mcp_instances.py
  ];
}
