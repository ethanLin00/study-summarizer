"""
Summarization pipeline using the Anthropic Claude API.

Supports:
- Per-section streaming summaries
- Prompt caching on the system prompt (saves tokens on repeated calls)
- Exponential backoff on rate-limit errors
- Global "Big Picture" synthesis across all sections
"""

import time
import random
from typing import Generator, List, Optional
import anthropic

from subject_detect import get_subject_note

# ── System prompt (cached across all calls via prompt caching) ────────────────

SYSTEM_PROMPT = """You are an expert tutor and mathematician/computer scientist helping an advanced undergraduate or graduate student study from their lecture notes. Your job is to produce a deeply useful, structured summary optimized for exam preparation and genuine understanding.

Rules:
- Precision matters: never paraphrase a definition or theorem statement in a way that loses mathematical accuracy
- Intuition also matters: always accompany formal statements with a plain-English explanation of what is really going on
- Be concise but complete — omit filler, never omit substance
- For proofs: focus on the KEY IDEA and the non-obvious step; assume the student can reconstruct routine algebra
- Use LaTeX notation inline where appropriate (wrap in $ ... $)
- Flag anything that is a "standard trick" students are expected to recognize on exams
- If content is ambiguous or the notes appear incomplete, say so explicitly rather than guessing"""

# ── Section summary template ──────────────────────────────────────────────────

SECTION_PROMPT_TEMPLATE = """\
You are summarizing **{section_title}** ({page_range}) from a {subject} course.
{subject_note_block}
Produce a structured study summary with these sections in order. Use `##` headers exactly as shown:

## A. Key Concepts & Definitions
Bulleted list of every definition introduced. **Bold** the term being defined. Include a "right mental image" or analogy in parentheses where it aids intuition.

## B. Theorems & Results
For every theorem, lemma, proposition, and corollary:
- **Name** (if named)
- Precise statement
- *Plain-English gloss: what this is really saying*
- Hypotheses: ... | Conclusion: ...

## C. Proof Sketches & Intuition
For every proof in the notes: 3-5 sentence intuitive explanation of WHY it works. Highlight the **key trick** or insight. Flag non-obvious techniques (induction on unusual quantity, diagonalization, pigeonhole in disguise, etc.).

## D. Examples & Worked Problems
List all examples with brief explanations of what they illustrate. For worked problems: identify which theorem/technique is demonstrated.

## E. Connections & Big Picture
4-6 sentences on how this material fits into the broader subject. Note dependencies ("This assumes you know X; it will be needed for Y"). Highlight recurring patterns.

## F. Common Pitfalls & Exam Traps
3-5 bullets on common mistakes or subtleties. E.g., "Don't confuse necessary vs. sufficient in the hypotheses."

## G. Quick-Reference Summary
Ultra-condensed cheat-sheet: definitions in one line, theorems in one line. Max 20 items. Suitable for last-minute review.

---

Here are the lecture notes to summarize:

{content}"""

# ── Global synthesis prompt ────────────────────────────────────────────────────

SYNTHESIS_PROMPT_TEMPLATE = """\
You have just summarized a multi-section {subject} document. Below are brief descriptions of each section:

{section_summaries}

Now write a **Global Big Picture** synthesis (use `# Global Big Picture` as the header) that:
1. Explains how all sections fit together in 5-8 sentences
2. Lists the 3-5 most important overarching theorems or ideas across the entire document
3. Notes the logical dependency chain between sections (what builds on what)
4. Highlights 2-3 recurring mathematical/conceptual patterns that appear in multiple sections
5. Ends with a "What to study first" recommendation for exam prep

Keep it under 500 words. Be concrete, not vague."""


def _build_section_prompt(
    section_title: str,
    page_range: str,
    subject: str,
    content: str,
) -> str:
    subject_note = get_subject_note(subject)
    subject_note_block = (
        f"**Subject-specific guidance:** {subject_note}\n" if subject_note else ""
    )
    return SECTION_PROMPT_TEMPLATE.format(
        section_title=section_title,
        page_range=page_range,
        subject=subject,
        subject_note_block=subject_note_block,
        content=content,
    )


def _api_call_with_backoff(fn, max_retries: int = 5):
    """Retry an API call with exponential backoff on rate-limit errors."""
    last_exc = None
    for attempt in range(max_retries):
        try:
            return fn()
        except anthropic.RateLimitError as exc:
            last_exc = exc
            delay = min((2 ** attempt) + random.uniform(0, 1), 60.0)
            print(f"  [rate limit] retrying in {delay:.1f}s (attempt {attempt + 1}/{max_retries})")
            time.sleep(delay)
        except anthropic.APIStatusError as exc:
            if exc.status_code >= 500:
                last_exc = exc
                delay = min((2 ** attempt) + random.uniform(0, 1), 60.0)
                print(f"  [server error {exc.status_code}] retrying in {delay:.1f}s")
                time.sleep(delay)
            else:
                raise
    raise last_exc


