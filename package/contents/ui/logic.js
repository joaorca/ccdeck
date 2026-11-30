.pragma library
.import "translations.js" as Tr
// =============================================================
// title:       logic
// description: Decisions and texts of the ccdeck cards (alert, suggestion, badges, countdowns, tooltip), as pure
//              functions that can be tested without Plasma
// author:      João R C Almeida
// created:     2026-11-28
// type:        read
// usage:       import "logic.js" as Logic, then Logic.cardTip(account, lang, Date.now())
// =============================================================
//
// No root, no Plasmoid and no Date.now() here: the language comes in "lang" ("en" or "pt_BR"), the clock in "now"
// (milliseconds, like Date.now()) and the limits from the readonly properties of main.qml. An account is a card of
// the ccdeck_data.py output.

// Alert of the active account at highPct (default 80), once per crossing of each window. alerted is the "alerted" of
// the previous call ({} at the start). Returns {alerted, crossed: [{key, pct}]}: a window at highPct or more is
// alerted, and crossed only if it was not alerted before; under highPct it leaves; with pct null or missing it stays
// as it was (a reading without data does not alert again later).
function alertDecision(account, alerted, highPct) {
    var limit = highPct === undefined || highPct === null ? 80 : highPct;
    var previous = alerted || {};
    var next = {};
    var crossed = [];
    if (!account || account.static)
        return { alerted: next, crossed: crossed };
    var keys = ["fiveHour", "sevenDay"];
    for (var i = 0; i < keys.length; i++) {
        var key = keys[i];
        var id = account.email + "/" + key;
        var pct = account[key] ? account[key].pct : null;
        if (pct === null || pct === undefined) {
            if (previous[id])
                next[id] = true;
        } else if (pct >= limit) {
            next[id] = true;
            if (!previous[id])
                crossed.push({ key: key, pct: pct });
        }
    }
    return { alerted: next, crossed: crossed };
}

// Account to suggest: the one with rank 1, or null when it should not be suggested: it is the active one, it is out
// of the suggestion (free null) or its 5-hour or 7-day usage is at highPct (default 80) or more. A null pct does not
// block: in the 5-hour window it means no open window.
function suggestion(accounts, highPct) {
    var limit = highPct === undefined || highPct === null ? 80 : highPct;
    var first = null;
    for (var i = 0; i < (accounts || []).length; i++) {
        if (accounts[i].rank === 1) {
            first = accounts[i];
            break;
        }
    }
    if (!first || first.active || first.free === null || first.free === undefined)
        return null;
    var high = function (window) {
        return !!window && window.pct !== null && window.pct !== undefined && window.pct >= limit;
    };
    return high(first.fiveHour) || high(first.sevenDay) ? null : first;
}

// login badge: "login expired", "login 9h" (at least 1) or "login 6d" (whole days)
function loginLabel(login, lang) {
    if (login.days < 0)
        return Tr.tr(lang, "login expired");
    if (login.days < 1)
        return Tr.tr(lang, "login %1h", [Math.max(1, Math.floor(login.days * 24))]);
    return Tr.tr(lang, "login %1d", [Math.floor(login.days)]);
}

// a name as shown on screen: its hyphens do not break the line (U+2011, non-breaking hyphen), so that a name that
// wraps with the text around it stays whole on one line
function unbreakable(name) {
    return String(name).replace(/-/g, "\u2011");
}

// position in the suggestion: "#2" / "2º"
function rankLabel(rank, lang) {
    return Tr.tr(lang, "#%1", [rank]);
}

// time left until a reset: "3d 12h", "4h 15m" or "12m"; "0m" when it has passed
function countdown(iso, lang, now) {
    var left = Math.max(0, Math.floor((Date.parse(iso) - now) / 60000)) || 0;
    var days = Math.floor(left / 1440), hours = Math.floor(left % 1440 / 60), minutes = left % 60;
    return days ? Tr.tr(lang, "%1d %2h", [days, hours])
        : hours ? Tr.tr(lang, "%1h %2m", [hours, minutes]) : Tr.tr(lang, "%1m", [minutes]);
}

// date in the language: "Nov 12" / "12/11", or with the time, "Nov 12, 16:35" / "12/11 16:35"
function formatDate(iso, lang, withTime) {
    return new Date(iso).toLocaleString(Qt.locale(Tr.localeName(lang)), Tr.dateFormat(lang, withTime));
}

// a window without a reset, or with a reset already past, is closed
function closed(info, now) {
    return !info || !info.resetsAt || Date.parse(info.resetsAt) <= now;
}

