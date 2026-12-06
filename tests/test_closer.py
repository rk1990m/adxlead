

def test_no_placeholder_booking_link():
    from salesagent import booking
    assert booking.own_link({"booking_link": "https://calendly.com/your-link/15min"}) == ""
    assert booking.own_link({}) == ""
    assert booking.own_link({"booking_link": "https://cal.com/zara/15"}) == "https://cal.com/zara/15"
