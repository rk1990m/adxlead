from salesagent import db, launch_check


def test_launch_check_never_prints_values(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("SAAS_STRIPE_SECRET_KEY", "sk_live_SECRETVALUE")
    monkeypatch.setenv("SAAS_STRIPE_WEBHOOK_SECRET", "whsec_SECRETVALUE")
    monkeypatch.setenv("APP_URL", "https://app.example.com")
    conn = db.connect(tmp_path / "t.db")
    rows = dict((n, ok) for n, ok, _ in launch_check.checks(conn))
    assert rows["Customer billing: Stripe (USD)"] is True
    assert rows["App address (https app. host)"] is True
    assert rows["Worker running"] is False
    launch_check.report(conn)
    out = capsys.readouterr().out
    assert "SECRETVALUE" not in out and "example.com" not in out
    assert "MISSING" in out


def test_keys_report_names_only(tmp_path, capsys):
    from salesagent import settings_store
    conn = db.connect(tmp_path / "t.db")
    settings_store.set_env_value(conn, "ANTHROPIC_API_KEY", "sk-ant-SECRETVALUE")
    launch_check.keys_report(conn)
    out = capsys.readouterr().out
    assert "ANTHROPIC_API_KEY" in out and "SECRETVALUE" not in out
