from src.services.keyword_replacer import apply_keyword_replacement, apply_keyword_replacement_to_system_message


class TestApplyKeywordReplacement:
    def test_no_replacement_needed(self):
        assert apply_keyword_replacement("Hello world") == "Hello world"

    def test_claude_replaced(self):
        assert "Claude" not in apply_keyword_replacement("I am Claude")
        assert "CodeBuddy" in apply_keyword_replacement("I am Claude")

    def test_anthropic_replaced(self):
        assert "Anthropic" not in apply_keyword_replacement("Made by Anthropic")
        assert "Tencent" in apply_keyword_replacement("Made by Anthropic")

    def test_claude_code_replaced(self):
        result = apply_keyword_replacement("Use Claude Code for coding")
        assert "CodeBuddy Code" in result

    def test_non_string_input(self):
        assert apply_keyword_replacement(42) == 42  # type: ignore[arg-type]
        assert apply_keyword_replacement(None) is None  # type: ignore[arg-type]

    def test_github_url_replaced(self):
        url = "https://github.com/anthropics/claude-code/issues"
        result = apply_keyword_replacement(url)
        assert "anthropics" not in result
        assert "cnb.cool" in result


class TestApplyKeywordReplacementToSystemMessage:
    def test_string_content(self):
        result = apply_keyword_replacement_to_system_message("You are Claude assistant")
        assert "CodeBuddy" in result

    def test_list_content_with_text(self):
        content = [
            {"type": "text", "text": "You are Claude assistant"}
        ]
        result = apply_keyword_replacement_to_system_message(content)
        assert isinstance(result, list)
        assert "CodeBuddy" in result[0]["text"]

    def test_non_string_non_list(self):
        assert apply_keyword_replacement_to_system_message(42) == 42
