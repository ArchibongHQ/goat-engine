"""Whole reader wording: one scan, one cleaner, every surface.

The report document is one reader surface, and Telegram and
WhatsApp channel text are reader surfaces too. Every visible
text node, every reader-facing attribute and every channel
message must carry full words.
The banned shorthand tokens are the verifier list, plus the
short forms the report itself used for expected goals, value
margin, language model, return on stakes, not publicly
available, points per game, wins draws and losses, average,
closing line value, Coordinated Universal Time, the simulated
reality league, the negative binomial proof, harm, the learned
engine weight, confidence interval, difference, log loss, the
sample size requirements, the top five leagues, against, the
bookmaker margin removed and natural log units. Lower
case spellings of the same short forms count too. A token
inside a compound field name in leg evidence text counts,
because the reader still sees the short form.

Exact values are not prose and keep their exact bytes: visible
load links and other addresses, email addresses, file names,
paths, handles, approved category names and booking code
shaped tokens. The scan masks those spans and the cleaner
protects them, so a visible code and its visible load link
always agree with the copy value and the link target.

Script, style and comment content is not reader text in the
generated documents and stays untouched. The tokeniser is
quote aware, so a greater-than sign inside a quoted attribute
value does not end the tag, and a less-than sign used as a
comparison in reader text does not swallow the words after it.

Generators fix their own strings at source where they own the
wording. This module is the output boundary for recorded text
the generator does not own, such as rationale and evidence
strings written by earlier stages, and the scan is the proof
that the finished document carries none of the banned forms.
"""
from __future__ import annotations

import html as _html
import re

BANNED_DASHES = ("\u2014", "\u2013")
SHORTHAND = ("c_hat", "lb_ev", "LB EV", "pts", "WAT", "wat",
             "NO_BET", "SELECTION", "final_p", "xG", "xg",
             "EV", "ev", "LLM", "llm", "ROI", "roi", "NPA",
             "npa", "PPG", "ppg", "WDL", "wdl", "Avg", "avg",
             "n/a", "CLV", "clv", "UTC", "utc", "SRL", "srl",
             "NB", "nb", "HARM", "w-hat", "CI", "diff",
             "log-loss", "R12", "top5", "vs", "de-vigged",
             "de-vig", "devigged", "devig", "Devig", "nats",
             "min", "max", "Min", "Max", "Nb", "Diff",
             "Nats", "Top5", "DEVIG", "DIFF", "NATS", "TOP5",
             "MIN", "MAX", "VS", "Vs", "PTS", "Pts", "XG", "Xg",
             "Ev", "Llm", "Roi", "Npa", "Ppg", "Wdl", "AVG",
             "Clv", "Utc", "Srl", "Ci",
             "Log-loss", "LOG-LOSS", "r12", "Wat", "C_hat",
             "C_HAT", "LB_EV", "Lb_ev", "Final_p", "FINAL_P",
             "DEVIGGED", "De-vigged", "DE-VIGGED", "De-vig",
             "DE-VIG", "W-hat", "W-HAT", "ETA", "eta", "Eta")

_COMPOUND_REPLACEMENTS = (
    ("mean_lb_ev", "mean cautious value margin"),
    ("negative_lb_ev_share",
     "negative cautious value margin share"),
    ("lb_best_agrees_with_pick",
     "cautious value margin best agrees with the shipped pick"),
    ("mu_total", "expected total goals"),
    ("w_hat", "learned blend weight"),
    ("w_ci", "learned engine weight confidence interval"),
    ("brier_diff_ci", "Brier difference confidence interval"),
    ("logloss_diff_ci", "log loss difference confidence interval"),
    ("logloss_diff", "log loss difference"),
    ("brier_diff", "Brier difference"),
    ("clv_coverage", "closing line value coverage"),
    ("clv_mean_log", "closing line value mean, log scale"),
    ("n_primary", "primary pick count"),
    ("days_primary", "primary day count"),
    ("w_hat_prior", "earlier learned engine weight"),
    ("r12_bars", "sample size requirements"),
    ("nb_corners", "negative binomial corners"),
    ("ev_plus_six", "value margin plus six"),
    ("xg_10", "expected goals 10"),
    ("no_xg", "no expected goals"),
    ("(H3/F5)", "(priced candidates)"),
    ("F7 INTERIM BANDS", "interim bands"),
    ("THIN-DATA", "Thin data"),
)

