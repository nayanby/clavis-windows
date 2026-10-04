"""The reading view's typography: the Relaxed spec and its font choices.

There is one mode. The user asked for Compact to go, so everything the reader shows
is the Relaxed spec, and nothing in this file leaves the app's own rendering
untouched on a mode's behalf any more.

:data:`RELAXED_SPEC` is the typography spec the user supplied, kept byte-for-byte so
its numbers can be diffed against what they actually wrote. It is never served as
written: two mechanical transforms run over it first. :func:`_fix_row_selectors`
corrects row selectors that cannot match the DOM the app builds, and
:func:`_apply_para_scale` turns every inter-block gap into a multiple of
``--cnl-para-scale`` so the paragraph-spacing control can move them. Both assert the
count of what they touched, so a future revision of the spec that reshapes those
rules fails the build instead of passing through half-converted.

``.cnl-view-relaxed`` survives as the scope every rule keys off, even though there is
no longer a second mode to keep it out of. Renaming it would mean rewriting every
hand-written override below plus the body classes ``save_js.py`` and the standalone
export write, to no visible effect and with a real chance of flipping a specificity
comparison that currently holds. :func:`_scope_to_view` adds it to the spec
mechanically rather than having it retyped there, which is what keeps the diff
property above.

Fonts are a separate axis from the spec: Inter or Averia Serif Libre, one choice
remembered for the reader. Those rules live after the spec and carry one more class
than the rule they beat, so they win on specificity as well as on source order. The
table overrides do not all have that property - see :data:`TABLE_FIXES_CSS`, where
one wins on source order alone.

Three things about the spec are not visible from reading it:

* Its row selectors cannot match the DOM the app builds - see
  :data:`_ROW_SELECTOR_FIXES`.
* Its table colours are not what paints tables. The app's ``applyFixedPalette``
  writes ``background``, ``color`` and ``border-color`` onto every cell as inline
  ``!important`` declarations, and an inline ``!important`` beats any stylesheet
  rule however specific, so no selector here can reach them. ``save_js.py``
  therefore writes the same values the same way, over the top, and takes the coat
  back off before each fresh one so a re-render cannot stack them. The rules are
  kept because the rest of the table spec - widths, padding, margins, layout -
  has no inline competition and does apply from here.
* ``data-cnl-has-header`` is always ``"true"``. ``save_js.py`` marks every table
  that way instead of guessing which first rows are headers, so the spec's
  header-off rules are inert by design. They are kept because the header-on rules
  are what shade row one when the JavaScript palette throws and is rolled back.

Two more are things the spec's own rules cannot achieve, corrected in
:data:`TABLE_FIXES_CSS` rather than edited in place so ``RELAXED_SPEC`` still diffs
against what was supplied: its "all table text" rule is outranked by its own
boldside rules, so a boldside paragraph inside a cell never reaches 9.5pt; and its
table margin and cell padding are not the ones that were asked for.
"""

from __future__ import annotations

import re

# The scope the supplied spec uses, and the scope this build serves it under. The
# second is not a mode choice any more - there is only one - it is the hook every
# hand-written override below keys off. See the module docstring for why the name
# stays.
_SPEC_SCOPE = "body.cnl-reading-view"
_VIEW_SCOPE = "body.cnl-reading-view.cnl-view-relaxed"

_COMMENT = re.compile(r"/\*.*?\*/", re.S)

# The spec's row selectors cannot match the DOM the app actually builds.
# renderTable appends a <colgroup> before the first <w:tr>, so no <tr> is ever the
# first or last child of the table, and nth-child counts the colgroup as row one -
# which would invert the header-off banding as well as missing the header row
# entirely. The app's own stylesheet works around this with tr:nth-child(2n) /
# (2n+1); *-of-type is the same correction stated plainly, and counts only <tr>.
# Values are not touched. The counts are asserted so a future revision that
# reshapes the table rules cannot pass through half-converted: the corner and
# outer-edge rules are new in this revision and are row-position selectors too,
# where the previous revision had none.
_ROW_SELECTOR_FIXES = (
    ("tr:first-child", "tr:first-of-type", 10),
    ("tr:last-child", "tr:last-of-type", 3),
    ("tr:nth-child(odd)", "tr:nth-of-type(odd)", 2),
    ("tr:nth-child(even)", "tr:nth-of-type(even)", 2),
)

