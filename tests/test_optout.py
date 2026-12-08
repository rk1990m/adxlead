

def test_hiring_inboxes_are_shared_and_never_a_first_name():
    from salesagent import optout
    for email in ("recruiting@ookla.example", "dliapps@state.example", "applicantaccom@corp.example", "talent@x.example"):
        assert optout.kind(email) == "shared", email
    assert optout.greeting_name({"contact_name": "Recruiting", "email": "recruiting@ookla.example", "company": "Ookla"}) == "Ookla team"
    assert optout.greeting_name({"contact_name": "Gab", "email": "gab@fourwaves.example", "company": "Fourwaves"}) == "Gab"