_TOKEN_REPLACEMENTS = (
    ("LB EV", "cautious value margin"),
    ("lb_ev", "cautious value margin"),
    ("c_hat", "estimated chance"),
    ("final_p", "final estimated chance"),
    ("NO_BET", "No bet"),
    ("SELECTION", "Selection"),
    ("WAT", "Nigerian time"),
    ("wat", "Nigerian time"),
    ("pts", "points"),
    ("xG", "expected goals"),
    ("xg", "expected goals"),
    ("EV", "value margin"),
    ("ev", "value margin"),
    ("LLM", "language model"),
    ("llm", "language model"),
    ("ROI", "return on stakes"),
    ("roi", "return on stakes"),
    ("NPA", "Not publicly available"),
    ("npa", "Not publicly available"),
    ("PPG", "points per game"),
    ("ppg", "points per game"),
    ("WDL", "wins, draws and losses"),
    ("wdl", "wins, draws and losses"),
    ("Avg", "Average"),
    ("avg", "average"),
    ("n/a", "Not publicly available"),
    ("CLV", "closing line value"),
    ("clv", "closing line value"),
    ("UTC", "Coordinated Universal Time"),
    ("utc", "Coordinated Universal Time"),
    ("SRL", "simulated reality league"),
    ("srl", "simulated reality league"),
    ("NB", "negative binomial"),
    ("nb", "negative binomial"),
    ("HARM", "harm"),
    ("w-hat", "learned engine weight"),
    ("CI", "confidence interval"),
    ("log-loss", "log loss"),
    ("diff", "difference"),
    ("R12", "sample size requirements"),
    ("top5", "top five"),
    ("vs", "against"),
    ("de-vigged", "with bookmaker margin removed"),
    ("de-vig", "bookmaker margin removal"),
    ("devigged", "with bookmaker margin removed"),
    ("devig", "bookmaker margin removal"),
    ("Devig", "Bookmaker margin removal"),
    ("nats", "natural log units"),
    ("min", "minimum"),
    ("max", "maximum"),
    ("Min", "Minimum"),
    ("Max", "Maximum"),
    ("Nb", "Negative binomial"),
    ("Diff", "Difference"),
    ("Nats", "Natural log units"),
    ("Top5", "Top five"),
    ("DEVIG", "Bookmaker margin removal"),
    ("DIFF", "Difference"),
    ("NATS", "Natural log units"),
    ("TOP5", "Top five"),
    ("MIN", "Minimum"),
    ("MAX", "Maximum"),
    ("VS", "Against"),
    ("Vs", "Against"),
    ("PTS", "Points"),
    ("Pts", "Points"),
    ("XG", "Expected goals"),
    ("Xg", "Expected goals"),
    ("Ev", "Value margin"),
    ("Llm", "Language model"),
    ("Roi", "Return on stakes"),
    ("Npa", "Not publicly available"),
    ("Ppg", "Points per game"),
    ("Wdl", "Wins, draws and losses"),
    ("AVG", "Average"),
    ("Clv", "Closing line value"),
    ("Utc", "Coordinated Universal Time"),
    ("Srl", "Simulated reality league"),
    ("Ci", "Confidence interval"),
    ("Log-loss", "Log loss"),
    ("LOG-LOSS", "Log loss"),
    ("r12", "sample size requirements"),
    ("Wat", "Nigerian time"),
    ("C_hat", "Estimated chance"),
    ("C_HAT", "Estimated chance"),
    ("LB_EV", "Cautious value margin"),
    ("Lb_ev", "Cautious value margin"),
    ("Final_p", "Final estimated chance"),
    ("FINAL_P", "Final estimated chance"),
    ("DEVIGGED", "With bookmaker margin removed"),
    ("De-vigged", "With bookmaker margin removed"),
    ("DE-VIGGED", "With bookmaker margin removed"),
    ("De-vig", "Bookmaker margin removal"),
    ("DE-VIG", "Bookmaker margin removal"),
    ("W-hat", "Learned engine weight"),
    ("W-HAT", "Learned engine weight"),
    ("ETA", "Estimated arrival time"),
    ("eta", "estimated arrival time"),
    ("Eta", "Estimated arrival time"),
)

