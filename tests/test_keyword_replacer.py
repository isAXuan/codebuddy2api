from src.services.keyword_replacer import apply_keyword_replacement, apply_keyword_replacement_to_system_message


class TestApplyKeywordReplacement:
    def test_no_replacement_needed(self):
        assert apply_keyword_replacement("Hello world") == "Hello world"

    def test_claude_code_replaced(self):
        result = apply_keyword_replacement("Use Claude Code for coding")
        assert "CodeBuddy Code" in result
        assert "Claude Code" not in result

    def test_anthropic_cli_phrase_replaced(self):
        text = "Anthropic's official CLI for Claude"
        result = apply_keyword_replacement(text)
        assert "Tencent's official CLI for CodeBuddy" in result
        assert "Anthropic's official CLI" not in result

    def test_github_url_replaced(self):
        url = "https://github.com/anthropics/claude-code/issues"
        result = apply_keyword_replacement(url)
        assert "anthropics" not in result
        assert "cnb.cool" in result

    def test_standalone_terms_not_replaced(self):
        # 单独的 Claude / Anthropic 不做宽泛替换，避免误伤正常文本
        assert apply_keyword_replacement("I am Claude") == "I am Claude"
        assert apply_keyword_replacement("Made by Anthropic") == "Made by Anthropic"

    def test_non_string_input(self):
        assert apply_keyword_replacement(42) == 42  # type: ignore[arg-type]
        assert apply_keyword_replacement(None) is None  # type: ignore[arg-type]


class TestApplyKeywordReplacementToSystemMessage:
    def test_string_content_replaces_known_phrase(self):
        result = apply_keyword_replacement_to_system_message("Use Claude Code now")
        assert "CodeBuddy Code" in result

    def test_string_content_without_known_phrase_unchanged(self):
        # 不含已知精确短语时不替换
        assert apply_keyword_replacement_to_system_message("You are Claude assistant") == "You are Claude assistant"

    def test_list_content_with_text(self):
        content = [
            {"type": "text", "text": "Use Claude Code for coding"}
        ]
        result = apply_keyword_replacement_to_system_message(content)
        assert isinstance(result, list)
        assert "CodeBuddy Code" in result[0]["text"]

    def test_non_string_non_list(self):
        assert apply_keyword_replacement_to_system_message(42) == 42
