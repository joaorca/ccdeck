# ccdeck

A KDE Plasma 6 widget that shows the usage of your Claude Code accounts as cards: the 5-hour and 7-day windows, the
time until each reset and the account suggested for next use. Click a card to switch to that account. A Codex card
shows the last limits recorded by the Codex CLI, and a Kiro card the credits of the month, read with `kiro-cli`.
The cards refresh every 60 seconds.

Unofficial; built for [ccswap](https://github.com/errhythm/ccswap).

![ccdeck](docs/screenshot.png)

In a panel, ccdeck shows only the two windows of the active account; a click opens the cards:

![ccdeck in a panel](docs/panel.png)

## Requirements

- KDE Plasma 6 and `kpackagetool6`.
- Python 3.11 or newer, as `python3` in the `PATH`.
- These KDE packages (Fedora names); without any of them the widget does not load:
  - `libplasma` (the widget itself);
  - `plasma5support`, with its `executable` engine (runs the data script);
  - `kf6-knotifications` (the 80% notification, QML module `org.kde.notification`);
  - `kf6-kirigami` (icons and the settings page);
  - `kf6-kcmutils` (the settings page).
- [ccswap](https://github.com/errhythm/ccswap), installed and with your accounts set up. The widget adds
  `~/.local/bin` to the `PATH`.
- Optional: `kiro-cli` (the Kiro CLI), logged in, for the Kiro card. The widget also looks for it in
  `~/.local/bin`. Without it, the Kiro card does not appear.
- `python3-pyqt6`, only for the tests of the widget code and the screen test.

Tested on Fedora 45, Plasma 6.8.3, KDE Frameworks 6.32, Qt 6.11, ccswap 1.0.1, kiro-cli 3.5.0.

## Install, update, remove

As your user (no `sudo`):

```bash
git clone https://github.com/joaorca/ccdeck && cd ccdeck
kpackagetool6 --type Plasma/Applet --install ./package/
```

Then right-click the desktop, open **Add or Manage Widgets**, search for **ccdeck** and drag it to the desktop or
to a panel.

To update after a change in `package/`:

```bash
kpackagetool6 --type Plasma/Applet --upgrade ./package/
```

If the old version keeps showing, restart the Plasma shell (`systemctl --user restart plasma-plasmashell.service`).

To remove, take the widget off the desktop or panel and run:

```bash
kpackagetool6 --type Plasma/Applet --remove io.github.joaorca.ccdeck
```

Coming from a 1.x version: the widget Id changed (see the [CHANGELOG](CHANGELOG.md)), so Plasma sees ccdeck as a new
widget. Remove the old one, install this one and add it to the desktop again.

## Reading the cards

- The **#1 · use** badge marks the account suggested for next use; the others show their place in the order. An
  account at 80% or more (5 hours or 7 days) goes after the others, and a shared one after those.
- An account that cannot be used (no usage data from ccswap, or login expired) is never suggested: it comes last, and
  its tooltip says **Not suggested: no usage data or login expired**. A bar without data shows **—**.
- An account name is never cut. In a narrow widget the badges get short ("3d" for the login, an icon for
  **shared**, "#1" without "use"); if that is not enough, they go to a row under the name, with the position. Only a
  name wider than the whole card or header wraps into more lines.
- A window whose reset time has already passed shows **No open window**: it has turned over, even if ccswap has not
  read the usage again yet.
- The light mark on the 7-day bar shows how much of the week has passed: where the usage would be if it were spread
  evenly. The bar turns orange when the usage is more than 5 points past the mark (from 80% on, it stays red). A
  percentage at 0% is gray.
- The login badge appears when the login expires in less than 7 days: yellow, and red under 2 days.
- When the active account reaches 80% in the 5-hour or the 7-day window, Plasma shows a notification, once each time
  it crosses; it suggests another account only when the #1 can be used.
- A switch waits up to 90 seconds for ccswap (plus a read of the accounts before and after it); the widget shows
  **Activating…** meanwhile. If ccswap takes longer, the widget says so: refresh to check which account is active.
- The **Kiro** card has one bar, the credits of the month, with the used credits, the limit and the renewal day
  below it ("1,820 of 10,000 · renews Dec 1"); the subtitle shows the plan and the day of the last read. A plan
  without a limit shows **—** and the credits used. Before the first good read, the card shows **Not read yet**.
  When the last read failed, the card keeps the last good read, the subtitle turns yellow and the tooltip says why.

## In a panel

- On a horizontal or vertical panel, ccdeck shows **5H** and **7D** of the active account, each with a thin bar, in
  the same colors as the cards. **—** means no data (or no active account).
- Click to open the cards in a popup, in two columns; click again, or outside it, to close it. The popup shows the
  active account, the suggestion and any error; the cards there have no tooltip (on the desktop they keep it).
- Each copy of the widget has its own settings and its own 80% notification. If you keep one on the desktop and one
  in a panel, set the shared accounts in both, and expect the notification twice.

## Settings

Right-click the widget and open its settings:

- **Language:** system default (the Plasma language), English or Português (Brasil).
- **Shared accounts:** accounts you share with other people, as e-mails or names (the part before the @), separated
  by commas. They come after the other usable accounts in the suggested order and get the **shared** badge.

## Where the data comes from

- Claude Code accounts: `ccswap list --json` (format `schemaVersion` 1). A click runs
  `ccswap switch <email> --json`.
- Codex: the last limits the Codex CLI wrote in `~/.codex/sessions/`, so the card shows the last session, not live
  data. Without Codex sessions, the card does not appear. The format of these files is not a stable interface of
  Codex: a new Codex version may change it, and then the card does not appear (the Claude Code cards are not
  affected).
- Kiro: `kiro-cli acp --agent-engine v3`, asked only for `initialize` and `_kiro/account/getUsage`. No prompt is
  sent, so a read spends no credits. The widget reads the Kiro at most every 10 minutes and keeps the last result in
  `~/.cache/ccdeck/kiro.json` (`$XDG_CACHE_HOME/ccdeck/`); an account switch uses only this cache. The ACP interface
  of `kiro-cli` is not public and may change: then the card shows the problem or does not appear, and the Claude
  Code cards are not affected. A read of the Kiro can delay a refresh by up to about 23 seconds in the worst case
  (20 seconds for `kiro-cli`, 3 more to stop it); meanwhile a click to switch accounts is ignored.

To see what the widget reads:

```bash
python3 package/contents/code/ccdeck_data.py
```

## Tests

From the root of this repository:

```bash
python3 -m unittest discover -s tests -v
python3 tests/check-qml.py
```

The first runs three groups of tests:

- `test_data.py`: the data script against a fake ccswap and a fake kiro-cli (`tests/fake_kiro.py`), with a fixed
  clock (data contract, order of the suggestion, invalid data, errors, Codex sessions, the Kiro card, its cache and
  its time limit), and the limits and bindings of `main.qml`; the real `kiro-cli` and the real cache are never
  used;
- `test_js.py`: the widget JavaScript (`logic.js` and `translations.js`) in the Qt engine of Plasma: the 80% alert,
  the suggestion, the texts of the cards in English and Portuguese, and the translations; skipped without
  `python3-pyqt6`;
- `test_version.py`: the version in `metadata.json` and in the CHANGELOG.

The second compiles the QML and draws the cards and the header off screen with `tests/accounts.json` and built
cases, at 596, 588 and 216 pixels, plus small sets with fewer cards than columns. It fails if a QML file does not
compile, a card goes past the edge, a card does not show an expected text (or shows a login badge it should not, or
"null", "undefined" or "NaN"), an account name is cut, the badges are not the long, short or below ones that the width
asks for, the cards of a grid row differ in height, a card is not one column wide, a "0%" is not gray, the header goes
past the edge or cuts the name of the active account, or Qt logs a runtime error. Options: `--lang pt_BR`, and
`--demo` for only the accounts of the file, which also draws and measures the whole widget (the image of this README).

## Versioning

[Semantic Versioning](https://semver.org/). The version is in `package/metadata.json`, and each version has an entry
in [CHANGELOG.md](CHANGELOG.md).

## License

[MIT](LICENSE).