# Exact values keep their exact bytes. Approved category names
# stay as approved on every channel, so the value margin plus
# six category keeps its approved name here too.
_EXACT_RE = re.compile(
    r"https?://[^\s<>\"']+"
    r"|[\w.+-]+@[\w-]+(?:\.[\w-]+)+"
    r"|\bEV\+ Six\b"
    r"|(?<![\w/-])(?:files|engine|oracle_imported|daily-runs|"
    r"workspace|app|src|tests)/[\w./-]*"
    r"|\b[\w./-]+\.(?:jsonl|json|html|py|md|txt|csv|js|css|"
    r"yaml|yml|toml|log|pdf|png|jpe?g|gif|svg|webp|zip|gz|xml|"
    r"ini|cfg|conf|sh|sql|db|sqlite|parquet|lock)\b"
    r"|(?:~/|/(?:home|tmp|workspace|var|etc)/)[\w./-]*"
    r"|@[\w]+"
    r"|\b(?=[A-Z0-9_]*\d)(?=[A-Z0-9_]*[A-Z])[A-Z0-9_]{4,}\b")

_READER_ATTRS = frozenset((
    "title", "aria-label", "aria-description",
    "aria-valuetext", "alt", "placeholder", "label"))
_TAG_NAME_RE = re.compile(r"<\s*/?\s*([A-Za-z][\w:.-]*)?")
_ATTR_NAME_RE = re.compile(r"[^\s=/>'\"]+")


def _token_pattern(token):
    # Underscore neighbours still count: a compound field name
    # such as mean_lb_ev or edge_pts shows the short form to
    # the reader exactly as the bare token does. Exact code
    # shaped spans are masked before this pattern ever runs.
    return re.compile(r"(?<![A-Za-z])%s(?![A-Za-z])"
                      % re.escape(token))


_TOKEN_PATTERNS = tuple(
    (token, _token_pattern(token)) for token in SHORTHAND)
# Every pattern below matches its literal token and nothing
# else, so a token absent from the text cannot match. The
# cleaner and scanner test literal presence first and run
# the regex only then. A full board report carries about
# 135000 tiny text nodes, and running every pattern on
# every node was the regen report timeout root.
_COMPOUND_PATTERNS = tuple(
    (short, _token_pattern(short), full)
    for short, full in _COMPOUND_REPLACEMENTS)
_REPLACEMENT_PATTERNS = tuple(
    (short, _token_pattern(short), full)
    for short, full in _TOKEN_REPLACEMENTS)


def _exact_values(exact_values):
    """Producer-named exact values, longest first, no blanks.

    A booking code shape alone cannot tell a code from a
    shorthand word, because the booker allows lower case
    letters, digits, underscores and hyphens. The producer
    that knows the codes names them here, and only those
    literal values are protected beyond the generic shapes.
    Only a possible booking code shape counts: letters,
    digits, underscores and hyphens, four to thirty-two
    characters. Anything else a caller names is judged as
    words, so an exact value list can never mask shorthand
    that is not a possible booking code. A named value that
    is itself a banned shorthand token, such as a booking
    code spelled like the difference short form, is
    protected only at a code occurrence, beside a code
    label, a load link or a do not place warning, so the
    same word in ordinary prose is still judged as words.
    """
    values = {str(value) for value in exact_values or ()
              if value and re.fullmatch(
                  r"[A-Za-z0-9_-]{4,32}", str(value))}
    return sorted(values, key=len, reverse=True)