# The block-level half of the spec's "remove blank imported paragraphs" rule.
# save_js.py's conditional-spacing pass has to skip exactly the blocks this hides,
# so the list is handed over from here rather than retyped in JavaScript. It cannot
# test computed visibility instead: the app also hides blocks with
# .cnl-section-hidden when a heading's section is collapsed, and those are real
# content that must still take part in the pairing.
BLANK_BLOCK_SELECTORS = (
    ".doc-block:has(> .doc-p:empty)",
    ".doc-block:has(> .doc-p > br:only-child)",
    ".doc-block:has(> .doc-p > span:only-child:empty)",
)


def _assert_blank_selectors(css: str) -> None:
    for selector in BLANK_BLOCK_SELECTORS:
        if selector not in css:
            raise ValueError(
                f"The Relaxed spec no longer hides {selector!r}, so the "
                "conditional-spacing pass would be skipping the wrong blocks."
            )


def _fix_row_selectors(css: str) -> str:
    for old, new, expected in _ROW_SELECTOR_FIXES:
        found = css.count(old)
        if found != expected:
            raise ValueError(
                f"Expected {expected} {old!r} row selector(s) in the Relaxed spec, "
                f"found {found}. The table rules have changed shape."
            )
        css = css.replace(old, new)
    return css


def _assert_all_scoped(css: str) -> None:
    """Every selector the spec contributed must carry the view scope.

    This guards :data:`RELAXED_SPEC` only. The hand-written blocks below state their
    own scope and are never passed through here.

    Counting occurrences of the two scopes cannot answer this, because the spec's own
    scope is a prefix of the served one and so is present in every rewritten selector
    whether or not the rewriting worked. Each selector is read instead. What it
    catches is a rule that would reach outside the reader - onto the home screen or
    into a poster - because the scope is the only thing standing between the spec and
    the rest of the app.
    """
    for chunk in _COMMENT.sub("", css).split("}"):
        if "{" not in chunk:
            continue
        for selector in chunk.split("{", 1)[0].split(","):
            selector = selector.strip()
            if selector and _VIEW_SCOPE not in selector:
                raise ValueError(
                    f"Selector {selector!r} from the Relaxed spec escaped the view "
                    "scope and would apply outside the reader."
                )


def _scope_to_view(css: str) -> str:
    """Rewrite the spec's scope to the one this build serves it under.

    The spec already scopes itself to the reading view, so all that is added here is
    the class the hand-written overrides share. ``str.replace`` is single-pass and
    does not rescan what it inserts, so the spec scope appearing inside the served
    scope cannot cause it to be applied twice.
    """
    if _SPEC_SCOPE not in css:
        raise ValueError(
            "The Relaxed spec no longer uses the selectors this scoping depends on."
        )
    out = _fix_row_selectors(css.replace(_SPEC_SCOPE, _VIEW_SCOPE))
    _assert_all_scoped(out)
    return out


# The paragraph-spacing control. The spec states every gap between blocks as a hard
# `!important` em padding on `.doc-block`, so nothing already on the page can move
# them: the app's own `--before`/`--after` machinery feeds paddings the spec
# overrides outright. The one lever is to rewrite the spec's own numbers into a
# multiple of a custom property, at build time, so there is still exactly one place
# that says how much room each level takes.
#
# `.doc-block` in the selector is the whole predicate, and it is what keeps this from
# reaching the heading paragraphs' own 0.22em/0.18em pill padding - that is the
# coloured band around a heading's text, not the space around it, and scaling it
# would fatten headings rather than separate them. Only `padding-top` and
# `padding-bottom` are touched, which also leaves the list indent's `padding-left:8px`
# alone.
#
# The counts are asserted for the same reason :data:`_ROW_SELECTOR_FIXES` asserts
# theirs: a future revision of the spec that moves a gap somewhere this predicate
# cannot see would otherwise ship a control that silently stops covering part of the
# page.
_PARA_SCALE = "var(--cnl-para-scale,1)"
_BLOCK_RULE = re.compile(r"([^{}]*\.doc-block[^{}]*)\{([^{}]*)\}", re.S)
_BLOCK_PADDING = re.compile(r"padding-(top|bottom):(\d+(?:\.\d+)?)em !important")
_PARA_SCALE_EXPECTED = {"top": 6, "bottom": 9}


