const form = { lang: "en-US", point: ".", thousands: "," };

export function setLanguage({ lang, decimal_point, thousands_sep }) {
    form.lang = (lang || "en_US").replace("@latin", "-Latn").replace("_", "-");
    form.point = decimal_point || ".";
    form.thousands = thousands_sep ?? ",";
    document.documentElement.lang = form.lang;
}

function show(moment, options) {
    try {
        return new Intl.DateTimeFormat(form.lang, options).format(new Date(moment));
    } catch {
        return new Intl.DateTimeFormat("en-US", options).format(new Date(moment));
    }
}

export function showTime(moment) {
    return show(moment, { hour: "2-digit", minute: "2-digit" });
}

export function showDay(moment) {
    return show(moment, { weekday: "long", day: "numeric", month: "long" });
}

/** A day of no time zone, as the server writes it. */
export function showDate(date) {
    return show(`${date}T12:00:00`, { day: "numeric", month: "short", year: "numeric" });
}

export function showMoment(moment) {
    const options = { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" };
    return show(moment, options);
}

export function dayOf(moment) {
    const day = new Date(moment);
    return new Date(day.getFullYear(), day.getMonth(), day.getDate()).getTime();
}

export function showHours(hours) {
    const minutes = Math.round(hours * 60);
    return `${String(Math.floor(minutes / 60)).padStart(2, "0")}:${String(minutes % 60).padStart(2, "0")}`;
}

export function showNumber(number) {
    const text = Number(number).toFixed(6).replace(/\.?0+$/, "");
    return text.replace(".", form.point);
}

/** 1.500 in Dutch is 1500 for one person and 1,5 for another: nobody guesses. */
export function bothNumbers(text) {
    const [, sign, whole, separator, rest] =
        /^(-?)([1-9]\d{0,2})([.,])(\d{3})$/.exec(text.trim()) || [];
    if (!separator || separator !== form.thousands) {
        return undefined;
    }
    return { one: showNumber(Number(`${sign}${whole}.${rest}`)), other: `${sign}${whole}${rest}` };
}

/** A point or a comma. Undefined: that is no number. */
export function readNumber(text) {
    const number = text.trim().replace(",", ".");
    if (bothNumbers(text) || !/^-?(\d+\.?\d*|\.\d+)$/.test(number)) {
        return undefined;
    }
    return Number(number);
}

/** The time between two moments that nobody works in one go, as the server sees it. */
export function isForgotten(since, now) {
    const hours = (now - Date.parse(since)) / 3600000;
    return hours > 12 || (hours > 6 && dayOf(since) !== dayOf(now));
}