def _protect_exact(text, exact_values=()):
    """Replace exact values with placeholders, return both.

    The placeholder sentinel is chosen absent from the text, so
    recorded text that happens to look like a placeholder can
    never be replaced by a protected exact value on restore.
    Generic exact shapes protect first, so a named code
    inside its load link stays inside the protected link.
    Producer-named values then protect in the remaining text.
    """
    sentinel = "\ue000"
    while sentinel in text:
        sentinel += "\ue000"
    kept = []

    def _keep(match):
        kept.append(match.group(0))
        return "%s%d\ue001" % (sentinel, len(kept) - 1)

    def _keep_generic(match):
        # A banned shorthand token that is also code shaped,
        # such as the top five short form in capital letters,
        # is prose unless the producer names it as an exact
        # booking code. Generic shape alone never protects it.
        if match.group(0) in SHORTHAND:
            return match.group(0)
        return _keep(match)

    out = _EXACT_RE.sub(_keep_generic, text)
    for value in _exact_values(exact_values):
        if _sub_exact(out, value, None, kept, sentinel) != out:
            kept.append(value)
            out = _sub_exact(
                out, value,
                "%s%d\ue001" % (sentinel, len(kept) - 1),
                kept, sentinel)
    return out, kept, sentinel


def _restore_exact(text, kept, sentinel):
    for index, value in enumerate(kept):
        text = text.replace("%s%d\ue001" % (sentinel, index),
                            value)
    return text


# A code label stands right beside its code, punctuation
# only between. Producers label every code they print,
# including each cancelled list entry, so no wide warning
# window is needed and prose after a cancellation word
# stays prose. Keeping the label context short also stops
# a labelled code early in a sentence from masking the
# same word in prose later in that sentence.
_CODE_CONTEXT = re.compile(
    r"(?i)\b(codes?|cancelled|do not (place|use)|reissue of"
    r"|load|link)\b[^A-Za-z0-9_-]{0,30}$|<code>\s*$")
_CODE_FOLLOW = re.compile(
    r"(?i)^\s*</code>|^[^A-Za-z0-9_-]{0,30}\b"
    r"(do not (place|use)|load|link)\b")
# A protected load link placeholder standing right beside
# the occurrence: compact formats strip the code label and
# leave the bare code beside its own load link. The same
# separator decision applies in the cleaner and the
# scanner: spaces, a hyphen, a colon, a comma, brackets or
# a vertical bar, at most four characters, anchored to the
# token. Only a placeholder whose kept value is a link
# carrying this exact code counts, so prose beside an
# unrelated link stays prose in both paths.
_LINK_SEPARATOR = r"[\s\-:,()\[\]|]{0,4}"


def _placeholder_link_beside(before, after, value, kept,
                             sentinel):
    if not kept or not sentinel:
        return False
    patterns = (
        (before, re.escape(sentinel) + r"(\d+)\ue001"
         + _LINK_SEPARATOR + r"$"),
        (after, r"^" + _LINK_SEPARATOR
         + re.escape(sentinel) + r"(\d+)\ue001"),
    )
    for text, pattern in patterns:
        match = re.search(pattern, text)
        if not match:
            continue
        index = int(match.group(1))
        if index >= len(kept):
            continue
        link = str(kept[index])
        if re.search(r"https?://\S*shareCode="
                     + re.escape(value)
                     + r"(?![A-Za-z0-9_-])", link):
            return True
    return False