def _apply_para_scale(css: str) -> str:
    """Make every inter-block gap in the spec a multiple of ``--cnl-para-scale``.

    The property is never declared here, only defaulted in the ``var()``, so the one
    value that reaches the page is the inline one ``save_js.py`` writes on ``#paper``
    - inline because an export rebuilds the page from ``#paper``'s HTML and has to
    carry the setting with it.
    """
    scaled = {"top": 0, "bottom": 0}

    def rewrite_rule(match: re.Match[str]) -> str:
        def rewrite_padding(padding: re.Match[str]) -> str:
            scaled[padding.group(1)] += 1
            return (
                f"padding-{padding.group(1)}:"
                f"calc({padding.group(2)}em * {_PARA_SCALE}) !important"
            )

        body = _BLOCK_PADDING.sub(rewrite_padding, match.group(2))
        return match.group(1) + "{" + body + "}"

    out = _BLOCK_RULE.sub(rewrite_rule, css)
    if scaled != _PARA_SCALE_EXPECTED:
        raise ValueError(
            f"Expected {_PARA_SCALE_EXPECTED} scaled block paddings in the Relaxed "
            f"spec, found {scaled}. The spacing rules have changed shape, so the "
            "paragraph-spacing control would be covering only part of the page."
        )
    return out


RELAXED_SPEC = """
/* =========================
   READING MODE — CURRENT FILE
   ========================= */

/* PAGE */
body.cnl-reading-view #paper{
  width:min(calc(100% - 60px),710px) !important;
  max-width:710px !important;
  margin-left:auto !important;
  margin-right:auto !important;
  padding-left:30px !important;
  padding-right:30px !important;
}

/* BASE FONT */
body.cnl-reading-view #paper,
body.cnl-reading-view #paper .doc-root{
  font-family:Inter,system-ui,-apple-system,"Segoe UI",sans-serif !important;
}

body.cnl-reading-view #paper .doc-root,
body.cnl-reading-view #paper .doc-p,
body.cnl-reading-view #paper .doc-list,
body.cnl-reading-view #paper .doc-list .list-content,
body.cnl-reading-view #paper .doc-list .list-marker{
  font-size:10pt !important;
  line-height:1.55 !important;
}

/* IMPORTED WORD RUNS INHERIT PARENT SIZE */
body.cnl-reading-view #paper .doc-p > span,
body.cnl-reading-view #paper .doc-p > span *,
body.cnl-reading-view #paper .list-content > span,
body.cnl-reading-view #paper .list-content > span *{
  font-size:inherit !important;
  line-height:inherit !important;
  font-family:inherit !important;
}

/* =========================
   HEADINGS
   ========================= */

body.cnl-reading-view #paper .doc-p.h1,
body.cnl-reading-view #paper .word-h1{
  font-size:15.45pt !important;
  line-height:1.15 !important;
  font-weight:700 !important;
}

body.cnl-reading-view #paper .doc-p.h2,
body.cnl-reading-view #paper .doc-p.h3,
body.cnl-reading-view #paper .word-h2,
body.cnl-reading-view #paper .word-h3{
  font-size:13.5pt !important;
  line-height:1.15 !important;
  font-weight:700 !important;
}

body.cnl-reading-view #paper .doc-p.h4,
body.cnl-reading-view #paper .doc-p.boldside1{
  font-size:11.5pt !important;
  line-height:1.15 !important;
  font-weight:700 !important;
}

body.cnl-reading-view #paper .doc-p.boldside2,
body.cnl-reading-view #paper .doc-p.boldside3{
  font-size:10.5pt !important;
  line-height:1.15 !important;
  font-weight:700 !important;
}

/* HEADING COLORS / SHADING */
body.cnl-reading-view #paper .doc-p.h1{
  background:#5C3A52 !important;
  color:#FFFFFF !important;
  border-left:3pt solid #6F3D5D !important;
}

body.cnl-reading-view #paper .doc-p.h1 *{
  color:#FFFFFF !important;
  background:transparent !important;
}

body.cnl-reading-view #paper .doc-p.h2{
  background:#E7E1E4 !important;
  color:#5C3A52 !important;
  border-left:3pt solid #E7E1E4 !important;
}

body.cnl-reading-view #paper .doc-p.h2 *{
  color:#5C3A52 !important;
  background:transparent !important;
}

body.cnl-reading-view #paper .doc-p.h3{
  background:#E8EFF8 !important;
  color:#294C7B !important;
  border-left:2.25pt solid #E8EFF8 !important;
}

body.cnl-reading-view #paper .doc-p.h3 *{
  color:#294C7B !important;
  background:transparent !important;
}

body.cnl-reading-view #paper .doc-p.h4{
  background:transparent !important;
  color:#5C3A52 !important;
  border-top:0 !important;
  border-right:0 !important;
  border-left:0 !important;
  border-bottom:1.5pt solid #5C3A52 !important;
}

/* ROUNDED SHADED HEADINGS */
body.cnl-reading-view #paper .doc-p.h1,
body.cnl-reading-view #paper .doc-p.h2,
body.cnl-reading-view #paper .doc-p.h3{
  border-radius:7px !important;
  overflow:hidden !important;
  padding-top:0.22em !important;
  padding-bottom:0.22em !important;
  padding-left:0.18em !important;
  padding-right:0.18em !important;
  background-clip:padding-box !important;
}

/* =========================
   BOLD SIDE STYLES
   ========================= */

body.cnl-reading-view #paper .doc-p.boldside1{
  color:#5C3A52 !important;
  background:transparent !important;
  border-top:0 !important;
  border-right:0 !important;
  border-left:0 !important;
  border-bottom:1pt solid #E7E1E4 !important;
}

body.cnl-reading-view #paper .doc-p.boldside1 *{
  color:#5C3A52 !important;
}

body.cnl-reading-view #paper .doc-p.boldside2{
  color:#5C3A52 !important;
  background:transparent !important;
  border:0 !important;
}

body.cnl-reading-view #paper .doc-p.boldside2 *{
  color:#5C3A52 !important;
}

body.cnl-reading-view #paper .doc-p.boldside3{
  color:#294C7B !important;
  background:transparent !important;
  border:0 !important;
}

body.cnl-reading-view #paper .doc-p.boldside3 *{
  color:#294C7B !important;
}

/* =========================
   CHARACTER EMPHASIS
   ========================= */

body.cnl-reading-view #paper [data-word-character-style="Emphasis"],
body.cnl-reading-view #paper [data-word-character-style="emphasis"]{
  color:#6F3D5D !important;
}

body.cnl-reading-view #paper [data-word-character-style="SubtleEmphasis"],
body.cnl-reading-view #paper [data-word-character-style="Subtle Emphasis"],
body.cnl-reading-view #paper [data-word-character-style="subtleemphasis"],
body.cnl-reading-view #paper [data-auto-subtle-emphasis="true"]{
  color:#28467C !important;
}

/* =========================
   SPACING
   ========================= */

body.cnl-reading-view #paper .doc-block{
  margin:0 !important;
}

body.cnl-reading-view #paper .doc-block.h1{
  padding-top:0.90em !important;
  padding-bottom:0.75em !important;
}

body.cnl-reading-view #paper .doc-block.h2,
body.cnl-reading-view #paper .doc-block.h3{
  padding-top:1.20em !important;
  padding-bottom:0.75em !important;
}

body.cnl-reading-view #paper .doc-block.h4{
  padding-top:1.05em !important;
  padding-bottom:0.55em !important;
}

body.cnl-reading-view #paper .doc-block.boldside1{
  padding-top:0.75em !important;
  padding-bottom:0.90em !important;
}

body.cnl-reading-view #paper .doc-block.boldside2{
  padding-top:0.70em !important;
  padding-bottom:0.50em !important;
}

body.cnl-reading-view #paper .doc-block.boldside3{
  padding-top:0.60em !important;
  padding-bottom:0.40em !important;
}

/* BODY PARAGRAPH */
body.cnl-reading-view #paper
.doc-block:not(.h1):not(.h2):not(.h3):not(.h4)
:not(.boldside1):not(.boldside2):not(.boldside3)
:not(:has(.doc-list)){
  padding-top:0 !important;
  padding-bottom:0.34em !important;
}

/* REMOVE IMPORTED MARGINS */
body.cnl-reading-view #paper .doc-root p,
body.cnl-reading-view #paper .doc-p,
body.cnl-reading-view #paper .doc-list{
  margin-top:0 !important;
  margin-bottom:0 !important;
}

/* REMOVE EMPTY IMPORTED PARAGRAPHS */
body.cnl-reading-view #paper .doc-p:empty,
body.cnl-reading-view #paper .doc-p:has(> br:only-child),
body.cnl-reading-view #paper .doc-p:has(> span:only-child:empty),
body.cnl-reading-view #paper .doc-block:has(> .doc-p:empty),
body.cnl-reading-view #paper .doc-block:has(> .doc-p > br:only-child),
body.cnl-reading-view #paper .doc-block:has(> .doc-p > span:only-child:empty){
  display:none !important;
  margin:0 !important;
  padding:0 !important;
  height:0 !important;
  min-height:0 !important;
}

/* =========================
   LEFT START POSITIONS
   ========================= */

/* Body / H4 / Bold Side start at 38 px from white page edge */
body.cnl-reading-view #paper
.doc-root > .doc-block:not(.h1):not(.h2):not(.h3):not(:has(.doc-list)),
body.cnl-reading-view #paper .doc-block.h4,
body.cnl-reading-view #paper .doc-block.boldside1,
body.cnl-reading-view #paper .doc-block.boldside2,
body.cnl-reading-view #paper .doc-block.boldside3{
  padding-left:8px !important;
  box-sizing:border-box !important;
}

/* Lists control their own indentation */
body.cnl-reading-view #paper .doc-block:has(.doc-list){
  padding-left:0 !important;
}

/* =========================
   BULLET POSITIONS
   ========================= */

/* Positions are from the white page edge, so #paper's own 30 px of left padding is
   already taken off every number below. The marker sits at --list-indent and the
   text at --list-indent + --marker-col + --marker-gap, so the gap is held at 5 px
   throughout and the column takes whatever the step needs.

   L1's marker lands on 38 px, which is exactly where body text, H4 and the three
   bold sides already start - the bullets are flush with the prose above them. */

/* L1: marker 38 px, text 53 px */
body.cnl-reading-view #paper .doc-list[data-list-level="0"]{
  --list-indent:8px !important;
  --marker-col:10px !important;
  --marker-gap:5px !important;
  padding-left:8px !important;
}

/* L2: marker 55 px, text 70 px. padding-left is restated because a copied
   phone rule was setting it to 10px and ignoring --list-indent, which put
   the hollow Level-2 ring on the same column as Level 1. */
body.cnl-reading-view #paper .doc-list[data-list-level="1"]{
  --list-indent:25px !important;
  --marker-col:10px !important;
  --marker-gap:5px !important;
  padding-left:25px !important;
}

/* L3: marker 72 px, text 85 px. Its marker-to-text step is 13 px where L1 and L2
   are 15 px, and the column absorbs the difference rather than the gap. Only the
   sum of the two decides where the text starts, and a numbered marker wider than
   its column overflows into the gap before it can reach that text, so the split
   itself is not load-bearing - it just keeps this level's column at the 8 px it
   already had. */
body.cnl-reading-view #paper .doc-list[data-list-level="2"]{
  --list-indent:42px !important;
  --marker-col:8px !important;
  --marker-gap:5px !important;
  padding-left:42px !important;
}

/* BULLET SPACING */
body.cnl-reading-view #paper
.doc-block:has(.doc-list[data-list-level="0"]){
  padding-top:0 !important;
  padding-bottom:0.30em !important;
}

body.cnl-reading-view #paper
.doc-block:has(.doc-list[data-list-level="1"]){
  padding-top:0 !important;
  padding-bottom:0.22em !important;
}

body.cnl-reading-view #paper
.doc-block:has(.doc-list[data-list-level="2"]){
  padding-top:0 !important;
  padding-bottom:0 !important;
}

/* =========================
   BULLET MARKERS
   ========================= */

/* L1 + L2 same 5 px size */
body.cnl-reading-view #paper
.doc-list[data-list-level="0"] .list-marker.is-bullet::before,
body.cnl-reading-view #paper
.doc-list[data-list-level="1"] .list-marker.is-bullet::before{
  width:5px !important;
  height:5px !important;
  flex:0 0 5px !important;
  box-sizing:border-box !important;
}

/* L1 filled navy — same as H3 / navy heading color */
body.cnl-reading-view #paper
.doc-list[data-list-level="0"] .list-marker{
  color:#294C7B !important;
}

body.cnl-reading-view #paper
.doc-list[data-list-level="0"] .list-marker.is-bullet::before{
  border-radius:50% !important;
  background:currentColor !important;
  border:0 !important;
}

/* L2 hollow */
body.cnl-reading-view #paper
.doc-list[data-list-level="1"] .list-marker.is-bullet::before{
  border-radius:50% !important;
  background:transparent !important;
  border:1.2px solid currentColor !important;
}

/* L3 square */
body.cnl-reading-view #paper
.doc-list[data-list-level="2"] .list-marker.is-bullet::before{
  width:5px !important;
  height:5px !important;
  flex:0 0 5px !important;
  border-radius:0 !important;
  background:currentColor !important;
}

/* VERTICAL CENTERING */
body.cnl-reading-view #paper .doc-list .list-marker{
  height:1.55em !important;
  min-height:1.55em !important;
  line-height:1.55 !important;
  display:flex !important;
  align-items:center !important;
  justify-content:flex-start !important;
  align-self:start !important;
}

/* =========================
   TABLES
   ========================= */

body.cnl-reading-view #paper .doc-root table{
  width:auto !important;
  max-width:100% !important;
  min-width:0 !important;
  table-layout:auto !important;
  margin-top:0.75em !important;
  margin-bottom:0.75em !important;
  margin-left:auto !important;
  margin-right:auto !important;
  box-sizing:border-box !important;

  border:1px solid #ADADAD !important;
  border-color:#ADADAD !important;
  border-radius:8px !important;
  border-collapse:separate !important;
  border-spacing:0 !important;
  overflow:hidden !important;
  background:#FFFFFF !important;
}

/* TABLE TYPOGRAPHY */
body.cnl-reading-view #paper table,
body.cnl-reading-view #paper table *,
body.cnl-reading-view #paper table th,
body.cnl-reading-view #paper table td,
body.cnl-reading-view #paper table p,
body.cnl-reading-view #paper table span,
body.cnl-reading-view #paper table .doc-p,
body.cnl-reading-view #paper table .list-content,
body.cnl-reading-view #paper table [style*="font-size"]{
  font-family:"Averia Serif Libre",serif !important;
  font-size:9.5pt !important;
  line-height:1.2 !important;
}

/* TABLE CELLS */
body.cnl-reading-view #paper .doc-root table th,
body.cnl-reading-view #paper .doc-root table td{
  width:auto !important;
  min-width:0 !important;
  max-width:none !important;
  padding:6px 7px !important;
  box-sizing:border-box !important;

  border:0 !important;
  border-right:1px solid #ADADAD !important;
  border-bottom:1px solid #ADADAD !important;

  white-space:normal !important;
  overflow-wrap:anywhere !important;
  word-break:normal !important;
}

/* TABLE OUTER EDGE CLEANUP */
body.cnl-reading-view #paper table tr > *:last-child{
  border-right:0 !important;
}

body.cnl-reading-view #paper table tr:last-child > *{
  border-bottom:0 !important;
}

/* TABLE CORNERS */
body.cnl-reading-view #paper table tr:first-child > *:first-child{
  border-top-left-radius:7px !important;
}

body.cnl-reading-view #paper table tr:first-child > *:last-child{
  border-top-right-radius:7px !important;
}

body.cnl-reading-view #paper table tr:last-child > *:first-child{
  border-bottom-left-radius:7px !important;
}

body.cnl-reading-view #paper table tr:last-child > *:last-child{
  border-bottom-right-radius:7px !important;
}

/* IGNORE DOCX WIDTHS */
body.cnl-reading-view #paper .doc-root table col,
body.cnl-reading-view #paper .doc-root table colgroup col{
  width:auto !important;
  min-width:0 !important;
  max-width:none !important;
}

/* =========================
   DOCX-AWARE TABLE HEADER
   ========================= */

/* HEADER OFF */
body.cnl-reading-view #paper
.doc-root table[data-cnl-has-header="false"] tr:first-child > th,
body.cnl-reading-view #paper
.doc-root table[data-cnl-has-header="false"] tr:first-child > td{
  background:#FFFFFF !important;
  color:#000000 !important;
  font-weight:inherit !important;
}

body.cnl-reading-view #paper
.doc-root table[data-cnl-has-header="false"] tr:first-child > th *,
body.cnl-reading-view #paper
.doc-root table[data-cnl-has-header="false"] tr:first-child > td *{
  background:transparent !important;
  color:#000000 !important;
}

/* HEADER-OFF BANDING */
body.cnl-reading-view #paper
.doc-root table[data-cnl-has-header="false"] tr:nth-child(odd) > th,
body.cnl-reading-view #paper
.doc-root table[data-cnl-has-header="false"] tr:nth-child(odd) > td{
  background:#FFFFFF !important;
  color:#000000 !important;
}

body.cnl-reading-view #paper
.doc-root table[data-cnl-has-header="false"] tr:nth-child(even) > th,
body.cnl-reading-view #paper
.doc-root table[data-cnl-has-header="false"] tr:nth-child(even) > td{
  background:#E7E1E4 !important;
  color:#000000 !important;
}

/* HEADER ON */
body.cnl-reading-view #paper
.doc-root table[data-cnl-has-header="true"] tr:first-child > th,
body.cnl-reading-view #paper
.doc-root table[data-cnl-has-header="true"] tr:first-child > td{
  background:#6F3D5D !important;
  color:#FFFFFF !important;
  font-weight:700 !important;
}

body.cnl-reading-view #paper
.doc-root table[data-cnl-has-header="true"] tr:first-child > th *,
body.cnl-reading-view #paper
.doc-root table[data-cnl-has-header="true"] tr:first-child > td *{
  background:transparent !important;
  color:#FFFFFF !important;
}
"""


