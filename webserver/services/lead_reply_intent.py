"""Classifies what an inbound reply actually means, so the pipeline knows

whether to draft a response at all and, if so, which kind. Deliberately
conservative: anything that doesn't clearly fit a category comes back
`unclear` rather than guessing, since a wrong auto-draft is worse than no
draft — the human approval gate catches bad drafts, but it can't catch a
draft that was never generated because the lead got misclassified as
"not interested" and silently opted out.
"""

from __future__ import annotations

import logging
import time
from datetime import datetime
from datetime import timedelta
from datetime import timezone
from typing import Literal

from langchain_core.messages import HumanMessage
from langchain_core.messages import SystemMessage

from config import get_llm
from services import untrusted


log = logging.getLogger(__name__)

ReplyIntent = Literal[
    'interested', 'meeting_time_proposed', 'declined', 'opt_out', 'out_of_office', 'unclear',
    'classifier_error',
]

# `classifier_error` is deliberately not a label the model may answer with: it
# means "the model call failed", which must not be mistaken for the model
# saying `unclear` (that one converts the lead to a project; a failure must not).
_VALID_INTENTS: tuple[ReplyIntent, ...] = (
    'interested', 'meeting_time_proposed', 'declined', 'opt_out', 'out_of_office', 'unclear',
)

_CLASSIFY_SYSTEM_PROMPT = (
    'Classify a B2B sales reply email into exactly one category. Respond '
    'with ONLY the category word, nothing else.\n\n'
    'Categories:\n'
    'interested - open to talking further, has not proposed a specific '
    'date/time for a call\n'
    'meeting_time_proposed - proposes or confirms a specific date/time (or a '
    'narrow range) they are available\n'
    'declined - the person rejects the offer itself (not interested, no '
    'thanks) but does not ask to be removed or left alone\n'
    'opt_out - the person asks to be removed, to unsubscribe, or to stop '
    'being contacted, or threatens to report the sender as spam\n'
    'out_of_office - an automated out-of-office / vacation auto-reply\n'
    'unclear - anything that does not clearly fit the above (confused, '
    'off-topic, ambiguous, or you are not confident)\n\n'
    'declined pauses the lead until a human reviews it, and opt_out blocks '
    'the lead for good, so use them only when the person themselves ends the '
    'conversation. A reply that postpones, redirects to someone else, raises '
    'an objection, or asks a question is not a refusal, even if it says no to '
    'something specific (the timing, the price, being the right contact). '
    'Those are unclear.\n\n'
    'When genuinely unsure between two categories, or the message is short '
    'and ambiguous, answer unclear rather than guessing. '
    + untrusted.RULE
)


# Circuit breaker: when the provider refuses calls for a reason that will not
# clear in seconds (daily free quota, no credit), stop calling it for a while
# instead of failing once per stranded lead on every 15-minute sync. In memory
# on purpose: a restart just costs one more failed call.
_blocked_until: float = 0.0


def _cooldown_seconds(error_text: str) -> float:
    """How long to stop calling the model after this error (0 = keep trying)."""
    if 'free-models-per-day' in error_text:
        now = datetime.now(timezone.utc)
        reset = (now + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
        return (reset - now).total_seconds()
    if '402' in error_text:
        return 30 * 60
    if 'RateLimit' in error_text or '429' in error_text:
        return 10 * 60
    return 0.0


def _parse_intent(raw: str) -> ReplyIntent:
    cleaned = raw.strip().lower().split()[0] if raw.strip() else ''
    cleaned = cleaned.strip('.,!"\'')
    if cleaned in _VALID_INTENTS:
        return cleaned  # type: ignore[return-value]
    log.warning('lead_reply_intent: unrecognized classifier output %r, defaulting to unclear', raw)
    return 'unclear'


async def classify_reply(*, reply_body: str, thread_context: str) -> ReplyIntent:
    """Classify one inbound reply. Never raises — returns `classifier_error`

    when the LLM call fails (outage, rate limit), so callers can leave the
    lead for a human instead of acting on a guess. An unparseable answer is
    still `unclear`: the model did answer, just not with a category.
    """
    # The answer is one word: cap output so a call stays cheap and cannot fail
    # a low-credit check that reserves the model's full default output budget.
    global _blocked_until
    if time.monotonic() < _blocked_until:
        return 'classifier_error'
    llm = get_llm().bind(max_tokens=32)
    user_content = (
        f'Prior thread (for context only):\n{thread_context}\n\n'
        f'Reply to classify:\n{untrusted.wrap("lead reply", reply_body, 1500)}'
    )
    try:
        response = await llm.ainvoke(
            [SystemMessage(content=_CLASSIFY_SYSTEM_PROMPT), HumanMessage(content=user_content)]
        )
        raw = response.content if hasattr(response, 'content') else str(response)
        return _parse_intent(raw if isinstance(raw, str) else str(raw))
    except Exception as exc:
        log.exception('lead_reply_intent: classification failed')
        cooldown = _cooldown_seconds(f'{type(exc).__name__}: {exc}')
        if cooldown > 0:
            _blocked_until = time.monotonic() + cooldown
            log.warning('lead_reply_intent: pausing classification for %d s', cooldown)
        return 'classifier_error'