def _sub_exact(text, value, replacement, kept=None,
               sentinel=None):
    """Replace whole-value occurrences of one exact value.

    A named code inside a longer word is part of that word,
    never a code occurrence. When the value is itself a
    banned shorthand token, only an occurrence in code
    context counts: beside a code label, inside a code
    element, beside its own load link, in a cancelled list
    under its warning, or alone on its line. The same word
    in ordinary prose stays for the cleaner
    and the scan to judge. A replacement of None only
    reports whether any protected occurrence exists.
    """
    pattern = re.compile(
        r"(?<![A-Za-z0-9_-])" + re.escape(value) +
        r"(?![A-Za-z0-9_-])")
    scoped = value in SHORTHAND
    parts = []
    last = 0
    changed = False
    for match in pattern.finditer(text):
        if scoped:
            before = text[max(0, match.start() - 160):match.start()]
            after = text[match.end():match.end() + 160]
            # Alone on its line, judged on the unstripped
            # text. A colon on the same line is prose, never
            # a code occurrence by itself.
            alone = bool(
                re.search(r"(?:^|\n)[ \t\r]*$", before)
                and re.match(r"[ \t\r]*(?:\n|$)", after))
            # Beside its own load link in raw text, judged
            # by adjacency only, so prose later in the same
            # message still scans. In cleaned text the link
            # is a placeholder and the beside check above
            # carries the same adjacency.
            own_link = bool(
                re.match(
                    _LINK_SEPARATOR + r"https?://\S*shareCode="
                    + re.escape(value) + r"(?![A-Za-z0-9_-])",
                    after)
                or re.search(
                    r"https?://\S*shareCode="
                    + re.escape(value)
                    + r"(?![A-Za-z0-9_-])\S*"
                    + _LINK_SEPARATOR + r"$",
                    before))
            if not (_CODE_CONTEXT.search(before)
                    or _CODE_FOLLOW.search(after)
                    or _placeholder_link_beside(
                        before, after, value, kept, sentinel)
                    or own_link or alone):
                continue
        changed = True
        if replacement is None:
            return text + "\ue002"
        parts.append(text[last:match.start()])
        parts.append(replacement)
        last = match.end()
    if replacement is None:
        return text
    if not changed:
        return text
    parts.append(text[last:])
    return "".join(parts)


def _mask_exact(text, exact_values=()):
    # Named values mask first, while a bare code still
    # stands beside its own load link in the raw text.
    # Generic shapes mask after, so link addresses and
    # other exact spans never count as shorthand.
    out = text
    for value in _exact_values(exact_values):
        out = _sub_exact(out, value, " ")
    return _EXACT_RE.sub(
        lambda match: match.group(0)
        if match.group(0) in SHORTHAND else " ", out)


def _decode_entities(text):
    """Decode entities to a fixed point, bounded.

    Recorded text can arrive multiply encoded. Decoding once
    left cleaning unstable: a second producer call changed
    the bytes again and split fingerprint binding. Decoding
    until stable, at most five passes, makes cleaning twice
    give the same text as cleaning once.
    """
    out = str(text or "")
    for _ in range(5):
        decoded = _html.unescape(out)
        if decoded == out:
            break
        out = decoded
    return out


def _clean_plain(text, exact_values=()):
    """One plain reader string in full words, unescaped.

    Entities are decoded to a fixed point first, so a numeric
    dash entity or a multiply encoded token is cleaned like
    the plain form and cleaning stays stable. Null bytes are
    never reader wording and come out, so corrupt recorded
    text cannot carry one into a channel message.
    """
    out = _decode_entities(text).replace("\x00", "")
    out, kept, sentinel = _protect_exact(out, exact_values)
    for dash in BANNED_DASHES:
        out = out.replace(dash, "-")
    # Internal finding codes name no reader meaning and come
    # out with their brackets, for example a proof reference
    # recorded beside a coverage sentence.
    out = re.sub(r"\s*\(F-\d+\)", "", out)
    out = re.sub(r"(?<![A-Za-z])F-\d+(?![A-Za-z])",
                 "the recorded finding", out)
    for short, pattern, full in _COMPOUND_PATTERNS:
        if short in out:
            out = pattern.sub(full, out)
    # A points field suffix reads as full words, for example
    # edge_pts becomes edge in points.
    out = re.sub(r"(?<=[A-Za-z])_pts(?![A-Za-z])",
                 " in points", out)
    for short, pattern, full in _REPLACEMENT_PATTERNS:
        if short in out:
            out = pattern.sub(full, out)
    # Remaining compound codes read as separate full words:
    # a category or reason code such as lottery_ticket or
    # no_odds is internal naming, not reader wording. Exact
    # values were protected above and are restored below.
    out = re.sub(r"(?<=[A-Za-z0-9])_(?=[A-Za-z0-9])", " ", out)
    return _restore_exact(out, kept, sentinel)


