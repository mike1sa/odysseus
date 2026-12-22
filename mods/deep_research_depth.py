#!/usr/bin/env python3
"""Idempotent depth patch for Odysseus deep research.

Root causes fixed here (see reports/deep-research-quality-fix.md):
  1. Chat-triggered research was hard-capped at 2 rounds / 120 s
     (src/tools/research.py + routes/research/research_routes.py).
  2. The stop gate let the LLM end a broad run after 2-3 rounds with ~10
     findings and one official source; synthesis then only saw the last 10
     findings (synthesis_window=10), so extra evidence never reached the report.
  3. The pinned SearXNG engine set (google,brave,duckduckgo) returns only
     cloaked brave URLs on this box, which are filtered, so the request fell
     back to "all engines" and landed on bing's generic entity pages. Now a
     working engine set is tried before dropping the pin.
  4. Browser reads are unavailable in this deployment yet were still offered
     as actions and used as fallback, doubling fetch work for nothing.
  5. A loose "what is" check disabled dictionary filtering on any question,
     and the category classifier could apply a how-to template to a survey
     question.

Run inside the container:
  docker cp deep_research_depth.py odysseus-odysseus-1:/tmp/drd.py
  docker exec odysseus-odysseus-1 python3 /tmp/drd.py
Safe to run repeatedly; backups written as <file>.bak-depth once.
"""
import json
import os
import shutil
import sys

EDITS = []

# ------------------------------------------------------------ deep_research.py
P = "/app/src/deep_research.py"

# a) more URLs extracted per query, bigger synthesis window
EDITS.append((P,
    "        max_urls_per_round: int = 3,\n",
    "        max_urls_per_round: int = 5,\n",
    "max_urls_per_round: int = 5"))

EDITS.append((P,
    "        synthesis_window: int = 10,\n",
    "        synthesis_window: int = 40,\n",
    "synthesis_window: int = 40"))

# b) more planned actions per round (queries + fetches)
EDITS.append((P,
    "        max_actions = 4 if round_num == 1 else 3\n",
    "        max_actions = 6 if round_num == 1 else 5\n",
    "max_actions = 6 if round_num == 1"))

# c) evidence floor used by the stop gate
EDITS.append((P,
    "        self.min_rounds = min_rounds\n        self.max_empty_rounds = max_empty_rounds\n",
    "        self.min_rounds = min_rounds\n"
    "        # Absolute evidence floor checked before the LLM is asked whether\n"
    "        # to stop. A weak local model calls a readable report \"complete\"\n"
    "        # after two rounds; this makes the report earn that verdict.\n"
    "        self.min_useful_findings = max(6, min(15, self.max_rounds * 2))\n"
    "        self.max_empty_rounds = max_empty_rounds\n",
    "min_useful_findings = max(6, min(15"))

# d) depth gate replaces the trivially-passing 2-finding check
OLD_GATE = '''    def _needs_more_evidence_before_stop(self, round_num: int) -> str:
        """General depth gate before asking the LLM if research is complete."""
        if round_num >= self.max_rounds:
            return ""
        coverage = self._source_coverage()
        useful = int(coverage.get("useful_findings") or 0)
        analyzed = int(coverage.get("sources_analyzed") or 0)
        primary = int(coverage.get("primary_or_official") or 0)
        best = int(coverage.get("best_source_score") or 0)
        if useful < 2:
            return "fewer than two useful findings"
        if analyzed < 2:
            return "fewer than two analyzed sources"
        if primary == 0 and useful < 4:
            return "no primary or official source yet"
        if best < 55 and useful < 4:
            return "source quality still weak"
        return ""
'''
NEW_GATE = '''    def _needs_more_evidence_before_stop(self, round_num: int) -> str:
        """General depth gate before asking the LLM if research is complete.

        The old gate passed as soon as two pages had been read, so a broad
        question stopped at round 2 with ~10 findings and one official source.
        Require a minimum number of rounds plus a real evidence floor; only
        then is the LLM's opinion about completeness worth asking for.
        """
        if round_num >= self.max_rounds:
            return ""
        if round_num < self.min_rounds:
            return f"minimum depth of {self.min_rounds} rounds not reached"
        coverage = self._source_coverage()
        useful = int(coverage.get("useful_findings") or 0)
        analyzed = int(coverage.get("sources_analyzed") or 0)
        primary = int(coverage.get("primary_or_official") or 0)
        best = int(coverage.get("best_source_score") or 0)
        if useful < self.min_useful_findings:
            return (f"only {useful} useful findings so far "
                    f"(target {self.min_useful_findings})")
        if analyzed < self.min_useful_findings + 4:
            return f"only {analyzed} sources analyzed so far"
        if primary < 2:
            return "fewer than two primary/official sources"
        if best < 60:
            return "no strong (>=60/100) source yet"
        return ""
'''
EDITS.append((P, OLD_GATE, NEW_GATE, "General depth gate before asking the LLM"))

