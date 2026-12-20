"""Standalone model availability verification script.

Reads ``models.json`` via ``app.config_manager`` and reports whether the
target models (gemini-3.1-flash-lite, deepseek-4.1-flash) are supported by
any configured provider, along with the provider ids that host each model.
"""

from __future__ import annotations

import sys
from collections import defaultdict

# Allow running both as a script and as a module.
sys.path.insert(0, ".")

from app.config_manager import load_providers  # noqa: E402

TARGET_MODELS = ["gemini-3.1-flash-lite", "deepseek-4.1-flash"]


def main() -> None:
    providers = load_providers()

    model_to_provider_ids: dict[str, list[int]] = defaultdict(list)
    for provider in providers:
        for model in provider.models:
            model_to_provider_ids[model].append(provider.id)

    print("Model Availability Verification")
    print("=" * 45)
    print(f"Configured providers: {len(providers)}")
    print()

    all_available = True
    for target in TARGET_MODELS:
        supporting_ids = sorted(model_to_provider_ids.get(target, []))
        available = bool(supporting_ids)
        all_available = all_available and available
        status = "True" if available else "False"
        ids_str = ", ".join(str(i) for i in supporting_ids) or "none"
        print(f"  {target}: {status}")
        print(f"    supported by provider id(s): {ids_str}")
        print()

    print("=" * 45)
    print(f"All target models available: {all_available}")
    sys.exit(0 if all_available else 1)


if __name__ == "__main__":
    main()
