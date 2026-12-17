// Primitive InDesign operations for the style agent. ExtendScript, ASCII only.
// Called through app.doScript with ARGS defined by the caller. No judgment lives here.
// Never uses app.activeDocument. Every call names a document by id and checks its path.

var REVIEW = 'Style Review';

function esc(s) {
    var out = '"';
    s = String(s);
    for (var i = 0; i < s.length; i++) {
        var c = s.charCodeAt(i);
        if (c === 34) out += '\\"';
        else if (c === 92) out += '\\\\';
        else if (c === 10) out += '\\n';
        else if (c === 13) out += '\\r';
        else if (c === 9) out += '\\t';
        else if (c < 32 || c > 126) {
            var h = c.toString(16);
            out += '\\u' + '0000'.substring(h.length) + h;
        } else out += s.charAt(i);
    }
    return out + '"';
}

function toJSON(v) {
    if (v === null || v === undefined) return 'null';
    var t = typeof v;
    if (t === 'number') return isFinite(v) ? String(v) : 'null';
    if (t === 'boolean') return v ? 'true' : 'false';
    if (t === 'string') return esc(v);
    if (v instanceof Array) {
        var a = [];
        for (var i = 0; i < v.length; i++) a.push(toJSON(v[i]));
        return '[' + a.join(',') + ']';
    }
    var o = [];
    for (var k in v) {
        if (v.hasOwnProperty(k)) o.push(esc(k) + ':' + toJSON(v[k]));
    }
    return '{' + o.join(',') + '}';
}

function attempt(fn, fallback) {
    try { return fn(); } catch (e) { return fallback; }
}

function getDoc() {
    var d = app.documents.itemByID(ARGS.doc_id);
    if (!d.isValid) throw new Error('run document is not open');
    if (d.fullName.fsName !== File(ARGS.doc_path).fsName) throw new Error('document id does not match the run path');
    return d;
}

function getStory(d) {
    var s = d.stories.itemByID(ARGS.story_id);
    if (!s.isValid) throw new Error('placed story not found');
    return s;
}

function styleKey(style) {
    var names = [style.name];
    var p = style.parent;
    while (p && p.constructor && (p.constructor.name === 'ParagraphStyleGroup' || p.constructor.name === 'CharacterStyleGroup')) {
        names.unshift(p.name);
        p = p.parent;
    }
    return names.join('/');
}

function findStyle(all, key) {
    for (var i = 0; i < all.length; i++) {
        if (styleKey(all[i]) === key) return all[i];
    }
    throw new Error('style not found: ' + key);
}

function describeParagraphStyle(s) {
    return {
        key: styleKey(s),
        name: s.name,
        based_on: attempt(function () { return s.basedOn.name; }, null),
        font: attempt(function () { return s.appliedFont.fontFamily; }, null),
        font_style: attempt(function () { return s.fontStyle; }, null),
        size: attempt(function () { return s.pointSize; }, null),
        leading: attempt(function () { return String(s.leading); }, null),
        list_type: attempt(function () { return String(s.bulletsAndNumberingListType); }, null),
        next_style: attempt(function () { return s.nextStyle.name; }, null)
    };
}

function actionEnv() {
    var prefs = app.wordRTFImportPreferences;
    var out = {};
    var props = prefs.reflect.properties;
    for (var i = 0; i < props.length; i++) {
        var n = props[i].name;
        if (n === 'parent' || n === 'properties' || n === 'events' || n === 'eventListeners' || n === 'isValid' || n === '__proto__') continue;
        out[n] = attempt(function () { return String(prefs[n]); }, 'unreadable');
    }
    return {
        version: app.version,
        word_import: out,
        remove_formatting: prefs.removeFormatting,
        clash_use_existing: prefs.resolveParagraphStyleClash === ResolveStyleClash.RESOLVE_CLASH_USE_EXISTING,
        character_clash_use_existing: prefs.resolveCharacterStyleClash === ResolveStyleClash.RESOLVE_CLASH_USE_EXISTING,
        lists_to_text: prefs.convertBulletsAndNumbersToText,
        interaction_level: String(app.scriptPreferences.userInteractionLevel)
    };
}

function actionConvert() {
    var saved = app.scriptPreferences.userInteractionLevel;
    app.scriptPreferences.userInteractionLevel = UserInteractionLevels.NEVER_INTERACT;
    var d = null;
    try {
        // As a copy: a template from an older InDesign cannot be saved in place, and the original stays untouched.
        d = app.open(File(ARGS.template), true, OpenOptions.OPEN_COPY);
        d.save(File(ARGS.doc_path));
        return { converted: true };
    } finally {
        try {
            if (d && d.isValid) d.close(SaveOptions.NO);
        } finally {
            app.scriptPreferences.userInteractionLevel = saved;
        }
    }
}