def clean_reader_text(text, exact_values=()):
    """One HTML reader string with every banned form in full
    words, escaped so decoded angle brackets can never become
    markup."""
    return _html.escape(_clean_plain(text, exact_values),
                        quote=False)


def clean_channel_text(text, exact_values=()):
    """One plain channel message in full words.

    Telegram and WhatsApp text is plain, never HTML, so the
    result keeps plain ampersands and angle brackets instead
    of escaped entities. Exact codes named by the producer
    and load links keep their exact bytes, as in the report
    document.
    """
    return _clean_plain(text, exact_values)


def _parts(document):
    """Yield (kind, text) parts with a quote aware tokeniser.

    Kinds are text, tag, script, style and comment. A tag ends
    at the first greater-than sign outside quotes. A less-than
    sign that cannot start a tag stays reader text. An
    unclosed script, style or comment block protects the rest
    of the document instead of rewriting it as reader text.
    """
    text = str(document or "")
    index = 0
    length = len(text)
    while index < length:
        start = text.find("<", index)
        if start < 0:
            yield ("text", text[index:])
            return
        if start > index:
            yield ("text", text[index:start])
        lowered = text[start:start + 9].lower()
        if lowered.startswith("<!--"):
            end = text.find("-->", start + 4)
            if end < 0:
                yield ("comment", text[start:])
                return
            yield ("comment", text[start:end + 3])
            index = end + 3
            continue
        block = None
        for name in ("script", "style"):
            if lowered.startswith("<" + name) and (
                    start + 1 + len(name) >= length
                    or text[start + 1 + len(name)] in " \t\r\n/>"):
                block = name
                break
        if block:
            close = text.lower().find("</" + block, start)
            if close < 0:
                yield (block, text[start:])
                return
            end = text.find(">", close)
            if end < 0:
                yield (block, text[start:])
                return
            yield (block, text[start:end + 1])
            index = end + 1
            continue
        following = text[start + 1:start + 2]
        if not (following.isalpha() or following in "/!?"):
            yield ("text", "<")
            index = start + 1
            continue
        cursor = start + 1
        quote = None
        while cursor < length:
            char = text[cursor]
            if quote:
                if char == quote:
                    quote = None
            elif char in "\"'":
                quote = char
            elif char == ">":
                break
            cursor += 1
        if cursor >= length:
            yield ("tag", text[start:])
            return
        yield ("tag", text[start:cursor + 1])
        index = cursor + 1


