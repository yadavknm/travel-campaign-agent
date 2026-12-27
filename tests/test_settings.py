from travel_campaign.settings import load_settings


def test_dotenv_supplies_api_key_and_models(tmp_path, monkeypatch):
    monkeypatch.setenv('OPENAI_API_KEY', 'key-from-shell')
    monkeypatch.setenv('TRAVEL_CHAT_MODEL', 'shell-chat')
    monkeypatch.chdir(tmp_path.parent)
    config = tmp_path / '.env'
    config.write_text(
        'OPENAI_API_KEY="key-from-file"\nTRAVEL_CHAT_MODEL=file-chat\nTRAVEL_EMBEDDING_MODEL=file-embedding\n',
        encoding='utf-8',
    )
    settings = load_settings(config)
    assert settings.openai_api_key == 'key-from-file'
    assert settings.chat_model == 'file-chat'
    assert settings.embedding_model == 'file-embedding'
    assert 'key-from-file' not in repr(settings)


def test_blank_dotenv_values_fall_back_to_shell_or_defaults(tmp_path, monkeypatch):
    monkeypatch.setenv('OPENAI_API_KEY', 'key-from-shell')
    monkeypatch.delenv('TRAVEL_CHAT_MODEL', raising=False)
    monkeypatch.delenv('TRAVEL_EMBEDDING_MODEL', raising=False)
    config = tmp_path / '.env'
    config.write_text('OPENAI_API_KEY=\nTRAVEL_CHAT_MODEL=\n', encoding='utf-8')

    settings = load_settings(config)
    assert settings.openai_api_key == 'key-from-shell'
    assert settings.chat_model == 'gpt-6.1-terra'
    assert settings.embedding_model == 'text-embedding-3-small'

    monkeypatch.delenv('OPENAI_API_KEY')
    assert load_settings(config).openai_api_key == ''
