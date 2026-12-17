

def test_reconnect_keeps_the_same_seat(client: TestClient):
    driver = "recon-a"
    first = act(client, driver, "recon-van", "enter", position=[1, 0, 1])
    assert first["role"] == "driver"
    # A reconnect is an idempotent enter: the seat is not duplicated or lost.
    again = act(client, driver, "recon-van", "enter")
    assert again["role"] == "driver"
    assert again["occupants"] == [driver]
    assert again["driver_user_id"] == driver