# e) STOP_PROMPT: explicit NO conditions, min depth in prompt
OLD_STOP = '''**Rounds completed:** {round_num} of {max_rounds}

Based on the report so far, do we have enough information to answer the question \\
comprehensively?  Consider:
- Are the key aspects of the question addressed?
- Are there obvious gaps or unanswered sub-questions?
- Is the evidence sufficient and from multiple sources?
- Does the evidence include primary/official sources where they should exist?

If rounds completed is well below the target, prefer continuing unless the \\
report is already exhaustive.

Reply with ONLY "YES" or "NO" followed by a brief one-sentence reason.
Example: "YES — The report covers all major aspects with evidence from multiple sources."
Example: "NO — We still lack information about the economic impact."
'''
NEW_STOP = '''**Rounds completed:** {round_num} of {max_rounds} (minimum useful depth: {min_rounds})

Do we have enough information to answer the question comprehensively AND is the \\
evidence actually there — not merely a well-written report?

Answer "NO" if ANY of these is true:
- fewer than {min_rounds} rounds have been completed
- fewer than {min_useful_findings} useful findings have been extracted
- fewer than two independent primary/official sources are represented
- the structured coverage JSON still lists an unresolved gap
- a major sub-question from the research plan is unanswered
- the report is padded with general background instead of specific evidence

Only answer "YES" when the report is genuinely exhaustive for a reader who \\
needs specifics, numbers, and named primary sources.

Reply with ONLY "YES" or "NO" followed by a brief one-sentence reason.
Example: "YES — The report covers all major aspects with evidence from multiple sources."
Example: "NO — We still lack information about the economic impact."
'''
EDITS.append((P, OLD_STOP, NEW_STOP, "minimum useful depth: {min_rounds}"))

# f) pass the new placeholders into the stop prompt
EDITS.append((P,
    '''            round_num=round_num,
            max_rounds=self.max_rounds,
        )

        try:
            response = await self._llm(
                [{"role": "user", "content": prompt}],
                temperature=0.1,
                max_tokens=128,
            )''',
    '''            round_num=round_num,
            max_rounds=self.max_rounds,
            min_rounds=self.min_rounds,
            min_useful_findings=self.min_useful_findings,
        )

        try:
            response = await self._llm(
                [{"role": "user", "content": prompt}],
                temperature=0.1,
                max_tokens=128,
            )''',
    "min_useful_findings=self.min_useful_findings,"))

# g) definition intent only for short dictionary-style questions
EDITS.append((P,
    '''        definition_question = bool(re.search(
            r"\\b(?:define|definition|meaning|mean|what is)\\b",
            str(question or "").lower(),
        ))''',
    '''        # "what is" inside a multi-clause research question is not a
        # dictionary lookup. Treating it as one let dictionary.com pages past
        # the filter below and burn extraction slots on them.
        _q_text = re.sub(r"\\s+", " ", str(question or "").lower()).strip()
        definition_question = (
            len(_q_text.split()) <= 12
            and bool(re.search(r"\\b(?:define|definition|meaning|mean|what is)\\b", _q_text))
        )''',
    "_q_text = re.sub"))

# h) longer fetch timeout: 10 s timed out on ordinary news sites
EDITS.append((P,
    "            page = await navigator.fetch(url, timeout=10)\n",
    "            page = await navigator.fetch(url, timeout=20)\n",
    "navigator.fetch(url, timeout=20)"))

# i) browser fallback off unless explicitly enabled
EDITS.append((P,
    "            enabled = bool(get_setting(\"research_browser_fallback\", True))\n"
    "        except Exception:\n            enabled = True\n"
    "        if not enabled:\n            return None\n",
    "            enabled = bool(get_setting(\"research_browser_fallback\", False))\n"
    "        except Exception:\n            enabled = False\n"
    "        if not enabled:\n            return None\n",
    "research_browser_fallback\", False"))