# The font axis. Written after the spec, and each selector carries one more class
# than the rule it overrides, so it wins on specificity and on source order.
FONT_RULES = """
/* ===== FONT CHOICE =====
   One choice for the reader, remembered across launches.

   Both options are stated even though the spec already defaults to Inter, so the two
   are symmetric and a future edit to the spec cannot silently drop one of them.
   Tables are deliberately left out - TABLE_FIXES_CSS pins them to Averia Serif
   Libre at 9pt whatever the body face is. */
body.cnl-reading-view.cnl-view-relaxed.cnl-font-inter #paper,
body.cnl-reading-view.cnl-view-relaxed.cnl-font-inter #paper .doc-root{
  font-family:Inter,system-ui,-apple-system,"Segoe UI",sans-serif !important;
}
body.cnl-reading-view.cnl-view-relaxed.cnl-font-averia #paper,
body.cnl-reading-view.cnl-view-relaxed.cnl-font-averia #paper .doc-root{
  font-family:"Averia Serif Libre",serif !important;
}
"""


# Two things the spec's own table rules cannot do, kept out of RELAXED_SPEC so that
# block still diffs byte-for-byte against what was supplied.
#
# 1. "All table text" never reaches the table's own size inside a boldside paragraph.
#    Scoped, the spec's `#paper table .doc-p` is (1,3,2), while its own
#    `.doc-p.boldside3` is (1,4,1) and matches the same paragraph, so a boldside line
#    in a cell renders at 10.5pt rather than the 9pt asked for below. Naming
#    `.doc-root` as well lifts the rule to (1,4,2), which outranks everything in the
#    spec and everything the app has. The runs inside the paragraph need no rule of
#    their own: the spec already gives them `font-size:inherit !important`, so they
#    follow the corrected paragraph, and the plain inline `font-size` the app writes on
#    them is beaten by `table *` because a stylesheet `!important` outranks a normal
#    inline.
#
# 2. The spec's spacing is not what was asked for. Relaxed tables should sit and pad
#    a particular way: `margin:0.20em auto 0.15em` around the table and `6px` on all
#    four sides of every cell, where the spec says `0.75em` and `6px 7px`. The spec
#    block stays verbatim, so both numbers are overridden here instead - and so is the
#    spec's own 9.5pt / 1.2, which the second rule below replaces with 9pt / 1.25.
#
#    The cell override wins on source order alone, and it is worth being precise about
#    that because the selectors look as though specificity settles it. _scope_to_view
#    rewrites the spec's scope to this one as well, so the spec's `6px 7px` rule and
#    this `6px` rule have character-for-character identical selectors -
#    `body.cnl-reading-view.cnl-view-relaxed #paper .doc-root table td`, both
#    `!important`, both (1,3,3). The later sheet wins; reordering TABLE_FIXES_CSS
#    before RELAXED_SPEC would silently bring `6px 7px` back. That regression is now
#    1px of horizontal padding and nothing else, so it would not be visible on the
#    page - the order of the two sheets is load-bearing in a way a glance cannot
#    check.
#
#    The table margin is the ordinary case: equal specificity, later in the served
#    stylesheet, which is how the tight-pair rules already win.
#
#    The border declarations ride along in the same cell rule. This revision of the
#    spec draws the inside grid itself, so they now restate what it already says;
#    they are kept so that one rule decides a cell's whole box.
#    `:last-of-type` for the row because a <colgroup> is every table's first child,
#    the same reason as :data:`_ROW_SELECTOR_FIXES`.
TABLE_FIXES_CSS = """
/* ===== TABLE TEXT SIZE AND INSIDE GRID ===== */
/* 0.20em above, 0.15em below, still centred. The em is the table's own, not the
   body's: cnlApplyReaderType skips `table` and everything under it, so no inline
   font-size is ever written here and 1em is the 9pt below at every text setting.
   That also puts this margin outside --cnl-para-scale, which rewrites padding on
   .doc-block rules and a table is not one - the same limit the 0.65em it replaces
   had. */
body.cnl-reading-view.cnl-view-relaxed #paper .doc-root table{
  margin:0.20em auto 0.15em !important;
}

body.cnl-reading-view.cnl-view-relaxed #paper .doc-root table,
body.cnl-reading-view.cnl-view-relaxed #paper .doc-root table *,
body.cnl-reading-view.cnl-view-relaxed #paper .doc-root table .doc-p{
  font-family:"Averia Serif Libre",serif !important;
  font-size:9pt !important;
  line-height:1.25 !important;
}

body.cnl-reading-view.cnl-view-relaxed #paper .doc-root table th,
body.cnl-reading-view.cnl-view-relaxed #paper .doc-root table td{
  padding:6px !important;
  border-right:1px solid #ADADAD !important;
  border-bottom:1px solid #ADADAD !important;
}
body.cnl-reading-view.cnl-view-relaxed #paper .doc-root table th:last-child,
body.cnl-reading-view.cnl-view-relaxed #paper .doc-root table td:last-child{
  border-right:0 !important;
}
body.cnl-reading-view.cnl-view-relaxed #paper .doc-root table tr:last-of-type > th,
body.cnl-reading-view.cnl-view-relaxed #paper .doc-root table tr:last-of-type > td{
  border-bottom:0 !important;
}
"""


