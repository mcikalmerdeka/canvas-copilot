from __future__ import annotations

from canvas_copilot.modes import prompt_mentions as pm


class TestMentionToken:
    def test_formats_at_filename(self) -> None:
        assert pm.mention_token("anime_chara.png") == "@anime_chara.png"


class TestContainsMention:
    def test_matches_case_insensitively(self) -> None:
        assert pm.contains_mention("use @ANIME_CHARA.PNG here", "anime_chara.png")

    def test_supports_spaces_and_regex_characters_in_filenames(self) -> None:
        name = "my photo (1).png"
        assert pm.contains_mention("use @my photo (1).png here", name)

    def test_requires_boundaries(self) -> None:
        assert not pm.contains_mention("email me at name@ref.png", "ref.png")
        assert not pm.contains_mention("@ref.png.backup", "ref.png")
        assert pm.contains_mention("use @ref.png. done", "ref.png")


class TestAppendMention:
    def test_appends_to_non_empty_prompt(self) -> None:
        assert pm.append_mention("a quiet harbor", "ref.png") == "a quiet harbor @ref.png"

    def test_empty_prompt_gets_only_token(self) -> None:
        assert pm.append_mention("   ", "ref.png") == "@ref.png"

    def test_does_not_duplicate_existing_mention_case_insensitively(self) -> None:
        prompt = "use @Ref.PNG here"
        assert pm.append_mention(prompt, "ref.png") == prompt

    def test_appends_only_missing_tokens_in_order(self) -> None:
        prompt = "use @one.png"
        assert pm.append_new_mentions(prompt, ["one.png", "two.png"]) == "use @one.png @two.png"


class TestInsertMention:
    def test_inserts_at_caret_with_surrounding_spacing(self) -> None:
        assert pm.insert_mention("hello world", "ref.png", (5, 5)) == (
            "hello @ref.png world",
            14,
        )
        assert pm.insert_mention("hello world", "ref.png", (6, 6)) == (
            "hello @ref.png world",
            15,
        )

    def test_replaces_the_selected_text(self) -> None:
        assert pm.insert_mention("change X here", "ref.png", (7, 8)) == (
            "change @ref.png here",
            15,
        )

    def test_does_not_duplicate_an_existing_mention(self) -> None:
        assert pm.insert_mention("use @ref.png", "ref.png", (0, 0)) == (
            "use @ref.png",
            0,
        )

    def test_falls_back_to_appending_when_selection_is_unknown(self) -> None:
        assert pm.insert_mention("hello", "ref.png", None) == (
            "hello @ref.png",
            len("hello @ref.png"),
        )
        assert pm.insert_mention("", "ref.png", None) == ("@ref.png", len("@ref.png"))

    def test_clamps_out_of_range_selection(self) -> None:
        assert pm.insert_mention("hello", "ref.png", (-5, 99)) == (
            "@ref.png",
            len("@ref.png"),
        )

    def test_does_not_add_a_trailing_space_before_punctuation(self) -> None:
        assert pm.insert_mention("hello.", "ref.png", (5, 5)) == (
            "hello @ref.png.",
            14,
        )


class TestRemoveMentions:
    def test_removes_mention_and_tidies_whitespace(self) -> None:
        assert pm.remove_mentions("change @ref.png here", ["ref.png"]) == "change here"
        assert pm.remove_mentions("@ref.png hello", ["ref.png"]) == "hello"
        assert pm.remove_mentions("hello @ref.png", ["ref.png"]) == "hello"
        assert pm.remove_mentions("replace @ref.png.", ["ref.png"]) == "replace."

    def test_removes_every_occurrence_case_insensitively(self) -> None:
        assert pm.remove_mentions("use @Ref.PNG and @ref.png.", ["ref.png"]) == "use and."

    def test_removes_only_named_mentions(self) -> None:
        assert pm.remove_mentions(
            "keep @other.png and @ref.png", ["ref.png"]
        ) == "keep @other.png and"

    def test_leaves_boundary_invalid_text_untouched(self) -> None:
        prompt = "email name@ref.png keep @ref.png.bak"
        assert pm.remove_mentions(prompt, ["ref.png"]) == prompt

    def test_handles_multiple_names_and_newlines(self) -> None:
        prompt = "line1\n@one.png line2 @two.png."
        assert pm.remove_mentions(prompt, ["one.png", "two.png"]) == "line1\nline2."

    def test_only_mention_leaves_empty_prompt(self) -> None:
        assert pm.remove_mentions("@ref.png", ["ref.png"]) == ""