# j) do not spend planner slots on browser actions when the browser is off
EDITS.append((P,
    '''            if tool == "private_browser":
                if original_action in {"", "read", "open", "snapshot", "screenshot"}:
                    tool = "browser_read"
                else:
                    _reject(tool, args, f"unsupported private_browser action: {original_action}")
                    continue''',
    '''            if tool == "private_browser":
                if original_action in {"", "read", "open", "snapshot", "screenshot"}:
                    tool = "browser_read"
                else:
                    _reject(tool, args, f"unsupported private_browser action: {original_action}")
                    continue
            if tool.startswith("browser") and not self._browser_available():
                # The browser producer is unavailable in headless deployments;
                # accepting these actions burned a slot every round on a
                # guaranteed failure ("cannot guarantee stable binding").
                _reject(tool, args, "browser unavailable")
                continue''',
    "browser unavailable"))

# k) browser availability helper + tab-URL rejection
EDITS.append((P,
    '''    async def _browser_fallback(self, url: str, title: str, page) -> Optional[object]:''',
    '''    def _browser_available(self) -> bool:
        """True only when the research browser fallback is enabled AND usable."""
        cached = getattr(self, "_browser_ok", None)
        if cached is not None:
            return cached
        try:
            from src.settings import get_setting
            enabled = bool(get_setting("research_browser_fallback", False))
        except Exception:
            enabled = False
        self._browser_ok = enabled
        return enabled

    async def _browser_fallback(self, url: str, title: str, page) -> Optional[object]:''',
    "def _browser_available(self)"))

# --------------------------------------------------------- research_utils.py
P = "/app/src/research_utils.py"
EDITS.append((P,
    '''    "does not contain",
    "not relevant to",
    "no relevant information",''',
    '''    "does not contain",
    "not relevant to",
    "no relevant information",
    # Weak local models often extract a page and then state this plainly; the
    # finding used to count as "useful" and inflate the stop gate.
    "does not answer the research goal",
    "does not answer the question",
    "does not address the research",
    "no substantive information",''',
    "does not answer the research goal"))

# ------------------------------------------------------------ research_handler.py
P = "/app/src/research_handler.py"
EDITS.append((P,
    '''                # Adaptive stop: for a fast local model the LLM's _should_stop
                # is the real terminator. Pinning min_rounds to max_rounds - 2
                # made any high round cap impossible to finish inside max_time.
                min_rounds=max(2, min(max_rounds, 3)),''',
    '''                # Depth floor: broad questions must gather for several rounds
                # before the LLM is asked whether to stop. The old floor of 3
                # (with a 2-finding gate) is why Cuba runs ended at round 2.
                min_rounds=max(3, min(max_rounds, 6)),
                max_urls_per_round=_bounded_int(
                    get_setting("research_urls_per_round", 5),
                    default=5, minimum=1, maximum=10,
                ),
                # Synthesis must see the full evidence set, not just the last
                # 10 findings, or later rounds never reach the report.
                synthesis_window=_bounded_int(
                    get_setting("research_synthesis_window", 40),
                    default=40, minimum=10, maximum=80,
                ),''',
    "research_synthesis_window"))

# ------------------------------------------------------- research_routes.py
P = "/app/routes/research/research_routes.py"
EDITS.append((P,
    '''        if body.origin_chat_id and 'max_rounds' not in body.model_fields_set:
            effective_max_rounds = 2
''',
    '''        # Chat-started jobs used to be forced to 2 rounds here even when the
        # caller asked for Auto. That produced shallow reports; the auto cap
        # (research_auto_rounds) is the real default now.
''',
    "Chat-started jobs used to be forced to 2 rounds"))

# ------------------------------------------------------------ src/tools/research.py
P = "/app/src/tools/research.py"
EDITS.append((P,
    '''    if chat_session_id:
        # The dispatcher supplies the origin, never model-authored arguments.
        payload.update(origin_chat_id=chat_session_id, max_rounds=2, max_time=120)''',
    '''    if chat_session_id:
        # The dispatcher supplies the origin, never model-authored arguments.
        # Do not pin rounds/time here: chat research used to be hard-capped at
        # 2 rounds / 120 s, which made every chat-initiated report shallow.
        # The route applies research_auto_rounds / research_max_time_seconds.
        payload.update(origin_chat_id=chat_session_id)''',
    "Do not pin rounds/time here"))

# --------------------------------------------------------------- tool_schemas.py
P = "/app/src/tool_schemas.py"
EDITS.append((P,
    "Chat defaults to a quick two-round pass; set max_rounds explicitly for deeper work. Returns a progress link.",
    "Chat jobs use the configured auto depth (research_auto_rounds, default 20); pass max_rounds to override. Returns a progress link.",
    "configured auto depth"))

