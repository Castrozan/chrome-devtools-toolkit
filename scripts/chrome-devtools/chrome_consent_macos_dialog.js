ObjC.import("AppKit");
ObjC.import("CoreGraphics");
ObjC.bindFunction("CGPreflightScreenCaptureAccess", ["bool", []]);

const DIALOG_TITLE = "Allow remote debugging?";
const CHROME_ACTIVATION_WINDOW_MILLISECONDS = 1000;
const CANCEL_WAIT_MILLISECONDS = 5000;
const POLL_INTERVAL_SECONDS = 0.01;
const systemEvents = Application("System Events");

function processWithIdentifier(processIdentifier) {
  return systemEvents.processes.whose({ unixId: processIdentifier })[0];
}

function frontmostProcessIdentifier() {
  return $.NSWorkspace.sharedWorkspace.frontmostApplication.processIdentifier;
}

function openDialogCount(chrome) {
  return chrome.windows.sheets
    .name()
    .flat()
    .filter((name) => name === DIALOG_TITLE).length;
}

function onlyDialogIsOpen(chrome) {
  const count = openDialogCount(chrome);
  if (count > 1)
    throw new Error("Several consent dialogs are open; refusing to choose");
  return count === 1;
}

function dialogIsOnScreen(chromeIdentifier) {
  const windows = ObjC.deepUnwrap(
    ObjC.castRefToObject(
      $.CGWindowListCopyWindowInfo($.kCGWindowListOptionOnScreenOnly, 0),
    ),
  );
  return windows.some(
    (window) =>
      window.kCGWindowOwnerPID === chromeIdentifier &&
      window.kCGWindowName === DIALOG_TITLE,
  );
}

function pressButton(chrome, name) {
  const dialog = chrome
    .windows()
    .flatMap((window) => window.sheets())
    .find((sheet) => sheet.name() === DIALOG_TITLE);
  const button = dialog
    .entireContents()
    .find(
      (element) => element.role() === "AXButton" && element.name() === name,
    );
  if (!button) throw new Error(`The consent dialog has no ${name} button`);
  button.actions.byName("AXPress").perform();
}

function waitUntil(deadline, condition) {
  while (!condition()) {
    if (Date.now() >= deadline)
      throw new Error("The consent dialog did not open and close in time");
    $.NSRunLoop.currentRunLoop.runUntilDate(
      $.NSDate.dateWithTimeIntervalSinceNow(POLL_INTERVAL_SECONDS),
    );
  }
}

function accept(chrome, chromeIdentifier, seconds) {
  const deadline = Date.now() + seconds * 1000;
  const windowTitlesAreReadable = $.CGPreflightScreenCaptureAccess();
  let userApplicationIdentifier;
  let userApplicationSeenAt = 0;
  waitUntil(deadline, () => {
    const identifier = frontmostProcessIdentifier();
    if (identifier !== chromeIdentifier) {
      userApplicationIdentifier = identifier;
      userApplicationSeenAt = Date.now();
    }
    return windowTitlesAreReadable
      ? dialogIsOnScreen(chromeIdentifier)
      : onlyDialogIsOpen(chrome);
  });
  const chromeJustTookFocus =
    Date.now() - userApplicationSeenAt < CHROME_ACTIVATION_WINDOW_MILLISECONDS;
  if (chromeJustTookFocus)
    processWithIdentifier(userApplicationIdentifier).frontmost = true;
  waitUntil(deadline, () => onlyDialogIsOpen(chrome));
  pressButton(chrome, "Allow");
  waitUntil(deadline, () => !onlyDialogIsOpen(chrome));
}

function cancelEveryDialog(chrome) {
  for (let open = openDialogCount(chrome); open > 0; open -= 1) {
    pressButton(chrome, "Cancel");
    waitUntil(
      Date.now() + CANCEL_WAIT_MILLISECONDS,
      () => openDialogCount(chrome) < open,
    );
  }
}

function run([operation, processIdentifier, seconds]) {
  const chromeIdentifier = Number(processIdentifier);
  const chrome = processWithIdentifier(chromeIdentifier);
  if (operation === "accept") accept(chrome, chromeIdentifier, Number(seconds));
  if (operation === "cancel") cancelEveryDialog(chrome);
  return JSON.stringify({
    windows: chrome.windows().length,
    dialogs: openDialogCount(chrome),
  });
}
