# Changelog

All notable changes to ccdeck are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project adheres to
[Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [2.1.0] - 2026-11-28

### Added

- Kiro card, after the Codex card: the credits of the month (used, limit and percentage), the renewal day and the
  plan, read with `kiro-cli` (optional) at most every 10 minutes and kept in a cache
  (`~/.cache/ccdeck/kiro.json`). When a read fails, the card keeps the last good read, with a yellow subtitle and
  the problem in its tooltip. Without `kiro-cli`, or without credit data, the card does not appear.

## [2.0.0] - 2026-11-28

First public version. After upgrading, fill in **Shared accounts** in the widget settings: until then, no account is
marked as shared.

### Added

- Settings page: language (system default, English or Português (Brasil)) and shared accounts.
- Brazilian Portuguese translation, chosen per widget; the default follows the Plasma language.
- README, MIT license, this changelog and tests (data contract, widget JavaScript, translations, version, QML
  check).

### Changed

- The widget is now called ccdeck, with the plugin Id `io.github.joaorca.ccdeck` (was `br.com.joaorca.contas`). Plasma
  sees it as a new widget: remove the old one, install this one and add it to the desktop again.
- Code, comments and texts in English.
- The data script is now `ccdeck_data.py` and returns only numbers, ISO 8601 dates and error codes; the widget
  formats every text and date in its language.
- The time left until each reset is counted by the widget clock, every 10 seconds.
- Dates follow the language: "Dec 2, 04:59" in English, "02/12 04:59" in Portuguese.
- An account that cannot be used (ccswap reports a usage problem, no 7-day usage, or login expired) is no longer
  suggested: it comes last, and its tooltip says why. The notification at 80% only suggests an account that can be
  used, and does not repeat after a reading without data.
- A window whose reset time has passed shows "No open window", for the Claude Code accounts as for Codex.
- An expired login reads "Login expired" in the tooltip.
- A long account name shrinks with an ellipsis instead of going past the edge of the card.
- A defect in the Codex session files, or an invalid date from ccswap, no longer hides the Claude Code accounts: only
  the Codex card, or that date, is left out.
- An account switch waits up to 90 seconds for ccswap (the reads of the accounts, 40 seconds); the timeout message no
  longer gives a number.
- Error details show only the last line of the message, up to 200 characters.
- The data script runs with the `python3` of the `PATH` (was `/usr/bin/python3`) and needs Python 3.11 or newer.
- Generic icons of the Plasma icon theme on the cards, instead of the Claude and OpenAI logos.

### Removed

- The shared account written in the code; it now comes from the settings.
- The `logo` field of the Codex card in the data script output.

## 1.x - private development

Versions 1.x (up to 1.7.0) were developed privately, in Portuguese, without a public changelog: account cards from
`ccswap list --json`, switching on click, the suggested order, the Codex card, the login badge, the pace mark on the
7-day bar and the Plasma notification at 80%.

[2.1.0]: https://github.com/joaorca/ccdeck/releases/tag/v2.1.0
[2.0.0]: https://github.com/joaorca/ccdeck/releases/tag/v2.0.0