function actionStart() {
    var saved = app.scriptPreferences.userInteractionLevel;
    var savedUnit = app.scriptPreferences.measurementUnit;
    app.scriptPreferences.userInteractionLevel = UserInteractionLevels.NEVER_INTERACT;
    app.scriptPreferences.measurementUnit = MeasurementUnits.POINTS;
    var d = null;
    try {
        // Visible window: placing into an invisible document crashed InDesign twice (2026-11-05).
        d = app.open(File(ARGS.doc_path), true, OpenOptions.OPEN_ORIGINAL);
        if (d.conditions.itemByName(REVIEW).isValid) {
            throw new Error('the template already has a condition named ' + REVIEW + '. Rename or delete it in a copy of the template');
        }
        if (d.textPreferences.linkTextFilesWhenImporting) {
            throw new Error('this template links Word files when placing them. In a copy of the template, clear ' +
                'Create Links When Placing Text and Spreadsheet Files in Preferences > File Handling');
        }
        var pStyles = [], cStyles = [];
        for (var i = 0; i < d.allParagraphStyles.length; i++) pStyles.push(describeParagraphStyle(d.allParagraphStyles[i]));
        for (var j = 0; j < d.allCharacterStyles.length; j++) {
            var cs = d.allCharacterStyles[j];
            cStyles.push({
                key: styleKey(cs), name: cs.name,
                font_style: attempt(function () { return String(cs.fontStyle); }, null)
            });
        }
        var page = d.pages[0];
        var m = page.marginPreferences;
        var b = page.bounds;
        var placed = page.place(File(ARGS.docx), [b[1] + m.left, b[0] + m.top], undefined, false, true);
        var item = placed[0];
        var story = item.hasOwnProperty('parentStory') ? item.parentStory : item;
        if (!story.paragraphs) story = item.parentStory;
        d.save();
        return {
            doc_id: d.id, story_id: story.id, paragraph_styles: pStyles, character_styles: cStyles,
            pages: d.pages.length, overflows: story.overflows
        };
    } catch (e) {
        // The run cannot continue, so do not leave a half-made copy open.
        attempt(function () { if (d && d.isValid) d.close(SaveOptions.NO); }, null);
        throw e;
    } finally {
        app.scriptPreferences.userInteractionLevel = saved;
        app.scriptPreferences.measurementUnit = savedUnit;
    }
}

// A style range can start before the paragraph or run past its end. Keep only the part inside it.
function runInfo(r, pStart, pEnd) {
    var from = r.characters[0].index, to = from + r.characters.length;
    var lo = Math.max(from, pStart), hi = Math.min(to, pEnd);
    return {
        start: lo - pStart,
        text: String(r.contents).substring(lo - from, hi - from),
        char_style: attempt(function () { return styleKey(r.appliedCharacterStyle); }, null),
        font: attempt(function () { return r.appliedFont.fontFamily; }, null),
        font_style: attempt(function () { return String(r.fontStyle); }, null),
        size: attempt(function () { return r.pointSize; }, null)
    };
}

function actionRead() {
    var d = getDoc();
    var s = getStory(d);
    var out = [];
    for (var i = 0; i < s.paragraphs.length; i++) {
        var p = s.paragraphs[i];
        var runs = [], ranges = p.textStyleRanges, joined = '';
        var pStart = p.characters[0].index, pEnd = pStart + p.characters.length;
        for (var r = 0; r < ranges.length; r++) {
            var info = runInfo(ranges[r], pStart, pEnd);
            info.text = info.text.replace(/\r$/, '');
            joined += info.text;
            if (info.text.length) runs.push(info);
        }
        if (joined !== String(p.contents).replace(/\r$/, '')) {
            throw new Error('cannot read the formatting of paragraph ' + (i + 1));
        }
        out.push({
            n: i + 1,
            text: String(p.contents).replace(/\r$/, ''),
            style: styleKey(p.appliedParagraphStyle),
            overridden: attempt(function () { return p.styleOverridden; }, null),
            size: attempt(function () { return p.pointSize; }, null),
            font: attempt(function () { return p.appliedFont.fontFamily; }, null),
            font_style: attempt(function () { return String(p.fontStyle); }, null),
            list_type: attempt(function () { return String(p.bulletsAndNumberingListType); }, null),
            list_level: attempt(function () { return p.numberingLevel; }, null),
            list_label: attempt(function () { return p.bulletsAndNumberingResultText; }, null),
            page: attempt(function () { return p.parentTextFrames[0].parentPage.name; }, null),
            runs: runs
        });
    }
    return { paragraphs: out, pages: d.pages.length, overflows: s.overflows };
}

// Layout only: keep every paragraph on a page so the check and the images can see it.
function flowOverset(d, s) {
    var added = 0;
    while (s.overflows && added < 200) {
        var frames = s.textContainers;
        var last = frames[frames.length - 1];
        var page = d.pages.add(LocationOptions.AT_END);
        var b = page.bounds, m = page.marginPreferences;
        var side = page.side === PageSideOptions.LEFT_HAND;
        var left = side ? m.right : m.left, right = side ? m.left : m.right;
        var f = page.textFrames.add({geometricBounds: [b[0] + m.top, b[1] + left, b[2] - m.bottom, b[3] - right]});
        last.nextTextFrame = f;
        added++;
    }
    return added;
}

