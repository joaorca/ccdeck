.pragma library
// =============================================================
// title:       translations
// description: Texts of the ccdeck widget in each language; the English text is the source and the key, as in gettext
// author:      João R C Almeida
// created:     2026-11-28
// type:        read
// usage:       import "translations.js" as Tr, then Tr.tr(lang, "Refresh now") or Tr.tr(lang, "Activate %1", [name])
// =============================================================
//
// The widget does not use KDE's i18n(): it follows the language of the whole Plasma process and cannot be chosen per
// widget. Here the language is a widget setting, and "system" follows the interface languages of Plasma.
// Another language: one more entry in LOCALES, FORMATS and CATALOG, in resolve() and in configGeneral.qml.

// Qt locale of each language: month and weekday names
var LOCALES = {
    "en": "en_US",
    "pt_BR": "pt_BR"
};

// Qt date formats of each language: day and month, and day, month and time
var FORMATS = {
    "en": { date: "MMM d", dateTime: "MMM d, HH:mm" },
    "pt_BR": { date: "dd/MM", dateTime: "dd/MM HH:mm" }
};

// message of each error code of ccdeck_data.py, and of a reply the widget cannot read; %1 is the detail
var ERRORS = {
    "usage": "Invalid arguments for the data script",
    "ccswap_missing": "ccswap was not found",
    "ccswap_failed": "ccswap list failed",
    "ccswap_invalid_json": "ccswap list did not return valid JSON",
    "schema_mismatch": "The ccswap format changed (schemaVersion %1); the widget understands version 1",
    "no_accounts": "ccswap has no Claude Code accounts",
    "not_found": "Account %1 was not found in ccswap",
    "switch_failed": "Could not switch the account",
    "switch_mismatch": "The active account is not the requested one. Refresh to check",
    "timeout": "ccswap took too long. Refresh to check the active account",
    "unexpected": "Could not read the accounts",
    "invalid_response": "Invalid response from ccdeck_data.py"
};