// text of a badge of a Claude card ("shared", "login" or "first", the badge of the #1), long or short: short when the
// name row has no room for the long ones (the name is never cut). The short "shared" is "": the badge shows an icon
function badgeLabel(kind, a, short, lang, highPct) {
    if (kind === "shared")
        return short ? "" : Tr.tr(lang, "shared");
    if (kind === "login") {
        if (!short)
            return loginLabel(a.login, lang);
        var days = a.login.days;
        if (days < 0)
            return Tr.tr(lang, "expired");
        if (days < 1)
            return Tr.tr(lang, "%1h", [Math.max(1, Math.floor(days * 24))]);
        return Tr.tr(lang, "%1d", [Math.floor(days)]);
    }
    if (kind === "first")
        return !short && suggestion([a], highPct) ? Tr.tr(lang, "#%1 · use", [1]) : rankLabel(1, lang);
    return "";
}

// color of a percentage: gray with no data or 0% (nothing used), green under midPct, yellow under highPct, red above
function pctColor(pct, highPct, midPct) {
    if (pct === null || pct === undefined || pct === 0)
        return "#aeb6be";
    return pct >= highPct ? "#ff747b" : pct >= midPct ? "#ffce68" : "#5ee0a0";
}

// the two blocks of the compact form in a panel (CompactView.qml): 5 hours and 7 days of the active account, as
// [{key, label, text, pct, color}], always in this order. pct is the pct of the window when it is a number, else null
// ("—", gray); a null account or a static one (Codex, Kiro) has no pct. The colors are the ones of the cards.
function compactItems(account, highPct, midPct, lang) {
    return [compactItem(account, "fiveHour", Tr.tr(lang, "5H"), highPct, midPct),
        compactItem(account, "sevenDay", Tr.tr(lang, "7D"), highPct, midPct)];
}

// one block of compactItems
function compactItem(account, key, label, highPct, midPct) {
    var window = account && !account.static ? account[key] : null;
    var pct = window && typeof window.pct === "number" && isFinite(window.pct) ? window.pct : null;
    return { key: key, label: label, text: pct === null ? "—" : pct + "%", pct: pct,
        color: pctColor(pct, highPct, midPct) };
}

// tooltip of the compact form, as {main, sub}: main is the name of the active account (the panel does not show it),
// "ccdeck" without one; sub is the two windows, then the suggestion and the error, each on a new line
function compactTip(account, suggested, errorMessage, lang) {
    var sub;
    if (account) {
        sub = Tr.tr(lang, "5 hours: %1 · 7 days: %2",
            [compactItem(account, "fiveHour", "").text, compactItem(account, "sevenDay", "").text]);
    } else {
        sub = Tr.tr(lang, "No active account");
    }
    if (suggested)
        sub += "\n" + Tr.tr(lang, "Suggestion: switch to %1.", [suggested.name]);
    if (errorMessage)
        sub += "\n" + errorMessage;
    return { main: account ? String(account.name) : "ccdeck", sub: sub };
}

// reset of a window for the tooltip: "Dec 2, 04:59 (in 3d 12h)", or only the time when it is today
function resetText(info, lang, now) {
    if (closed(info, now))
        return Tr.tr(lang, "no open window");
    var when = new Date(info.resetsAt);
    var time = when.toDateString() === new Date(now).toDateString()
        ? when.toLocaleTimeString(Qt.locale(Tr.localeName(lang)), "HH:mm") : formatDate(info.resetsAt, lang, true);
    return time + " (" + Tr.tr(lang, "in %1", [countdown(info.resetsAt, lang, now)]) + ")";
}

// whole number in the format of the language: "1,820" / "1.820"; "—" without a number
function wholeNumber(value, lang) {
    if (typeof value !== "number" || !isFinite(value))
        return "—";
    return Math.round(value).toLocaleString(Qt.locale(Tr.localeName(lang)), "f", 0);
}

// a day without time ("2026-12-01") in the language: "Dec 1" / "01/12"; built from its parts, so that it is the same
// day in any time zone
function dayText(day, lang) {
    var parts = String(day).split("-");
    var when = new Date(Number(parts[0]), Number(parts[1]) - 1, Number(parts[2]));
    return when.toLocaleString(Qt.locale(Tr.localeName(lang)), Tr.dateFormat(lang, false));
}

// text of the code of a problem of the Kiro card
function kiroProblemText(problem, lang) {
    return Tr.tr(lang, problem && problem.code === "kiro_timeout" ? "kiro-cli took too long" : "kiro-cli failed");
}