class TestMissingMentions:
    def test_lists_unique_unmatched_tokens_in_first_appearance_order(self) -> None:
        prompt = "use @ghost.png and @missing.jpg and @ghost.png"
        assert pm.missing_mentions(prompt, ["real.png"]) == ["@ghost.png", "@missing.jpg"]

    def test_known_mentions_are_not_missing(self) -> None:
        assert pm.missing_mentions("use @Real.PNG and @other.png", ["real.png"]) == ["@other.png"]

    def test_ignores_plain_handles_and_emails(self) -> None:
        prompt = "ping @handle or name@domain.com about @ref.png"
        assert pm.missing_mentions(prompt, ["ref.png"]) == []

    def test_detects_unknown_longer_name_that_starts_with_known_name(self) -> None:
        assert pm.missing_mentions("use @ref.png.bak", ["ref.png"]) == ["@ref.png.bak"]

    def test_previously_attached_names_are_missing_when_not_current(self) -> None:
        prompt = "use @my photo (1).png and @café.png and @写真.png"
        assert pm.missing_mentions(
            prompt, [], ["my photo (1).png", "café.png", "写真.png"]
        ) == ["@my photo (1).png", "@café.png", "@写真.png"]

    def test_current_attached_names_are_not_missing_registry_mentions(self) -> None:
        assert pm.missing_mentions(
            "use @my photo (1).png", ["my photo (1).png"], ["my photo (1).png"]
        ) == []


class TestResolveMentions:
    def test_resolves_every_mention_to_positional_reference(self) -> None:
        prompt = (
            "change the character in this anime character image @anime_chara.png "
            "with this chisato character in the character sheet reference @character_ref.png. "
            "follow the same style as the character image @anime_chara.png"
        )
        assert pm.resolve_mentions(prompt, ["anime_chara.png", "character_ref.png"]) == (
            "change the character in this anime character image "
            "reference image 1 (anime_chara.png) with this chisato character in the "
            "character sheet reference reference image 2 (character_ref.png). "
            "follow the same style as the character image reference image 1 (anime_chara.png)"
        )

    def test_uses_canonical_filename_casing_and_keeps_sentence_period(self) -> None:
        assert pm.resolve_mentions("use @REF.PNG.", ["ref.png"]) == "use reference image 1 (ref.png)."

    def test_longest_matching_filename_wins(self) -> None:
        assert pm.resolve_mentions(
            "use @image.png.bak", ["image.png", "image.png.bak"]
        ) == "use reference image 2 (image.png.bak)"

    def test_supports_spaces_and_regex_metacharacters(self) -> None:
        name = "my photo (1).png"
        assert pm.resolve_mentions(f"use @{name}", [name]) == (
            "use reference image 1 (my photo (1).png)"
        )

    def test_duplicate_names_map_to_first_reference(self) -> None:
        assert pm.resolve_mentions("use @ref.png", ["ref.png", "ref.png"]) == (
            "use reference image 1 (ref.png)"
        )

    def test_unknown_tokens_and_non_mentions_stay_intact(self) -> None:
        prompt = "email name@ref.png, keep @ghost.png, and @handle"
        assert pm.resolve_mentions(prompt, ["ref.png"]) == prompt

    def test_unicode_case_variants_resolve_without_crashing(self) -> None:
        assert pm.resolve_mentions("use @img.png", ["İMG.png"]) == (
            "use reference image 1 (İMG.png)"
        )
        assert pm.resolve_mentions("use @İMG.png", ["img.png"]) == (
            "use reference image 1 (img.png)"
        )
        assert pm.contains_mention("use @img.png", "İMG.png")
        assert pm.missing_mentions("use @img.png", ["İMG.png"]) == []
        assert pm.missing_mentions("use @İMG.png", ["img.png"]) == []
