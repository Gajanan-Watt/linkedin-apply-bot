import re
import time
from playwright.sync_api import Page

from src.handlers.base import ApplyHandler
from src.ai_answerer import get_answer, save_qa
from src.filter import is_relevant_job


class EasyApplyHandler(ApplyHandler):
    """Handles LinkedIn Easy Apply (the in-page modal flow)."""

    def can_handle(self, page: Page, job: dict) -> bool:
        return (
            page.locator("a[aria-label='Easy Apply to this job']").count() > 0
            or page.locator("a", has_text="Easy Apply").count() > 0
        )

    def apply(self, page: Page, job: dict, profile: dict, prefs: dict | None = None) -> tuple[bool, str]:
        print(f"[easy_apply] Opening: {job['title']} at {job['company']}")
        try:
            page.goto(job["url"], timeout=60000)
            time.sleep(5)

            job_description = self._extract_job_description(page)
            job_context = {
                "title": job["title"],
                "company": job["company"],
                "description": job_description,
                "location": job.get("location", "India"),
            }
            print(f"[filter] Title: '{job['title']}' | Description: {len(job_description)} chars")

            if prefs:
                relevant, reason = is_relevant_job(job, job_description, prefs)
                if not relevant:
                    print(f"[filter] SKIP — {reason}")
                    return False, f"skipped: {reason}"
                print(f"[filter] PASS — {reason}")

            print(f"[easy_apply] Applying to: {job['title']} at {job['company']}")
            print(f"[debug] Current URL: {page.url}")

            easy_apply = page.locator("a[aria-label='Easy Apply to this job']")
            if easy_apply.count() == 0:
                easy_apply = page.locator("a", has_text="Easy Apply").first
            try:
                easy_apply.wait_for(state="visible", timeout=10000)
                box = easy_apply.bounding_box()
                if box:
                    page.mouse.move(box['x'] + box['width'] / 2 - 30, box['y'] + 10, steps=8)
                    time.sleep(0.3)
                easy_apply.click(delay=150)
                print("[easy_apply] Easy Apply clicked.")
            except Exception as e:
                print(f"[easy_apply] Easy Apply button not found: {e}")
                return False, "no Easy Apply button"

            page.mouse.move(640, 400, steps=5)
            time.sleep(2)

            # Detect LinkedIn daily limit dialog
            try:
                limit_text = page.evaluate("""
                    () => {
                        const checks = [
                            document.querySelector('#interop-outlet')?.shadowRoot,
                            document,
                        ];
                        for (const root of checks) {
                            if (!root) continue;
                            const text = (root.body?.innerText || root.innerText || '').toLowerCase();
                            if (
                                text.includes("daily limit") ||
                                text.includes("you've reached") ||
                                text.includes("application limit") ||
                                text.includes("too many applications") ||
                                text.includes("reached your limit")
                            ) return text.slice(0, 200);
                        }
                        return '';
                    }
                """)
                if limit_text:
                    print(f"[easy_apply] LinkedIn daily limit detected: {limit_text[:120]}")
                    return False, "daily_limit_reached"
            except Exception:
                pass

            modal, modal_frame = self._detect_modal(page)

            if modal is None and modal_frame is None:
                print("[easy_apply] Modal not detected.")
                return False, "modal did not open"

            def modal_locator(selector):
                if modal_frame:
                    return modal_frame.locator(selector)
                return modal.locator(selector)

            return self._step_through_form(page, modal, modal_frame, modal_locator, job, profile, job_context)

        except Exception as e:
            print(f"[easy_apply] Error: {e}")
            try:
                dismiss = page.query_selector("button[aria-label='Dismiss']")
                if dismiss:
                    dismiss.click()
            except Exception:
                pass
            return False, str(e)[:120]

    # ── Modal detection ───────────────────────────────────────────────────────

    def _detect_modal(self, page: Page):
        dom_info = page.evaluate("""
            () => {
                const o = document.querySelector('#interop-outlet');
                if (!o) return { found: false };
                const shadow = o.shadowRoot;
                const iframe = o.querySelector('iframe');
                return {
                    found: true,
                    hasShadow: !!shadow,
                    shadowBtnCount: shadow ? shadow.querySelectorAll('button').length : 0,
                    hasIframe: !!iframe,
                    iframeSrc: iframe ? (iframe.src || iframe.srcdoc || 'no-src') : null,
                    childCount: o.childElementCount,
                    innerHTML: o.innerHTML.slice(0, 400),
                };
            }
        """)
        print(f"[debug] #interop-outlet: {dom_info}")
        all_frames = [(f.url[:80], f.name) for f in page.frames if f != page.main_frame]
        print(f"[debug] Non-main frames: {all_frames}")

        modal = modal_frame = None

        if dom_info.get('hasShadow'):
            btn_count = page.locator("#interop-outlet button").count()
            print(f"[debug] Shadow DOM buttons via Playwright: {btn_count}")
            if btn_count > 0:
                modal = page.locator("#interop-outlet")
                print("[easy_apply] Using shadow DOM modal.")

        if modal is None and dom_info.get('hasIframe'):
            try:
                fl = page.frame_locator("#interop-outlet iframe").first
                fl.locator("button").first.wait_for(state="visible", timeout=5000)
                modal = fl
                print("[easy_apply] Using iframe modal (frame_locator).")
            except Exception:
                pass

        if modal is None:
            for frame in page.frames:
                if frame == page.main_frame:
                    continue
                try:
                    if frame.locator("button").count() > 0:
                        modal_frame = frame
                        print(f"[easy_apply] Using frame: {frame.url[:60]}")
                        break
                except Exception:
                    pass

        return modal, modal_frame

    # ── Form stepping ─────────────────────────────────────────────────────────

    def _step_through_form(self, page, modal, modal_frame, modal_locator, job, profile, job_context):
        prev_snapshot = None
        stuck_count = 0

        for step in range(10):
            target = modal_frame if modal_frame else modal
            self._fill_form_page(target, profile, job_context)
            time.sleep(1)

            try:
                modal_text = page.evaluate("""
                    () => {
                        const shadow = document.querySelector('#interop-outlet')?.shadowRoot;
                        return shadow ? (shadow.innerText || '').trim().slice(0, 500) : '';
                    }
                """)
                print(f"[debug] Step {step} modal:\n{modal_text}")
            except Exception:
                print(f"[debug] Step {step}: modal gone — stopping.")
                break

            try:
                snapshot = str(page.evaluate("""
                    () => {
                        const s = document.querySelector('#interop-outlet')?.shadowRoot;
                        if (!s) return '';
                        const title = (s.querySelector('h1,h2,h3,[class*="title"]')?.innerText || '').trim().slice(0, 100);
                        const values = Array.from(s.querySelectorAll('input,select,textarea'))
                            .filter(el => el.type !== 'hidden')
                            .map(el => el.value || '');
                        return title + '|' + values.join(',');
                    }
                """))
            except Exception:
                snapshot = ""

            has_errors = bool(self._check_validation_errors(page))
            if not has_errors and snapshot and snapshot == prev_snapshot:
                stuck_count += 1
                if stuck_count >= 2:
                    print(f"[easy_apply] Form stuck for {stuck_count} steps — stopping.")
                    break
            else:
                stuck_count = 0
            prev_snapshot = snapshot

            # Uncheck "Follow company" before submitting
            try:
                page.evaluate(r"""
                    () => {
                        const sh = document.querySelector('#interop-outlet')?.shadowRoot;
                        if (!sh) return;
                        sh.querySelectorAll('input[type="checkbox"]').forEach(cb => {
                            const label = sh.querySelector('label[for="' + cb.id + '"]');
                            const text = (label?.innerText || cb.getAttribute('aria-label') || '').toLowerCase();
                            if (text.includes('follow') && cb.checked) cb.click();
                        });
                    }
                """)
            except Exception:
                pass

            # Submit
            submit_btn = modal_locator("button:has-text('Submit application')")
            if submit_btn.count() > 0:
                print("[easy_apply] Found Submit button — clicking...")
                try:
                    submit_btn.first.click(timeout=5000)
                except Exception:
                    pass
                page.evaluate("""
                    () => {
                        const s = document.querySelector('#interop-outlet')?.shadowRoot;
                        if (!s) return;
                        const btn = Array.from(s.querySelectorAll('button'))
                            .find(b => (b.innerText || '').toLowerCase().includes('submit'));
                        if (btn) btn.click();
                    }
                """)
                time.sleep(4)
                modal_still_open = page.evaluate("""
                    () => {
                        const s = document.querySelector('#interop-outlet')?.shadowRoot;
                        return s ? s.querySelectorAll('button').length > 2 : false;
                    }
                """)
                page_shows_applied = (
                    page.locator("text=Applied").count() > 0
                    or page.locator("[aria-label*='Applied']").count() > 0
                )
                if not modal_still_open or page_shows_applied:
                    print(f"[easy_apply] Submitted: {job['title']} at {job['company']}")
                    try:
                        not_now = page.locator("button:has-text('Not now')")
                        if not_now.count() > 0:
                            not_now.first.click(timeout=3000)
                            # Wait for LinkedIn's SPA navigation to settle so Playwright's
                            # background nav task completes before context.close() is called.
                            try:
                                page.wait_for_load_state("networkidle", timeout=4000)
                            except Exception:
                                pass
                            print("[easy_apply] Dismissed post-apply popup.")
                    except Exception:
                        pass
                    return True, "applied"
                else:
                    errors = self._check_validation_errors(page)
                    print(f"[easy_apply] Submit clicked but modal still open. Errors: {errors or 'none detected'}")
                    if errors:
                        self._fix_validation_errors(page, profile, job_context)

            # Next / Review / Continue
            clicked_next = False
            for label in ["Next", "Review", "Continue"]:
                candidate = modal_locator(f"button:has-text('{label}')")
                if candidate.count() > 0:
                    print(f"[easy_apply] Clicking '{label}'...")
                    candidate.first.click(delay=150)
                    time.sleep(2)
                    clicked_next = True
                    errors = self._check_validation_errors(page)
                    if errors:
                        print(f"[easy_apply] Validation errors: {errors}")
                        fixed = self._fix_validation_errors(page, profile, job_context)
                        if fixed:
                            time.sleep(1)
                            try:
                                candidate.first.click(delay=150)
                                time.sleep(2)
                                print(f"[easy_apply] Retried '{label}' after auto-fix.")
                            except Exception:
                                pass
                    break

            if not clicked_next:
                print(f"[easy_apply] No next/submit button at step {step} — stopping.")
                break

        return False, "submit button not reached"

    # ── Form filling ──────────────────────────────────────────────────────────

    def _fill_form_page(self, modal, profile: dict, job_context: dict):
        """Fill all fields on the current step inside the Easy Apply shadow DOM."""
        fields = modal.page.evaluate("""
            () => {
                const shadow = document.querySelector('#interop-outlet')?.shadowRoot;
                if (!shadow) return [];
                return Array.from(shadow.querySelectorAll('input, select, textarea'))
                    .filter(el => el.type !== 'hidden' && el.type !== 'file' && el.type !== 'submit')
                    .map(el => {
                        let label = el.getAttribute('aria-label') || el.getAttribute('placeholder') || '';
                        if (!label && el.id) {
                            const lEl = shadow.querySelector('label[for="' + el.id + '"]');
                            if (lEl) label = lEl.innerText.trim();
                        }
                        if (!label) {
                            let p = el.parentElement;
                            for (let i = 0; i < 6 && p; i++) {
                                const l = p.querySelector('label, legend');
                                if (l && l.innerText.trim()) { label = l.innerText.trim(); break; }
                                p = p.parentElement;
                            }
                        }
                        return {
                            tag: el.tagName,
                            type: el.getAttribute('type') || el.tagName.toLowerCase(),
                            id: el.id || null,
                            name: el.getAttribute('name') || null,
                            ariaLabel: el.getAttribute('aria-label') || null,
                            placeholder: el.getAttribute('placeholder') || null,
                            label: label,
                            value: el.value,
                            required: el.required,
                            options: el.tagName === 'SELECT'
                                ? Array.from(el.options).map(o => o.text.trim()).filter(Boolean)
                                : [],
                        };
                    });
            }
        """)
        print(f"[form] Shadow fields: {[(f['type'], f['label'], f['value'][:20] if f['value'] else '') for f in fields]}")

        for field in fields:
            fid         = field.get('id')
            fname       = field.get('name')
            aria_label  = field.get('ariaLabel')
            placeholder = field.get('placeholder')
            label = (field.get('label') or '').strip()
            ftype = field.get('type', '')
            value = field.get('value', '')
            opts  = field.get('options', [])

            if value.strip():
                if field['tag'] == 'SELECT' and opts:
                    real_opts = [o for o in opts if not any(p in o.lower() for p in ('select an', 'choose', 'please select'))]
                    if any(value.lower() in o.lower() for o in real_opts):
                        continue
                else:
                    continue

            if fid:
                el = modal.locator(f'[id="{fid}"]')
            elif fname:
                el = modal.locator(f'[name="{fname}"]')
            elif aria_label:
                el = modal.locator(f'[aria-label="{aria_label}"]')
            elif placeholder:
                el = modal.locator(f'[placeholder="{placeholder}"]')
            else:
                continue

            if el.count() == 0:
                continue

            try:
                if ftype == 'select' or field['tag'] == 'SELECT':
                    if opts:
                        real_opts = [o for o in opts if not any(p in o.lower() for p in ('select an', 'choose', 'please select'))]
                        if not real_opts:
                            real_opts = opts
                        answer = get_answer(f"{label}. Options: {', '.join(real_opts)}", profile, job_context)
                        best = next((o for o in real_opts if answer.lower() in o.lower()), real_opts[0])
                        try:
                            el.first.select_option(label=best)
                        except Exception:
                            modal.page.evaluate("""
                                ({fid, fname, bestLower}) => {
                                    const sh = document.querySelector('#interop-outlet')?.shadowRoot || document;
                                    const sel = sh.querySelector('[id="' + fid + '"]') || sh.querySelector('[name="' + fname + '"]');
                                    if (!sel) return;
                                    const opt = Array.from(sel.options).find(o => o.text.trim().toLowerCase().includes(bestLower));
                                    if (opt) {
                                        sel.value = opt.value;
                                        sel.dispatchEvent(new Event('change', {bubbles: true}));
                                        sel.dispatchEvent(new Event('input', {bubbles: true}));
                                    }
                                }
                            """, {"fid": fid or '', "fname": fname or '', "bestLower": best.lower()})
                        time.sleep(0.3)

                elif ftype in ('radio', 'checkbox'):
                    pass  # handled per-fieldset below

                else:
                    answer = get_answer(label or ftype, profile, job_context)
                    el.first.fill(answer)
                    time.sleep(0.3)
                    if any(kw in label.lower() for kw in ('city', 'location', 'zip', 'where are you', 'current location')):
                        self._select_typeahead(modal, el)

            except Exception as e:
                print(f"[form] Field fill error ({label}): {e}")

        # Radio / checkbox groups via fieldset
        fieldset_data = modal.page.evaluate("""
            () => {
                const shadow = document.querySelector('#interop-outlet')?.shadowRoot;
                if (!shadow) return [];
                return Array.from(shadow.querySelectorAll('fieldset')).map(fs => {
                    const legend = fs.querySelector('legend');
                    const question = legend ? legend.innerText.trim() : '';
                    const options = Array.from(fs.querySelectorAll('label')).map(l => l.innerText.trim());
                    const inputs  = Array.from(fs.querySelectorAll('input[type=radio],input[type=checkbox]'))
                        .map(i => ({ id: i.id, name: i.getAttribute('name'), value: i.value, checked: i.checked }));
                    return { question, options, inputs };
                });
            }
        """)

        for fs in fieldset_data:
            question = fs.get('question', '')
            options  = fs.get('options', [])
            inputs   = fs.get('inputs', [])
            if not options or not inputs:
                continue
            if any(i.get('checked') for i in inputs):
                continue
            try:
                answer = get_answer(f"{question}. Options: {', '.join(options)}", profile, job_context)
                for idx, opt in enumerate(options):
                    if answer.lower() in opt.lower() and idx < len(inputs):
                        inp_id   = inputs[idx].get('id')
                        inp_name = inputs[idx].get('name')
                        inp_val  = inputs[idx].get('value', '')
                        clicked  = False
                        if inp_id:
                            lbl = modal.locator(f'label[for="{inp_id}"]')
                            if lbl.count() > 0:
                                lbl.first.click(timeout=5000)
                                clicked = True
                        if not clicked:
                            modal.page.evaluate("""
                                ({inp_id, inp_name, inp_val}) => {
                                    const s = document.querySelector('#interop-outlet')?.shadowRoot;
                                    if (!s) return;
                                    const el = s.querySelector('[id="' + inp_id + '"]') ||
                                               s.querySelector('[name="' + inp_name + '"][value="' + inp_val + '"]');
                                    if (el) el.click();
                                }
                            """, {"inp_id": inp_id or '', "inp_name": inp_name or '', "inp_val": inp_val or ''})
                        time.sleep(0.3)
                        break
            except Exception as e:
                print(f"[form] Fieldset error ({question}): {e}")

    def _select_typeahead(self, modal, el):
        try:
            suggestion = modal.locator('[role="option"]').first
            suggestion.wait_for(state="visible", timeout=3000)
            suggestion.click()
            time.sleep(0.3)
            print("[form] Typeahead: selected first suggestion.")
            return
        except Exception:
            pass
        try:
            el.first.press("ArrowDown")
            time.sleep(0.5)
            el.first.press("Enter")
            time.sleep(0.3)
            print("[form] Typeahead: used ArrowDown+Enter fallback.")
        except Exception:
            pass

    # ── Validation ────────────────────────────────────────────────────────────

    def _get_errored_fields(self, page: Page) -> list:
        try:
            return page.evaluate(r"""
                () => {
                    const sh = document.querySelector('#interop-outlet')?.shadowRoot || document;
                    const results = [];
                    sh.querySelectorAll('input, select, textarea').forEach(el => {
                        if (el.type === 'hidden') return;
                        let errorMsg = '';
                        const descIds = (el.getAttribute('aria-describedby') || el.getAttribute('aria-errormessage') || '').split(' ');
                        for (const id of descIds) {
                            if (!id) continue;
                            const errEl = sh.querySelector('#' + id);
                            if (errEl && errEl.innerText.trim()) { errorMsg = errEl.innerText.trim(); break; }
                        }
                        if (!errorMsg) {
                            let p = el.parentElement;
                            for (let i = 0; i < 6 && p; i++) {
                                const errEl = p.querySelector(
                                    '[class*="error"],[class*="invalid"],.artdeco-inline-feedback--error,' +
                                    '[data-test-form-element-error]'
                                );
                                if (errEl && errEl.innerText.trim()) { errorMsg = errEl.innerText.trim(); break; }
                                p = p.parentElement;
                            }
                        }
                        if (!errorMsg) return;
                        let label = el.getAttribute('aria-label') || '';
                        if (!label && el.id) {
                            const lbl = sh.querySelector('label[for="' + el.id + '"]');
                            if (lbl) label = lbl.innerText.trim();
                        }
                        label = label.replace(/[\r\n]+/g, ' ').replace(/\s*(required|optional)\s*$/i, '').trim();
                        results.push({ id: el.id || '', name: el.getAttribute('name') || '', label, value: el.value || '', errorMsg });
                    });
                    return results;
                }
            """)
        except Exception:
            return []

    def _check_validation_errors(self, page: Page) -> list[str]:
        return list({f['errorMsg'] for f in self._get_errored_fields(page) if f.get('errorMsg')})

    def _fix_radio_groups(self, page: Page, profile: dict, job_context: dict):
        """Re-run fieldset click logic for any radio groups that have validation errors."""
        fieldsets_with_errors = page.evaluate(r"""
            () => {
                const sh = document.querySelector('#interop-outlet')?.shadowRoot || document;
                const result = [];
                sh.querySelectorAll('fieldset').forEach(fs => {
                    let hasError = false;
                    fs.querySelectorAll('input').forEach(inp => {
                        const descIds = (inp.getAttribute('aria-describedby') || inp.getAttribute('aria-errormessage') || '').split(' ');
                        for (const id of descIds) {
                            if (!id) continue;
                            const errEl = sh.querySelector('#' + id);
                            if (errEl && errEl.innerText.trim()) { hasError = true; break; }
                        }
                        if (!hasError) {
                            let p = inp.parentElement;
                            for (let i = 0; i < 6 && p && p !== fs; i++) {
                                const errEl = p.querySelector('[class*="error"],[class*="invalid"],.artdeco-inline-feedback--error,[data-test-form-element-error]');
                                if (errEl && errEl.innerText.trim()) { hasError = true; break; }
                                p = p.parentElement;
                            }
                        }
                    });
                    if (!hasError) return;
                    const legend = fs.querySelector('legend');
                    const question = legend ? legend.innerText.trim() : '';
                    const options = Array.from(fs.querySelectorAll('label')).map(l => l.innerText.trim());
                    const inputs = Array.from(fs.querySelectorAll('input[type=radio],input[type=checkbox]'))
                        .map(i => ({ id: i.id, name: i.getAttribute('name'), value: i.value, checked: i.checked }));
                    result.push({ question, options, inputs });
                });
                return result;
            }
        """)
        modal = page.locator("#interop-outlet")
        for fs in fieldsets_with_errors:
            question = fs.get('question', '')
            options  = fs.get('options', [])
            inputs   = fs.get('inputs', [])
            if not options or not inputs:
                continue
            try:
                answer = get_answer(f"{question}. Options: {', '.join(options)}", profile, job_context)
                for idx, opt in enumerate(options):
                    if answer.lower() in opt.lower() and idx < len(inputs):
                        inp_id  = inputs[idx].get('id')
                        inp_name = inputs[idx].get('name')
                        inp_val  = inputs[idx].get('value', '')
                        clicked  = False
                        if inp_id:
                            lbl = modal.locator(f'label[for="{inp_id}"]')
                            if lbl.count() > 0:
                                lbl.first.click(timeout=5000)
                                clicked = True
                        if not clicked:
                            page.evaluate("""
                                ({inp_id, inp_name, inp_val}) => {
                                    const s = document.querySelector('#interop-outlet')?.shadowRoot;
                                    if (!s) return;
                                    const el = s.querySelector('[id="' + inp_id + '"]') ||
                                               s.querySelector('[name="' + inp_name + '"][value="' + inp_val + '"]');
                                    if (el) el.click();
                                }
                            """, {"inp_id": inp_id or '', "inp_name": inp_name or '', "inp_val": inp_val or ''})
                        time.sleep(0.3)
                        print(f"[form] Fixed radio group '{question}' → '{opt}'")
                        break
            except Exception as e:
                print(f"[form] Radio group fix error ({question}): {e}")

    def _fix_validation_errors(self, page: Page, profile: dict, job_context: dict) -> bool:
        errored = self._get_errored_fields(page)
        if not errored:
            return False

        # Re-run proper fieldset click logic for radio groups with errors
        self._fix_radio_groups(page, profile, job_context)

        fixed_any = False
        for field in errored:
            fid   = field.get('id', '')
            fname = field.get('name', '')
            label = field.get('label', '')
            value = field.get('value', '')
            error = field.get('errorMsg', '').lower()

            print(f"[form] Auto-fixing '{label}': value='{value}' | error='{error}'")
            new_value = None

            if 'decimal' in error or ('number' in error and 'years' not in error):
                numeric = re.sub(r'[^\d.]', '', value)
                new_value = numeric if numeric else re.sub(r'[^\d.]', '', get_answer(label, profile, job_context))
            elif 'url' in error or 'link' in error:
                candidate = value if value else get_answer(label, profile, job_context)
                new_value = candidate if candidate.startswith('http') else 'https://' + candidate
            elif any(k in error for k in ('required', 'selection', 'please select', 'make a selection')):
                new_value = get_answer(label, profile, job_context)
            elif 'valid' in error or 'invalid' in error:
                new_value = get_answer(label, profile, job_context)

            if not new_value or new_value == value:
                print(f"[form] No fix found for '{label}' (error: {error})")
                continue

            selector = f'[id="{fid}"]' if fid else (f'[name="{fname}"]' if fname else None)
            if not selector:
                continue
            try:
                modal = page.locator("#interop-outlet")
                el = modal.locator(selector)
                if el.count() == 0:
                    continue

                # Detect element type to use the correct interaction
                el_type = page.evaluate("""
                    ({fid, fname}) => {
                        const sh = document.querySelector('#interop-outlet')?.shadowRoot || document;
                        const el = (fid ? sh.querySelector('[id="' + fid + '"]') : null)
                                || (fname ? sh.querySelector('[name="' + fname + '"]') : null);
                        return el ? (el.type || el.tagName.toLowerCase()) : '';
                    }
                """, {"fid": fid, "fname": fname})

                if el_type in ('radio', 'checkbox'):
                    # Handled above by _fix_radio_groups — skip individual radio fill
                    continue
                elif el_type in ('select-one', 'select-multiple'):
                    try:
                        el.first.select_option(label=new_value)
                    except Exception:
                        page.evaluate("""
                            ({fid, fname, valLower}) => {
                                const sh = document.querySelector('#interop-outlet')?.shadowRoot || document;
                                const sel = (fid ? sh.querySelector('[id="' + fid + '"]') : null)
                                        || (fname ? sh.querySelector('[name="' + fname + '"]') : null);
                                if (!sel) return;
                                const opt = Array.from(sel.options).find(o => o.text.trim().toLowerCase().includes(valLower));
                                if (opt) {
                                    sel.value = opt.value;
                                    sel.dispatchEvent(new Event('change', {bubbles: true}));
                                    sel.dispatchEvent(new Event('input', {bubbles: true}));
                                }
                            }
                        """, {"fid": fid, "fname": fname, "valLower": new_value.lower()})
                    time.sleep(0.3)
                    print(f"[form] Fixed '{label}': '{value}' → '{new_value}'")
                    save_qa(label, new_value)
                    fixed_any = True
                else:
                    el.first.fill(new_value)
                    time.sleep(0.3)
                    print(f"[form] Fixed '{label}': '{value}' → '{new_value}'")
                    save_qa(label, new_value)
                    fixed_any = True
            except Exception as e:
                print(f"[form] Could not fix '{label}': {e}")

        return fixed_any

    # ── Description extraction ────────────────────────────────────────────────

    def _extract_job_description(self, page: Page) -> str:
        selectors = [
            "#job-details",
            ".jobs-description__content",
            ".jobs-description-content__text",
            ".jobs-box__html-content",
            ".job-view-layout",
            ".jobs-description",
            "[class*='job-details']",
            "[class*='description']",
            "article",
        ]
        for selector in selectors:
            try:
                el = page.query_selector(selector)
                if el:
                    text = el.inner_text().strip()
                    if len(text) > 100:
                        return text[:3000]
            except Exception:
                continue
        try:
            text = page.evaluate("""
                () => {
                    const main = document.querySelector('main') || document.querySelector('[role="main"]');
                    return main ? main.innerText.trim() : '';
                }
            """)
            if len(text) > 100:
                return text[:3000]
        except Exception:
            pass
        return ""
