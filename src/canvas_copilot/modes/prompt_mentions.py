"""Inline `@filename` reference mentions for Image Generation prompts.

The editor and request flow share these pure helpers so mention insertion,
validation, and model-facing resolution stay consistent without depending on
Streamlit.
"""

from __future__ import annotations

import re
from collections.abc import Sequence

# Mention boundaries keep email-like text and longer filenames from matching a
# shorter attached filename, while allowing sentence punctuation after a token.
_BEFORE = r"(?<![A-Za-z0-9_.@-])"
_AFTER = r"(?![A-Za-z0-9_-])(?!\.[A-Za-z0-9])"
_UNKNOWN_MENTION = re.compile(
    r"(?<![A-Za-z0-9_.@-])@[A-Za-z0-9][A-Za-z0-9._-]*\.[A-Za-z0-9]{2,8}(?![A-Za-z0-9_-])"
)


def mention_token(name: str) -> str:
    """Return the inline token shown for an attached reference filename."""
    return f"@{name}"


def _unique_names(names: Sequence[str]) -> list[str]:
    """Deduplicate filenames case-insensitively, keeping the first casing."""
    unique: list[str] = []
    seen: set[str] = set()
    for name in names:
        if not name:
            continue
        key = name.casefold()
        if key in seen:
            continue
        seen.add(key)
        unique.append(name)
    return unique


def _known_pattern(
    names: Sequence[str],
) -> tuple[re.Pattern[str], dict[str, str]] | None:
    """Compile one boundary-aware pattern; map each group to its canonical name.

    Each canonical filename gets its own named capture group so replacement
    identifies the matched branch directly instead of re-deriving a casefold
    key under re.IGNORECASE's Unicode rules.
    """
    unique_names = sorted(_unique_names(names), key=len, reverse=True)
    if not unique_names:
        return None
    branches: list[str] = []
    branch_names: dict[str, str] = {}
    for index, name in enumerate(unique_names):
        group = f"n{index}"
        branches.append(f"(?P<{group}>{re.escape(name)})")
        branch_names[group] = name
    pattern = re.compile(
        rf"{_BEFORE}@(?:{'|'.join(branches)}){_AFTER}",
        flags=re.IGNORECASE,
    )
    return pattern, branch_names


def contains_mention(prompt: str, name: str) -> bool:
    """Whether `prompt` contains a boundary-valid, case-insensitive `@name`."""
    compiled = _known_pattern([name])
    return bool(compiled and compiled[0].search(prompt))


def append_mention(prompt: str, name: str) -> str:
    """Append `@name` once at the end of a prompt, preserving existing text."""
    if contains_mention(prompt, name):
        return prompt
    token = mention_token(name)
    if not prompt.strip():
        return token
    return f"{prompt.rstrip()} {token}"


def append_new_mentions(prompt: str, names: Sequence[str]) -> str:
    """Append every missing mention in the order given."""
    for name in names:
        prompt = append_mention(prompt, name)
    return prompt


_OPENING_PUNCTUATION = "([{\"'"
_CLOSING_PUNCTUATION = ".,!?;:)]}\"'"


def insert_mention(
    prompt: str,
    name: str,
    selection: tuple[int, int] | None = None,
) -> tuple[str, int]:
    """Insert `@name` at `selection`, replacing selected text; return (prompt, caret).

    With no known selection, falls back to the historical append-at-end
    behavior. Whitespace is added on either side only when needed to keep the
    token from gluing to adjacent words.
    """
    if selection is None:
        updated = append_mention(prompt, name)
        return updated, len(updated)

    length = len(prompt)
    start = max(0, min(int(selection[0]), length))
    end = max(0, min(int(selection[1]), length))
    if start > end:
        start, end = end, start
    if contains_mention(prompt, name):
        return prompt, start

    before = prompt[:start]
    after = prompt[end:]
    prefix = (
        " "
        if before and not before[-1].isspace() and before[-1] not in _OPENING_PUNCTUATION
        else ""
    )
    suffix = (
        " "
        if after and not after[0].isspace() and after[0] not in _CLOSING_PUNCTUATION
        else ""
    )
    insertion = f"{prefix}{mention_token(name)}{suffix}"
    return f"{before}{insertion}{after}", start + len(insertion)


def _tidy_removed_mentions_spacing(text: str) -> str:
    """Collapse whitespace left behind after deleting mention tokens."""
    text = re.sub(r"[ \t]{2,}", " ", text)
    text = re.sub(r"[ \t]+([.,!?;:)])", r"\1", text)
    text = re.sub(r"([(\[])[ \t]+", r"\1", text)
    text = re.sub(r"[ \t]+\n", "\n", text)
    text = re.sub(r"\n[ \t]+", "\n", text)
    return text.strip(" \t")


def remove_mentions(prompt: str, names: Sequence[str]) -> str:
    """Remove every boundary-valid `@name` mention and tidy leftover spacing."""
    compiled = _known_pattern(names)
    if compiled is None:
        return prompt
    pattern, _ = compiled
    if not pattern.search(prompt):
        return prompt
    return _tidy_removed_mentions_spacing(pattern.sub("", prompt))


def missing_mentions(
    prompt: str,
    names: Sequence[str],
    known_names: Sequence[str] = (),
) -> list[str]:
    """Return unmatched `@filename` tokens, unique and in appearance order.

    `names` are currently attached references. `known_names` are filenames
    previously attached in this composer session; mentions of those still in
    the prompt count as missing when no longer in `names`. This catches tokens
    the composer inserted for filenames whose syntax the generic unknown-token
    regex cannot parse (spaces, punctuation, non-ASCII).
    """
    current_keys = {name.casefold() for name in names if name}
    missing_known = [
        name
        for name in _unique_names(known_names)
        if name.casefold() not in current_keys
    ]
    compiled = _known_pattern([*names, *missing_known])
    candidates: list[tuple[int, str]] = []
    if compiled:
        pattern, branch_names = compiled
        for match in pattern.finditer(prompt):
            group = match.lastgroup
            if group is None:
                continue
            canonical = branch_names[group]
            if canonical.casefold() not in current_keys:
                candidates.append((match.start(), match.group(0)))
        # Keep offsets aligned while removing known mentions from the generic scan.
        remaining = pattern.sub(lambda match: " " * len(match.group(0)), prompt)
    else:
        remaining = prompt

    for match in _UNKNOWN_MENTION.finditer(remaining):
        candidates.append((match.start(), match.group(0)))

    seen: set[str] = set()
    missing: list[str] = []
    for _, token in sorted(candidates, key=lambda item: item[0]):
        key = token.casefold()
        if key not in seen:
            seen.add(key)
            missing.append(token)
    return missing


def resolve_mentions(prompt: str, names: Sequence[str]) -> str:
    """Replace known mentions with ordered `reference image N (filename)` text."""
    compiled = _known_pattern(names)
    if compiled is None:
        return prompt
    pattern, branch_names = compiled
    index_by_key: dict[str, int] = {}
    for index, name in enumerate(names, start=1):
        index_by_key.setdefault(name.casefold(), index)

    def replace(match: re.Match[str]) -> str:
        group = match.lastgroup
        canonical = branch_names[group] if group is not None else ""
        index = index_by_key.get(canonical.casefold())
        if index is None:
            return match.group(0)
        return f"reference image {index} ({canonical})"

    return pattern.sub(replace, prompt)