# Conditional tightening, asked for after the spec was written: when a boldside
# block follows an H1/H2 or a higher boldside, and when two blocks of the *same*
# level follow each other, the gap between them is a fixed 12px instead of the sum
# of the two blocks' own paddings. Each rule subtracts the predecessor's
# padding-bottom from that gap, so the total stays 12px if the spec's numbers are
# edited later, and the gap itself is one custom property.
#
# A class is therefore keyed to a predecessor's padding-bottom, not to one
# particular pair, and levels that share a padding-bottom share a class: h1-h3 all
# sit on 0.75em, h4 sits on 0.55em, and boldside1 is 0.90em. Only boldside3's 0.40em is used
# by the same-level pairs alone, so its rule was added when they were.
#
# The classes come from save_js.py rather than from an adjacent-sibling selector
# because the spec hides blank imported paragraphs with display:none, and a hidden
# block is still a sibling - so `h1 + .boldside1` would stop matching in exactly the
# notes that leave a blank line under a heading.
#
# Both halves of every rule carry `--cnl-para-scale`, and they have to move together.
# These pairs are the commonest spacing in the library - boldside runs outnumber
# repeated headings by hundreds to single digits - so a paragraph-spacing control that
# skipped them would look as though it did nothing. Scaling the gap alone would leave
# the subtraction taking an unscaled 0.75em off a scaled predecessor, which is a
# different total at every step; scaling the subtraction alone would pin these pairs
# at 12px while everything around them grew.
#
# The one spacing this deliberately does not reach is a table's own `margin:0.20em
# auto 0.15em` in :data:`TABLE_FIXES_CSS`. Those numbers were commissioned as an
# absolute, and :func:`_apply_para_scale` cannot see them, because a table is not a
# `.doc-block`.
TIGHT_PAIR_CSS = """
/* ===== CONDITIONAL SPACING ===== */
body.cnl-reading-view.cnl-view-relaxed #paper{
  --cnl-tight-gap:calc(12px * var(--cnl-para-scale,1));
}

/* after H1 / H2 / H3, whose padding-bottom is 0.75em */
body.cnl-reading-view.cnl-view-relaxed #paper .doc-block.cnl-tight-after-heading{
  padding-top:calc(var(--cnl-tight-gap) - 0.75em * var(--cnl-para-scale,1)) !important;
}

/* after H4, whose padding-bottom is 0.55em */
body.cnl-reading-view.cnl-view-relaxed #paper .doc-block.cnl-tight-after-bs1{
  padding-top:calc(var(--cnl-tight-gap) - 0.55em * var(--cnl-para-scale,1)) !important;
}

/* after BoldSide 1, whose padding-bottom is 0.90em */
body.cnl-reading-view.cnl-view-relaxed #paper .doc-block.cnl-tight-after-bs1b{
  padding-top:calc(var(--cnl-tight-gap) - 0.90em * var(--cnl-para-scale,1)) !important;
}

/* after BoldSide 2, whose padding-bottom is 0.50em */
body.cnl-reading-view.cnl-view-relaxed #paper .doc-block.cnl-tight-after-bs2{
  padding-top:calc(var(--cnl-tight-gap) - 0.50em * var(--cnl-para-scale,1)) !important;
}

/* after BoldSide 3, whose padding-bottom is 0.40em */
body.cnl-reading-view.cnl-view-relaxed #paper .doc-block.cnl-tight-after-bs3{
  padding-top:calc(var(--cnl-tight-gap) - 0.40em * var(--cnl-para-scale,1)) !important;
}
"""


_assert_blank_selectors(RELAXED_SPEC)

VIEW_MODES_CSS = (
    '<style id="cnl-view-modes">\n'
    + _apply_para_scale(_scope_to_view(RELAXED_SPEC))
    + TABLE_FIXES_CSS
    + TIGHT_PAIR_CSS
    + FONT_RULES
    + "</style>\n"
)