# ---------------------------------------------------------------- settings.py
P = "/app/src/settings.py"
EDITS.append((P,
    '''    # Round cap applied when the UI is set to "Auto" (0).
    "research_auto_rounds": 20,
''',
    '''    # Round cap applied when the UI is set to "Auto" (0).
    "research_auto_rounds": 20,
    # URLs extracted per search query per round (x queries = per-round budget).
    "research_urls_per_round": 5,
    # Findings visible to each synthesis pass; must cover the whole run or
    # later evidence never makes it into the report.
    "research_synthesis_window": 40,
    # Private-browser fallback. Unavailable in headless/local-launch
    # deployments; leaving it on wasted a round slot per attempt.
    "research_browser_fallback": False,
''',
    "research_synthesis_window"))

# Raise soft/hard research time caps so a 20-round Auto run can finish.
EDITS.append((P,
    """    "research_run_timeout_seconds": 1800,
    # Soft per-run budget checked between rounds (the panel default).
    "research_max_time_seconds": 900,""",
    """    "research_run_timeout_seconds": 2400,
    # Soft per-run budget checked between rounds (the panel default).
    # 20 rounds at ~87s/round needs ~1740s; hard cap raised above it.
    "research_max_time_seconds": 1700,""",
    "20 rounds at ~87s/round needs"))

# ------------------------------------------------------------------ providers.py
P = "/app/services/search/providers.py"
EDITS.append((P,
    '''_GENERAL_ENGINES = os.environ.get("SEARXNG_GENERAL_ENGINES", "google,brave,duckduckgo")''',
    '''_GENERAL_ENGINES = os.environ.get("SEARXNG_GENERAL_ENGINES", "google,brave,duckduckgo")
# Engines that still return real (fetchable) URLs from this network. Used when
# the pinned general set is blocked: google 403s, duckduckgo CAPTCHAs, and
# brave returns cloaked http:///go/v1/... links that the URL filter drops.
# Falling straight through to "all engines" used to land on bing's generic
# entity pages for every Cuba query.
_FALLBACK_ENGINES = os.environ.get("SEARXNG_FALLBACK_ENGINES", "yandex,mwmbl")''',
    "_FALLBACK_ENGINES"))

EDITS.append((P,
    '''        if not parsed and active_params.get("engines"):
            fallback = dict(active_params)
            fallback.pop("engines", None)
            logger.info(
                "SearXNG pinned engines returned 0 results for %r; retrying default engines",
                query,
            )
            parsed, data = _run(fallback)''',
    '''        if not parsed and active_params.get("engines"):
            # Try a known-working pinned set before giving up on the pin.
            # Dropping "engines" queries every configured engine, and on this
            # instance bing answers with generic entity pages that are useless
            # for the actual query (all Cuba queries -> same 10 country pages).
            fallback = dict(active_params)
            fallback["engines"] = _FALLBACK_ENGINES
            logger.info(
                "SearXNG pinned engines returned 0 results for %r; retrying fallback engines %s",
                query, _FALLBACK_ENGINES,
            )
            parsed, data = _run(fallback)
        if not parsed and active_params.get("engines"):
            fallback = dict(active_params)
            fallback.pop("engines", None)
            logger.info(
                "SearXNG pinned engines returned 0 results for %r; retrying default engines",
                query,
            )
            parsed, data = _run(fallback)''',
    "retrying fallback engines"))

# ---------------------------------------------------- category misclassification
P = "/app/src/deep_research.py"
EDITS.append((P,
    '''_PRODUCT_NOUNS = (''',
    '''# Words that justify a specialised report structure. The classifier LLM used
# to be trusted blindly; it labelled a Cuba healthcare survey "howto", which
# prepended a "Quick Guide" step list to an explanatory report.
_CATEGORY_SIGNALS = {
    "product": ("buy", "purchase", "price", "pricing", "best ", "top ", "recommend",
                "where to get", "shopping"),
    "comparison": ("compare", "comparison", "versus", " vs ", "difference",
                   "better", "alternative", "pros and cons"),
    "howto": ("how to", "how do i", "how can i", "step by step", "step-by-step",
              "tutorial", "walk me through", "instructions", "setup", "set up",
              "install", "configure", "guide to "),
    "factcheck": ("fact check", "fact-check", "true", "false", "debunk", "claim",
                  "verify", "really", "hoax", "myth"),
}


def _category_signal(question: str, label: str) -> bool:
    text = " " + re.sub(r"\\s+", " ", str(question or "").lower()) + " "
    return any(term in text for term in _CATEGORY_SIGNALS.get(label, ()))


_PRODUCT_NOUNS = (''',
    "_CATEGORY_SIGNALS"))

