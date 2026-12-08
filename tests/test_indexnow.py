from salesagent import indexnow


class R:
    def __init__(self, code): self.status_code = code


def test_submits_only_new_urls(tmp_path):
    out = tmp_path / "out"; out.mkdir()
    (out / "sitemap.xml").write_text("<urlset><url><loc>https://adxlead.com</loc></url><url><loc>https://adxlead.com/blog/a</loc></url>"
                                     "<url><loc>https://evil.example/x</loc></url></urlset>")
    sent = []
    post = lambda url, json, **k: sent.append((url, json)) or R(200)
    state = tmp_path / "sent.json"
    assert indexnow.run(out, state, post=post) == (2, 2)
    assert sent[0][0] == indexnow.ENDPOINT and sent[0][1]["key"] == indexnow.KEY and "https://evil.example/x" not in sent[0][1]["urlList"]
    (out / "sitemap.xml").write_text((out / "sitemap.xml").read_text().replace("</urlset>", "<url><loc>https://adxlead.com/blog/b</loc></url></urlset>"))
    assert indexnow.run(out, state, post=post) == (1, 1) and sent[1][1]["urlList"] == ["https://adxlead.com/blog/b"]
    assert indexnow.run(out, state, post=post) == (0, 0) and len(sent) == 2


def test_key_file_is_served_on_both_hosts():
    from pathlib import Path
    from salesagent.web.app import BOTH_HOSTS
    assert (Path(indexnow.ROOT) / "frontend" / "public" / f"{indexnow.KEY}.txt").read_text() == indexnow.KEY
    assert f"/{indexnow.KEY}.txt" in BOTH_HOSTS