def summarize_section_streaming(
    section_title: str,
    page_start: int,
    page_end: int,
    subject: str,
    content: str,
    client: anthropic.Anthropic,
) -> Generator[str, None, None]:
    """
    Stream the summary for a single section. Yields text tokens as they arrive.
    Uses prompt caching on the system prompt to reduce costs across sections.
    """
    page_range = (
        f"p. {page_start}" if page_start == page_end
        else f"pp. {page_start}–{page_end}"
    )
    user_content = _build_section_prompt(section_title, page_range, subject, content)

    def _open_stream():
        return client.messages.stream(
            model="claude-opus-4-7",
            max_tokens=8192,
            thinking={"type": "adaptive"},
            system=[{
                "type": "text",
                "text": SYSTEM_PROMPT,
                "cache_control": {"type": "ephemeral"},  # cache system prompt
            }],
            messages=[{"role": "user", "content": user_content}],
        )

    # The stream context manager must stay open while we yield from it
    try:
        with _api_call_with_backoff(_open_stream) as stream:
            for text in stream.text_stream:
                yield text
    except anthropic.BadRequestError as exc:
        yield f"\n\n> **Error summarizing this section:** {exc.message}\n"


def summarize_section_sync(
    section_title: str,
    page_start: int,
    page_end: int,
    subject: str,
    content: str,
    client: anthropic.Anthropic,
) -> str:
    """Non-streaming version: returns the complete summary text."""
    return "".join(summarize_section_streaming(
        section_title, page_start, page_end, subject, content, client
    ))


def synthesize_big_picture(
    subject: str,
    section_titles_and_summaries: List[tuple[str, str]],
    client: anthropic.Anthropic,
) -> Generator[str, None, None]:
    """
    After all sections are summarized, generate a cross-section synthesis.
    Yields streaming text tokens.
    """
    section_summaries = "\n".join(
        f"- **{title}**: {summary[:300].strip()}..."
        for title, summary in section_titles_and_summaries
    )

    user_content = SYNTHESIS_PROMPT_TEMPLATE.format(
        subject=subject,
        section_summaries=section_summaries,
    )

    def _open_stream():
        return client.messages.stream(
            model="claude-opus-4-7",
            max_tokens=2048,
            system=[{
                "type": "text",
                "text": SYSTEM_PROMPT,
                "cache_control": {"type": "ephemeral"},
            }],
            messages=[{"role": "user", "content": user_content}],
        )

    try:
        with _api_call_with_backoff(_open_stream) as stream:
            for text in stream.text_stream:
                yield text
    except anthropic.BadRequestError as exc:
        yield f"\n\n> **Error generating Big Picture:** {exc.message}\n"


# ── Async variants (for FastAPI) ───────────────────────────────────────────────

async def summarize_section_async(
    section_title: str,
    page_start: int,
    page_end: int,
    subject: str,
    content: str,
    client: anthropic.AsyncAnthropic,
):
    """Async streaming variant for use in FastAPI endpoints."""
    page_range = (
        f"p. {page_start}" if page_start == page_end
        else f"pp. {page_start}–{page_end}"
    )
    user_content = _build_section_prompt(section_title, page_range, subject, content)

    try:
        async with client.messages.stream(
            model="claude-opus-4-7",
            max_tokens=8192,
            thinking={"type": "adaptive"},
            system=[{
                "type": "text",
                "text": SYSTEM_PROMPT,
                "cache_control": {"type": "ephemeral"},
            }],
            messages=[{"role": "user", "content": user_content}],
        ) as stream:
            async for text in stream.text_stream:
                yield text
    except anthropic.RateLimitError:
        yield "\n\n> **Rate limit reached.** Please wait a moment and try again.\n"
    except anthropic.BadRequestError as exc:
        yield f"\n\n> **Error:** {exc.message}\n"


async def synthesize_big_picture_async(
    subject: str,
    section_titles_and_summaries: List[tuple[str, str]],
    client: anthropic.AsyncAnthropic,
):
    """Async streaming variant of the Big Picture synthesis."""
    section_summaries = "\n".join(
        f"- **{title}**: {summary[:300].strip()}..."
        for title, summary in section_titles_and_summaries
    )
    user_content = SYNTHESIS_PROMPT_TEMPLATE.format(
        subject=subject,
        section_summaries=section_summaries,
    )

    try:
        async with client.messages.stream(
            model="claude-opus-4-7",
            max_tokens=2048,
            system=[{
                "type": "text",
                "text": SYSTEM_PROMPT,
                "cache_control": {"type": "ephemeral"},
            }],
            messages=[{"role": "user", "content": user_content}],
        ) as stream:
            async for text in stream.text_stream:
                yield text
    except Exception as exc:
        yield f"\n\n> **Error generating Big Picture:** {exc}\n"