var CATALOG = {
    "pt_BR": {
        // title and status
        "Accounts": "Contas",
        "Active account": "Conta ativa",
        "The active account is shared with other people: do not let it reach 100%":
            "A conta ativa é compartilhada com outras pessoas: não deixar chegar a 100%",
        "Suggestion: %1": "Sugestão: %1",
        "Activating %1…": "Ativando %1…",
        "Updating…": "Atualizando…",
        "Account %1 activated. It takes effect with the next message.":
            "Conta %1 ativada. Vale a partir da próxima mensagem.",
        "%1 s ago": "há %1 s",
        "%1 min ago": "há %1 min",
        "Loading…": "Carregando…",
        "Refresh now": "Atualizar agora",

        // badges of the card
        "shared": "compartilhada",
        "login expired": "login vencido",
        "login %1h": "login %1h",
        "login %1d": "login %1d",
        "#%1": "%1º",
        "#%1 · use": "%1º · usar",
        "expired": "vencido",
        "%1h": "%1h",
        "%1d": "%1d",

        // usage bars
        "5 hours": "5 horas",
        "7 days": "7 dias",
        "No data": "Sem dados",
        "No open window": "Sem janela aberta",
        "in %1": "em %1",
        "%1d %2h": "%1d %2h",
        "%1h %2m": "%1h %2m",
        "%1m": "%1m",

        // tooltip of the card
        "no open window": "sem janela aberta",
        "5h: %1": "5h: %1",
        "7d: %1": "7d: %1",
        "Data from the last session (%1)": "Dados da última sessão (%1)",
        "Data from the last session": "Dados da última sessão",
        "Pace: %1% of the week has passed": "Ritmo: %1% da semana já passou",
        "Click to activate %1": "Clique para ativar %1",
        "Shared with other people: do not let it reach 100%":
            "Compartilhada com outras pessoas: não deixar chegar a 100%",
        "Login expires %1": "Login vence em %1",
        "Login expired %1": "Login venceu em %1",
        "Not suggested: no usage data or login expired": "Fora da sugestão: sem dados de uso ou login vencido",
        "ChatGPT · session of %1": "ChatGPT · sessão de %1",

        // Kiro card
        "Credits": "Créditos",
        "%1 of %2 · renews %3": "%1 de %2 · renova em %3",
        "%1 of %2": "%1 de %2",
        "%1 credits used": "%1 créditos usados",
        "read %1": "lido %1",
        "Credits this month: %1 of %2": "Créditos do mês: %1 de %2",
        "Read at %1": "Lido em %1",
        "Renews %1": "Renova em %1",
        "Not read yet": "Ainda não lido",
        "Last read failed: %1": "A última leitura falhou: %1",
        "kiro-cli took too long": "kiro-cli demorou demais",
        "kiro-cli failed": "kiro-cli falhou",

        // accessibility
        "%1, active account": "%1, conta ativa",
        "Activate %1": "Ativar %1",

        // Plasma notification at 80%
        "Account %1 reached %2%": "Conta %1 chegou a %2%",
        "5 hours at %1%": "5 horas em %1%",
        "7 days at %1%": "7 dias em %1%",
        "Suggestion: switch to %1.": "Sugestão: trocar para %1.",

        // compact form in a panel and its tooltip
        "5H": "5H",
        "7D": "7D",
        "5 hours: %1 · 7 days: %2": "5 horas: %1 · 7 dias: %2",
        "No active account": "Nenhuma conta ativa",

        // errors (ERRORS)
        "Invalid arguments for the data script": "Argumentos inválidos para o script de dados",
        "ccswap was not found": "O ccswap não foi encontrado",
        "ccswap list failed": "O ccswap list falhou",
        "ccswap list did not return valid JSON": "O ccswap list não retornou um JSON válido",
        "The ccswap format changed (schemaVersion %1); the widget understands version 1":
            "O formato do ccswap mudou (schemaVersion %1); o widget entende a versão 1",
        "ccswap has no Claude Code accounts": "O ccswap não tem contas do Claude Code",
        "Account %1 was not found in ccswap": "Conta %1 não encontrada no ccswap",
        "Could not switch the account": "Não foi possível trocar a conta",
        "The active account is not the requested one. Refresh to check":
            "A conta ativa não corresponde à solicitada. Atualize para conferir",
        "ccswap took too long. Refresh to check the active account":
            "O ccswap demorou demais. Atualize para conferir a conta ativa",
        "Could not read the accounts": "Não foi possível ler as contas",
        "Invalid response from ccdeck_data.py": "Resposta inválida do ccdeck_data.py",

        // settings
        "General": "Geral",
        "Language:": "Idioma:",
        "System default": "Padrão do sistema",
        "Shared accounts:": "Contas compartilhadas:",
        "e-mails or names, separated by commas": "e-mails ou nomes, separados por vírgula",
        "Accounts you share with other people: they always come last in the suggestion and get the \"shared\" badge.":
            "Contas que você divide com outras pessoas: ficam sempre por último na sugestão e ganham o selo \"compartilhada\"."
    }
};

// Language of the texts, "en" or "pt_BR". setting is the widget setting ("system", "en" or "pt_BR"); "system" takes
// the first interface language of Plasma (Qt.locale().uiLanguages, in order) that the widget has; none: English.
function resolve(setting, uiLanguages) {
    if (setting === "en" || setting === "pt_BR")
        return setting;
    var languages = uiLanguages || [];
    for (var i = 0; i < languages.length; i++) {
        var name = String(languages[i]).toLowerCase();
        if (name.indexOf("pt") === 0)
            return "pt_BR";
        if (name.indexOf("en") === 0)
            return "en";
    }
    return "en";
}

// Text in the language, with %1, %2... replaced by args; a text missing from the catalog stays in English.
function tr(lang, text, args) {
    var catalog = CATALOG[lang] || {};
    var result = catalog.hasOwnProperty(text) ? catalog[text] : text;
    if (!args)
        return result;
    return result.replace(/%(\d+)/g, function (match, number) {
        var value = args[number - 1];
        return value === undefined ? match : String(value);
    });
}

// Message for an error of ccdeck_data.py: the text of the code, with the detail in %1 or after a colon.
function errorText(lang, code, detail) {
    var text = ERRORS.hasOwnProperty(code) ? ERRORS[code] : ERRORS.unexpected;
    var value = detail === undefined || detail === null ? "" : String(detail);
    if (text.indexOf("%1") >= 0)
        return tr(lang, text, [value]) + ".";
    return tr(lang, text) + (value ? ": " + value : ".");
}

// Qt locale name of the language ("en_US", "pt_BR")
function localeName(lang) {
    return LOCALES[lang] || LOCALES.en;
}

// Qt date format of the language: day and month, or day, month and time
function dateFormat(lang, withTime) {
    var formats = FORMATS[lang] || FORMATS.en;
    return withTime ? formats.dateTime : formats.date;
}