def _tag_attrs(tag):
    """Real attributes of one tag, parsed in order.

    Returns (tag name, attributes) where each attribute is a
    dict with its lower case name, its raw value or None, the
    value span inside the tag, and its quote character or
    None for an unquoted value. Parsing is sequential and
    quote aware, so a reader attribute name inside another
    attribute value, such as a load link query naming a
    title, is data and never matches as an attribute. That
    distinction protects exact links byte for byte.
    """
    match = _TAG_NAME_RE.match(tag)
    name = (match.group(1) or "").lower() if match else ""
    cursor = match.end() if match else 1
    attrs = []
    length = len(tag)
    while cursor < length:
        while cursor < length and tag[cursor] in " \t\r\n/":
            cursor += 1
        if cursor >= length or tag[cursor] == ">":
            break
        name_match = _ATTR_NAME_RE.match(tag, cursor)
        if not name_match:
            cursor += 1
            continue
        attr_name = name_match.group(0).lower()
        cursor = name_match.end()
        while cursor < length and tag[cursor] in " \t\r\n":
            cursor += 1
        value = None
        span = None
        quote = None
        if cursor < length and tag[cursor] == "=":
            cursor += 1
            while cursor < length and tag[cursor] in " \t\r\n":
                cursor += 1
            if cursor < length and tag[cursor] in "\"'":
                quote = tag[cursor]
                end = tag.find(quote, cursor + 1)
                if end < 0:
                    end = length
                value = tag[cursor + 1:end]
                span = (cursor + 1, end)
                cursor = min(end + 1, length)
            else:
                start = cursor
                while cursor < length and tag[cursor] not in " \t\r\n>":
                    cursor += 1
                value = tag[start:cursor]
                span = (start, cursor)
        attrs.append({"name": attr_name, "value": value,
                      "span": span, "quote": quote})
    return name, attrs


_READER_INPUT_TYPES = frozenset((
    "", "text", "search", "tel", "url", "email",
    "submit", "button", "reset"))
_DESCRIPTION_META = frozenset((
    "description", "og:description", "twitter:description"))


def _reader_attrs(tag):
    """Reader-facing attributes of one tag, in order.

    The named reader attributes count on any tag. A reader
    visible input value counts too: text-like inputs show
    their value and submit, button and reset inputs show
    theirs as the button label. Hidden, password, checkbox,
    radio, file and other data values keep their exact
    bytes. An option value is data beside its reader label
    and never counts. Page description metadata content is
    reader facing in search and share previews and counts.
    """
    tag_name, attrs = _tag_attrs(tag)
    input_type = ""
    meta_name = ""
    for attr in attrs:
        if attr["value"] is None:
            continue
        if tag_name == "input" and attr["name"] == "type" \
                and not input_type:
            input_type = _decode_entities(
                attr["value"]).strip().lower()
        if tag_name == "meta" and attr["name"] in (
                "name", "property") and not meta_name:
            meta_name = _decode_entities(
                attr["value"]).strip().lower()
    out = []
    for attr in attrs:
        if attr["value"] is None:
            continue
        if attr["name"] in _READER_ATTRS or (
                tag_name == "input" and attr["name"] == "value"
                and input_type in _READER_INPUT_TYPES) or (
                tag_name == "meta" and attr["name"] == "content"
                and meta_name in _DESCRIPTION_META):
            out.append(attr)
    return out


def _reader_parts(document):
    """Yield (surface, text) for every reader string in order."""
    for kind, part in _parts(document):
        if kind == "text":
            yield ("text", _decode_entities(part))
        elif kind == "tag":
            for attr in _reader_attrs(part):
                yield (attr["name"],
                       _decode_entities(attr["value"] or ""))


def visible_text(document):
    """All reader text in one document, space joined."""
    return " ".join(text for _surface, text
                    in _reader_parts(document) if text.strip())


def _scan_parts(parts, surface, exact_values=()):
    """Named findings over (reader surface, text) parts."""
    counts = {}
    surfaces = {}
    for part_surface, text in parts:
        text = _mask_exact(text, exact_values)
        for dash in BANNED_DASHES:
            found = text.count(dash)
            if found:
                counts["banned dash"] = \
                    counts.get("banned dash", 0) + found
                surfaces.setdefault("banned dash", set()).add(
                    part_surface)
        for token, pattern in _TOKEN_PATTERNS:
            found = len(pattern.findall(text)) if token in text else 0
            if found:
                counts[token] = counts.get(token, 0) + found
                surfaces.setdefault(token, set()).add(part_surface)
    return [{
        "code": "writing_banned_dash"
                if token == "banned dash" else "writing_shorthand",
        "surface": surface,
        "token": token,
        "count": counts[token],
        "reader_surfaces": sorted(surfaces[token]),
        "detail": "%s carries shorthand %s %d time(s) on %s. "
                  "Write the full words in a full sentence."
                  % (surface, token, counts[token],
                     ", ".join(sorted(surfaces[token]))),
    } for token in sorted(counts)]


