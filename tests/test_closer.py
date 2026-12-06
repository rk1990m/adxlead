

def test_no_placeholder_booking_link():
    from salesagent import closer
    assert closer.booking_link({"booking_link": "https://calendly.com/your-link/15min"}) == ""
    assert closer.booking_link({}) == ""
    assert closer.booking_link({"booking_link": "https://cal.com/zara/15"}) == "https://cal.com/zara/15"
