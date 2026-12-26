# AI contract fixtures

Recorded OpenAI-compatible provider response shapes used by
`tests/test_ai_contract.py`. They let the AI contract tests run offline:
no network, no API keys. Keep them in this folder — the tests read them
from `tests/fixtures/ai/`.

After changing `core/_core.pyx` or `core/helpers.h`, run the manual
"Rebuild shipped cores" workflow so the shipped compiled cores match
the source again.