function actionApplyParagraph() {
    var d = getDoc();
    var s = getStory(d);
    var out = [];
    for (var i = 0; i < ARGS.items.length; i++) {
        var it = ARGS.items[i];
        var p = s.paragraphs[it.n - 1];
        p.applyParagraphStyle(findStyle(d.allParagraphStyles, it.style), it.clear_overrides !== false);
        out.push({ n: it.n, style: styleKey(p.appliedParagraphStyle) });
    }
    var pagesAdded = flowOverset(d, s);
    d.save();
    return { applied: out, pages_added: pagesAdded };
}

// Offsets come from the agent. Never let one reach into the next paragraph.
function rangeIn(s, it) {
    var p = s.paragraphs[it.n - 1];
    var length = String(p.contents).replace(/\r$/, '').length;
    if (it.start < 0 || it.length < 1 || it.start + it.length > length) {
        throw new Error('range is outside paragraph ' + it.n);
    }
    return p.characters.itemByRange(it.start, it.start + it.length - 1);
}

function actionApplyCharacter() {
    var d = getDoc();
    var s = getStory(d);
    var out = [];
    for (var i = 0; i < ARGS.items.length; i++) {
        var it = ARGS.items[i];
        var chars = rangeIn(s, it);
        chars.applyCharacterStyle(findStyle(d.allCharacterStyles, it.style));
        out.push({ n: it.n, start: it.start, text: chars.contents });
    }
    d.save();
    return { applied: out };
}

function actionEmphasis() {
    var d = getDoc();
    var s = getStory(d);
    var out = [];
    for (var i = 0; i < ARGS.items.length; i++) {
        var it = ARGS.items[i];
        var chars = rangeIn(s, it);
        var ok = true;
        try { chars.fontStyle = it.emphasis; } catch (e) { ok = false; }
        out.push({ n: it.n, start: it.start, emphasis: it.emphasis, ok: ok });
    }
    d.save();
    return { applied: out };
}

function actionStrip() {
    var d = getDoc();
    var s = getStory(d);
    var out = [];
    for (var i = 0; i < ARGS.items.length; i++) {
        var it = ARGS.items[i];
        var p = s.paragraphs[it.n - 1];
        var text = String(p.contents);
        if (text.indexOf(it.marker) !== 0) {
            out.push({ n: it.n, removed: false, why: 'paragraph does not start with this marker' });
            continue;
        }
        p.characters.itemByRange(0, it.marker.length - 1).remove();
        out.push({ n: it.n, removed: true });
    }
    d.save();
    return { items: out };
}

function actionFlag() {
    var d = getDoc();
    var s = getStory(d);
    var c = d.conditions.itemByName(REVIEW);
    if (!c.isValid) c = d.conditions.add({ name: REVIEW });
    var out = [];
    for (var i = 0; i < ARGS.items.length; i++) {
        var it = ARGS.items[i];
        s.paragraphs[it.n - 1].texts[0].applyConditions([c], false);
        out.push(it.n);
    }
    d.save();
    return { flagged: out };
}

function actionRender() {
    var d = getDoc();
    var prefs = app.pngExportPreferences;
    // Export settings are application-wide, so restore them even on failure.
    var saved = {
        range: prefs.pngExportRange, pages: prefs.pageString, res: prefs.exportResolution,
        quality: prefs.pngQuality, spreads: prefs.exportingSpread
    };
    var files = [];
    try {
        prefs.pngExportRange = PNGExportRangeEnum.EXPORT_RANGE;
        prefs.exportResolution = ARGS.dpi;
        prefs.exportingSpread = false;
        for (var i = 0; i < d.pages.length; i++) {
            prefs.pageString = '+' + (i + 1);
            var f = File(ARGS.out_dir + '/page_' + (i + 1) + '.png');
            d.exportFile(ExportFormat.PNG_FORMAT, f, false);
            files.push(f.fsName);
        }
    } finally {
        prefs.pngExportRange = saved.range;
        prefs.pageString = saved.pages;
        prefs.exportResolution = saved.res;
        prefs.pngQuality = saved.quality;
        prefs.exportingSpread = saved.spreads;
    }
    return { files: files, restored_pages: prefs.pageString === saved.pages };
}

function actionClose() {
    var d = getDoc();
    if (ARGS.save) d.save();
    d.close(SaveOptions.NO);
    return { closed: true };
}

var ACTIONS = {
    env: actionEnv, convert: actionConvert, start: actionStart, read: actionRead,
    apply_paragraph: actionApplyParagraph, apply_character: actionApplyCharacter,
    emphasis: actionEmphasis, strip: actionStrip, flag: actionFlag,
    render: actionRender, close: actionClose
};

(function () {
    // Page geometry in this script is in points, whatever the document's rulers say. Restored after every call.
    var unit = app.scriptPreferences.measurementUnit;
    app.scriptPreferences.measurementUnit = MeasurementUnits.POINTS;
    try {
        return '{"ok":true,"data":' + toJSON(ACTIONS[ARGS.action]()) + '}';
    } catch (e) {
        return '{"ok":false,"error":' + esc(String(e) + ' line ' + e.line) + '}';
    } finally {
        app.scriptPreferences.measurementUnit = unit;
    }
})();