EDITS.append((P,
    '''            if first in CATEGORY_PROMPTS:
                return first
            # Weak local models often wrap the label in preamble ("the category
            # is product") — scan the whole reply for any known category word
            # before giving up (which would default to the generic format).
            for c in CATEGORY_PROMPTS:
                if c in cat:
                    return c
            return None''',
    '''            if first in CATEGORY_PROMPTS:
                return first if _category_signal(question, first) else None
            # Weak local models often wrap the label in preamble ("the category
            # is product") — scan the whole reply for any known category word
            # before giving up (which would default to the generic format).
            for c in CATEGORY_PROMPTS:
                if c in cat:
                    return c if _category_signal(question, c) else None
            return None''',
    "_category_signal(question, first)"))



# ---------------------------------------------------------------- stop verdict fix
P = "/app/src/deep_research.py"
EDITS.append((P,
    """            response = await self._llm(
                [{"role": "user", "content": prompt}],
                temperature=0.1,
                max_tokens=128,
            )""",
    """            response = await self._llm(
                [{"role": "user", "content": prompt}],
                temperature=0.1,
                max_tokens=64,
                # Thinking on + 128 tokens meant the reasoning block ate the
                # whole budget and the verdict came back empty every round, so
                # the loop only ever ended on max_time.
                thinking_mode="off",
            )""",
    "max_tokens=64,"))

EDITS.append((P,
    """            clean = strip_thinking(response).strip()""",
    """            clean = strip_thinking(response).strip()
            if not clean:
                logger.info(
                    "Stop decision (round %s): empty reply, using saturation fallback",
                    round_num,
                )
                return self._saturated_stop(round_num)""",
    "using saturation fallback"))

EDITS.append((P,
    """    async def _should_stop(self, question: str, report: str,""",
    '''    def _saturated_stop(self, round_num: int) -> bool:
        """Fallback verdict when the model returns nothing.

        Empty used to mean "keep going" until the wall-clock cap. If the last
        two rounds each added almost no new findings, the topic is saturated
        and another round will not help.
        """
        recent = list(getattr(self, "_round_new_findings", []))[-2:]
        if len(recent) < 2:
            return False
        floor = max(1, self.min_useful_findings // 8)
        return all(n <= floor for n in recent)

    async def _should_stop(self, question: str, report: str,''',
    "floor = max(1, self.min_useful_findings // 8)"))

EDITS.append((P,
    """                consecutive_empty_rounds = 0
                logger.info(f"Round {round_num}: extracted {len(round_findings)} findings")""",
    """                consecutive_empty_rounds = 0
                self._round_new_findings.append(len(round_findings))
                logger.info(f"Round {round_num}: extracted {len(round_findings)} findings")""",
    "_round_new_findings.append"))

EDITS.append((P,
    """        self.findings: List[Dict] = []""",
    """        self.findings: List[Dict] = []
        self._round_new_findings: List[int] = []""",
    "_round_new_findings: List[int]"))

# --------------------------------------------------- topically gate every page
EDITS.append((P,
    """        if (getattr(self, "simple_research_mode", False)
                and not self._topic_relevant(question, page_topic_text)
                and page.retrieval != "browser"):""",
    """        if (not self._topic_relevant(question, page_topic_text)
                and page.retrieval != "browser"):""",
    "if (not self._topic_relevant(question, page_topic_text)"))

EDITS.append((P,
    """        if (getattr(self, "simple_research_mode", False)
                and not self._topic_relevant(question, page_topic_text)):""",
    """        if not self._topic_relevant(question, page_topic_text):""",
    "if not self._topic_relevant(question, page_topic_text):"))

# ------------------------------------------- primary wording needs host/path/title
P = "/app/src/research_navigator.py"
OLD_ASSESS = '''    elif any(token in text for token in ("official", "documentation", "docs", "release notes", "press release")):
        kind, score, reason = "primary", 78, "primary-source wording"
'''
NEW_ASSESS = '''    elif any(token in (host + path) for token in (
            "docs.", "/docs", "documentation", "release-notes", "press-release")) \
            or any(token in str(title or "").lower() for token in ("official", "press release")):
        # Only host/path/title evidence counts. Matching prose in the summary
        # labelled arbitrary pages (nintendo.com, linkedin.com) "primary 78",
        # which satisfied the stop gate's primary-source requirement.
        kind, score, reason = "primary", 70, "primary-source wording"
'''
EDITS.append((P, OLD_ASSESS, NEW_ASSESS, "Only host/path/title evidence counts"))