// text below the credits bar of the Kiro card: "1,820 of 10,000 · renews Dec 1", "1,820 credits used" without a
// limit, "Not read yet" when it was never read
function kiroBarText(a, lang) {
    var credits = a.credits;
    if (!credits)
        return Tr.tr(lang, "Not read yet");
    var used = wholeNumber(credits.used, lang);
    if (credits.limit === null || credits.limit === undefined)
        return Tr.tr(lang, "%1 credits used", [used]);
    var limit = wholeNumber(credits.limit, lang);
    return credits.resetsOn ? Tr.tr(lang, "%1 of %2 · renews %3", [used, limit, dayText(credits.resetsOn, lang)])
        : Tr.tr(lang, "%1 of %2", [used, limit]);
}

// subtitle of the Kiro card: "KIRO POWER · read Nov 28", or "Not read yet" when it was never read
function kiroSubtitle(a, lang) {
    if (!a.credits)
        return Tr.tr(lang, "Not read yet");
    var parts = [];
    if (a.plan)
        parts.push(a.plan);
    if (a.readAt)
        parts.push(Tr.tr(lang, "read %1", [formatDate(a.readAt, lang, false)]));
    return parts.join(" · ");
}

// tooltip of the Kiro card
function kiroTip(a, lang) {
    if (!a.credits)
        return [a.name, Tr.tr(lang, "Not read yet")].concat(a.problem
            ? [kiroProblemText(a.problem, lang) + (a.problem.detail ? ": " + a.problem.detail : "")] : []).join(" · ");
    var credits = a.credits;
    var used = wholeNumber(credits.used, lang);
    var parts = [a.name];
    if (a.plan)
        parts.push(a.plan);
    parts.push(credits.limit === null || credits.limit === undefined ? Tr.tr(lang, "%1 credits used", [used])
        : Tr.tr(lang, "Credits this month: %1 of %2", [used, wholeNumber(credits.limit, lang)]));
    if (credits.resetsOn)
        parts.push(Tr.tr(lang, "Renews %1", [dayText(credits.resetsOn, lang)]));
    if (a.readAt)
        parts.push(Tr.tr(lang, "Read at %1", [formatDate(a.readAt, lang, true)]));
    if (a.problem)
        parts.push(Tr.tr(lang, "Last read failed: %1", [a.problem.detail || kiroProblemText(a.problem, lang)]));
    return parts.join(" · ");
}

// tooltip of a card
function cardTip(a, lang, now) {
    if (a.kind === "kiro")
        return kiroTip(a, lang);
    var windows = " · " + Tr.tr(lang, "5h: %1", [resetText(a.fiveHour, lang, now)])
        + " · " + Tr.tr(lang, "7d: %1", [resetText(a.sevenDay, lang, now)]);
    if (a.static)
        return a.name + " · " + (a.seenAt ? Tr.tr(lang, "Data from the last session (%1)", [formatDate(a.seenAt, lang, true)])
            : Tr.tr(lang, "Data from the last session")) + windows;
    var pace = a.sevenDay && a.sevenDay.expected !== null && a.sevenDay.expected !== undefined
        ? " · " + Tr.tr(lang, "Pace: %1% of the week has passed", [a.sevenDay.expected]) : "";
    var place = a.free === null || a.free === undefined
        ? Tr.tr(lang, "Not suggested: no usage data or login expired")
        : Tr.tr(lang, "Suggestion: %1", [rankLabel(a.rank, lang) + " · " + a.free + "%"]);
    var expiry = a.login ? [formatDate(a.login.expiresAt, lang, true)] : [];
    var login = !a.login ? ""
        : " · " + (a.login.days < 0 ? Tr.tr(lang, "Login expired %1", expiry) : Tr.tr(lang, "Login expires %1", expiry));
    return (a.active ? Tr.tr(lang, "Active account") : Tr.tr(lang, "Click to activate %1", [a.name]))
        + (a.shared ? " · " + Tr.tr(lang, "Shared with other people: do not let it reach 100%") : "")
        + " · " + place + windows + pace + login;
}

// error detail for the widget: the last line that is not empty, up to 200 characters
function lastLine(text) {
    var lines = String(text === undefined || text === null ? "" : text).split("\n")
        .map(function (line) { return line.trim(); })
        .filter(function (line) { return line.length > 0; });
    return lines.length ? lines[lines.length - 1].substring(0, 200) : "";
}
