"""Generic, ATS-agnostic form scanning, shared by every automation module.

Rather than hardcoding each ATS's wrapper class names (which are
undocumented, unversioned, and change without notice), this walks the live
DOM in-page: every visible input/textarea/select is paired with its label
by the normal HTML association rules (label[for], a wrapping <label>, or
the nearest label-ish ancestor), and radio/checkbox inputs are grouped by
`name` so a "Yes/No" question is detected as one field, not two.

Every matched control gets a unique `data-jobagent-*` marker attribute
stamped onto it, and the DetectedField.selector returned to Python is
built from that marker -- never from label text. This matters: label text
is free-form (can contain quotes, unicode, newlines) and using it directly
in a CSS/text selector is both fragile and, if ever combined with
unsanitized input, a selector-injection risk. Marker-based selection sidesteps
that class of bug entirely.
"""
from .base import DetectedField

_SCAN_JS = """
() => {
  function visible(el) {
    if (!el) return false;
    // File inputs are routinely display:none behind a styled "Upload"
    // button (Greenhouse and Lever both do this) -- check this BEFORE the
    // display/visibility check below, not after, or every hidden-but-real
    // resume upload field gets silently dropped.
    if ((el.type || '').toLowerCase() === 'file') return true;
    const style = window.getComputedStyle(el);
    if (style.display === 'none' || style.visibility === 'hidden') return false;
    const rect = el.getBoundingClientRect();
    return rect.width > 0 && rect.height > 0;
  }

  // Finds the nearest preceding sibling (walking up through ancestors,
  // not down into unrelated descendant subtrees) that has real text and
  // doesn't itself contain another form control. This is deliberately
  // NOT a "search this ancestor's whole subtree for any <label>"
  // approach -- on a real page with many fields, that grabs the first
  // <label> anywhere under a shared container, which is very often a
  // completely different field's label. `skipTexts` lets the group-label
  // search exclude text that belongs to one of the group's own options
  // (e.g. a "Yes"/"No" radio option's own label) so it doesn't mistake an
  // option label for the question itself.
  function nearestPrecedingText(startEl, skipTexts) {
    let node = startEl;
    for (let depth = 0; depth < 4 && node && node.parentElement; depth++) {
      let sib = node.previousElementSibling;
      while (sib) {
        if (!sib.querySelector('input, textarea, select')) {
          const text = (sib.innerText || '').trim();
          if (text && !(skipTexts && skipTexts.has(text))) return text;
        }
        sib = sib.previousElementSibling;
      }
      node = node.parentElement;
    }
    return '';
  }

  function labelFor(el) {
    if (el.id) {
      const l = document.querySelector('label[for="' + CSS.escape(el.id) + '"]');
      if (l && l.innerText.trim()) return l.innerText.trim();
    }
    const wrapping = el.closest('label');
    if (wrapping && wrapping.innerText.trim()) return wrapping.innerText.trim();
    const nearby = nearestPrecedingText(el);
    if (nearby) return nearby;
    return (el.getAttribute('aria-label') || el.getAttribute('placeholder') || '').trim();
  }

  function groupLabel(groupEls) {
    const first = groupEls[0];
    const fieldset = first.closest('fieldset');
    if (fieldset) {
      const legend = fieldset.querySelector('legend');
      if (legend && legend.innerText.trim()) return legend.innerText.trim();
    }
    // Each option (e.g. the "Yes" in a Yes/No pair) usually has its own
    // per-option label via label[for] -- exclude those so the search
    // below finds the actual question text, not one option's label.
    const optionTexts = new Set(groupEls.map(g => labelFor(g)).filter(Boolean));
    // A lone checkbox's own label IS the full statement (e.g. "I agree to
    // the Terms of Service") -- there's no separate question label to go
    // looking for, and searching further risks landing on unrelated
    // preceding text (a page heading, etc.).
    if (groupEls.length === 1) return [...optionTexts][0] || '';
    const nearby = nearestPrecedingText(first, optionTexts);
    if (nearby) return nearby;
    return [...optionTexts][0] || '';
  }

  const results = [];
  let idx = 0;
  const handledGroups = new Set();

  const controls = Array.from(document.querySelectorAll('input, textarea, select')).filter(visible);

  for (const el of controls) {
    const type = (el.type || '').toLowerCase();
    if (['hidden', 'submit', 'button', 'reset', 'image'].includes(type)) continue;

    if (type === 'radio' || type === 'checkbox') {
      const groupKey = el.name || ('__nogroup__' + idx);
      if (handledGroups.has(groupKey)) continue;
      handledGroups.add(groupKey);
      const groupEls = el.name
        ? Array.from(document.querySelectorAll('input[name="' + CSS.escape(el.name) + '"]'))
        : [el];
      const marker = 'jg' + (idx++);
      groupEls.forEach(g => g.setAttribute('data-jobagent-group', marker));
      results.push({
        label: groupLabel(groupEls) || ('Unlabeled ' + type + ' group'),
        kind: type === 'radio' ? 'radio_group' : 'checkbox_group',
        required: groupEls.some(g => g.required),
        options: groupEls.map(g => labelFor(g)).filter(Boolean),
        selector: '[data-jobagent-group="' + marker + '"]',
      });
      continue;
    }

    const marker = 'jf' + (idx++);
    el.setAttribute('data-jobagent-id', marker);
    const tag = el.tagName.toLowerCase();
    let kind = 'text';
    let options = [];
    if (tag === 'textarea') kind = 'textarea';
    else if (tag === 'select') {
      kind = 'select';
      options = Array.from(el.options).map(o => o.textContent.trim()).filter(Boolean);
    } else if (type === 'file') {
      kind = 'file';
    }
    results.push({
      label: labelFor(el) || ('Unlabeled field ' + marker),
      kind,
      required: !!el.required,
      options,
      selector: '[data-jobagent-id="' + marker + '"]',
    });
  }

  return results;
}
"""


async def scan_fields(page) -> list[DetectedField]:
    """Scans the currently-loaded page/step and returns every field it
    found, with selectors already stamped onto the live DOM. Call this
    once per page load -- markers don't survive navigation."""
    raw = await page.evaluate(_SCAN_JS)
    return [
        DetectedField(
            label=r["label"],
            kind=r["kind"],
            required=r["required"],
            options=r.get("options", []),
            selector=r["selector"],
        )
        for r in raw
    ]


async def fill_field(page, field: DetectedField, value: str) -> None:
    """Fills one previously-scanned field. Raises on radio/checkbox
    groups on purpose -- callers should never reach this for those kinds
    (see DetectedField's docstring); the assertion here is a deliberate
    tripwire in case a future refactor forgets to filter them out."""
    if field.kind in ("radio_group", "checkbox_group"):
        raise ValueError(
            f"Refusing to auto-fill radio/checkbox group '{field.label}' -- "
            "these are always left for manual review."
        )
    loc = page.locator(field.selector)
    if field.kind == "file":
        await loc.set_input_files(value)
    elif field.kind == "select":
        await loc.select_option(label=value)
    else:
        await loc.first.fill(value)