# --------------------------------------------- cheap stop verdict (no full report)
P = "/app/src/deep_research.py"
EDITS.append((P,
    """        prompt = STOP_PROMPT.format(
            question=question,
            report=report,""",
    """        # The full evolving report can be 40-50k chars; sending it to a slow
        # local model for a one-word verdict took ~70s and often returned an
        # empty string (reasoning ate the small token budget). The verdict only
        # needs the shape of the report plus the structured coverage below.
        prompt = STOP_PROMPT.format(
            question=question,
            report=(report or "")[:6000],""",
    "The verdict only"))

EDITS.append((P,
    """                temperature=0.1,
                max_tokens=64,""",
    """                temperature=0.1,
                max_tokens=64,
                timeout=45,""",
    "timeout=45,"))


# ------------------------------------- deterministic saturation before LLM verdict
P = "/app/src/deep_research.py"
EDITS.append((P,
    """                should_stop = await self._should_stop(question, report, round_num)""",
    """                # Cheap deterministic check first: two consecutive rounds
                # with almost no new findings means the topic is exhausted,
                # regardless of what the model says about its own report.
                should_stop = self._saturated_stop(round_num)
                if not should_stop:
                    should_stop = await self._should_stop(question, report, round_num)""",
    "Cheap deterministic check first"))


# ------------------------------------------- circuit breaker for the verdict call
P = "/app/src/deep_research.py"
EDITS.append((P,
    """        \"\"\"Let the LLM decide whether the report is comprehensive enough.\"\"\"""",
    """        \"\"\"Let the LLM decide whether the report is comprehensive enough.\"\"\"
        # This tiny call has proven unreliable on local reasoning engines: the
        # reply comes back empty after ~70s. Ask at most once per run, then
        # fall back to deterministic saturation instead of paying that cost
        # every round.
        if getattr(self, "_stop_llm_failed", False):
            return self._saturated_stop(round_num)""",
    "_stop_llm_failed"))

EDITS.append((P,
    """                return self._saturated_stop(round_num)""",
    """                self._stop_llm_failed = True
                return self._saturated_stop(round_num)""",
    "self._stop_llm_failed = True"))

EDITS.append((P,
    """        except Exception as e:
            logger.warning(f"Stop decision failed: {e}")
            return False  # continue on error""",
    """        except Exception as e:
            self._stop_llm_failed = True
            logger.warning(f"Stop decision failed: {e}")
            return self._saturated_stop(round_num)""",
    "logger.warning(f\"Stop decision failed: {e}\")\n            return self._saturated_stop"))


def main():
    failed = 0
    for path, old, new, marker in EDITS:
        try:
            with open(path, encoding="utf-8") as f:
                src = f.read()
        except OSError as e:
            print("MISSING FILE:", path, e)
            failed += 1
            continue
        if marker in src:
            print("skip (already patched):", path, "->", marker)
            continue
        if old not in src:
            print("FAIL anchor missing:", path, "->", marker)
            failed += 1
            continue
        if not os.path.exists(path + ".bak-depth"):
            shutil.copy2(path, path + ".bak-depth")
        with open(path, "w", encoding="utf-8") as f:
            f.write(src.replace(old, new, 1))
        print("patched:", path, "->", marker)

    # Runtime settings for the live install (data/settings.json).
    settings_path = "/app/data/settings.json"
    try:
        with open(settings_path, encoding="utf-8") as f:
            data = json.load(f)
        want = {
            "research_urls_per_round": 5,
            "research_synthesis_window": 40,
            "research_browser_fallback": False,
            "research_auto_rounds": 20,
            "research_max_time_seconds": 1700,
            "research_run_timeout_seconds": 2400,
            "search_result_count": 10,
        }
        changed = {k: v for k, v in want.items() if data.get(k) != v}
        if changed:
            data.update(changed)
            if not os.path.exists(settings_path + ".bak-depth"):
                shutil.copy2(settings_path, settings_path + ".bak-depth")
            with open(settings_path, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2)
            print("settings updated:", changed)
        else:
            print("settings already tuned")
    except (OSError, ValueError) as e:
        print("WARN: settings update failed:", e)
        failed += 1

    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