def scan_reader_html(document, surface="report",
                     exact_values=()):
    """Named findings for one whole reader document.

    Returns one finding per banned token with its total count
    and the reader surfaces it appeared on. Exact values are
    masked, so a booking code or file name never counts as
    shorthand. An empty list is the proof the document carries
    full words throughout.
    """
    return _scan_parts(_reader_parts(document), surface,
                       exact_values)


def scan_channel_text(text, surface="channel",
                      exact_values=()):
    """Named findings for one plain channel message.

    Entities are decoded before scanning, matching the
    cleaner, so an entity-encoded token counts exactly as
    the plain form does. Exact codes and load links are
    masked and never count as shorthand.
    """
    plain = _decode_entities(text)
    return _scan_parts([("text", plain)], surface,
                       exact_values)


def clean_reader_html(document, exact_values=()):
    """One document with reader text in full words throughout.

    Only visible text nodes and reader-facing attributes are
    rewritten. Script, style, comments, links, data attributes
    and exact values keep their exact bytes. Cleaning twice
    gives the same document as cleaning once.
    """
    out = []
    for kind, part in _parts(document):
        if kind == "text":
            out.append(clean_reader_text(part, exact_values))
        elif kind == "tag":
            # Replace reader attribute values by their parsed
            # spans, last first, so every other byte of the
            # tag, including exact link and data values that
            # merely contain a reader attribute name, keeps
            # its exact bytes.
            tag = part
            for attr in reversed(_reader_attrs(part)):
                cleaned = clean_reader_text(attr["value"] or "",
                                            exact_values)
                start, end = attr["span"]
                if attr["quote"]:
                    cleaned = cleaned.replace(
                        attr["quote"],
                        "&#39;" if attr["quote"] == "'"
                        else "&quot;")
                    tag = tag[:start] + cleaned + tag[end:]
                else:
                    cleaned = cleaned.replace("'", "&#39;")
                    tag = (tag[:start] + "'" + cleaned + "'"
                           + tag[end:])
            out.append(tag)
        else:
            out.append(part)
    return "".join(out)


class ReaderWordingError(ValueError):
    """Banned shorthand remained after cleaning.

    A ValueError subclass, so older callers catching
    ValueError keep working, while channel fallbacks can
    catch this named failure alone.
    """


def clean_and_scan(document, surface="report",
                   exact_values=()):
    """Clean one document and refuse if anything banned remains.

    Returns the cleaned document. Raises ReaderWordingError naming
    the remaining findings, so a report that still carries banned
    shorthand fails closed instead of shipping.
    """
    cleaned = clean_reader_html(document, exact_values)
    findings = scan_reader_html(cleaned, surface,
                                exact_values)
    if findings:
        raise ReaderWordingError(
            "%s still carries banned shorthand after cleaning: %s"
            % (surface, "; ".join(f["detail"] for f in findings)))
    return cleaned


def clean_and_scan_channel(text, surface="channel",
                           exact_values=()):
    """Clean one channel message and refuse if anything banned
    remains.

    Returns the cleaned plain text. Raises ReaderWordingError naming
    the remaining findings, so a Telegram or WhatsApp message
    that still carries banned shorthand fails closed at its
    producer instead of sending. Exact codes and load links
    keep their exact bytes, and cleaning twice gives the
    same message as cleaning once.
    """
    cleaned = clean_channel_text(text, exact_values)
    findings = scan_channel_text(cleaned, surface,
                                 exact_values)
    if findings:
        raise ReaderWordingError(
            "%s still carries banned shorthand after cleaning: %s"
            % (surface, "; ".join(f["detail"] for f in findings)))
    return cleaned
